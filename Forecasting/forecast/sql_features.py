"""Lag and rolling-mean features computed in PostgreSQL with window functions (sql/features.sql).

The same clues forecast/features.py builds in numpy, made by the database: lags of 1, 7, 14 and 28 days and
7- and 28-day means of demand, with every window frame ending the day before the forecast day.

    python -m forecast sql-features --as-of 2025-11-30           # features for a forecast made at that origin
    python -m forecast sql-features --as-of 2025-11-30 --check   # ...and compare with the numpy features
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C

log = logging.getLogger(__name__)

SQL = (Path(__file__).resolve().parents[1] / "sql" / "features.sql").read_text(encoding="utf-8")
COLUMNS = ["lag_1", "lag_7", "lag_14", "lag_28", "mean_7", "mean_28", "valid_days_28"]


def features(start: date, end: date, conn=None) -> pd.DataFrame:
    """One row per store x drug x forecast day in [start, end]. Reads daily_sales only before `start`... `end`."""
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    if conn is None:
        import psycopg
        from .db import _settings
        with psycopg.connect(**_settings()) as c:
            return features(start, end, c)
    with conn.cursor() as cur:
        cur.execute(SQL, {"start": start, "end": end})            # parameterised: dates are never pasted in
        df = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
    df["forecast_day"] = pd.to_datetime(df["forecast_day"])
    for c in COLUMNS:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    return df


def as_of(origin: date, conn=None) -> pd.DataFrame:
    """Features for a forecast made at `origin`: the rows for day origin + 1, so data up to origin only."""
    return features(origin + timedelta(days=1), origin + timedelta(days=1), conn)


def check(origin: date) -> pd.DataFrame:
    """Compare with the numpy features (forecast/features.py, forecast/data.py) for the same origin."""
    from . import data
    from .features import origin_features
    p = data.load_panel()
    o = p.day(pd.Timestamp(origin))
    f = origin_features(p, o)
    ref = pd.DataFrame({"store_id": p.series.store_id.to_numpy(), "drug_id": p.series.drug_id.to_numpy(),
                        "lag_1": p.demand[:, o], "lag_7": p.demand[:, o - 6], "lag_14": p.demand[:, o - 13],
                        "lag_28": p.demand[:, o - 27], "mean_7": f["mean_7"], "mean_28": f["mean_28"],
                        "valid_days_28": f["valid_days_28"]})
    got = as_of(origin)
    m = got.merge(ref, on=["store_id", "drug_id"], suffixes=("_sql", "_numpy"))
    rows = []
    for c in COLUMNS:
        a, b = m[f"{c}_sql"].to_numpy(float), m[f"{c}_numpy"].to_numpy(float)
        both = ~np.isnan(a) & ~np.isnan(b)
        rows.append({"feature": c, "series": len(m), "same missing": int((np.isnan(a) == np.isnan(b)).sum()),
                     "max abs difference": float(np.abs(a[both] - b[both]).max()) if both.any() else 0.0})
    return pd.DataFrame(rows)


def run(origin: str, do_check: bool) -> None:
    o = date.fromisoformat(origin)
    df = as_of(o)
    out = C.OUT / "sql_features"
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / f"as_of_{o}.parquet", index=False)
    log.info("sql features as of %s: %d series -> %s", o, len(df), out)
    if do_check:
        res = check(o)
        res.to_csv(out / f"check_{o}.csv", index=False)
        log.info("SQL vs numpy features:\n%s", res.to_string(index=False))
