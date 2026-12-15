"""Structural negative-binomial GLM: an explainable model shaped like the way demand is built.

    E[demand] = series level x recent change in that level (last 13 weeks)
              x exp( weekday x store type + holiday x store type + day-before-holiday x store type
                     + other holidays in the same week + promotion + after-promotion dip + price discount
                     + per-drug yearly seasonality (2 harmonics) + per-drug response to illness two weeks earlier
                     + launch ramp (how long the series has been stocked) )

Fitted fresh at every origin on the last `fit_days` days that were open and not stocked out.

How it is fitted (backfitting, a few rounds):
  * the shared effects (everything inside exp) are a Poisson GLM with a ridge penalty per block (glum), with the
    series levels as a fixed offset;
  * each series level is then updated in closed form with Gamma-Poisson shrinkage:
        level = (sales + A) / (expected sales at level 1 + A / prior)
    where the prior is drug effect x store effect (or category x store for a drug never sold). A series with
    little history leans on its prior; a new series gets the prior exactly. The recent-change factor is shrunk
    towards 1 the same way, with B pseudo-units.
This is the same model as one big GLM with one column per series, but takes seconds instead of many minutes.

Stock-outs: days that start with zero stock are dropped (their demand is unknown). Days that sold out during
the day are right-censored (demand was at least the sales); EM replaces their sales with the expected demand
given that it was at least that much.

The point forecast is the mean x chance the store is open. Bounds come from a negative binomial with a
dispersion fitted per series type, mixed with the chance the store is closed.
"""
from __future__ import annotations

import json
import logging
import pickle
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy import stats

from .. import config as C
from .. import covariates as COV
from ..backtest import LEVEL, Forecast
from ..data import series_regime

log = logging.getLogger(__name__)

STORE_TYPES = ["chain", "govt_generic", "hospital", "independent"]
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass
class GLMConfig:
    fit_days: int = 448          # 64 weeks: covers last year's same season
    recent_days: int = 91        # the "recent level" window
    rounds: int = 4              # backfitting rounds
    em_steps: int = 1            # extra rounds after replacing sold-out days' sales by expected demand
    shrink_series: float = 10.0  # A: pseudo-units pulling a series level towards drug x store
    shrink_recent: float = 50.0  # B: pseudo-units pulling the recent change towards 1 (no change)
    pen_calendar: float = 1.0    # ridge on weekday / holiday / promo effects (prior precision)
    pen_season: float = 10.0
    pen_illness: float = 10.0
    max_iter: int = 50


class _Design:
    """Columns of the shared effects. Every block is one-hot or one value per row."""

    def __init__(self, p):
        s = p.series
        self.S = len(s)
        self.drug, self.drug_labels = pd.factorize(s.drug_id, sort=True)
        self.store = pd.factorize(s.store_id, sort=True)[0]
        self.cat = pd.factorize(s.category, sort=True)[0]
        self.st = s.store_type.map({k: i for i, k in enumerate(STORE_TYPES)}).fillna(0).astype(int).to_numpy()
        nD = self.drug.max() + 1
        blocks = [("dow_st", 28), ("hol_st", 4), ("eve_st", 4), ("holweek_st", 4),
                  ("promo", 1), ("post_promo", 1), ("price", 1),
                  ("season", nD * 4), ("illness", nD), ("age", 3)]
        self.off, n = {}, 0
        for name, size in blocks:
            self.off[name] = (n, size)
            n += size
        self.n_cols = n
        has = p.exists
        self.first_day = np.where(has.any(1), np.argmax(has, 1), 0)

    def penalties(self, cfg: GLMConfig) -> np.ndarray:
        pen = {"season": cfg.pen_season, "illness": cfg.pen_illness}
        out = np.empty(self.n_cols)
        for name, (a, size) in self.off.items():
            out[a:a + size] = pen.get(name, cfg.pen_calendar)
        return out

    def matrix(self, p, cov, s_idx, t_idx) -> sp.csr_matrix:
        n = len(s_idx)
        rows, cols, vals = [], [], []
        r_all = np.arange(n)

        def put(block, col, val=None):
            a, _ = self.off[block]
            v = np.ones(n) if val is None else np.asarray(val, float)
            m = (v != 0) & np.isfinite(v)
            c = np.broadcast_to(np.asarray(col), (n,))
            rows.append(r_all[m]); cols.append(a + c[m]); vals.append(v[m])

        dow = p.days.dayofweek.to_numpy()[t_idx]
        st = self.st[s_idx]
        put("dow_st", st * 7 + dow)
        put("hol_st", st, cov["holiday"][s_idx, t_idx])
        put("eve_st", st, cov["holiday_eve"][s_idx, t_idx])
        put("holweek_st", st, cov["holidays_in_week"][s_idx, t_idx] - cov["holiday"][s_idx, t_idx])
        put("promo", 0, cov["promo"][s_idx, t_idx])
        put("post_promo", 0, cov["post_promo"][s_idx, t_idx])
        put("price", 0, cov["log_price_ratio"][s_idx, t_idx])
        doy = p.days.dayofyear.to_numpy()[t_idx]
        for j, (k, fn) in enumerate([(1, np.sin), (1, np.cos), (2, np.sin), (2, np.cos)]):
            put("season", self.drug[s_idx] * 4 + j, fn(2 * np.pi * k * doy / 365.25))
        put("illness", self.drug[s_idx], np.nan_to_num(cov["illness_lag14"][s_idx, t_idx]))
        age = (t_idx - self.first_day[s_idx]).clip(0)
        for j, tau in enumerate((14, 45, 120)):
            put("age", j, np.exp(-age / tau))
        r, c, v = (np.concatenate(x) for x in (rows, cols, vals))
        return sp.csr_matrix((v, (r, c)), shape=(n, self.n_cols))


