"""Fit generator parameters from the Kaggle weekly data.

For each of the 19 Kaggle drugs we fit, on log weekly demand per 50k catchment:

    log(demand / (pop/50k)) = a + g*t_years + A*sin(woy) + B*cos(woy)
                              + sum_k beta_k * sev_k[region, week - lag]
                              + phi * festival_intensity + rho * rainfall_anomaly + e

by ordinary least squares, with the lag (0, 1 or 2 weeks) chosen by R^2. We also estimate
the negative-binomial dispersion of the weekly counts and a per-store residual effect.

Only weeks before the sealed test window are used, so the calibration never sees the
period that becomes our test set.
"""
from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from . import config as C

log = logging.getLogger(__name__)


def load_raw():
    disp = pd.read_csv(C.RAW / "dispensing.csv", parse_dates=["date"])
    drugs = pd.read_csv(C.RAW / "drugs.csv")
    stores = pd.read_csv(C.RAW / "stores.csv")
    ctx = pd.read_csv(C.RAW / "context.csv", parse_dates=["date"])
    return disp, drugs, stores, ctx


def responds(s: str) -> list[str]:
    return [] if s == "none" else s.split(";")


def lagged_context(ctx: pd.DataFrame, lag: int) -> pd.DataFrame:
    """Shift each region's severity columns forward by `lag` weeks (value seen `lag` weeks later)."""
    sev = [f"sev_{d}" for d in C.DISEASES]
    out = ctx[["region", "week"] + sev].copy()
    out["week"] = out["week"] + lag
    return out


def design(df: pd.DataFrame, diseases: list[str]) -> np.ndarray:
    t = df["week"].to_numpy() / 52.0
    ang = 2 * np.pi * df["week_of_year"].to_numpy() / 52.0
    cols = [np.ones(len(df)), t, np.sin(ang), np.cos(ang)]
    cols += [df[f"sev_{d}"].to_numpy() for d in diseases]
    cols += [df["festival_intensity"].to_numpy(), df["rainfall_anomaly"].to_numpy()]
    return np.column_stack(cols)


def fit_drug(dd: pd.DataFrame, ctx: pd.DataFrame, diseases: list[str]) -> dict:
    base = dd.merge(ctx[["region", "week", "week_of_year", "festival_intensity", "rainfall_anomaly"]],
                    on=["region", "week"])
    best = None
    for lag in (0, 1, 2):
        df = base.merge(lagged_context(ctx, lag), on=["region", "week"], how="inner")
        y = np.log(np.maximum(df["demand"].to_numpy(), 0.5)) - np.log(df["catchment_population"].to_numpy() / 5e4)
        X = design(df, diseases)
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        resid = y - X @ coef
        r2 = 1 - resid.var() / y.var()
        if best is None or r2 > best["r2"]:
            best = dict(lag=lag, coef=coef, r2=r2, df=df, resid=resid, X=X)

    coef, df, resid = best["coef"], best["df"], best["resid"]
    k = len(diseases)
    # store residual effect (beyond catchment population)
    df = df.assign(resid=resid)
    store_eff = df.groupby("store_id")["resid"].mean()
    resid_w = resid - df["store_id"].map(store_eff).to_numpy()
    # NB dispersion of weekly counts, method of moments on the fitted mean
    mu = np.exp(best["X"] @ coef + df["store_id"].map(store_eff).to_numpy()) * df["catchment_population"].to_numpy() / 5e4
    y = df["demand"].to_numpy()
    excess = np.sum((y - mu) ** 2 - mu)
    r_weekly = float(np.sum(mu ** 2) / excess) if excess > 0 else 100.0
    # weekly residual autocorrelation (averaged over series)
    df = df.assign(rw=resid_w).sort_values(["store_id", "week"])
    ac = df.groupby("store_id")["rw"].apply(lambda s: s.autocorr(1)).mean()
    return {
        "intercept": float(coef[0]),
        "trend": float(coef[1]),
        "season_sin": float(coef[2]),
        "season_cos": float(coef[3]),
        "beta": {d: float(coef[4 + i]) for i, d in enumerate(diseases)},
        "festival": float(coef[4 + k]),
        "rainfall": float(coef[5 + k]),
        "lag_weeks": int(best["lag"]),
        "r2": float(best["r2"]),
        "resid_sd": float(resid_w.std()),
        "resid_ac1": float(ac),
        "r_weekly": float(np.clip(r_weekly, 2.0, 100.0)),
        "store_effect": {s: float(v) for s, v in store_eff.items()},
    }


def calibrate() -> dict:
    disp, drugs, stores, ctx = load_raw()
    test_week = (C.TEST_START - C.KAGGLE_WEEK0).days // 7
    disp = disp[disp["week"] < test_week]
    disp = disp.merge(stores[["store_id", "catchment_population"]], on="store_id")
    out = {"source": C.KAGGLE_DATASET, "fit_weeks": [0, int(test_week) - 1], "drugs": {}}
    for _, row in drugs.iterrows():
        dis = responds(row["responds_to"])
        fit = fit_drug(disp[disp["drug_id"] == row["drug_id"]], ctx, dis)
        fit.update(
            name=row["name"], category=row["category"], responds_to=dis,
            shelf_life_weeks=int(row["shelf_life_weeks"]),
            unit_price_inr=float(disp.loc[disp["drug_id"] == row["drug_id"], "unit_price_inr"].iloc[0]),
        )
        out["drugs"][row["drug_id"]] = fit
        log.info("calibrated %s %-28s lag=%d r2=%.3f r_w=%.1f beta=%s", row["drug_id"], row["name"],
                 fit["lag_weeks"], fit["r2"], fit["r_weekly"],
                 {k: round(v, 2) for k, v in fit["beta"].items()})
    pops = stores["catchment_population"].to_numpy()
    out["stores"] = {
        "log_pop_mean": float(np.log(pops).mean()),
        "log_pop_sd": float(np.log(pops).std()),
        "pop_min": int(pops.min()), "pop_max": int(pops.max()),
        "store_effect_sd": float(np.mean([np.std(list(d["store_effect"].values())) for d in out["drugs"].values()])),
    }
    C.CALIBRATION.write_text(json.dumps(out, indent=2))
    log.info("wrote %s", C.CALIBRATION)
    return out
