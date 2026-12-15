"""Chronos-2 (Amazon): a pretrained time-series foundation model, used zero-shot as a benchmark.

Nothing is trained on our data. For each series the model reads up to `context_days` of demand (stock-out days
passed as missing, not as zero) plus the same known-in-advance covariates the other models get, and returns
quantiles for the 28 days after the origin. Bounds are its 10% and 90% quantiles.

Series with no history at the origin get the cold-start estimate (coldstart.py).
The weights (amazon/chronos-2, ~120M parameters) download from the Hugging Face Hub on first use.
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from scipy import stats

from .. import coldstart
from .. import config as C
from .. import covariates as COV
from ..backtest import LEVEL, Forecast

log = logging.getLogger(__name__)

COVARIATES = ["promo", "post_promo", "log_price_ratio", "holiday", "holiday_eve", "illness_lag14", "p_open"]


@dataclass
class Chronos2Config:
    model_id: str = "amazon/chronos-2"
    context_days: int = 364
    batch_size: int = 256
    use_covariates: bool = True
    threads: int = os.cpu_count() or 4


class Chronos2Model:
    name = "chronos2"
    _pipeline = None                     # loaded once per process
    _pipeline_id = None

    def __init__(self, cfg: Chronos2Config | None = None):
        self.cfg = cfg or Chronos2Config()

    def _load(self):
        if Chronos2Model._pipeline is None or Chronos2Model._pipeline_id != self.cfg.model_id:
            import torch
            from chronos import Chronos2Pipeline
            torch.set_num_threads(self.cfg.threads)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            Chronos2Model._pipeline = Chronos2Pipeline.from_pretrained(self.cfg.model_id, device_map=device)
            Chronos2Model._pipeline_id = self.cfg.model_id
        return Chronos2Model._pipeline

    def inputs(self, p, o: int, rows: np.ndarray, cov: dict) -> list[dict]:
        cfg, H = self.cfg, C.HORIZON
        lo = max(o - cfg.context_days + 1, 0)
        first = np.argmax(p.exists, 1)
        out = []
        for i in rows:
            a = max(lo, first[i])
            item = {"target": p.demand[i, a:o + 1].astype(np.float32)}
            if cfg.use_covariates:
                item["past_covariates"] = {c: np.nan_to_num(cov[c][i, a:o + 1]).astype(np.float32) for c in COVARIATES}
                item["future_covariates"] = {c: np.nan_to_num(cov[c][i, o + 1:o + 1 + H]).astype(np.float32)
                                             for c in COVARIATES}
            out.append(item)
        return out

    def forecast(self, p, o: int) -> Forecast:
        cfg, H = self.cfg, C.HORIZON
        t0 = time.time()
        pipe = self._load()
        cov = COV.build(p, o)
        has_hist = (~np.isnan(p.demand[:, :o + 1])).any(1)
        rows = np.flatnonzero(has_hist)
        a = (1 - LEVEL) / 2
        qs, means = pipe.predict_quantiles(self.inputs(p, o, rows, cov), prediction_length=H,
                                           quantile_levels=[a, 0.5, 1 - a], batch_size=cfg.batch_size)
        S = len(p.series)
        out = {k: np.full((S, H), np.nan) for k in ("mean", "median", "low", "high")}
        q = np.stack([x[0].numpy() for x in qs])           # (n, H, 3)
        out["low"][rows], out["median"][rows], out["high"][rows] = q[..., 0], q[..., 1], q[..., 2]
        out["mean"][rows] = np.stack([m[0].numpy() for m in means])

        cold = coldstart.daily(p, o, H)
        new = ~has_hist & ~np.isnan(cold[:, 0])
        for k in ("mean", "median"):
            out[k][new] = cold[new]
        out["low"][new] = stats.nbinom.ppf(a, 2, 2 / (2 + np.maximum(cold[new], 1e-9)))
        out["high"][new] = stats.nbinom.ppf(1 - a, 2, 2 / (2 + np.maximum(cold[new], 1e-9)))
        self.last_fit = {"origin": str(p.days[o]), "series": len(rows), "cold_series": int(new.sum()),
                         "seconds": time.time() - t0}
        log.info("chronos2 %s: %d series, %d cold-start (%.0fs)", p.days[o].date(), len(rows), new.sum(),
                 time.time() - t0)
        return Forecast(out["mean"], out["low"], out["high"], {"median": out["median"]})

    # --- saving --------------------------------------------------------------------------------------
    def architecture(self) -> str:
        net = self._load().model
        n_par = sum(t.numel() for t in net.parameters())
        return f"{net}\n\nparameters: {n_par:,} (pretrained, not trained on our data)"

    def save(self, folder, weights: bool = True) -> list:
        """Write the config and architecture, and (weights=True) a local copy of the pretrained weights."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.json").write_text(json.dumps({"config": asdict(self.cfg),
                                                        "last_run": getattr(self, "last_fit", None)}, indent=2))
        (folder / "architecture.txt").write_text(self.architecture())
        files = [folder / "config.json", folder / "architecture.txt"]
        if weights:
            self._load().save_pretrained(folder / "weights")
            files.append(folder / "weights")
        return files

    @classmethod
    def load(cls, folder) -> "Chronos2Model":
        """Use the saved local copy of the weights (no download)."""
        folder = Path(folder)
        cfg = Chronos2Config(**json.loads((folder / "config.json").read_text())["config"])
        cfg.model_id = str(folder / "weights")
        return cls(cfg)
