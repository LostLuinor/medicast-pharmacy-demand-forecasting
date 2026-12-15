"""Base-model forecasts for the ensemble (notebooks/04_ensemble.ipynb).

    python scripts/base_forecasts.py <model> [<model> ...]

Each model forecasts 8 windows with the same code it was scored with before:
the 6 backtest windows, the December stress window (origin 2024-12-01) and the sealed test window (origin 2025-11-30).
Writes outputs/base/<model>.parquet: origin, store_id, drug_id, sale_date, forecast (+ median where the model has one).
The file is rewritten after every window, so a run that stops early keeps what it finished.

Models
  lgb_l1_sales, nn2_raw56_ens, seq_gru   the Level 2 models in scripts/backtest_models.py (the neural ones need a GPU)
  nb_glm_test, deepar_test               the sealed window only, for the NB GLM (refit) and DeepAR (saved network);
                                         their 7 scored windows are already in outputs/models/<model>/backtest.parquet
"""
from __future__ import annotations

import glob
import logging
import os
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
if os.path.isdir("/kaggle/input"):                       # same layout as the notebooks on Kaggle
    os.environ.setdefault("FORECAST_DATA_DIR", os.path.dirname(glob.glob("/kaggle/input/**/splits.json", recursive=True)[0]))
    os.environ.setdefault("FORECAST_OUT_DIR", "/kaggle/working/outputs")

from forecast import backtest as B           # noqa: E402  (fixes the data and output folders first)
from forecast import config as C             # noqa: E402
from forecast.data import load_panel         # noqa: E402

log = logging.getLogger("base")
LEVEL2 = ("lgb_l1_sales", "nn2_raw56_ens", "seq_gru")
OUT = C.OUT / "base"


def origins(p) -> list[tuple[str, str]]:
    """(origin date, kind) for the 7 scored windows and the sealed test window (BASE_ORIGINS=a,b limits them)."""
    keep = [x for x in os.environ.get("BASE_ORIGINS", "").split(",") if x]
    return [o for o in _all_origins(p) if not keep or o[0] in keep]


def _all_origins(p) -> list[tuple[str, str]]:
    return [(w["origin"], w["kind"]) for w in B.folds()] + [(str(p.days[B.test_origin(p)].date()), "test")]


def level2(name: str, p) -> None:
    import backtest_models as BM            # the teammate's Level 2 variants, unchanged
    rows = []
    for origin, kind in origins(p):
        t0 = time.time()
        te, _, _ = BM.VARIANTS[name](p, p.day(origin))
        d = te[["store_id", "drug_id", "sale_date", "pred"]].rename(columns={"pred": "forecast"})
        rows.append(d.assign(origin=pd.Timestamp(origin), kind=kind))
        _save(name, rows)
        y = te.y if kind != "test" else None
        score = "" if y is None else f"WAPE {(te.pred - y).abs()[y.notna()].sum() / y.sum():.4f} "
        log.info("%s %s (%s): %s%d rows, %.1f min", name, origin, kind, score, len(d), (time.time() - t0) / 60)


def sealed_window(name: str, p) -> None:
    """NB GLM and DeepAR on the sealed window, keeping the median as well as the mean."""
    o = B.test_origin(p)
    t0 = time.time()
    if name == "nb_glm_test":
        from forecast.probabilistic.glm import NBGLM
        fc = NBGLM().forecast(p.as_of(o), o)
    else:
        from forecast.probabilistic.deepar import DeepARModel
        fc = DeepARModel.load(saved_model("deepar")).predict(p.as_of(o), o)
    df = B._long(p, o, B._clean(fc, C.HORIZON, len(p.series)), C.HORIZON, with_actuals=False)
    cols = ["origin", "store_id", "drug_id", "sale_date", "forecast"] + [c for c in ("median",) if c in df]
    _save(name, [df[cols].assign(kind="test")])
    log.info("%s: %d rows, %.1f min", name, len(df), (time.time() - t0) / 60)


def saved_model(name: str) -> Path:
    """outputs/models/<name> locally; on Kaggle the copy shipped in the dataset under saved/models/<name>."""
    for d in (C.OUT / "models" / name, C.ROOT / "saved" / "models" / name):
        if (d / "config.json").is_file():
            return d
    raise FileNotFoundError(f"no saved {name} model in {C.OUT / 'models'} or {C.ROOT / 'saved' / 'models'}")


def _save(name: str, rows: list[pd.DataFrame]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    d = pd.concat(rows, ignore_index=True)
    for c in ("store_id", "drug_id"):
        d[c] = d[c].astype(str)
    d["sale_date"] = pd.to_datetime(d["sale_date"])
    d.to_parquet(OUT / f"{name}.parquet", index=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stderr)
    p = load_panel()
    for name in sys.argv[1:]:
        (level2 if name in LEVEL2 else sealed_window)(name, p)
