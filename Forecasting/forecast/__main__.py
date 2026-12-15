"""python -m forecast [baseline|features|leakcheck|level2|compare|ablation|predict|score] [--source files|db]"""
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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m forecast")
    ap.add_argument("step", choices=["baseline", "features", "leakcheck", "level2", "compare", "ablation", "predict", "score"])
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
    elif a.step == "ablation":
        from .ablation import run as ablation
        ablation()
    elif a.step == "predict":
        from .predict import predict
        predict()
    elif a.step == "score":
        from .predict import score
        score()
    else:
        leakcheck()
    logging.info("done in %.0fs", time.time() - t0)


if __name__ == "__main__":
    main()
