"""Daily demand level for series with no usable history at the origin.

Order of fallbacks, all from days <= o:
  1. the same drug in other stores: median demand per 50k catchment people over the last 28 days,
     scaled to this store's catchment;
  2. a drug with no sales anywhere yet (it launches in the window): the median per-50k level of past
     launches in the same category over their first 28 days on sale, else of all past launches.
The result is a flat daily level; callers apply the store's weekday and open-day pattern.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _per50k(p, o: int, n: int = 28) -> np.ndarray:
    w = p.demand[:, max(o - n + 1, 0):o + 1]
    with np.errstate(all="ignore"), np.testing.suppress_warnings() as sup:
        sup.filter(RuntimeWarning)
        m = np.nanmean(w, 1)
    return m / (p.series.catchment_population.to_numpy() / 50_000)


def _launch_curve_level(p, o: int) -> pd.Series:
    """Per category: median per-50k demand of launched series over their first 28 stocked days."""
    has = ~np.isnan(p.demand[:, :o + 1])
    first = np.where(has.any(1), np.argmax(has, 1), -1)
    launch = (p.series.launch_date >= "2024-06-01").to_numpy() & (first >= 0) & (first + 28 <= o)
    vals = np.full(len(p.series), np.nan)
    for i in np.flatnonzero(launch):
        vals[i] = np.nanmean(p.demand[i, first[i]:first[i] + 28])
    vals = vals / (p.series.catchment_population.to_numpy() / 50_000)
    df = pd.DataFrame({"category": p.series.category, "v": vals}).dropna()
    by_cat = df.groupby("category").v.median()
    by_cat["__all__"] = df.v.median() if len(df) else 1.0
    return by_cat


def store_dow_profile(p, o: int, n: int = 91) -> np.ndarray:
    """(S, 7) each store's weekday shape (mean 1), closed days included, from the last n days."""
    store = pd.factorize(p.series.store_id)[0]
    lo = max(o - n + 1, 0)
    dow = p.days.dayofweek.to_numpy()[lo:o + 1]
    tot = np.nan_to_num(p.demand[:, lo:o + 1])
    prof = np.zeros((store.max() + 1, 7))
    for d in range(7):
        prof[:, d] = np.bincount(store, tot[:, dow == d].sum(1), minlength=store.max() + 1)
    prof = prof / np.maximum(prof.mean(1, keepdims=True), 1e-9)
    return prof[store]


def daily(p, o: int, horizon: int) -> np.ndarray:
    """(S, horizon) cold-start forecasts; NaN for series that have history."""
    lv = level(p, o)
    prof = store_dow_profile(p, o)
    dows = p.days.dayofweek.to_numpy()[o + 1:o + 1 + horizon]
    return lv[:, None] * prof[:, dows]


def level(p, o: int) -> np.ndarray:
    """(S,) daily level for series with no demand history at o; NaN for series that have history."""
    S = len(p.series)
    has_hist = (~np.isnan(p.demand[:, :o + 1])).any(1)
    pop = p.series.catchment_population.to_numpy() / 50_000
    per50k = _per50k(p, o)
    drug = p.series.drug_id.to_numpy()
    drug_med = pd.Series(per50k).groupby(drug).median()
    curve = _launch_curve_level(p, o)
    out = np.full(S, np.nan)
    for i in np.flatnonzero(~has_hist):
        v = drug_med.get(drug[i], np.nan)
        if np.isnan(v):
            v = curve.get(p.series.category.iat[i], curve["__all__"])
        out[i] = v * pop[i]
    return out
