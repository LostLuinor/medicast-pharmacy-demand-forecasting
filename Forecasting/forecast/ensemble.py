"""Ensemble of every base model, chosen and checked on the scored windows only (notebooks/04_ensemble.ipynb).

Base models (each forecasts the same rows: every store x drug x day of a window)
  nb_glm_mean, nb_glm_median   NB GLM (forecast/probabilistic/glm.py)
  deepar_mean, deepar_median   DeepAR (forecast/probabilistic/deepar.py)
  chronos2                     Chronos-2, zero-shot (forecast/probabilistic/chronos2.py)
  lgb_l1_sales                 LightGBM on ~50 clues, median (scripts/backtest_models.py)
  nn2_raw56_ens                neural net on the clues + raw last 56 days, 5 seeds
  seq_gru                      GRU over the last 112 days

Windows: the 6 backtest windows plus the December 2024 stress window = 7 scored windows; the sealed window is
only ever forecast. Every way of combining the models is scored leave-one-window-out: fit on 6 windows, score the 7th,
for each of the 7. The method with the lowest pooled WAPE is picked, then refit on all 7 windows.

Methods
  best_single     the single base model with the lowest WAPE on the training windows
  mean_all        plain average of every base model
  convex          one weight per model (>= 0, sum 1) that minimises absolute error (a linear programme)
  convex_regime   the same, separately for regular / intermittent / launch series
  stack_lgb       LightGBM (absolute-error loss) on the base forecasts + series type, weekday, holiday, forecast day

Bounds: residuals of the out-of-window forecasts, by series type and forecast size, tuned so 80% of actual sales
fall inside (forecast/models.py fit_bounds). Expected units (for chain totals and reorders): a blend of the
two mean forecasts, weighted for the lowest chain-day error.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as B
from . import config as C
from . import models as L2           # teammate's bounds code (fit_bounds / apply_bounds)
from .metrics import wape

log = logging.getLogger(__name__)

KEYS = ["origin", "store_id", "drug_id", "sale_date"]
MINE = {"nb_glm": ("nb_glm_mean", "nb_glm_median"), "deepar": ("deepar_mean", "deepar_median"),
        "chronos2": (None, "chronos2")}
LEVEL2 = ("lgb_l1_sales", "nn2_raw56_ens", "seq_gru")
MEAN_BASES = ("nb_glm_mean", "deepar_mean")
REGIMES = ("regular", "intermittent", "launch")
METHODS = ("best_single", "mean_all", "convex", "convex_regime", "stack_lgb")
LGB_STACK = {"objective": "l1", "learning_rate": 0.05, "num_leaves": 63, "min_data_in_leaf": 500,
             "feature_fraction": 0.8, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0,
             "verbose": -1, "num_threads": 4, "seed": 7}
LGB_ROUNDS = 600


# ---------------------------------------------------------------- data

def _norm(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    for c in ("store_id", "drug_id"):
        d[c] = d[c].astype(str)
    d["origin"] = pd.to_datetime(d["origin"]).dt.normalize().astype("datetime64[us]")
    d["sale_date"] = pd.to_datetime(d["sale_date"]).astype("datetime64[us]")
    return d


def load_bases(p, models_dir: Path, base_dir: Path) -> tuple[pd.DataFrame, list[str]]:
    """One table: every row of the 7 scored windows and the sealed window, with context, actuals (scored windows)
    and one column per base model. Returns (table, base column names). A base model that is missing is skipped."""
    models_dir, base_dir = Path(models_dir), Path(base_dir)
    ref = _norm(pd.read_parquet(models_dir / "nb_glm" / "backtest.parquet"))
    frame = ref[KEYS + ["h", "regime", "category", "store_type", "actual", "censored", "is_open", "fold_kind"]]
    o = B.test_origin(p)
    zero = B.Forecast(np.zeros((len(p.series), C.HORIZON)))
    test = _norm(B._long(p, o, zero, C.HORIZON, with_actuals=False)).drop(columns="forecast")
    test["fold_kind"] = "test"
    frame = pd.concat([frame, test], ignore_index=True)
    frame["dow"] = frame.sale_date.dt.dayofweek
    S = {k: i for i, k in enumerate(zip(p.series.store_id.astype(str), p.series.drug_id.astype(str)))}
    si = np.array([S[k] for k in zip(frame.store_id, frame.drug_id)])
    frame["holiday"] = p.holiday[si, p.days.get_indexer(frame.sale_date)].astype(np.int8)

    cols = []
    for m, (mean_col, med_col) in MINE.items():
        bt_file, test_file = models_dir / m / "backtest.parquet", base_dir / f"{m}_test.parquet"
        if not bt_file.is_file():
            log.warning("skipping %s: no %s", m, bt_file)
            continue
        bt = _norm(pd.read_parquet(bt_file))
        if m == "chronos2":                                    # its forecast is the median
            te = _norm(pd.read_csv(models_dir / m / "test_predictions.csv").assign(origin=p.days[o]))
            te["median"] = te["forecast"]
        elif test_file.is_file():
            te = _norm(pd.read_parquet(test_file))
        else:
            log.warning("skipping %s: no sealed-window forecast %s", m, test_file)
            continue
        both = pd.concat([bt[KEYS + ["forecast", "median"]], te[KEYS + ["forecast", "median"]]], ignore_index=True)
        rename = {"median": med_col, **({"forecast": mean_col} if mean_col else {})}
        frame = frame.merge(both[KEYS + list(rename)].rename(columns=rename), on=KEYS, how="left")
        cols += [c for c in (mean_col, med_col) if c]
    for m in LEVEL2:
        f = base_dir / f"{m}.parquet"
        if not f.is_file():
            log.warning("skipping %s: no %s", m, f)
            continue
        d = _norm(pd.read_parquet(f))[KEYS + ["forecast"]].rename(columns={"forecast": m})
        frame = frame.merge(d, on=KEYS, how="left")
        cols.append(m)
    # a few rows may be missing from one model (it skipped a series): use the other models' average there
    miss = frame[cols].isna()
    for c in cols:
        share = miss[c].mean()
        if share > 0.02:
            raise ValueError(f"{c} is missing {share:.1%} of rows")
        if share:
            log.info("%s: %.3f%% of rows missing, filled with the other models' average", c, 100 * share)
    fill = frame[cols].mean(1)
    for c in cols:
        frame[c] = frame[c].fillna(fill).clip(lower=0)
    return frame, cols


# ---------------------------------------------------------------- combining

def _convex_l1(X: np.ndarray, y: np.ndarray, max_rows: int = 200_000, seed: int = 0) -> np.ndarray:
    """Weights w >= 0, sum(w) = 1, minimising sum |y - Xw| (a linear programme, on a random sample of rows)."""
    from scipy.optimize import linprog
    from scipy.sparse import csr_matrix, hstack, identity, vstack
    if len(y) > max_rows:
        i = np.random.default_rng(seed).choice(len(y), max_rows, replace=False)
        X, y = X[i], y[i]
    n, k = X.shape
    # variables [w (k), u (n)]; minimise sum(u) with u >= y - Xw and u >= Xw - y
    c = np.r_[np.zeros(k), np.ones(n)]
    Xs, I = csr_matrix(X), identity(n, format="csr")
    A = vstack([hstack([-Xs, -I]), hstack([Xs, -I])]).tocsr()
    b = np.r_[-y, y]
    res = linprog(c, A_ub=A, b_ub=b, A_eq=np.r_[np.ones(k), np.zeros(n)][None], b_eq=[1.0],
                  bounds=[(0, None)] * (k + n), method="highs")
    if not res.success:
        raise RuntimeError(res.message)
    w = np.clip(res.x[:k], 0, None)
    return w / w.sum()


def _stack_features(d: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    X = d[cols].astype(np.float32).copy()
    m = X.mean(1)
    X["base_mean"] = m
    X["base_spread"] = d[cols].std(1) / (m + 0.5)
    X["regime"] = pd.Categorical(d.regime, categories=list(REGIMES)).codes
    X["store_type"] = d.store_type.astype("category").cat.codes
    X["h"], X["dow"], X["holiday"] = d.h.to_numpy(), d.dow.to_numpy(), d.holiday.to_numpy()
    return X


class Ensemble:
    """fit(train) learns the method's weights or stacker; predict(rows) returns the combined point forecast."""

    def __init__(self, method: str, cols: list[str]):
        assert method in METHODS, method
        self.method, self.cols = method, list(cols)
        self.weights: dict = {}
        self.booster = None

    def fit(self, d: pd.DataFrame) -> "Ensemble":
        y = d.actual.to_numpy(float)
        if self.method == "best_single":
            self.weights = {"model": min(self.cols, key=lambda c: wape(y, d[c]))}
        elif self.method == "mean_all":
            self.weights = {"all": dict.fromkeys(self.cols, 1 / len(self.cols))}
        elif self.method == "convex":
            self.weights = {"all": dict(zip(self.cols, _convex_l1(d[self.cols].to_numpy(float), y).round(4)))}
        elif self.method == "convex_regime":
            self.weights = {r: dict(zip(self.cols, _convex_l1(g[self.cols].to_numpy(float), g.actual.to_numpy(float)).round(4)))
                            for r, g in d.groupby("regime")}
        else:
            import lightgbm as lgb
            self.booster = lgb.train(LGB_STACK, lgb.Dataset(_stack_features(d, self.cols), y), LGB_ROUNDS)
        return self

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        if self.method == "best_single":
            return d[self.weights["model"]].to_numpy(float)
        if self.method == "stack_lgb":
            return np.maximum(self.booster.predict(_stack_features(d, self.cols)), 0)
        out = np.zeros(len(d))
        for r, w in self.weights.items():
            m = np.ones(len(d), bool) if r == "all" else (d.regime == r).to_numpy()
            out[m] = d.loc[m, list(w)].to_numpy(float) @ np.array(list(w.values()))
        if "all" not in self.weights:                       # a series type unseen in training: plain average
            seen = d.regime.isin(list(self.weights)).to_numpy()
            out[~seen] = d.loc[~seen, self.cols].mean(1)
        return out


