"""python -m forecast STEP

  baseline [--source files|db]                   Level 1 seasonal-naive baseline
  features | leakcheck                           build the Level 2 features / check they never see the future
  level2 | compare | level3 | ablation | predict | score  Level 2 comparison, Level 3 checks, final predictions
  backtest --model NAME [--folds ORIGIN ...]     probabilistic models (forecast/probabilistic/): nb_glm, deepar, chronos2
  predict-model --model NAME                     sealed-window forecast from one probabilistic model
  sql-features [--as-of DATE] [--check]          lags + rolling means from PostgreSQL window functions (sql/features.sql)
  release [--model NAME]                         pick the best model and write outputs/release/ for the app
"""
from __future__ import annotations

import argparse
import logging
import time

import numpy as np
import pandas as pd

from . import config as C


def features_for_backtests() -> None:
    from .data import load_panel, load_splits
    from .features import build, feature_columns
    p = load_panel()
    C.OUT.mkdir(parents=True, exist_ok=True)
    (C.OUT / "features").mkdir(exist_ok=True)
    for w in load_splits()["backtest"]:
        df = build(p, p.day(w["origin"]))
        df.to_parquet(C.OUT / "features" / f"backtest_{w['origin']}.parquet", index=False)
        logging.info("origin %s: %d rows, %d features", w["origin"], len(df), len(feature_columns(df)))


def leakcheck() -> None:
    """Scramble everything after the origin; the features must not change."""
    from .data import load_panel, load_splits
    from .features import TARGET_COLS, build
    p = load_panel()
    o = p.day(load_splits()["backtest"][0]["origin"])
    a = build(p, o).drop(columns=TARGET_COLS)
    rng = np.random.default_rng(0)
    for arr in (p.y, p.demand):
        arr[:, o + 1:] = rng.integers(0, 500, arr[:, o + 1:].shape)
    p.cens[:, o + 1:] = rng.random(p.cens[:, o + 1:].shape) < 0.5
    p.illness[:, :] = np.where(np.arange(p.illness.shape[1]) >= np.searchsorted(p.illness_weeks, p.days[o]),
                               rng.random(p.illness.shape), p.illness)
    b = build(p, o).drop(columns=TARGET_COLS)
    pd.testing.assert_frame_equal(a, b)
    logging.info("leak check passed: features unchanged when all data after the origin is scrambled")


MODELS = {
    "seasonal_naive": lambda: __import__("forecast.backtest", fromlist=["x"]).SeasonalNaive(),
    "same_weekday_mean4": lambda: __import__("forecast.backtest", fromlist=["x"]).SameWeekdayMean4(),
    "nb_glm": lambda: __import__("forecast.probabilistic.glm", fromlist=["x"]).NBGLM(),
    "deepar": lambda: __import__("forecast.probabilistic.deepar", fromlist=["x"]).DeepARModel(),
    "chronos2": lambda: __import__("forecast.probabilistic.chronos2", fromlist=["x"]).Chronos2Model(),
}


def backtest_models(names: list[str], origins: list[str] | None) -> None:
    from . import backtest as B
    from .data import load_panel
    p = load_panel()
    fl = [w for w in B.folds() if not origins or w["origin"] in origins]
    for n in names:
        df = B.run(MODELS[n](), p, fl)
        logging.info("%s overall:\n%s", n, B.summarize(df, "fold_kind").round(4).to_string())


def predict_models(names: list[str]) -> None:
    from . import backtest as B
    from .data import load_panel
    p = load_panel()
    for n in names:
        B.predict_test(MODELS[n](), p)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m forecast")
    ap.add_argument("step", choices=["baseline", "features", "leakcheck", "level2", "compare", "level3", "ablation",
                                     "predict", "score", "backtest", "predict-model", "release", "sql-features"])
    ap.add_argument("--model", nargs="+", default=None,
                    help=f"backtest / predict-model: {', '.join(MODELS)}; release: one of forecast/release.py CANDIDATES")
    ap.add_argument("--folds", nargs="*", help="backtest origins to run (default: all, incl. the December stress fold)")
    ap.add_argument("--as-of", default="2025-11-30", help="sql-features: forecast origin (last day of known data)")
    ap.add_argument("--check", action="store_true", help="sql-features: compare with the numpy features")
    ap.add_argument("--source", choices=["files", "db"], default="files",
                    help="where to read the sales history (baseline only)")
    a = ap.parse_args()
    t0 = time.time()
    if a.step == "baseline":
        from .baseline import run
        run(a.source)
    elif a.step == "features":
        features_for_backtests()
    elif a.step == "level2":
        from .evaluate import run as level2
        level2()
    elif a.step == "compare":
        from .compare import run as compare
        compare()
    elif a.step == "level3":
        from .level3 import run as level3
        level3()
    elif a.step == "ablation":
        from .ablation import run as ablation
        ablation()
    elif a.step == "predict":
        from .predict import predict
        predict()
    elif a.step == "score":
        from .predict import score
        score()
    elif a.step in ("backtest", "predict-model"):
        names = a.model or ["nb_glm"]
        unknown = set(names) - set(MODELS)
        if unknown:
            ap.error(f"unknown model {sorted(unknown)}; choose from {list(MODELS)}")
        (backtest_models(names, a.folds) if a.step == "backtest" else predict_models(names))
    elif a.step == "sql-features":
        from .sql_features import run as sql_features
        sql_features(a.as_of, a.check)
    elif a.step == "release":
        from .release import release
        release(a.model[0] if a.model else None)
    else:
        leakcheck()
    logging.info("done in %.0fs", time.time() - t0)


if __name__ == "__main__":
    main()
