"""Make store-level forecasts add up to chain-level totals.

Two views of the same demand:
  bottom-up  the sum of the 40 store forecasts for a drug and day
  top-down   a forecast made directly on the chain total for that drug (smoother, so often more accurate)
The chain total we commit to is a mix of the two (weight picked on the validation origin). Each store keeps
its share of the bottom-up sum, so after scaling the store forecasts add up exactly to the chain total.
"""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

from . import config as C
from .data import Panel
from .models import smoothing_forecast, wape


def chain_panel(p: Panel) -> Panel:
    """One series per drug: the chain-wide daily demand. Stock-out days are filled with the series'
    recent same-weekday average before adding up, so a stock-out does not look like a dip in demand."""
    D = p.demand.copy()
    fill = np.full_like(D, np.nan)
    for lag in (7, 14, 21, 28):
        shifted = np.full_like(D, np.nan)
        shifted[:, lag:] = p.demand[:, :-lag]
        fill = np.where(np.isnan(fill), shifted, fill)
    D = np.where(p.cens, fill, D)
    drugs = p.series.drug_id.to_numpy()
    uniq = np.unique(drugs)
    tot = np.stack([np.nansum(np.where(p.exists[drugs == d], D[drugs == d], 0), 0) for d in uniq])
    any_row = np.stack([p.exists[drugs == d].any(0) for d in uniq])
    tot = np.where(any_row, tot, np.nan).astype(np.float32)
    series = pd.DataFrame({"store_id": "CHAIN", "drug_id": uniq})
    z = np.zeros_like(tot, bool)
    return dataclasses.replace(p, series=series, y=tot, exists=any_row, open_=~z, cens=z, demand=tot,
                               price=np.full_like(tot, np.nan), promo=z, holiday=np.zeros((len(uniq), tot.shape[1] + 1), bool),
                               illness=np.full((len(uniq), p.illness.shape[1]), np.nan, np.float32))


def chain_forecast(p: Panel, cp: Panel, o: int) -> pd.DataFrame:
    fc = smoothing_forecast(cp, o)
    days = p.days[o + 1:o + C.HORIZON + 1]
    return pd.DataFrame({"drug_id": np.repeat(cp.series.drug_id.to_numpy(), C.HORIZON),
                         "sale_date": np.tile(days, len(cp.series)), "top_down": fc.ravel()})


def pick_weight(val: pd.DataFrame, col: str, top: pd.DataFrame) -> float:
    """Weight on the bottom-up sum that best matches the actual chain totals on the validation origin."""
    g = val.groupby(["drug_id", "sale_date"], observed=True).agg(bu=(col, "sum"), y=("y", "sum")).reset_index()
    g = g.merge(top, on=["drug_id", "sale_date"])
    grid = np.linspace(0, 1, 11)
    return float(grid[np.argmin([wape(g.y, w * g.bu + (1 - w) * g.top_down) for w in grid])])


def reconcile(df: pd.DataFrame, col: str, top: pd.DataFrame, w: float) -> pd.Series:
    """Scale store forecasts so that, for every drug and day, they add up to the chain total."""
    key = ["drug_id", "sale_date"]
    bu = df.groupby(key, observed=True)[col].transform("sum")
    t = df[key].merge(top, on=key, how="left")["top_down"].to_numpy()
    total = w * bu.to_numpy() + (1 - w) * np.nan_to_num(t, nan=bu.to_numpy())
    share = np.where(bu > 0, df[col] / np.maximum(bu, 1e-9), 1.0 / df.groupby(key, observed=True)[col].transform("size"))
    return pd.Series(total * share, index=df.index)
