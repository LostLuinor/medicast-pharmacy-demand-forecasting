"""Paths and constants for the forecasting code."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET_NAME = "indian-pharmacy-demand-and-stockout-forecasting"

# Where the dataset lives. Repo layout: <repo>/Forecasting/forecast + <repo>/Datasets/ProcessedDataset/dataset/<name>.
# Workspace layout: <root>/forecast + <root>/data/<name>. FORECAST_DATA_DIR overrides both.
_repo_data = ROOT.parent / "Datasets" / "ProcessedDataset" / "dataset" / DATASET_NAME
if os.environ.get("FORECAST_DATA_DIR"):
    DATA = Path(os.environ["FORECAST_DATA_DIR"])
elif _repo_data.is_dir():
    DATA = _repo_data
else:
    DATA = ROOT / "data" / DATASET_NAME

PROCESSED = DATA / "processed"
SPLITS = DATA / "splits.json"
OUT = Path(os.environ.get("FORECAST_OUT_DIR", ROOT / "outputs"))
OUT_BASELINE = OUT / "baseline"   # Level 1: the seasonal-naive baseline
OUT_LEVEL2 = OUT / "level2"       # Level 2: model comparison (forecast/evaluate.py, compare.py, ablation.py)
OUT_LEVEL3 = OUT / "level3"       # Level 3: chain totals and trust flags

HORIZON = 28
ILLNESS_LAG_DAYS = 13   # use the illness week that ended at least a week before the origin
