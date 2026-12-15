"""Step 2: turn history into clues (features) for each store x drug x target day.

Rule: every clue for a forecast made at origin day o uses only data from days <= o.
(Planned inputs for the target day itself are allowed: price, promo flag, calendar, holidays.)
Stock-out days are not used as demand: they read as NaN in `demand`.

One row = one series x one target day t = o + h, h = 1..28.
"""
from __future__ import annotations

import logging
import warnings

import numpy as np
import pandas as pd

from . import config as C
from .data import Panel

log = logging.getLogger(__name__)

CATEGORICAL = ["store_type", "region", "category"]


def _nanstat(fn, a):
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return fn(a, axis=1)


def _group_nanmean(x: np.ndarray, codes: np.ndarray) -> np.ndarray:
    """Mean of x over each group (ignoring NaN), broadcast back to every member. NaN if a group has no data."""
    ok = ~np.isnan(x)
    n = np.bincount(codes[ok], minlength=codes.max() + 1)
    s = np.bincount(codes[ok], x[ok], minlength=codes.max() + 1)
    with np.errstate(all="ignore"):
        return np.where(n > 0, s / np.maximum(n, 1), np.nan)[codes]


def _window(a: np.ndarray, end: int, n: int) -> np.ndarray:
    """Columns end-n+1 .. end (inclusive), clipped at 0."""
    return a[:, max(end - n + 1, 0):end + 1]


def origin_features(p: Panel, o: int) -> dict[str, np.ndarray]:
    """Clues that depend only on the origin (same for all 28 target days)."""
    D, y = p.demand, p.y
    f = {}
    for n in (7, 28, 91, 182):
        f[f"mean_{n}"] = _nanstat(np.nanmean, _window(D, o, n))
    w28 = _window(D, o, 28)
    f["std_28"] = _nanstat(np.nanstd, w28)
    f["max_28"] = _nanstat(np.nanmax, w28)
    f["zero_share_28"] = _nanstat(np.nanmean, np.where(np.isnan(w28), np.nan, w28 == 0))
    f["valid_days_28"] = (~np.isnan(w28)).sum(1).astype(np.float32)
    f["last_value"] = D[:, o]
    f["trend_28_91"] = f["mean_28"] / np.maximum(f["mean_91"], 0.1)
    f["momentum_7_28"] = f["mean_7"] / np.maximum(f["mean_28"], 0.1)

    # stock-outs
    open28 = _window(p.open_, o, 28)
    f["stockout_share_28"] = _window(p.cens, o, 28).sum(1) / np.maximum(open28.sum(1), 1)
    past_c = p.cens[:, :o + 1]
    days_back = np.argmax(past_c[:, ::-1], 1)                  # 0 = the origin day itself
    f["days_since_stockout"] = np.where(past_c.any(1), np.minimum(days_back, 365), 365).astype(np.float32)
    f["stockout_now"] = p.cens[:, o].astype(np.float32)

    # history length (days since the series first had a row, up to the origin)
    has = ~np.isnan(y[:, :o + 1])
    first = np.where(has.any(1), np.argmax(has, 1), o + 1)
    f["history_days"] = (o + 1 - first).astype(np.float32)

    # last year: how the 28 days after this date compared with the 28 days before it
    ly0 = o - 364
    if ly0 - 27 >= 0:
        before = _nanstat(np.nanmean, _window(D, ly0, 28))
        after = _nanstat(np.nanmean, D[:, ly0 + 1:ly0 + 29])
        f["ly_growth_28"] = after / np.maximum(before, 0.1)
    else:
        f["ly_growth_28"] = np.full(len(D), np.nan, np.float32)

    # same drug across all stores, and the store across all drugs (helps series with little history)
    drug_codes = pd.factorize(p.series.drug_id)[0]
    store_codes = pd.factorize(p.series.store_id)[0]
    cat_store_codes = pd.factorize(p.series.store_id + "|" + p.series.category)[0]
    f["drug_mean_28_all_stores"] = _group_nanmean(f["mean_28"], drug_codes)
    f["store_cat_mean_28"] = _group_nanmean(f["mean_28"], cat_store_codes)   # typical level for this category here
    f["store_mean_28"] = _group_nanmean(f["mean_28"], store_codes)           # store size
    # cold start: what this drug sells at other stores, scaled to this store's size
    with np.errstate(all="ignore"):
        f["drug_level_scaled_to_store"] = (f["drug_mean_28_all_stores"] * f["store_mean_28"]
                                           / np.nanmean(np.unique(f["store_mean_28"])))
    st28 = np.nansum(_window(D, o, 28), 1)
    st91 = np.nansum(_window(D, o - 28, 63), 1)
    s28 = np.bincount(store_codes, st28)
    s_prev = np.bincount(store_codes, st91) * 28 / 63
    f["store_trend_28"] = (s28 / np.maximum(s_prev, 1))[store_codes]

    # promotions and price
    f["promo_days_28"] = _window(p.promo, o, 28).sum(1).astype(np.float32)
    f["price_median_91"] = _nanstat(np.nanmedian, _window(p.price, o, 91))

    # illness: last week that ended at least ILLNESS_LAG_DAYS before the origin, and its 4-week change
    cutoff = p.days[o] - pd.Timedelta(days=C.ILLNESS_LAG_DAYS)
    wk = int(np.searchsorted(p.illness_weeks, cutoff, side="right")) - 1
    f["illness_now"] = p.illness[:, wk]
    f["illness_change_4w"] = p.illness[:, wk] - p.illness[:, max(wk - 4, 0)]
    return {k: np.asarray(v, np.float32) for k, v in f.items()}


