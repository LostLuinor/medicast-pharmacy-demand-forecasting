"""Load a forecast release (Forecasting/outputs/release: forecast.csv + model_card.json) into the database.

A release is checked before anything is written: every store and drug code must exist, every row must have a
forecast, low <= high, and the dates must match the model card. Loading is one transaction, so a bad file never
replaces the forecast the app is serving. Loading the same file twice does not duplicate it.
"""

import hashlib
import io
import json
import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, text

log = logging.getLogger("medicast")
COLUMNS = ["store_id", "drug_id", "date", "forecast", "low", "high", "expected", "dont_trust", "reason"]


class ReleaseError(ValueError):
    """The release folder is missing something or its data does not fit the database."""


def read_release(folder: Path) -> tuple[pd.DataFrame, dict, str]:
    folder = Path(folder)
    csv, card_file = folder / "forecast.csv", folder / "model_card.json"
    for f in (csv, card_file):
        if not f.is_file():
            raise ReleaseError(f"missing {f}. Run `python -m forecast release` in Forecasting/ first.")
    raw = csv.read_bytes()
    card = json.loads(card_file.read_text())
    df = pd.read_csv(io.BytesIO(raw), dtype={"store_id": str, "drug_id": str, "reason": str},
                     keep_default_na=False, na_values={"forecast": [""], "low": [""], "high": [""], "expected": [""]})
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise ReleaseError(f"forecast.csv lacks columns {sorted(missing)}")
    df = df[COLUMNS].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    if df[["forecast", "low", "high", "expected"]].isna().any().any():
        raise ReleaseError("forecast.csv has empty forecast, low, high or expected values")
    if (df.low > df.high).any() or (df[["forecast", "low", "expected"]] < 0).any().any():
        raise ReleaseError("forecast.csv has negative values or low above high")
    if df.duplicated(["store_id", "drug_id", "date"]).any():
        raise ReleaseError("forecast.csv has more than one row for a store, drug and day")
    start, end = str(df.date.min()), str(df.date.max())
    window = card.get("window", {})
    if (window.get("start"), window.get("end")) != (start, end):
        raise ReleaseError(f"model_card.json window {window} does not match the file ({start} to {end})")
    df["dont_trust"] = df.dont_trust.astype(str).str.lower().isin(["true", "1"])
    df["reason"] = df.reason.fillna("").str.slice(0, 80)
    return df, card, hashlib.sha256(raw).hexdigest()


def load_release(conn: Connection, folder: Path, activate: bool = True) -> dict:
    """Load (or find) the release and, by default, make it the forecast the app serves. Caller commits."""
    df, card, sha = read_release(folder)
    found = conn.execute(text("SELECT id FROM forecast_run WHERE file_sha256 = :s"), {"s": sha}).scalar()
    if found is None:
        stores = dict(conn.execute(text("SELECT code, id FROM store")).all())
        drugs = dict(conn.execute(text("SELECT code, id FROM drug")).all())
        unknown_s = sorted(set(df.store_id) - set(stores))
        unknown_d = sorted(set(df.drug_id) - set(drugs))
        if unknown_s or unknown_d:
            raise ReleaseError(f"codes not in the database: stores {unknown_s[:10]}, drugs {unknown_d[:10]}")
        found = conn.execute(
            text("""INSERT INTO forecast_run (model, about, window_start, window_end, trained_through, rows,
                                              model_card, file_sha256)
                    VALUES (:m, :a, :ws, :we, :tt, :n, CAST(:card AS jsonb), :sha) RETURNING id"""),
            {"m": card.get("model", "unknown")[:60], "a": (card.get("about") or "")[:255],
             "ws": df.date.min(), "we": df.date.max(), "tt": card.get("trained_through") or df.date.min(),
             "n": len(df), "card": json.dumps(card), "sha": sha},
        ).scalar()
        rows = pd.DataFrame({"run_id": found, "store_id": df.store_id.map(stores), "drug_id": df.drug_id.map(drugs),
                             "forecast_date": df.date, "forecast": df.forecast, "low": df.low.astype(int),
                             "high": df.high.astype(int), "expected": df.expected, "dont_trust": df.dont_trust,
                             "reason": pd.Series([r or None for r in df.reason], dtype=object)})
        cur = conn.connection.cursor()                  # psycopg COPY: ~160k rows in a few seconds
        with cur.copy("COPY demand_forecast (run_id, store_id, drug_id, forecast_date, forecast, low, high, "
                      "expected, dont_trust, reason) FROM STDIN") as copy:
            for r in rows.itertuples(index=False):
                copy.write_row(r)
        log.info("forecast run %s: loaded %d rows of %s", found, len(rows), card.get("model"))
    else:
        log.info("forecast run %s: this file is already loaded", found)
    if activate:
        activate_run(conn, found)
    return {"run_id": found, "model": card.get("model"), "rows": len(df), "activated": activate}


def activate_run(conn: Connection, run_id: int) -> None:
    if conn.execute(text("SELECT 1 FROM forecast_run WHERE id = :i"), {"i": run_id}).scalar() is None:
        raise ReleaseError(f"no forecast run {run_id}")
    conn.execute(text("UPDATE forecast_run SET is_active = false WHERE is_active AND id <> :i"), {"i": run_id})
    conn.execute(text("UPDATE forecast_run SET is_active = true, activated_at = now() WHERE id = :i AND NOT is_active"),
                 {"i": run_id})
