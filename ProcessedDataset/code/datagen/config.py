"""Central configuration for the Track D data pipeline.

Every number that shapes the generated data lives here so it can be cited in DATA.md
and changed in one place.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

SEED = int(os.environ.get("DATAGEN_SEED", "42"))

ROOT = Path(__file__).resolve().parent.parent
DATASET_NAME = "indian-pharmacy-demand-and-stockout-forecasting"   # named after the source Kaggle dataset
# Where the data lives. Repo layout: <ProcessedDataset>/code/datagen + <ProcessedDataset>/dataset/<name>.
# Standalone layout: <root>/datagen + <root>/data/<name>. DATAGEN_DATA_DIR overrides both.
if os.environ.get("DATAGEN_DATA_DIR"):
    DATA = Path(os.environ["DATAGEN_DATA_DIR"]).resolve()
elif (ROOT.parent / "dataset").is_dir():
    DATA = ROOT.parent / "dataset" / DATASET_NAME
else:
    DATA = ROOT / "data" / DATASET_NAME
RAW = DATA / "raw"                 # Kaggle download (gitignored)
PROCESSED = DATA / "processed"     # generated tables (gitignored)
TRUTH = DATA / "truth"             # latent demand, analysis only (gitignored)
SEALED = DATA / "sealed"           # sealed test actuals (gitignored)
CALIBRATION = DATA / "calibration.json"   # small, committed
SPLITS = DATA / "splits.json"             # committed
SEAL_HASH = DATA / "SEALED_SHA256.txt"    # committed

KAGGLE_DATASET = "algozenith/indian-pharmacy-demand-and-stockout-forecasting"
KAGGLE_FILES = ["dispensing.csv", "drugs.csv", "stores.csv", "context.csv"]

# Simulation span: Kaggle weeks 48..155 = 108 full Monday-start weeks (~2 years + 4 weeks,
# so the table clears 4M rows after assortment gaps and staggered launches).
START = pd.Timestamp("2023-12-04")   # Monday, Kaggle week 48
END = pd.Timestamp("2025-12-28")     # Sunday, last day of Kaggle week 155
KAGGLE_WEEK0 = pd.Timestamp("2023-01-02")
N_DAYS = (END - START).days + 1      # 756

# Sealed test window = final 28 days. Backtest windows = 6 earlier 28-day blocks.
HORIZON = 28
TEST_START = END - pd.Timedelta(days=HORIZON - 1)   # 2025-12-01
N_BACKTEST = 6

# Scale
N_STORES = 40          # 16 Kaggle + 24 new (3 more per region)
N_DRUGS = 150          # 19 Kaggle + 131 new
ESTABLISHED_LAUNCH_RANGE = ("2015-01-01", "2023-06-30")   # catalogue listing date for non-launch drugs
NEW_STORES_PER_REGION = 3

# Noise
WEEKLY_AR_RHO = 0.6     # persistence of weekly log demand shocks
WEEKLY_AR_SIGMA = 0.10  # innovation sd of weekly log shocks
AFFINITY_SIGMA = 0.30   # lognormal sd of store x drug affinity (new series only)

# Inventory policy: safety factor z by store type (lower z -> more stock-outs)
SERVICE_Z = {"chain": 2.05, "independent": 1.4, "hospital": 1.2, "govt_generic": 0.8}
SUPPLIER_DELAY_PROB = 0.06            # chance a given order is late
SUPPLIER_DELAY_DAYS = (3, 10)
N_SHORTAGE_EPISODES = 14              # drug x region supply disruptions
SHORTAGE_DAYS = (14, 35)

# Promotions (chain + independent stores only)
PROMO_EVENTS_PER_SERIES = 5.0         # expected events per eligible series over 2 years
PROMO_LEN_DAYS = (7, 14)
PROMO_UPLIFT_MEAN = 1.40
PROMO_DISCOUNT = (0.10, 0.25)
POST_PROMO_DIP = 0.90                 # pull-forward dip for 7 days after a promo

# Kickoff scenario (applied to the sealed test window only)
KICKOFF_SPIKE_CATEGORY = "Analgesic/Antipyretic"
KICKOFF_SPIKE_DISEASE = "flu"
KICKOFF_SPIKE_REGIONS = ["North", "North-West", "East"]
KICKOFF_SPIKE_PEAK_MULT = 2.2         # category demand multiplier at peak
KICKOFF_SPIKE_SEV_BUMP = 0.6          # added to sev_flu at peak in the illness table
KICKOFF_N_CLOSED_STORES = 4
KICKOFF_CLOSURE_DAYS = (3, 10)
KICKOFF_REBOUND = 1.3                 # chronic-drug demand multiplier for 2 days after reopening

DISEASES = ["dengue", "malaria", "flu", "diarrhoeal", "respiratory",
            "typhoid", "chikungunya", "leptospirosis"]


def scenario_dir(scenario: str) -> Path:
    """Generated tables for a scenario. 'kickoff' is the main dataset."""
    return PROCESSED if scenario == "kickoff" else PROCESSED / f"scenario_{scenario}"
