"""'Don't trust this forecast' flags, each with a plain reason.

A forecast is flagged when we know, before the window starts, that it is shaky:
  new          the series has under 8 weeks of history at this store
  stock-outs   it ran out of stock on more than 15% of open days in the last 4 weeks (true demand is hidden)
  erratic      day-to-day sales swing more than 1.5x their average (and it is not a tiny seller)
  wide range   the 80% range is more than 3x the forecast itself
The thresholds were set on the backtest windows: flagged rows must be clearly worse than unflagged ones.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RULES = {
    "new": lambda d: d.history_days < 56,
    "stock-outs": lambda d: d.stockout_share_28 > 0.15,
    "erratic": lambda d: (d.std_28 / np.maximum(d.mean_28, 0.1) > 1.5) & (d.mean_28 >= 1),
    "wide range": lambda d, col="forecast": (d.high - d.low) > 3 * np.maximum(d[col], 1),
}


def add_flags(df: pd.DataFrame, col: str) -> pd.DataFrame:
    """Adds 'dont_trust' (bool) and 'reason' (text) to a table that has the feature columns,
    the forecast column `col` and its low/high bounds."""
    d = df.assign(low=df[f"{col}_low"], high=df[f"{col}_high"], forecast=df[col])
    hits = {name: rule(d).fillna(False).to_numpy() for name, rule in RULES.items()}
    reason = np.full(len(df), "", dtype=object)
    for name, m in hits.items():
        reason = np.where(m, np.where(reason == "", name, reason + ", " + name), reason)
    df["dont_trust"] = reason != ""
    df["reason"] = reason
    return df
