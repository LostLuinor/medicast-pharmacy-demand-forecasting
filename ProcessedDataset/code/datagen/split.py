"""Seal the final 28 days and define the rolling backtest windows.

Outputs
  data/processed/sales_history.parquet   rows before the sealed window (load this into the DB)
  data/processed/test_inputs.parquet     sealed-window rows with only inputs known in advance
                                          (planned promo flag and price), no sales or stock
  data/sealed/test_actuals.parquet       sealed-window actuals (gitignored, used once for scoring)
  data/sealed/test_actuals_normal.parquet  same window without the kickoff events, for comparison
  data/sealed/latent_demand_test*.parquet  true (uncensored) demand in the window, error analysis only
  data/splits.json                        test window and backtest origins (committed)
  data/SEALED_SHA256.txt                  hash of the canonical sealed actuals (committed)

The full generated table (data/processed/sales.parquet) is deleted afterwards, so the only
copy of sealed-window actuals is under data/sealed/.
"""
from __future__ import annotations

import hashlib
import json
import logging

import pandas as pd

from . import config as C

log = logging.getLogger(__name__)
ACTUAL_COLS = ["store_id", "drug_id", "sale_date", "units_sold", "closing_stock", "is_open"]
INPUT_COLS = ["store_id", "drug_id", "sale_date", "unit_price", "promo_flag"]


def canonical_hash(df: pd.DataFrame) -> str:
    d = df[ACTUAL_COLS].sort_values(["store_id", "drug_id", "sale_date"])
    return hashlib.sha256(d.to_csv(index=False, date_format="%Y-%m-%d").encode()).hexdigest()


def backtest_windows(cfg=C) -> list[dict]:
    out = []
    for k in range(cfg.N_BACKTEST, 0, -1):
        start = cfg.TEST_START - pd.Timedelta(days=cfg.HORIZON * k)
        out.append(dict(origin=str((start - pd.Timedelta(days=1)).date()),   # last day of usable history
                        start=str(start.date()),
                        end=str((start + pd.Timedelta(days=cfg.HORIZON - 1)).date())))
    return out


def split(cfg=C) -> dict:
    full = cfg.PROCESSED / "sales.parquet"
    if not full.exists():
        raise SystemExit("data/processed/sales.parquet not found: run `python -m datagen generate` first "
                         "(split removes the full table after sealing)")
    sales = pd.read_parquet(full)
    test = sales["sale_date"] >= cfg.TEST_START
    cfg.SEALED.mkdir(parents=True, exist_ok=True)
    sales.loc[~test].to_parquet(cfg.PROCESSED / "sales_history.parquet", index=False)
    sales.loc[test, INPUT_COLS].to_parquet(cfg.PROCESSED / "test_inputs.parquet", index=False)
    sales.loc[test, ACTUAL_COLS].to_parquet(cfg.SEALED / "test_actuals.parquet", index=False)
    digest = canonical_hash(sales.loc[test])

    normal_path = cfg.scenario_dir("normal") / "sales.parquet"
    if normal_path.exists():
        n = pd.read_parquet(normal_path)
        n.loc[n["sale_date"] >= cfg.TEST_START, ACTUAL_COLS].to_parquet(
            cfg.SEALED / "test_actuals_normal.parquet", index=False)

    # Nothing that contains sealed-window actuals may stay outside data/sealed.
    for scen_truth, tag in ((cfg.TRUTH, ""), (cfg.TRUTH / "scenario_normal", "_normal")):
        tp = scen_truth / "latent_demand.parquet"
        if tp.exists():
            t = pd.read_parquet(tp)
            t.loc[t["sale_date"] >= cfg.TEST_START].to_parquet(cfg.SEALED / f"latent_demand_test{tag}.parquet", index=False)
            t.loc[t["sale_date"] < cfg.TEST_START].to_parquet(tp, index=False)
    full.unlink()
    if normal_path.exists():
        normal_path.unlink()

    splits = dict(
        seed=cfg.SEED,
        horizon_days=cfg.HORIZON,
        history=dict(start=str(cfg.START.date()), end=str((cfg.TEST_START - pd.Timedelta(days=1)).date())),
        test=dict(start=str(cfg.TEST_START.date()), end=str(cfg.END.date()), sealed=True),
        backtest=backtest_windows(cfg),
        rule="A forecast for window [start, end] may only use rows with sale_date <= origin.",
    )
    cfg.SPLITS.write_text(json.dumps(splits, indent=2))
    cfg.SEAL_HASH.write_text(f"{digest}  sealed test actuals {splits['test']['start']}..{splits['test']['end']}"
                           f" ({int(test.sum())} rows, seed {cfg.SEED})\n")
    log.info("history %d rows, sealed %d rows, sha256 %s", int((~test).sum()), int(test.sum()), digest[:16])
    return splits
