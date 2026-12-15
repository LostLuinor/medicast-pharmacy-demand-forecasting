"""Step 1: the baseline every model must beat.

Seasonal naive: each day in the 28-day window is forecast with what sold on the same weekday
in the last week before the origin. A series with no sale that week gets 0.
Also reported, for reference: the mean of the last 4 same weekdays (a slightly smarter rule).
"""
from __future__ import annotations

import json
import logging
import warnings

import numpy as np
import pandas as pd

from . import config as C
from .data import Panel, load_panel, load_splits
from .metrics import wape

log = logging.getLogger(__name__)


def seasonal_naive(p: Panel, o: int, h: int) -> np.ndarray:
    """Forecast for day o+h: same weekday, last week before origin o."""
    k = -(-h // 7)                       # weeks back so the lag day is on or before the origin
    return np.nan_to_num(p.y[:, o + h - 7 * k], nan=0.0)


def same_weekday_mean4(p: Panel, o: int, h: int) -> np.ndarray:
    k = -(-h // 7)
    lags = np.stack([p.y[:, o + h - 7 * (k + j)] for j in range(4)])
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nan_to_num(np.nanmean(lags, 0), nan=0.0)


def backtest(p: Panel, windows: list[dict], methods: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    preds, rows = [], []
    for w in windows:
        o = p.day(w["origin"])
        for h in range(1, C.HORIZON + 1):
            t = o + h
            m = p.exists[:, t]
            df = pd.DataFrame({"origin": w["origin"], "store_id": p.series.store_id[m].to_numpy(),
                               "drug_id": p.series.drug_id[m].to_numpy(), "sale_date": p.days[t],
                               "h": h, "actual": p.y[m, t]})
            for name, fn in methods.items():
                df[name] = fn(p, o, h)[m]
            preds.append(df)
    preds = pd.concat(preds, ignore_index=True)
    for origin, g in preds.groupby("origin"):
        rows.append({"origin": origin, "rows": len(g), "units": int(g.actual.sum()),
                     **{n: round(wape(g.actual, g[n]), 4) for n in methods}})
    rows.append({"origin": "ALL", "rows": len(preds), "units": int(preds.actual.sum()),
                 **{n: round(wape(preds.actual, preds[n]), 4) for n in methods}})
    return pd.DataFrame(rows), preds


def run(source: str = "files") -> pd.DataFrame:
    p = load_panel(source=source)
    log.info("sales read from %s: %d series x %d days", source, len(p.series), len(p.days))
    splits = load_splits()
    methods = {"seasonal_naive": seasonal_naive, "same_weekday_mean4": same_weekday_mean4}
    summary, preds = backtest(p, splits["backtest"], methods)
    C.OUT_BASELINE.mkdir(parents=True, exist_ok=True)
    summary.to_csv(C.OUT_BASELINE / "baseline_backtest.csv", index=False)
    preds.to_parquet(C.OUT_BASELINE / "baseline_predictions.parquet", index=False)
    (C.OUT_BASELINE / "baseline_backtest.json").write_text(json.dumps(summary.to_dict("records"), indent=2))
    by_h = pd.DataFrame({n: preds.groupby("h").apply(lambda d, n=n: wape(d.actual, d[n]), include_groups=False)
                         for n in methods}).round(4)
    by_h.to_csv(C.OUT_BASELINE / "baseline_wape_by_forecast_day.csv")   # Level 1 output: WAPE by forecast day
    log.info("baseline WAPE by window:\n%s", summary.to_string(index=False))
    return summary
