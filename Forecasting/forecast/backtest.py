"""Rolling-origin backtest shared by every model.

A model is any object with a `name` and a `forecast(p, o) -> Forecast` method. The harness gives it
`panel.as_of(o)`, a copy where nothing after the origin is visible, so a model cannot leak by accident.
It then scores the forecasts against the real sales of the 28 days after the origin.

Folds: the 6 committed windows in splits.json, plus one December stress window (origin 2024-12-01) because
the sealed test window is December and the committed windows only cover June to November. The stress window
is defined here in code; splits.json and the sealed test set are not changed.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C
from .data import Panel, load_panel, load_splits, series_regime
from .metrics import coverage, wape

log = logging.getLogger(__name__)

STRESS_FOLDS = [{"origin": "2024-12-01", "start": "2024-12-02", "end": "2024-12-29", "kind": "stress"}]
LEVEL = 0.80          # the low/high bounds aim to hold 80% of actual sales


@dataclass
class Forecast:
    point: np.ndarray                     # (S, H) the forecast scored by WAPE
    low: np.ndarray | None = None         # (S, H) lower bound
    high: np.ndarray | None = None        # (S, H) upper bound
    extra: dict = field(default_factory=dict)   # other (S, H) columns to keep, e.g. mean and median


def folds(include_stress: bool = True) -> list[dict]:
    out = [{**w, "kind": "backtest"} for w in load_splits()["backtest"]]
    return out + (STRESS_FOLDS if include_stress else [])


def test_origin(p: Panel) -> int:
    return p.day(load_splits()["test"]["start"]) - 1


def _clean(fc: Forecast, H: int, S: int) -> Forecast:
    def fix(a):
        if a is None:
            return None
        a = np.asarray(a, np.float64)
        assert a.shape == (S, H), f"forecast shape {a.shape}, expected {(S, H)}"
        return np.maximum(np.nan_to_num(a, nan=0.0), 0.0)
    return Forecast(fix(fc.point), fix(fc.low), fix(fc.high), {k: fix(v) for k, v in fc.extra.items()})


def _long(p: Panel, o: int, fc: Forecast, H: int, with_actuals: bool) -> pd.DataFrame:
    regime = series_regime(p.as_of(o), o)
    parts = []
    for h in range(1, H + 1):
        t = o + h
        m = p.exists[:, t]
        d = {"origin": p.days[o], "store_id": p.series.store_id.to_numpy()[m],
             "drug_id": p.series.drug_id.to_numpy()[m], "sale_date": p.days[t], "h": h,
             "regime": regime[m], "category": p.series.category.to_numpy()[m],
             "store_type": p.series.store_type.to_numpy()[m],
             "forecast": fc.point[m, h - 1]}
        if fc.low is not None:
            d["low"], d["high"] = fc.low[m, h - 1], fc.high[m, h - 1]
        for k, v in fc.extra.items():
            d[k] = v[m, h - 1]
        if with_actuals:
            d["actual"] = p.y[m, t]
            d["censored"] = p.cens[m, t]
            d["is_open"] = p.open_[m, t]
        parts.append(pd.DataFrame(d))
    return pd.concat(parts, ignore_index=True)


def run(model, p: Panel | None = None, fold_list: list[dict] | None = None, save: bool = True) -> pd.DataFrame:
    """Backtest `model` on every fold. Returns (and saves) one row per series x target day x fold."""
    p = p if p is not None else load_panel()
    fold_list = fold_list if fold_list is not None else folds()
    H = C.HORIZON
    out = []
    for w in fold_list:
        o = p.day(w["origin"])
        t0 = time.time()
        fc = _clean(model.forecast(p.as_of(o), o), H, len(p.series))
        df = _long(p, o, fc, H, with_actuals=True)
        df["fold_kind"] = w.get("kind", "backtest")
        df["seconds"] = round(time.time() - t0, 1)          # train + forecast time for this window
        out.append(df)
        log.info("%s origin %s: WAPE %.4f (%.0fs)", model.name, w["origin"], wape(df.actual, df.forecast),
                 time.time() - t0)
    res = pd.concat(out, ignore_index=True)
    if save:
        (C.OUT / "backtest").mkdir(parents=True, exist_ok=True)
        res.to_parquet(C.OUT / "backtest" / f"{model.name}.parquet", index=False)
    return res


def predict_test(model, p: Panel | None = None) -> pd.DataFrame:
    """Forecast the sealed window from its origin (the last history day) and write the predictions file."""
    p = p if p is not None else load_panel()
    o = test_origin(p)
    H = C.HORIZON
    fc = _clean(model.forecast(p.as_of(o), o), H, len(p.series))
    df = _long(p, o, fc, H, with_actuals=False)
    cols = ["store_id", "drug_id", "sale_date", "forecast"] + (["low", "high"] if fc.low is not None else [])
    folder = C.OUT / "models" / model.name
    folder.mkdir(parents=True, exist_ok=True)
    df[cols].to_csv(folder / "test_predictions.csv", index=False)
    log.info("%s: wrote %d test predictions", model.name, len(df))
    return df


def summarize(df: pd.DataFrame, by: str | list[str] | None = None, col: str = "forecast") -> pd.DataFrame:
    """WAPE, bias (forecast / actual - 1) and bound coverage, overall or per group."""
    def one(g):
        r = {"rows": len(g), "units": float(g.actual.sum()), "wape": wape(g.actual, g[col]),
             "bias": float(g[col].sum() / max(g.actual.sum(), 1e-9) - 1)}
        if "low" in g and col == "forecast":
            r["coverage"] = coverage(g.actual, g.low, g.high)
        return pd.Series(r)
    if by is None:
        return one(df).to_frame().T
    return df.groupby(by, observed=True).apply(one, include_groups=False)


def chain_wape(df: pd.DataFrame, level: list[str], col: str = "forecast") -> float:
    """WAPE after summing store forecasts up to `level` (e.g. ["origin", "sale_date"] for chain-day)."""
    g = df.groupby(level, observed=True)[["actual", col]].sum()
    return wape(g.actual, g[col])


class SeasonalNaive:
    """Same weekday last week. The baseline every model must beat."""
    name = "seasonal_naive"

    def forecast(self, p, o):
        H = C.HORIZON
        pt = np.stack([p.y[:, o + h - 7 * (-(-h // 7))] for h in range(1, H + 1)], 1)
        return Forecast(np.nan_to_num(pt))


class SameWeekdayMean4:
    """Mean of the last 4 same weekdays."""
    name = "same_weekday_mean4"

    def forecast(self, p, o):
        H = C.HORIZON
        cols = []
        for h in range(1, H + 1):
            k = -(-h // 7)
            lags = np.stack([p.y[:, o + h - 7 * (k + j)] for j in range(4)])
            with np.errstate(all="ignore"), np.testing.suppress_warnings() as sup:
                sup.filter(RuntimeWarning)
                cols.append(np.nanmean(lags, 0))
        return Forecast(np.nan_to_num(np.stack(cols, 1)))
