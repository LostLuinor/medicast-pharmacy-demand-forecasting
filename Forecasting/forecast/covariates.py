"""Daily covariates shared by all models, as (S, T) arrays.

Everything here is either planned in advance (calendar, holidays, promo flag, price) or computed from days
<= the origin o. Call these on the as-of panel (Panel.as_of), never on the full one.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .illness import lag14_daily


def _rolling_median_price(p, o: int, n: int = 91) -> np.ndarray:
    w = p.price[:, max(o - n + 1, 0):o + 1]
    with np.errstate(all="ignore"), np.testing.suppress_warnings() as sup:
        sup.filter(RuntimeWarning)
        med = np.nanmedian(w, 1)
    # series with no price yet (not stocked before o): use their first planned price
    has = ~np.isnan(p.price)
    first = p.price[np.arange(len(p.price)), np.argmax(has, 1)]
    return np.where(np.isnan(med), first, med)


def post_promo(promo: np.ndarray, days: int = 7) -> np.ndarray:
    """True on the `days` days after a promotion ends (sales dip after a promo)."""
    out = np.zeros_like(promo)
    for k in range(1, days + 1):
        out[:, k:] |= promo[:, :-k]
    return out & ~promo


def holidays_in_week(p) -> np.ndarray:
    """Holidays in the Monday-Sunday week of each day (closed-day demand moves to other days)."""
    hol = p.holiday[:, :len(p.days)].astype(np.int16)
    week = (p.days - pd.to_timedelta(p.days.dayofweek, unit="D")).to_numpy()
    _, wid = np.unique(week, return_inverse=True)
    sums = np.zeros((hol.shape[0], wid.max() + 1), np.int16)
    np.add.at(sums.T, wid, hol.T)
    return sums[:, wid]


def open_probability(p, o: int) -> np.ndarray:
    """(S, T) chance the store is open: per store, from days <= o, split by weekday and by holiday.

    Govt stores shut on Sundays and holidays; independents often shut on holidays. Unplanned closures
    (the kickoff closures) cannot be known and are not predicted.
    """
    T = len(p.days)
    store = pd.factorize(p.series.store_id)[0]
    dow = p.days.dayofweek.to_numpy()
    hol = p.holiday[:, :T]
    past = np.arange(T) <= o
    has = ~np.isnan(p.y) & past
    out = np.ones((len(p.series), T), np.float32)
    n_st = store.max() + 1
    for is_h in (False, True):
        for d in range(7):
            cols = (dow == d)
            m = has & (hol == is_h) & cols
            num = np.bincount(store, (p.open_ & m).sum(1), minlength=n_st)
            den = np.bincount(store, m.sum(1), minlength=n_st)
            rate = np.where(den > 0, num / np.maximum(den, 1), 1.0)
            sel = (hol == is_h) & cols
            out = np.where(sel, rate[store][:, None], out)
    return out.astype(np.float32)


def build(p, o: int) -> dict[str, np.ndarray]:
    """All daily covariates for the as-of panel p at origin o."""
    T = len(p.days)
    med = _rolling_median_price(p, o)
    price = np.where(np.isnan(p.price), med[:, None], p.price)
    doy = p.days.dayofyear.to_numpy()
    cal = {
        "dow": np.broadcast_to(p.days.dayofweek.to_numpy(), (len(p.series), T)),
        "doy_sin": np.broadcast_to(np.sin(2 * np.pi * doy / 365.25), (len(p.series), T)),
        "doy_cos": np.broadcast_to(np.cos(2 * np.pi * doy / 365.25), (len(p.series), T)),
    }
    return {
        **cal,
        "promo": p.promo.astype(np.float32),
        "post_promo": post_promo(p.promo).astype(np.float32),
        "log_price_ratio": np.log(np.maximum(price, 1e-3) / np.maximum(med, 1e-3)[:, None]).astype(np.float32),
        "holiday": p.holiday[:, :T].astype(np.float32),
        "holiday_eve": (p.holiday[:, 1:T + 1] & ~p.holiday[:, :T]).astype(np.float32),
        "holidays_in_week": holidays_in_week(p).astype(np.float32),
        "illness_lag14": lag14_daily(p, o),
        "p_open": open_probability(p, o),
    }
