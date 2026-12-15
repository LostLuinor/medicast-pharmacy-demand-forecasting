"""Forecast the sealed 28-day test window and (separately, once) score it.

predict: mixes the three final models (outputs/final/, trained on all history up to 2025-11-30) and writes
         predictions/test_predictions.csv: one row per store, drug and day of the sealed window, with
         forecast (the mix), expected (average demand), low/high (80% range) and the don't-trust flags.
score:   compares that file with the sealed actuals. The actuals are not in git: recreate them with the data
         generator (Datasets/ProcessedDataset/code: python -m datagen all) and point FORECAST_SEALED_DIR at its sealed/ folder.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import models as M
from .data import load_panel, load_splits
from .evaluate import forecast_window
from .flags import add_flags

log = logging.getLogger(__name__)

# The final model: the best of Level 2, an equal mix of three different models (WAPE 0.485 on the backtest).
# Each is trained on all history up to 2025-11-30 with `python scripts/backtest_models.py <name> --final`
# (the neural ones on a GPU), which writes outputs/final/<name>.parquet.
MIX = ("nn2_raw56_ens", "seq_gru", "lgb_l1_sales")
KEYS = ["store_id", "drug_id", "sale_date"]

PRED_DIR = C.ROOT / "predictions"
PRED_FILE = PRED_DIR / "test_predictions.csv"
FINAL_DIR = C.OUT / "final"


def _mix(part: str) -> pd.DataFrame:
    out = None
    for name in MIX:
        f = FINAL_DIR / f"{name}.parquet"
        if not f.exists():
            raise FileNotFoundError(f"{f} missing: run python scripts/backtest_models.py {name} --final")
        d = pd.read_parquet(f)
        d = d[d.part == part][KEYS + ["forecast"]].rename(columns={"forecast": name})
        d["store_id"], d["drug_id"] = d.store_id.astype(str), d.drug_id.astype(str)
        d["sale_date"] = pd.to_datetime(d.sale_date)
        out = d if out is None else out.merge(d, on=KEYS)
    out["mix"] = out[list(MIX)].mean(1)
    return out[KEYS + ["mix"]]


def predict() -> pd.DataFrame:
    """forecast = the mix (median-style, what WAPE scores). expected = LightGBM aimed at the average demand,
    used for chain totals and reorder quantities (median forecasts add up to too little)."""
    p = load_panel()
    splits = load_splits()
    o = p.day(splits["history"]["end"])
    df, info = forecast_window(p, o)                    # features, baseline and the average LightGBM ("lgbm")
    for c in ("store_id", "drug_id"):
        df[c] = df[c].astype(str)
    df = df.merge(_mix("test"), on=KEYS, how="left")
    if df.mix.isna().any():
        raise ValueError(f"{int(df.mix.isna().sum())} rows have no mix forecast")
    val = _mix("val")                                   # the 28 days before the window, to fit the 80% range
    key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]].astype(str))
    si = key.get_indexer(pd.MultiIndex.from_frame(val[["store_id", "drug_id"]]))
    ti = p.days.get_indexer(val.sale_date)
    val["y"] = np.where(p.exists[si, ti], p.y[si, ti], np.nan)
    bounds = M.fit_bounds(val, "mix")
    df["mix_low"], df["mix_high"] = M.apply_bounds(df.mix.to_numpy(), bounds)
    add_flags(df, "mix")
    out = pd.DataFrame({
        "store_id": df.store_id, "drug_id": df.drug_id,
        "date": df.sale_date.dt.strftime("%Y-%m-%d"),
        "forecast": df["mix"].round(2),
        "expected": df["lgbm"].round(2),
        "low": df["mix_low"].astype(int), "high": df["mix_high"].astype(int),
        "baseline": df["seasonal_naive"].round(2),
        "dont_trust": df["dont_trust"], "reason": df["reason"],
    }).sort_values(["store_id", "drug_id", "date"])
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    out.to_csv(PRED_FILE, index=False)
    (PRED_DIR / "model_info.json").write_text(json.dumps({
        "model": "mix: " + " + ".join(MIX), "forecast": "equal mix of the three (median-style)",
        "expected": "LightGBM, average demand (for chain totals and reorders)",
        "trained_up_to": info["origin"], "backtest_wape": 0.4845}, indent=2))
    log.info("wrote %d forecasts for %s .. %s to %s", len(out), out.date.min(), out.date.max(), PRED_FILE)
    return out


def score(sealed_dir: str | None = None) -> pd.DataFrame:
    sealed = Path(sealed_dir or os.environ.get("FORECAST_SEALED_DIR") or C.DATA / "sealed")
    pred = pd.read_csv(PRED_FILE, parse_dates=["date"])
    rows = []
    for name, file in (("with kickoff events (official)", "test_actuals.parquet"),
                       ("same window without kickoff events", "test_actuals_normal.parquet")):
        path = sealed / file
        if not path.exists():
            raise FileNotFoundError(f"{path} not found: recreate the sealed set with the data generator")
        act = pd.read_parquet(path).rename(columns={"sale_date": "date"})
        d = pred.merge(act[["store_id", "drug_id", "date", "units_sold"]], on=["store_id", "drug_id", "date"],
                       how="outer", indicator=True)
        if (d._merge != "both").any():
            raise ValueError(f"predictions and actuals do not line up: {d._merge.value_counts().to_dict()}")
        rows.append({"test window": name, "rows": len(d),
                     "baseline WAPE": round(M.wape(d.units_sold, d.baseline), 4),
                     "model WAPE": round(M.wape(d.units_sold, d.forecast), 4),
                     "inside bounds": round(float(((d.units_sold >= d.low) & (d.units_sold <= d.high)).mean()), 4)})
    out = pd.DataFrame(rows)
    out.to_csv(C.OUT_LEVEL2 / "test_score.csv", index=False)
    log.info("sealed test score:\n%s", out.to_string(index=False))
    return out
