"""Scores."""
from __future__ import annotations

import numpy as np


def wape(actual, forecast) -> float:
    """Total amount we were off / total actually sold. Lower is better."""
    actual = np.asarray(actual, float)
    forecast = np.asarray(forecast, float)
    return float(np.abs(actual - forecast).sum() / actual.sum())


def coverage(actual, low, high) -> float:
    """Share of actual values that fell inside [low, high]."""
    actual = np.asarray(actual, float)
    return float(((actual >= low) & (actual <= high)).mean())
