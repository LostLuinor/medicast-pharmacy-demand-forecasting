"""Results tables and the per-model output folder, shared by the three model notebooks.

Every model writes to outputs/models/<model>/:
  model files            the trained model (format depends on the model; see its save())
  config.json            the configuration it was trained with
  architecture.*         what the model is made of
  backtest.parquet       every backtest forecast, one row per series x day x window
  metrics.json           headline scores
  comparison.csv         the model next to the two baselines
  wape_by_*.csv          WAPE by window, forecast day, series type and category
  test_predictions.csv   the sealed-window forecast with low/high bounds
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as B
from . import config as C
from .metrics import wape


def model_dir(name: str) -> Path:
    d = C.OUT / "models" / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def baselines(p, fold_list) -> dict[str, pd.DataFrame]:
    """The two baselines on the same windows (a second each)."""
    return {m.name: B.run(m, p, fold_list, save=False) for m in (B.SeasonalNaive(), B.SameWeekdayMean4())}


def headline(df: pd.DataFrame) -> dict:
    bt, st = df[df.fold_kind == "backtest"], df[df.fold_kind == "stress"]
    r = {"WAPE (backtest)": wape(bt.actual, bt.forecast) if len(bt) else np.nan}
    if "median" in df:
        r["WAPE, median as point"] = wape(bt.actual, bt["median"]) if len(bt) else np.nan
    r["bias"] = float(bt.forecast.sum() / max(bt.actual.sum(), 1e-9) - 1) if len(bt) else np.nan
    r["chain-day WAPE"] = B.chain_wape(bt, ["origin", "sale_date"]) if len(bt) else np.nan
    r["drug-chain-day WAPE"] = B.chain_wape(bt, ["origin", "drug_id", "sale_date"]) if len(bt) else np.nan
    if "low" in df and len(bt):
        r["coverage of 80% bounds"] = float(((bt.actual >= bt.low) & (bt.actual <= bt.high)).mean())
    if len(st):
        r["WAPE (December stress)"] = wape(st.actual, st.forecast)
    r["seconds per window"] = float(df.groupby("origin").seconds.first().mean()) if "seconds" in df else np.nan
    return r


def comparison(name: str, df: pd.DataFrame, base: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = {name: headline(df), **{k: headline(v) for k, v in base.items()}}
    t = pd.DataFrame(rows).T
    t.insert(1, "vs seasonal naive", t["WAPE (backtest)"] / t.loc["seasonal_naive", "WAPE (backtest)"] - 1)
    return t


def wape_by(col: str, name: str, df: pd.DataFrame, base: dict[str, pd.DataFrame],
            kind: str = "backtest") -> pd.DataFrame:
    runs = {name: df, **base}
    return pd.DataFrame({n: d[d.fold_kind == kind].groupby(col, observed=True).apply(
        lambda g: wape(g.actual, g.forecast), include_groups=False) for n, d in runs.items()})


def coverage_by(col: str, df: pd.DataFrame) -> pd.Series:
    bt = df[df.fold_kind == "backtest"]
    return bt.groupby(col, observed=True).apply(
        lambda g: ((g.actual >= g.low) & (g.actual <= g.high)).mean(), include_groups=False)


def error_by_day_type(df: pd.DataFrame) -> pd.DataFrame:
    """Stock-out days score a demand forecast against 0 sales; closed days were not predictable."""
    bt = df[df.fold_kind == "backtest"]
    err = (bt.actual - bt.forecast).abs()
    out = []
    for lab, m in [("stock-out days", bt.censored), ("closed days", ~bt.is_open),
                   ("other days", ~bt.censored & bt.is_open)]:
        out.append({"days": lab, "share of rows": m.mean(), "share of error": err[m].sum() / err.sum(),
                    "WAPE on these days": err[m].sum() / max(bt.actual[m].sum(), 1)})
    return pd.DataFrame(out).set_index("days")


def save_results(folder: Path, name: str, df: pd.DataFrame, base: dict[str, pd.DataFrame],
                 test: pd.DataFrame | None = None) -> list[Path]:
    folder = Path(folder)
    df.to_parquet(folder / "backtest.parquet", index=False)
    (folder / "metrics.json").write_text(json.dumps(
        {k: (None if pd.isna(v) else float(v)) for k, v in headline(df).items()}, indent=2))
    comparison(name, df, base).to_csv(folder / "comparison.csv")
    files = [folder / "backtest.parquet", folder / "metrics.json", folder / "comparison.csv"]
    for col in ("origin", "h", "regime", "category"):
        f = folder / f"wape_by_{'window' if col == 'origin' else col}.csv"
        wape_by(col, name, df, base).to_csv(f)
        files.append(f)
    if test is not None:
        cols = ["store_id", "drug_id", "sale_date", "forecast"] + (["low", "high"] if "low" in test else [])
        test[cols].to_csv(folder / "test_predictions.csv", index=False)
        files.append(folder / "test_predictions.csv")
    return files


def list_files(folder: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(Path(folder).rglob("*")):
        if f.is_file():
            rows.append({"file": str(f.relative_to(folder)), "KB": round(f.stat().st_size / 1024, 1)})
    return pd.DataFrame(rows)