# ---------------------------------------------------------------- evaluation

def scored(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[frame.fold_kind != "test"]


def leave_one_window_out(frame: pd.DataFrame, cols: list[str], methods=METHODS) -> dict[str, np.ndarray]:
    """Out-of-window forecasts for every method: each window predicted by a fit on the other 6."""
    d = scored(frame)
    oof = {m: np.zeros(len(d)) for m in methods}
    for o in sorted(d.origin.unique()):
        held = (d.origin == o).to_numpy()
        for m in methods:
            t0 = time.time()
            oof[m][held] = Ensemble(m, cols).fit(d[~held]).predict(d[held])
            log.info("%s, window %s left out: WAPE %.4f (%.0fs)", m, pd.Timestamp(o).date(),
                     wape(d.actual[held], oof[m][held]), time.time() - t0)
    return oof


def table(frame: pd.DataFrame, cols: list[str], oof: dict[str, np.ndarray]) -> pd.DataFrame:
    """WAPE (6 backtest windows, December stress, all 7), bias and chain-day WAPE for every base model and method."""
    d = scored(frame)
    bt, st = (d.fold_kind == "backtest").to_numpy(), (d.fold_kind == "stress").to_numpy()
    rows = []
    for name, f in [(c, d[c].to_numpy(float)) for c in cols] + [(f"ensemble: {m}", v) for m, v in oof.items()]:
        ch = pd.DataFrame({"o": d.origin, "t": d.sale_date, "y": d.actual, "f": f})[bt].groupby(["o", "t"])[["y", "f"]].sum()
        rows.append({"model": name, "WAPE (6 backtest windows)": wape(d.actual[bt], f[bt]),
                     "WAPE (December stress)": wape(d.actual[st], f[st]), "WAPE (all 7)": wape(d.actual, f),
                     "bias": f[bt].sum() / d.actual[bt].sum() - 1, "chain-day WAPE": wape(ch.y, ch.f)})
    return pd.DataFrame(rows).set_index("model").sort_values("WAPE (all 7)")


# ---------------------------------------------------------------- bounds and expected units

def fit_bounds(d: pd.DataFrame, point: np.ndarray) -> dict:
    """80% bounds per series type from out-of-window residuals (forecast/models.py fit_bounds)."""
    v = d.assign(y=d.actual.to_numpy(float), f=point)
    out = {r: L2.fit_bounds(g, "f") for r, g in v.groupby("regime")}
    out["_all"] = L2.fit_bounds(v, "f")
    return out


def apply_bounds(d: pd.DataFrame, point: np.ndarray, bounds: dict) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = np.zeros(len(d)), np.zeros(len(d))
    reg = d.regime.to_numpy()
    for r in set(reg):
        m = reg == r
        lo[m], hi[m] = L2.apply_bounds(point[m], bounds.get(r, bounds["_all"]))
    return lo, hi


def bounds_out_of_window(d: pd.DataFrame, point: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Bounds for each window fitted on the other windows' residuals, so coverage is measured honestly."""
    lo, hi = np.zeros(len(d)), np.zeros(len(d))
    for o in d.origin.unique():
        held = (d.origin == o).to_numpy()
        b = fit_bounds(d[~held], point[~held])
        lo[held], hi[held] = apply_bounds(d[held], point[held], b)
    return lo, hi


def expected_weight(d: pd.DataFrame) -> float:
    """Weight on the GLM mean (rest on DeepAR mean) with the lowest chain-day WAPE."""
    have = [c for c in MEAN_BASES if c in d]
    if len(have) < 2:
        return 1.0
    grid = np.linspace(0, 1, 21)
    def chain(w):
        f = w * d[have[0]] + (1 - w) * d[have[1]]
        g = pd.DataFrame({"o": d.origin, "t": d.sale_date, "y": d.actual, "f": f}).groupby(["o", "t"])[["y", "f"]].sum()
        return wape(g.y, g.f)
    return float(grid[int(np.argmin([chain(w) for w in grid]))])


def expected_units(d: pd.DataFrame, w: float) -> np.ndarray:
    have = [c for c in MEAN_BASES if c in d]
    if len(have) < 2:
        return d[have[0]].to_numpy(float) if have else np.full(len(d), np.nan)
    return (w * d[have[0]] + (1 - w) * d[have[1]]).to_numpy(float)


# ---------------------------------------------------------------- final model

class FinalEnsemble:
    """The chosen method refit on all 7 scored windows, with its bounds and the expected-units blend."""

    def __init__(self, method: str, cols: list[str]):
        self.method, self.cols = method, list(cols)
        self.model = Ensemble(method, cols)
        self.bounds: dict = {}
        self.expected_w = 1.0
        self.scores: dict = {}

    def fit(self, frame: pd.DataFrame, oof_point: np.ndarray) -> "FinalEnsemble":
        d = scored(frame)
        self.model.fit(d)
        self.bounds = fit_bounds(d, oof_point)        # residuals of honest (out-of-window) forecasts
        self.expected_w = expected_weight(d)
        return self

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        point = self.model.predict(rows)
        lo, hi = apply_bounds(rows, point, self.bounds)
        out = rows[["store_id", "drug_id", "sale_date", "regime"]].copy()
        out["forecast"], out["low"], out["high"] = point.round(2), lo.astype(int), hi.astype(int)
        out["expected"] = expected_units(rows, self.expected_w).round(2)
        return out

    def save(self, folder: Path) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        cfg = {"method": self.method, "base_models": self.cols, "weights": self.model.weights,
               "expected_units": {"nb_glm_mean": self.expected_w, "deepar_mean": round(1 - self.expected_w, 4)},
               "bounds": {r: {k: np.asarray(v).tolist() for k, v in b.items()} for r, b in self.bounds.items()},
               "stacker": {"params": LGB_STACK, "rounds": LGB_ROUNDS} if self.method == "stack_lgb" else None,
               "scores": self.scores}
        (folder / "config.json").write_text(json.dumps(cfg, indent=2, default=float))
        if self.model.booster is not None:
            self.model.booster.save_model(str(folder / "stacker.txt"))

    @classmethod
    def load(cls, folder: Path) -> "FinalEnsemble":
        folder = Path(folder)
        cfg = json.loads((folder / "config.json").read_text())
        f = cls(cfg["method"], cfg["base_models"])
        f.model.weights = cfg["weights"]
        f.bounds = {r: {k: np.asarray(v) for k, v in b.items()} for r, b in cfg["bounds"].items()}
        f.expected_w = cfg["expected_units"]["nb_glm_mean"]
        f.scores = cfg.get("scores", {})
        if cfg["method"] == "stack_lgb":
            import lightgbm as lgb
            f.model.booster = lgb.Booster(model_file=str(folder / "stacker.txt"))
        return f
