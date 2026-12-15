"""Level 2 models.

1. LightGBM: one global gradient-boosting model for every store x drug, trained on the clues in features.py.
   Rows whose target day was a stock-out are left out of training: their 0 is not real demand.
2. Smoothing: a per-series statistical model. For each store x drug it keeps a smoothed level of daily demand
   (exponential smoothing, with its own smoothing speed picked per series) times a weekday pattern.
   Stock-out days are skipped, so they never pull the level down.
3. Blend: a weighted mix of the two, with the weight picked on the most recent 28 days before the origin.
"""
from __future__ import annotations

import logging
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd

from . import config as C
from .data import Panel
from .features import build, build_many, feature_columns

log = logging.getLogger(__name__)

LGB_PARAMS = {
    "objective": "tweedie", "tweedie_variance_power": 1.3, "learning_rate": 0.05,
    "num_leaves": 255, "min_data_in_leaf": 200, "feature_fraction": 0.8,
    "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0, "verbose": -1,
    "num_threads": 4, "seed": 42,   # keep the laptop usable
}
MAX_ROUNDS = 3000
TRAIN_EVERY_DAYS = 14          # one training origin every two weeks
FIRST_TRAIN_ORIGIN = "2024-03-03"


def training_origins(p: Panel, o: int) -> tuple[list[int], int]:
    """Training origins (all targets end 28+ days before o) and the validation origin o-28."""
    first = p.day(FIRST_TRAIN_ORIGIN)
    val = o - C.HORIZON
    train = list(range(val - C.HORIZON, first - 1, -TRAIN_EVERY_DAYS))[::-1]
    return train, val


def _xy(df: pd.DataFrame, feats: list[str]):
    keep = df.y.notna() & ~df.target_censored          # stock-out days are not demand
    return df.loc[keep, feats], df.loc[keep, "y"]


def train_lgbm(p: Panel, o: int, drop_features: tuple[str, ...] = ()) -> tuple[lgb.Booster, list[str], pd.DataFrame]:
    """Train on origins before o; early-stop on the validation origin. Returns the model, its features
    and the validation table (with predictions) used later for bounds and blend weights."""
    tr_o, val_o = training_origins(p, o)
    train = build_many(p, tr_o)
    val = build(p, val_o)
    feats = [f for f in feature_columns(train) if f not in drop_features]
    Xt, yt = _xy(train, feats)
    Xv, yv = _xy(val, feats)
    dt = lgb.Dataset(Xt, yt, free_raw_data=True)
    dv = lgb.Dataset(Xv, yv, reference=dt)
    model = lgb.train(LGB_PARAMS, dt, MAX_ROUNDS, valid_sets=[dv],
                      callbacks=[lgb.early_stopping(100, verbose=False)])
    log.info("lgbm origin %s: %d train rows, %d origins, best iteration %d",
             p.days[o].date(), len(Xt), len(tr_o), model.best_iteration)
    val["lgbm"] = predict_lgbm(model, feats, val)
    return model, feats, val


def predict_lgbm(model: lgb.Booster, feats: list[str], df: pd.DataFrame) -> np.ndarray:
    return np.maximum(model.predict(df[feats], num_iteration=model.best_iteration), 0)


# ---------- per-series smoothing model ----------

ALPHAS = np.array([0.02, 0.05, 0.1, 0.2, 0.35])
FIT_DAYS = 182
SCORE_DAYS = 91


