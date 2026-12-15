"""Forecast the sealed 28-day test window and (separately, once) score it.

predict: trains on all history up to the last history day (2025-11-30) and writes
         predictions/test_predictions.csv: one row per store, drug and day of the sealed window.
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

CANDIDATES = ("lgbm", "blend", "lgbm_reconciled")


def chosen_model() -> str:
    """The candidate with the lowest WAPE on the 6 backtest windows (never chosen on the test window)."""
    f = C.OUT_LEVEL2 / "level2_comparison.csv"
    if not f.exists():
        return "lgbm"
    t = pd.read_csv(f)
    t = t[t.model.isin(CANDIDATES)]
    return str(t.sort_values("WAPE").model.iloc[0])


PRED_DIR = C.ROOT / "predictions"
PRED_FILE = PRED_DIR / "test_predictions.csv"


def predict() -> pd.DataFrame:
    p = load_panel()
    splits = load_splits()
    o = p.day(splits["history"]["end"])
    df, info = forecast_window(p, o)
    chosen = chosen_model()
    log.info("model picked on the backtest windows: %s", chosen)
    add_flags(df, chosen)
    out = pd.DataFrame({
        "store_id": df.store_id.astype(str), "drug_id": df.drug_id.astype(str),
        "date": df.sale_date.dt.strftime("%Y-%m-%d"),
        "forecast": df[chosen].round(2),
        "low": df[f"{chosen}_low"].astype(int), "high": df[f"{chosen}_high"].astype(int),
        "baseline": df["seasonal_naive"].round(2),
        "dont_trust": df["dont_trust"], "reason": df["reason"],
    })
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    out.to_csv(PRED_FILE, index=False)
    (PRED_DIR / "model_info.json").write_text(json.dumps({**info, "model": chosen}, indent=2))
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
