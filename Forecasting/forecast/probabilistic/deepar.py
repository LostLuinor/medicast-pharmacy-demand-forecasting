"""DeepAR: one recurrent network for every series, with a negative-binomial output (neuralforecast).

Why this model: daily demand here is negative-binomial by construction, so predicting that distribution's
parameters gives the low/high bounds directly, and they suit count data, including intermittent series.

  * target: demand. Stock-out days are masked out of the loss (available_mask = 0), not treated as zero demand.
    Closed days stay in as real zeros: the network learns e.g. that govt stores sell nothing on Sundays.
  * known-future inputs: weekday (embedded), day of year, promotion, after-promotion dip, price discount,
    holiday, day before a holiday, holidays in the week, chance the store is open, and illness two weeks
    earlier (published value where known, forecast beyond that: see illness.py).
  * fixed inputs: store, drug, store type, region and category (embedded), catchment size, recent level.
  * scaling: each window is divided by 1 + its mean, as in the DeepAR paper. neuralforecast's built-in scalers
    shift by a location, which with a negative binomial forces the forecast above that location, so the
    "minmax" scaler is replaced by mean scaling in this process (see _use_mean_scaling).
Series with no history at the origin get the cold-start estimate (coldstart.py).
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .. import coldstart
from .. import config as C
from .. import covariates as COV
from ..backtest import LEVEL, Forecast

log = logging.getLogger(__name__)

FUTR = ["promo", "post_promo", "log_price_ratio", "holiday", "holiday_eve", "holidays_in_week",
        "illness_lag14", "p_open", "doy_sin", "doy_cos", "dow"]
STAT_CAT = ["store_id", "drug_id", "store_type", "region", "category"]
STAT_NUM = ["log_pop", "log_level"]


@dataclass
class DeepARConfig:
    # v2 (after the first Kaggle run: loss still falling at 1,500 steps, WAPE 0.553): train ~4x longer on a
    # bigger network that reads 16 weeks instead of 8, with the learning rate decayed 3 times along the way.
    train_days: int = 420          # days of history used for training (before the origin)
    input_size: int = 112          # days the network reads before forecasting
    hidden: int = 128
    layers: int = 2
    dropout: float = 0.1
    max_steps: int = 6000
    lr: float = 1e-3
    lr_decays: int = 3             # learning rate halved 3 times over training
    batch_size: int = 128          # series per step
    windows_batch_size: int = 1024 # windows per step
    early_stop_patience: int = 4   # validation checks without improvement before stopping
    val_check_steps: int = 500
    samples: int = 200             # sampled paths for the forecast distribution
    seed: int = 1
    threads: int = os.cpu_count() or 4
    accelerator: str = "auto"      # "auto" uses a GPU when there is one
    devices: int = 1               # one device: no multi-GPU (DDP) inside a notebook


def _use_mean_scaling():
    """Make scaler_type='minmax' mean scaling: shift 0, scale 1 + mean of the (unmasked) window."""
    import torch
    from neuralforecast.common import _scalers as S

    def mean_statistics(x, mask, eps=1e-6, dim=-1):
        m = S.masked_mean(x=x, mask=mask, dim=dim)
        return torch.zeros_like(m), 1.0 + torch.nan_to_num(m)
    S.minmax_statistics = mean_statistics


class DeepARModel:
    name = "deepar"

    def __init__(self, cfg: DeepARConfig | None = None):
        self.cfg = cfg or DeepARConfig()
        self.last_fit = None

    def _frames(self, p, o):
        cfg, H = self.cfg, C.HORIZON
        cov = COV.build(p, o)
        cov["dow"] = cov["dow"].astype(np.int64)
        lo = max(o - cfg.train_days + 1, 0)
        has_hist = (~np.isnan(p.y[:, :o + 1])).any(1)
        sid = (p.series.store_id + "|" + p.series.drug_id).to_numpy()

        # history rows: every existing row in [lo, o] of series with history
        ex = p.exists.copy()
        ex[:, :lo] = False
        ex[:, o + 1:] = False
        ex &= has_hist[:, None]
        s_idx, t_idx = np.nonzero(ex)
        y = p.demand[s_idx, t_idx]
        hist = pd.DataFrame({"unique_id": sid[s_idx], "ds": p.days[t_idx],
                             "y": np.nan_to_num(y).astype(np.float32),
                             "available_mask": (~np.isnan(y)).astype(np.float32)})
        for c in FUTR:
            hist[c] = np.nan_to_num(cov[c][s_idx, t_idx])

        # future rows: the 28 days after the origin
        keep = np.flatnonzero(has_hist)
        fs = np.repeat(keep, H)
        ft = np.tile(np.arange(o + 1, o + H + 1), len(keep))
        futr = pd.DataFrame({"unique_id": sid[fs], "ds": p.days[ft]})
        for c in FUTR:
            futr[c] = np.nan_to_num(cov[c][fs, ft])

        with np.errstate(all="ignore"), np.testing.suppress_warnings() as sup:
            sup.filter(RuntimeWarning)
            lvl = np.nanmean(p.demand[:, max(o - 90, 0):o + 1], 1)
        static = p.series[["store_id", "drug_id", "store_type", "region", "category"]].copy()
        static.insert(0, "unique_id", sid)
        static["log_pop"] = np.log(p.series.catchment_population.to_numpy() / 50_000)
        static["log_level"] = np.log1p(np.nan_to_num(lvl))
        static = static.iloc[keep].reset_index(drop=True)
        return hist, futr, static, keep, cov

    def forecast(self, p, o: int) -> Forecast:
        """Train at origin o, then forecast the 28 days after it (what the backtest calls)."""
        self.fit(p, o)
        return self.predict(p, o)

    def build(self, card: dict):
        """The untrained network, with this config."""
        from neuralforecast.losses.pytorch import MAE, DistributionLoss
        from neuralforecast.models import DeepAR
        cfg, H = self.cfg, C.HORIZON
        return DeepAR(
            h=H, input_size=cfg.input_size, lstm_n_layers=cfg.layers, lstm_hidden_size=cfg.hidden,
            lstm_dropout=cfg.dropout, trajectory_samples=cfg.samples,
            futr_exog_list=FUTR, stat_exog_list=STAT_CAT + STAT_NUM, cat_exog_list=STAT_CAT + ["dow"],
            categorical_cardinalities=card,
            loss=DistributionLoss(distribution="NegativeBinomial", level=[int(LEVEL * 100)]),
            valid_loss=MAE(), max_steps=cfg.max_steps, learning_rate=cfg.lr, num_lr_decays=cfg.lr_decays,
            early_stop_patience_steps=cfg.early_stop_patience, val_check_steps=cfg.val_check_steps,
            batch_size=cfg.batch_size, windows_batch_size=cfg.windows_batch_size,
            start_padding_enabled=True, scaler_type="minmax", random_seed=cfg.seed,
            accelerator=cfg.accelerator, devices=cfg.devices, enable_progress_bar=False, enable_model_summary=False, logger=False,
            enable_checkpointing=False,
        )

    def fit(self, p, o: int) -> "DeepARModel":
        import torch
        from neuralforecast import NeuralForecast
        cfg, H = self.cfg, C.HORIZON
        t0 = time.time()
        torch.set_num_threads(cfg.threads)
        _use_mean_scaling()
        logging.getLogger("pytorch_lightning").setLevel(logging.WARNING)
        logging.getLogger("lightning.pytorch").setLevel(logging.WARNING)
        hist, futr, static, keep, cov = self._frames(p, o)
        # distinct values per categorical input (neuralforecast reserves 0 for unseen values)
        card = {c: int(static[c].nunique()) for c in STAT_CAT}
        card["dow"] = 7
        nf = NeuralForecast(models=[self.build(card)], freq="D")
        # the last H days are held out for early stopping, so only series with at least 2H days train;
        # the network is global, so shorter (newly launched) series are still forecast in predict()
        n_rows = hist.groupby("unique_id").size()
        long_ids = n_rows.index[n_rows >= 2 * H]
        nf.fit(df=hist[hist.unique_id.isin(long_ids)], static_df=static[static.unique_id.isin(long_ids)],
               val_size=H)
        self.last_fit = {"nf": nf, "origin": p.days[o], "origin_index": o, "train_rows": len(hist),
                         "series": len(keep), "fit_seconds": time.time() - t0}
        log.info("deepar %s: trained on %d rows, %d series (%.0fs)", p.days[o].date(), len(hist), len(keep),
                 time.time() - t0)
        return self

    def predict(self, p, o: int) -> Forecast:
        """Forecast the 28 days after o with the last trained (or loaded) network."""
        H = C.HORIZON
        nf = self.last_fit["nf"]
        hist, futr, static, keep, cov = self._frames(p, o)
        pred = nf.predict(df=hist, futr_df=futr, static_df=static).sort_values(["unique_id", "ds"])
        lvl = int(LEVEL * 100)
        S = len(p.series)
        out = {k: np.full((S, H), np.nan) for k in ("mean", "median", "low", "high")}
        order = static.unique_id.to_numpy()
        pos = pd.Series(np.arange(len(order)), index=order).loc[pred.unique_id.to_numpy()[::H]].to_numpy()
        for k, col in [("mean", "DeepAR"), ("median", "DeepAR-median"),
                       ("low", f"DeepAR-lo-{lvl}"), ("high", f"DeepAR-hi-{lvl}")]:
            out[k][keep[pos]] = pred[col].to_numpy().reshape(-1, H)

        # cold start for series with no history
        cold = coldstart.daily(p, o, H)
        new = np.isnan(out["mean"][:, 0]) & ~np.isnan(cold[:, 0])
        a = (1 - LEVEL) / 2
        for k in ("mean", "median"):
            out[k][new] = cold[new]
        out["low"][new] = stats.nbinom.ppf(a, 2, 2 / (2 + np.maximum(cold[new], 1e-9)))
        out["high"][new] = stats.nbinom.ppf(1 - a, 2, 2 / (2 + np.maximum(cold[new], 1e-9)))
        self.last_fit["cold_series"] = int(new.sum())
        return Forecast(out["mean"], out["low"], out["high"], {"median": out["median"]})

    # --- saving --------------------------------------------------------------------------------------
    def network(self):
        return self.last_fit["nf"].models[0]

    def architecture(self) -> str:
        net = self.network()
        n_par = sum(t.numel() for t in net.parameters())
        layers = "\n".join(f"({name}): {child}" for name, child in net.named_children())
        return f"DeepAR\n{layers}\n\ntrainable parameters: {n_par:,}"

    def training_curve(self) -> pd.DataFrame:
        net = self.network()
        tr = pd.DataFrame(net.train_trajectories, columns=["step", "train_loss"])
        va = pd.DataFrame(net.valid_trajectories, columns=["step", "valid_mae"])
        return tr.merge(va, on="step", how="outer").sort_values("step")

    def save(self, folder) -> list:
        """Write the trained network (neuralforecast format), config and architecture to `folder`."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.last_fit["nf"].save(path=str(folder / "neuralforecast"), save_dataset=False, overwrite=True)
        meta = {k: (str(v) if k == "origin" else v) for k, v in self.last_fit.items() if k != "nf"}
        (folder / "config.json").write_text(json.dumps({"config": asdict(self.cfg), "fit": meta}, indent=2))
        (folder / "architecture.txt").write_text(self.architecture())
        self.training_curve().to_csv(folder / "training_curve.csv", index=False)
        return [folder / "neuralforecast", folder / "config.json", folder / "architecture.txt",
                folder / "training_curve.csv"]

    @classmethod
    def load(cls, folder) -> "DeepARModel":
        from neuralforecast import NeuralForecast
        _use_mean_scaling()
        d = json.loads((Path(folder) / "config.json").read_text())
        m = cls(DeepARConfig(**d["config"]))
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"     # a GPU-trained model loads on a CPU too
        m.last_fit = {**d["fit"], "nf": NeuralForecast.load(str(Path(folder) / "neuralforecast"), map_location=device)}
        return m