def smoothing_forecast(p: Panel, o: int) -> np.ndarray:
    """Forecast (S, 28) for target days o+1..o+28."""
    D = p.demand[:, max(o - FIT_DAYS + 1, 0):o + 1]               # stock-out days are NaN
    days = p.days[max(o - FIT_DAYS + 1, 0):o + 1]
    S, T = D.shape
    dow = days.dayofweek.to_numpy()

    # weekday pattern from the last 8 weeks, shrunk toward flat when data is thin
    recent = D[:, -56:]
    rdow = dow[-56:]
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        base = np.nanmean(recent, 1, keepdims=True)
        prof = np.stack([np.nanmean(recent[:, rdow == d], 1) for d in range(7)], 1) / base
        n = np.stack([(~np.isnan(recent[:, rdow == d])).sum(1) for d in range(7)], 1)
    prof = np.where(np.isfinite(prof), prof, 1.0)
    prof = (n * prof + 4 * 1.0) / (n + 4)
    prof = prof / prof.mean(1, keepdims=True)

    x = D / prof[:, dow]                                              # weekday-adjusted demand
    # exponential smoothing for every alpha; pick the alpha with the lowest one-step error per series
    first_valid = np.where(np.isnan(x), np.inf, np.arange(T)).min(1)
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        init = np.nanmean(x[:, :28], 1)
        init = np.where(np.isnan(init), np.nanmean(x, 1), init)
    levels = np.repeat(np.nan_to_num(init)[:, None], len(ALPHAS), 1)  # (S, A)
    err = np.zeros((S, len(ALPHAS)))
    for t in range(T):
        xt = x[:, t]
        ok = ~np.isnan(xt)
        if t >= T - SCORE_DAYS:
            err[ok] += np.abs(xt[ok, None] - levels[ok])
        levels[ok] += ALPHAS[None, :] * (xt[ok, None] - levels[ok])
    best = err.argmin(1)
    level = levels[np.arange(S), best]
    level = np.where(np.isfinite(first_valid), level, np.nan)         # no history at all -> unknown

    # series with no usable history: fall back to the same drug's average level at other stores
    drug_codes = pd.factorize(p.series.drug_id)[0]
    ok = ~np.isnan(level)
    nd = np.bincount(drug_codes[ok], minlength=drug_codes.max() + 1)
    sd = np.bincount(drug_codes[ok], level[ok], minlength=drug_codes.max() + 1)
    fallback = np.where(nd > 0, sd / np.maximum(nd, 1), 0.0)[drug_codes]
    level = np.where(ok, level, fallback)

    tdow = p.days[o + 1:o + C.HORIZON + 1].dayofweek.to_numpy()
    return np.maximum(level[:, None] * prof[:, tdow], 0)


def attach_smoothing(p: Panel, o: int, df: pd.DataFrame) -> None:
    """Add a 'smoothing' column to a feature table built for origin o."""
    fc = smoothing_forecast(p, o)
    key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]])
    s = key.get_indexer(pd.MultiIndex.from_frame(df[["store_id", "drug_id"]].astype(str)))
    df["smoothing"] = fc[s, df.h.to_numpy() - 1]


# ---------- blend and bounds ----------

def wape(a, f) -> float:
    a = np.asarray(a, float)
    return float(np.abs(a - np.asarray(f, float)).sum() / max(a.sum(), 1e-9))


def pick_blend_weight(val: pd.DataFrame) -> float:
    """Weight on LightGBM (rest on smoothing) that scores best on the validation origin."""
    grid = np.linspace(0, 1, 21)
    scores = [wape(val.y, w * val.lgbm + (1 - w) * val.smoothing) for w in grid]
    return float(grid[int(np.argmin(scores))])


N_BINS = 10
TARGET_COVERAGE = 0.80          # we promise: about 80% of actual sales fall inside [low, high]
_LEVELS = np.linspace(0.02, 0.30, 29)


def _bin_quantiles(resid, b, nb, q):
    return np.array([np.quantile(resid[b == i], q) if (b == i).any() else 0.0 for i in range(nb)])


def fit_bounds(val: pd.DataFrame, col: str) -> dict:
    """Learn how far actual sales fall from the forecast, by forecast size, on the validation origin
    (the 28 days just before the forecast date, never the window being scored).
    All rows count, including stock-out and closed days, because the range is about actual sales.
    The tail level is tuned so that, after rounding to whole units, 80% of validation actuals are inside."""
    v = val[val.y.notna()]
    pred, y = v[col].to_numpy(), v.y.to_numpy()
    edges = np.unique(np.quantile(pred, np.linspace(0, 1, N_BINS + 1)[1:-1]))
    b = np.searchsorted(edges, pred)
    resid = y - pred
    best = None
    for q in _LEVELS:
        bd = {"edges": edges, "lo": _bin_quantiles(resid, b, len(edges) + 1, q),
              "hi": _bin_quantiles(resid, b, len(edges) + 1, 1 - q)}
        lo, hi = apply_bounds(pred, bd)
        cov = ((y >= lo) & (y <= hi)).mean()
        if best is None or abs(cov - TARGET_COVERAGE) < best[0]:
            best = (abs(cov - TARGET_COVERAGE), bd)
    return best[1]


def apply_bounds(pred: np.ndarray, bounds: dict) -> tuple[np.ndarray, np.ndarray]:
    b = np.searchsorted(bounds["edges"], pred)
    low = np.maximum(pred + bounds["lo"][b], 0)
    high = np.maximum(pred + bounds["hi"][b], low)
    return np.round(low), np.round(high)