def build(p: Panel, o: int, only_existing: bool = True) -> pd.DataFrame:
    """Feature rows for origin day index o, target days o+1..o+28."""
    of = origin_features(p, o)
    S = len(p.series)
    static = p.series
    out = []
    for h in range(1, C.HORIZON + 1):
        t = o + h
        m = p.exists[:, t] if only_existing else np.ones(S, bool)
        k = -(-h // 7)
        lags = np.stack([p.demand[:, t - 7 * (k + j)] for j in range(4)])     # all on or before o
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            sw_mean4 = np.nanmean(lags, 0)
            ly = p.demand[:, t - 364] if t - 364 >= 0 else np.full(S, np.nan)
            ly7 = np.nanmean(p.demand[:, max(t - 367, 0):max(t - 360, 1)], 1)
        d = p.days[t]
        cols = {
            "store_id": static.store_id.to_numpy(), "drug_id": static.drug_id.to_numpy(),
            "origin": np.full(S, p.days[o]), "sale_date": np.full(S, d), "h": np.full(S, h, np.int8),
            # target-day calendar (known in advance)
            "dow": np.full(S, d.dayofweek, np.int8), "dom": np.full(S, d.day, np.int8),
            "month": np.full(S, d.month, np.int8),
            "doy_sin": np.full(S, np.sin(2 * np.pi * d.dayofyear / 365.25), np.float32),
            "doy_cos": np.full(S, np.cos(2 * np.pi * d.dayofyear / 365.25), np.float32),
            "is_holiday": p.holiday[:, t], "holiday_tomorrow": p.holiday[:, t + 1],
            "promo": p.promo[:, t],
            "price_ratio": p.price[:, t] / np.maximum(of["price_median_91"], 1e-3),
            # same weekday in recent weeks, and last year
            "sw_lag1": lags[0], "sw_lag2": lags[1], "sw_lag3": lags[2], "sw_lag4": lags[3],
            "sw_mean4": sw_mean4, "ly_same_day": ly, "ly_mean7": ly7,
            # store and drug attributes
            "store_type": static.store_type.to_numpy(), "region": static.region.to_numpy(),
            "category": static.category.to_numpy(),
            "catchment_population": static.catchment_population.to_numpy(np.float32),
            "lead_time_days": static.lead_time_days.to_numpy(np.float32),
            "shelf_life_weeks": static.shelf_life_weeks.to_numpy(np.float32),
            "list_price": static.unit_price_inr.to_numpy(np.float32),
            "days_since_launch": ((d - static.launch_date).dt.days).to_numpy(np.float32),
            **of,
            # target and flags for training / scoring (never used as features)
            "y": p.y[:, t], "target_censored": p.cens[:, t], "target_open": p.open_[:, t],
        }
        out.append(pd.DataFrame({k: (v[m] if isinstance(v, np.ndarray) and len(v) == S else v)
                                 for k, v in cols.items()}))
    out = [d for d in out if len(d)]
    df = pd.concat(out, ignore_index=True)
    for c in CATEGORICAL:   # fixed category list, so tables from different origins line up
        df[c] = pd.Categorical(df[c], categories=sorted(p.series[c].dropna().unique()))
    f32 = [c for c in df.columns if df[c].dtype == np.float64]
    df[f32] = df[f32].astype(np.float32)
    return df


def build_many(p: Panel, origins: list[int]) -> pd.DataFrame:
    """Stack the feature rows of several origins (used as training data)."""
    return pd.concat([build(p, o) for o in origins], ignore_index=True)


TARGET_COLS = ["y", "target_censored", "target_open"]
ID_COLS = ["store_id", "drug_id", "origin", "sale_date"]


def feature_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if c not in TARGET_COLS + ID_COLS]
