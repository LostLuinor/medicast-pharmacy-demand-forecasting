"""Does each Level 2 idea actually help? Retrain LightGBM with one idea switched off and compare.

Variants:
  full                          everything on
  stock-outs counted as zero    stock-out days are treated as real zero demand (features and training)
(Clues can be dropped the same way by adding a variant with their names.)

Scored on the last backtest windows against actual sales, and also against the TRUE demand the data
generator kept aside (truth/latent_demand.parquet, analysis only, never used for training).
That second score shows whether stock-outs were mistaken for low demand.
"""
from __future__ import annotations

import dataclasses
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import models as M
from .data import load_panel, load_splits
from .features import build

log = logging.getLogger(__name__)

VARIANTS = {            # kept small on purpose: each variant retrains LightGBM per window
    "full": (),
    "stock-outs counted as zero": (),
}


def _truth() -> pd.DataFrame | None:
    path = Path(os.environ.get("FORECAST_TRUTH_DIR") or C.DATA / "truth") / "latent_demand.parquet"
    if not path.exists():
        log.warning("no truth file at %s: skipping the true-demand score", path)
        return None
    return pd.read_parquet(path, columns=["store_id", "drug_id", "sale_date", "latent_demand"])


def run(n_windows: int = 2) -> pd.DataFrame:
    p = load_panel()
    p_zero = dataclasses.replace(p, demand=p.y.copy(), cens=np.zeros_like(p.cens))
    truth = _truth()
    windows = load_splits()["backtest"][-n_windows:]
    rows = []
    for name, drop in VARIANTS.items():
        pv = p_zero if name == "stock-outs counted as zero" else p
        frames = []
        for w in windows:
            o = p.day(w["origin"])
            model, feats, _ = M.train_lgbm(pv, o, drop)
            df = build(p, o)                                   # targets/flags always from the real panel
            df["pred"] = M.predict_lgbm(model, feats, build(pv, o) if pv is not p else df)
            frames.append(df)
        d = pd.concat(frames, ignore_index=True)
        d = d[d.y.notna()]
        row = {"variant": name, "WAPE vs actual sales": round(M.wape(d.y, d.pred), 4)}
        for label, m in (("illness-sensitive drugs", d.illness_now.notna()), ("promo days", d.promo.astype(bool)),
                         ("holidays", d.is_holiday.astype(bool))):
            row[f"WAPE on {label}"] = round(M.wape(d.y[m], d.pred[m]), 4)
        if truth is not None:
            t = d.merge(truth, on=["store_id", "drug_id", "sale_date"], how="inner")
            t = t[t.target_open]
            row["WAPE vs true demand (open days)"] = round(M.wape(t.latent_demand, t.pred), 4)
            row["forecast / true demand"] = round(float(t.pred.sum() / t.latent_demand.sum()), 4)
            r = t[t.days_since_stockout <= 28]
            row["forecast / true demand, series with a stock-out in the last 28 days"] = round(
                float(r.pred.sum() / max(r.latent_demand.sum(), 1)), 4)
        rows.append(row)
        log.info("%s", row)
    out = pd.DataFrame(rows)
    C.OUT_LEVEL2.mkdir(parents=True, exist_ok=True)
    out.to_csv(C.OUT_LEVEL2 / "level2_ablation.csv", index=False)
    return out
