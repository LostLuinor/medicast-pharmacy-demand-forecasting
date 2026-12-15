"""Turn a forecast into a reorder quantity (see docs/reorder_guide.md for the plain-language version).

Stores order once a week, and an order takes `lead_time_days` to arrive. So today's order has to cover
demand until the NEXT order arrives: lead time + 7 days.

  expected need = sum of the daily expected (average) demand over (lead time + 7) days
  safety stock  = extra to cover a bad-but-plausible week, from the daily high bounds:
                  sqrt(sum((high - expected)^2))  (days are partly independent, so their extras do not all add up)
  order         = expected need + safety stock - stock on hand, never below 0, rounded up
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

REVIEW_DAYS = 7


def reorder_quantity(forecast: pd.DataFrame, stock_on_hand: float, lead_time_days: int) -> dict:
    """`forecast`: rows for ONE store and drug, sorted by date, with columns expected (or forecast), high,
    dont_trust. Ordering uses the average demand (`expected`): the median-style forecast runs low in total."""
    if stock_on_hand is None or stock_on_hand < 0:
        raise ValueError("stock_on_hand must be a number >= 0")
    if lead_time_days is None or lead_time_days < 0:
        raise ValueError("lead_time_days must be a number >= 0")
    days = min(int(lead_time_days) + REVIEW_DAYS, len(forecast))
    f = forecast.iloc[:days]
    avg = f["expected"] if "expected" in f else f["forecast"]
    need = float(avg.sum())
    safety = float(np.sqrt(((f.high - avg).clip(lower=0) ** 2).sum()))
    order = max(0, math.ceil(need + safety - stock_on_hand))
    return {"cover_days": days, "expected_need": round(need, 1), "safety_stock": round(safety, 1),
            "stock_on_hand": stock_on_hand, "order_quantity": order,
            "check_before_ordering": bool(f.dont_trust.any())}