def _ratio(num, den, groups, n):
    return np.bincount(groups, num, minlength=n) / np.maximum(np.bincount(groups, den, minlength=n), 1e-12)


def _poisson_dev(y, mu):
    y, mu = np.asarray(y, float), np.maximum(np.asarray(mu, float), 1e-12)
    return 2 * np.sum(np.where(y > 0, y * np.log(np.maximum(y, 1e-12) / mu), 0) - (y - mu))


def _nb_quantile(q: float, mu: np.ndarray, r: np.ndarray, p_open: np.ndarray) -> np.ndarray:
    """Quantile of: closed (0) with prob 1-p_open, else NegBin(mean mu, size r)."""
    closed = 1 - p_open
    qq = np.clip((q - closed) / np.maximum(p_open, 1e-9), 1e-6, 1 - 1e-6)
    out = stats.nbinom.ppf(qq, r, r / (r + np.maximum(mu, 1e-9)))
    return np.where(q <= closed, 0.0, out)


class NBGLM:
    name = "nb_glm"

    def __init__(self, cfg: GLMConfig | None = None):
        self.cfg = cfg or GLMConfig()
        self.last_fit = None           # details of the last origin, for explanation

    # --- series levels -------------------------------------------------------------------------------
    def _priors(self, D, y, base, s_idx):
        """Multiplicative drug x store prior for every series (category x store for unseen drugs)."""
        S = D.S
        drug, store, cat = D.drug[s_idx], D.store[s_idx], D.cat[s_idx]
        nD, nSt, nC = D.drug.max() + 1, D.store.max() + 1, D.cat.max() + 1
        st_eff = np.ones(nSt)
        for _ in range(3):
            dr_eff = _ratio(y, base * st_eff[store], drug, nD)
            st_eff = _ratio(y, base * dr_eff[drug], store, nSt)
        cat_eff = _ratio(y, base * st_eff[store], cat, nC)
        seen = np.bincount(drug, minlength=nD) > 0
        drug_prior = np.where(seen[D.drug], dr_eff[D.drug], cat_eff[D.cat])
        return np.maximum(drug_prior * st_eff[D.store], 1e-6)

    def _update_levels(self, D, y, base, s_idx, recent_row, rec):
        cfg = self.cfg
        prior = self._priors(D, y, base * rec[s_idx], s_idx)
        exp1 = base * np.where(recent_row, rec[s_idx], 1.0)
        level = (np.bincount(s_idx, y, minlength=D.S) + cfg.shrink_series) / (
            np.bincount(s_idx, exp1, minlength=D.S) + cfg.shrink_series / prior)
        e_rec = (base * level[s_idx])[recent_row]
        rec = (np.bincount(s_idx[recent_row], y[recent_row], minlength=D.S) + cfg.shrink_recent) / (
            np.bincount(s_idx[recent_row], e_rec, minlength=D.S) + cfg.shrink_recent)
        return level, rec, prior

    # --- fit + forecast ------------------------------------------------------------------------------
    def forecast(self, p, o: int) -> Forecast:
        """Train at origin o, then forecast the 28 days after it (what the backtest calls)."""
        self.fit(p, o)
        return self.predict(p, o)

    def fit(self, p, o: int) -> "NBGLM":
        from glum import GeneralizedLinearRegressor
        cfg = self.cfg
        t0 = time.time()
        cov = COV.build(p, o)
        D = _Design(p)

        lo = max(o - cfg.fit_days + 1, 0)
        fit_mask = np.zeros_like(p.exists)
        fit_mask[:, lo:o + 1] = True
        fit_mask &= ~np.isnan(p.demand) & p.open_
        s_idx, t_idx = np.nonzero(fit_mask)
        y = p.demand[s_idx, t_idx].astype(float)
        recent_row = t_idx > o - cfg.recent_days
        X = D.matrix(p, cov, s_idx, t_idx)
        n = len(y)

        model = GeneralizedLinearRegressor(family="poisson", alpha=1.0 / n, l1_ratio=0.0, P2=D.penalties(cfg),
                                           fit_intercept=True, max_iter=cfg.max_iter, warm_start=True)
        level = np.ones(D.S)
        rec = np.ones(D.S)
        base = np.ones(n)
        cens = p.soldout[s_idx, t_idx]
        y_obs = y.copy()
        history = []
        for rnd in range(cfg.rounds + cfg.em_steps):
            if rnd >= cfg.rounds and cens.any():
                # E[D | D >= y] for Poisson(mu) = mu * P(D >= y-1) / P(D >= y)
                mu = (base * level[s_idx] * np.where(recent_row, rec[s_idx], 1.0))[cens]
                yc = y_obs[cens]
                y[cens] = np.maximum(mu * stats.poisson.sf(yc - 2, mu)
                                     / np.maximum(stats.poisson.sf(yc - 1, mu), 1e-12), yc)
            level, rec, prior = self._update_levels(D, y, base, s_idx, recent_row, rec)
            offset = np.log(level[s_idx] * np.where(recent_row, rec[s_idx], 1.0))
            model.fit(X, y, offset=offset)
            base = model.predict(X, offset=np.zeros(n))
            mu_now = base * level[s_idx] * np.where(recent_row, rec[s_idx], 1.0)
            history.append({"round": rnd + 1, "step": "EM" if rnd >= cfg.rounds else "backfit",
                            "poisson_deviance_per_row": float(_poisson_dev(y, mu_now) / n),
                            "in_sample_wape": float(np.abs(y - mu_now).sum() / y.sum())})
        level, rec, prior = self._update_levels(D, y, base, s_idx, recent_row, rec)
        mu_fit = base * level[s_idx] * np.where(recent_row, rec[s_idx], 1.0)

        # dispersion per series type, from in-sample residuals (method of moments)
        regime = series_regime(p, o)
        reg_rows = regime[s_idx]
        r_by = {}
        for g in ("regular", "intermittent", "launch"):
            m = reg_rows == g
            excess = ((y[m] - mu_fit[m]) ** 2 - mu_fit[m]).sum() if m.sum() >= 100 else 0
            r_by[g] = float(np.clip((mu_fit[m] ** 2).sum() / excess, 0.2, 200)) if excess > 0 else 5.0

        self.last_fit = {"glum": model, "design": D, "coef": model.coef_, "intercept": model.intercept_,
                         "dispersion": r_by, "level": level, "recent": rec, "prior": prior, "rows": n,
                         "origin": p.days[o], "origin_index": o, "history": pd.DataFrame(history),
                         "fit_seconds": time.time() - t0}
        log.info("nb_glm %s: %d rows, %d shared columns, dispersion %s (%.0fs)", p.days[o].date(), n, D.n_cols,
                 {k: round(v, 2) for k, v in r_by.items()}, time.time() - t0)
        return self

    def predict(self, p, o: int) -> Forecast:
        """Forecast the 28 days after o with the last fitted (or loaded) model."""
        f, H = self.last_fit, C.HORIZON
        model, D = f["glum"], f["design"]
        cov = COV.build(p, o)
        regime = series_regime(p, o)
        S = D.S
        fs, ft = np.meshgrid(np.arange(S), np.arange(o + 1, o + H + 1), indexing="ij")
        base_f = model.predict(D.matrix(p, cov, fs.ravel(), ft.ravel()), offset=np.zeros(fs.size)).reshape(S, H)
        mu = base_f * (f["level"] * f["recent"])[:, None]
        p_open = cov["p_open"][:, o + 1:o + H + 1]
        r = np.array([f["dispersion"][g] for g in regime])[:, None] * np.ones((1, H))
        a = (1 - LEVEL) / 2
        low = _nb_quantile(a, mu, r, p_open)
        high = _nb_quantile(1 - a, mu, r, p_open)
        median = _nb_quantile(0.5, mu, r, p_open)
        return Forecast(mu * p_open, low, high, {"median": median, "mean_if_open": mu})

    # --- saving --------------------------------------------------------------------------------------
    def architecture(self) -> pd.DataFrame:
        """The model's parts: one row per block of effects, with how many parameters it has."""
        D = self.last_fit["design"] if self.last_fit else None
        about = {
            "dow_st": "weekday x store type", "hol_st": "holiday x store type",
            "eve_st": "day before a holiday x store type", "holweek_st": "other holidays in the same week x store type",
            "promo": "promotion day", "post_promo": "7 days after a promotion", "price": "log price vs 91-day median",
            "season": "per-drug yearly seasonality (2 harmonics: sin/cos)",
            "illness": "per-drug response to illness index 2 weeks earlier",
            "age": "launch ramp: exp(-age/14), exp(-age/45), exp(-age/120)"}
        rows = [{"block": "series level", "parameters": D.S if D else None,
                 "how": f"Gamma-Poisson shrinkage to drug x store prior, A={self.cfg.shrink_series} units"},
                {"block": "recent change (last %d days)" % self.cfg.recent_days, "parameters": D.S if D else None,
                 "how": f"Gamma-Poisson shrinkage to 1, B={self.cfg.shrink_recent} units"}]
        if D:
            rows += [{"block": about[k], "parameters": size, "how": "Poisson GLM, ridge"} for k, (a, size) in D.off.items()]
        rows.append({"block": "dispersion (NB size) per series type", "parameters": 3, "how": "method of moments"})
        return pd.DataFrame(rows)

    def save(self, folder) -> list:
        """Write the fitted model (pickle) and its config (JSON) to `folder`."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "model.pkl", "wb") as fh:
            pickle.dump({"config": asdict(self.cfg), "last_fit": self.last_fit}, fh)
        (folder / "config.json").write_text(json.dumps(asdict(self.cfg), indent=2))
        return [folder / "model.pkl", folder / "config.json"]

    @classmethod
    def load(cls, folder) -> "NBGLM":
        with open(Path(folder) / "model.pkl", "rb") as fh:
            d = pickle.load(fh)
        m = cls(GLMConfig(**d["config"]))
        m.last_fit = d["last_fit"]
        return m

    # --- explanation ---------------------------------------------------------------------------------
    def effects(self) -> pd.DataFrame:
        """Readable multiplicative effects from the last fit (exp of coefficients)."""
        D, b = self.last_fit["design"], self.last_fit["coef"]
        rows = []
        a, _ = D.off["dow_st"]
        for i, st in enumerate(STORE_TYPES):
            wk = b[a + i * 7:a + i * 7 + 7]
            for d, name in enumerate(DOW):
                rows.append(("weekday (vs the store type's average day)", f"{st} {name}", wk[d] - wk.mean()))
        for blk, label in [("hol_st", "holiday"), ("eve_st", "day before a holiday"),
                           ("holweek_st", "each other holiday in the same week")]:
            a, _ = D.off[blk]
            for i, st in enumerate(STORE_TYPES):
                rows.append((label, st, b[a + i]))
        for blk, label in [("promo", "promotion day"), ("post_promo", "7 days after a promotion"),
                           ("price", "price 10% below usual")]:
            a, _ = D.off[blk]
            rows.append((label, "all", b[a] * (np.log(0.9) if blk == "price" else 1)))
        df = pd.DataFrame(rows, columns=["effect", "where", "log_effect"])
        df["multiplier"] = np.exp(df.log_effect)
        return df.drop(columns="log_effect")

    def illness_effects(self, drugs: pd.DataFrame) -> pd.DataFrame:
        """Per drug: sales multiplier for +0.1 on the illness index two weeks earlier."""
        D, b = self.last_fit["design"], self.last_fit["coef"]
        a, size = D.off["illness"]
        out = pd.DataFrame({"drug_id": np.asarray(D.drug_labels), "per_0.1_illness": np.exp(0.1 * b[a:a + size])})
        return out.merge(drugs[["drug_id", "name", "category", "responds_to"]], on="drug_id")
