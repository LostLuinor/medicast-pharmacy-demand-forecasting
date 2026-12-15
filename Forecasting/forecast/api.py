"""Forecast API.

Run:  uvicorn forecast.api:app --port 8001     (from the Forecasting folder)
Docs: http://localhost:8001/docs

Serves the committed forecasts (predictions/test_predictions.csv) and reorder suggestions.
Stock on hand comes from the database (inventory table, parameterised query); if the database is
not reachable it falls back to the last closing stock in the sales history file, and says so.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query

from . import config as C
from .reorder import reorder_quantity

log = logging.getLogger("forecast.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

PRED_FILE = Path(os.environ.get("FORECAST_PREDICTIONS_FILE") or C.ROOT / "predictions" / "test_predictions.csv")
STORE_RE = re.compile(r"^S\d{2}$")
DRUG_RE = re.compile(r"^D\d{3}$")

app = FastAPI(title="MediCast forecast API", version="1.0",
              description="28-day forecasts per store and drug, with an 80% range, trust flags and reorder quantities.")


@lru_cache(maxsize=1)
def predictions() -> pd.DataFrame:
    if not PRED_FILE.exists():
        raise RuntimeError(f"predictions file not found: {PRED_FILE} (run: python -m forecast predict)")
    df = pd.read_csv(PRED_FILE, dtype={"store_id": str, "drug_id": str}, keep_default_na=False)
    df["dont_trust"] = df["dont_trust"].astype(str).str.lower().eq("true") if "dont_trust" in df else False
    if "reason" not in df:
        df["reason"] = ""
    log.info("loaded %d forecasts from %s", len(df), PRED_FILE)
    return df


@lru_cache(maxsize=1)
def stores() -> pd.DataFrame:
    return pd.read_parquet(C.PROCESSED / "stores.parquet").set_index("store_id")


def _check_store(store_id: str) -> None:
    if not STORE_RE.match(store_id):
        raise HTTPException(422, "store_id must look like S01")
    if store_id not in set(predictions().store_id):
        raise HTTPException(404, f"no forecasts for store {store_id}")


def _check_drug(drug_id: str) -> None:
    if not DRUG_RE.match(drug_id):
        raise HTTPException(422, "drug_id must look like D001")
    if drug_id not in set(predictions().drug_id):
        raise HTTPException(404, f"no forecasts for drug {drug_id}")


def stock_on_hand(store_id: str, drug_id: str) -> tuple[float, str]:
    """Current stock: database first, history file as fallback."""
    try:
        import psycopg

        from .db import _settings
        with psycopg.connect(**_settings(), connect_timeout=3) as conn, conn.cursor() as cur:
            cur.execute("""SELECT i.current_stock FROM inventory i
                           JOIN store s ON s.id = i.store_id JOIN drug d ON d.id = i.drug_id
                           WHERE s.code = %s AND d.code = %s""", (store_id, drug_id))
            row = cur.fetchone()
        if row is not None:
            return float(row[0]), "database"
    except Exception as e:  # database down or not configured: fall back, but log it
        log.warning("database stock lookup failed (%s); using sales history file", type(e).__name__)
    h = pd.read_parquet(C.PROCESSED / "sales_history.parquet", columns=["store_id", "drug_id", "sale_date", "closing_stock"],
                        filters=[("store_id", "==", store_id), ("drug_id", "==", drug_id)])
    if h.empty:
        raise HTTPException(404, f"no stock record for {store_id}/{drug_id}")
    return float(h.sort_values("sale_date").closing_stock.iloc[-1]), "sales history file"


@app.get("/health", summary="Is the service up and are forecasts loaded?")
def health():
    try:
        n = len(predictions())
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    return {"status": "ok", "forecast_rows": n}


@app.get("/version", summary="Code commit and model version")
def version():
    sha = os.environ.get("GIT_SHA")
    if not sha:
        try:
            sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=C.ROOT,
                                 timeout=5).stdout.strip() or "unknown"
        except Exception:
            sha = "unknown"
    info_file = PRED_FILE.parent / "model_info.json"
    info = json.loads(info_file.read_text()) if info_file.exists() else {}
    return {"commit_sha": sha, "model": info.get("model", "unknown"),
            "trained_up_to": info.get("trained_up_to", info.get("origin", "unknown"))}


@app.get("/forecast", summary="Daily forecast for one store and drug")
def forecast(store_id: str = Query(..., examples=["S01"]), drug_id: str = Query(..., examples=["D001"])):
    _check_store(store_id)
    _check_drug(drug_id)
    d = predictions()
    rows = d[(d.store_id == store_id) & (d.drug_id == drug_id)].sort_values("date")
    if rows.empty:
        raise HTTPException(404, f"{drug_id} is not stocked at {store_id}")
    return {"store_id": store_id, "drug_id": drug_id,
            "days": rows[[c for c in ("date", "forecast", "expected", "low", "high", "dont_trust", "reason")
                          if c in rows]].to_dict("records")}


@app.get("/forecast/chain", summary="Chain-wide daily total for one drug (sum of all stores)")
def chain(drug_id: str = Query(..., examples=["D001"])):
    """The chain total is the sum of the stores' expected (average) demand, so store and chain numbers always
    match. The median-style forecast is not summed: medians add up to too little."""
    _check_drug(drug_id)
    d = predictions()
    col = "expected" if "expected" in d else "forecast"
    g = d[d.drug_id == drug_id].groupby("date").agg(forecast=(col, "sum"), stores=("store_id", "nunique"))
    return {"drug_id": drug_id, "days": g.round(1).reset_index().to_dict("records")}


@app.get("/reorder", summary="Suggested order quantity for one store and drug")
def reorder(store_id: str = Query(..., examples=["S01"]), drug_id: str = Query(..., examples=["D001"])):
    _check_store(store_id)
    _check_drug(drug_id)
    d = predictions()
    rows = d[(d.store_id == store_id) & (d.drug_id == drug_id)].sort_values("date")
    if rows.empty:
        raise HTTPException(404, f"{drug_id} is not stocked at {store_id}")
    stock, source = stock_on_hand(store_id, drug_id)
    lead = int(stores().loc[store_id, "lead_time_days"])
    out = reorder_quantity(rows, stock, lead)
    log.info("reorder %s/%s: stock %s (%s), lead %d d -> order %d", store_id, drug_id, stock, source, lead,
             out["order_quantity"])
    return {"store_id": store_id, "drug_id": drug_id, "lead_time_days": lead, "stock_source": source, **out}
