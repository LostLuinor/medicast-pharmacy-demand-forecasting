"""Illness activity: what is known at a forecast date, and a forecast of the weeks after it.

Demand reacts to illness about two weeks later (strongest correlation at a 2-week lag for analgesics).
The illness index for a week is only used once that week ended at least a week before the origin
(config.ILLNESS_LAG_DAYS). Weeks after that are forecast here, from data up to the last known week only.

The daily covariate every model uses is `illness_lag14`: the drug's illness index in the store's region for
the week containing day t - 14. In the history it is the published value; past the last known week it is
the forecast. Models are trained on the same definition, so training and forecasting see the same thing.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C

LAG_DAYS = 14          # demand follows illness by about two weeks
# Chosen on illness weeks before the sealed window only (mean abs error 1-4 weeks ahead):
# last year's change alone 0.027, persistence 0.054, adding the recent trend made it worse.
DAMPING = 0.0          # how quickly the recent trend fades, per week (0 = no trend term)
SEASON_WEIGHT = 1.0    # how much of last year's week-to-week change to add


def known_week(p, o: int) -> int:
    """Index of the last illness week that is published at the end of day o."""
    cutoff = p.days[o] - pd.Timedelta(days=C.ILLNESS_LAG_DAYS)
    return int(np.searchsorted(p.illness_weeks, cutoff, side="right")) - 1


def project_cube(cube: np.ndarray, wk: int, n_ahead: int) -> np.ndarray:
    """Forecast weeks wk+1 .. wk+n_ahead for every region x disease, using weeks <= wk only.

    forecast(k) = last + damped recent trend + SEASON_WEIGHT * (last year's change over the same k weeks),
    floored at 0. Weeks after wk in `cube` are ignored (they may be NaN or real; this never reads them).
    """
    last = cube[..., wk]
    prev = cube[..., max(wk - 2, 0)]
    trend = np.nan_to_num((last - prev) / 2)
    out = np.empty(cube.shape[:2] + (n_ahead,), np.float32)
    damp = 0.0
    for k in range(1, n_ahead + 1):
        damp += DAMPING ** k
        ly_from, ly_to = wk - 52, wk - 52 + k
        if ly_from >= 0 and ly_to <= wk:
            season = np.nan_to_num(cube[..., ly_to] - cube[..., ly_from])
        else:
            season = 0.0
        out[..., k - 1] = np.maximum(last + damp * trend + SEASON_WEIGHT * season, 0)
    return out


def filled_cube(p, o: int, n_ahead: int = 8) -> np.ndarray:
    """ill_cube with every week after the last known one replaced by the forecast made at day o."""
    wk = known_week(p, o)
    cube = p.ill_cube.copy()
    n = min(n_ahead, cube.shape[-1] - wk - 1)
    if n > 0:
        cube[..., wk + 1:wk + 1 + n] = project_cube(p.ill_cube, wk, n)
    cube[..., wk + 1 + max(n, 0):] = np.nan
    return cube


def lag14_daily(p, o: int) -> np.ndarray:
    """(S, T) illness index for the week holding day t-14, as known at day o (NaN where unknown).

    0 for drugs that respond to no tracked disease, so the column is never missing for them.
    """
    cube = filled_cube(p, o)
    unknown = np.isnan(cube).all(axis=(0, 1))                     # weeks past the forecast range
    n_resp = p.resp.sum(1, keepdims=True)
    weekly = np.einsum("sd,sdw->sw", p.resp, np.nan_to_num(cube)[p.r_idx]) / np.maximum(n_resp, 1)
    weekly = np.where(n_resp > 0, weekly, 0.0)
    weekly[:, unknown] = np.nan
    wk_of_day = np.searchsorted(p.illness_weeks, p.days - pd.Timedelta(days=LAG_DAYS), side="right") - 1
    out = np.full((len(p.series), len(p.days)), np.nan, np.float32)
    ok = wk_of_day >= 0
    out[:, ok] = weekly[:, wk_of_day[ok]]
    return out
