"""Pick the best model and write the forecast the app serves.

    python -m forecast release                 # the candidate with the lowest backtest WAPE
    python -m forecast release --model ensemble

Candidates are the models that have a forecast for the sealed window. All are scored on the same 6 backtest
windows; the choice never looks at the sealed window. Writes outputs/release/:
  forecast.csv      store_id, drug_id, date, forecast, low, high, expected, dont_trust, reason
                    forecast = the point forecast scored by WAPE; low/high = its 80% range (daily);
                    expected = expected units (a mean forecast) for chain totals and reorder quantities
  model_card.json   which model, why it was chosen (every candidate's scores), what it covers
The app loads them with app/backend/scripts/load_forecast.py.
"""
from __future__ import annotations

import json
import logging
import subprocess
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import config as C

log = logging.getLogger(__name__)
RELEASE = C.OUT / "release"

# name -> (model folder in outputs/models, key of its backtest WAPE in metrics.json, description)
CANDIDATES = {
    "level3_mix": ("level3_mix", "WAPE (backtest)", "Level 3 final model: equal mix of neural net + GRU + LightGBM (predictions/)"),
    "ensemble": ("ensemble", "WAPE (backtest)", "Ensemble of every model (notebooks/04_ensemble.ipynb)"),
    "nb_glm_median": ("nb_glm", "WAPE, median as point", "NB GLM, median of the forecast distribution"),
    "nb_glm_mean": ("nb_glm", "WAPE (backtest)", "NB GLM, mean of the forecast distribution"),
    "deepar_median": ("deepar", "WAPE, median as point", "DeepAR, median"),
    "deepar_mean": ("deepar", "WAPE (backtest)", "DeepAR, mean"),
    "chronos2": ("chronos2", "WAPE (backtest)", "Chronos-2, pre-trained, used as is"),
}


LEVEL3 = C.ROOT / "predictions"           # the Level 3 final model (forecast/predict.py, forecast/level3.py)


def _metrics(folder: str) -> dict:
    if folder == "level3_mix":
        f = LEVEL3 / "model_info.json"
        return {"WAPE (backtest)": json.loads(f.read_text())["backtest_wape"]} if f.is_file() else {}
    f = C.OUT / "models" / folder / "metrics.json"
    return json.loads(f.read_text()) if f.is_file() else {}


def _sealed_file(name: str) -> pd.DataFrame | None:
    """The candidate's sealed-window forecast with forecast, low, high and expected, or None if there is none."""
    folder = CANDIDATES[name][0]
    if name == "level3_mix":
        f = LEVEL3 / "test_predictions.csv"
        return pd.read_csv(f, dtype={"store_id": str, "drug_id": str}).rename(columns={"date": "sale_date"}) if f.is_file() else None
    test = C.OUT / "models" / folder / "test_predictions.csv"
    if not test.is_file():
        return None
    d = pd.read_csv(test, dtype={"store_id": str, "drug_id": str})
    if name == "ensemble":
        return d
    if name == "chronos2":
        return d.assign(expected=d.forecast)
    base = C.OUT / "base" / f"{folder}_test.parquet"          # mean and median (scripts/base_forecasts.py)
    if not base.is_file():
        return None
    b = pd.read_parquet(base)[["store_id", "drug_id", "sale_date", "forecast", "median"]]
    b["sale_date"] = b.sale_date.dt.strftime("%Y-%m-%d")
    d = d.drop(columns="forecast").merge(b, on=["store_id", "drug_id", "sale_date"], how="inner")
    point = "median" if name.endswith("_median") else "forecast"
    return d.assign(expected=d.forecast, forecast=d[point])


def candidates() -> pd.DataFrame:
    rows = []
    for name, (folder, key, about) in CANDIDATES.items():
        m = _metrics(folder)
        if key not in m:
            continue
        rows.append({"model": name, "about": about, "WAPE (6 backtest windows)": m[key],
                     "WAPE (December stress)": m.get("WAPE (December stress)") if not name.endswith("_median") else None,
                     "chain-day WAPE": m.get("chain-day WAPE") if not name.endswith("_median") else None,
                     "coverage of 80% bounds": m.get("coverage of 80% bounds"),
                     "has sealed-window forecast": _sealed_file(name) is not None})
    return pd.DataFrame(rows).sort_values("WAPE (6 backtest windows)").reset_index(drop=True)


def _flags(d: pd.DataFrame) -> pd.DataFrame:
    """Add the "don't trust" flags (forecast/flags.py) where the file has none."""
    if "dont_trust" in d:
        return d
    from .data import load_panel
    from .features import build
    from .flags import add_flags
    from .backtest import test_origin
    p = load_panel()
    f = build(p, test_origin(p))[["store_id", "drug_id", "sale_date", "history_days", "stockout_share_28", "std_28", "mean_28"]]
    f = f.assign(store_id=f.store_id.astype(str), drug_id=f.drug_id.astype(str),
                 sale_date=pd.to_datetime(f.sale_date).dt.strftime("%Y-%m-%d"))
    d = d.merge(f, on=["store_id", "drug_id", "sale_date"], how="left")
    flagged = add_flags(d.assign(forecast_low=d.low, forecast_high=d.high), "forecast")
    d["dont_trust"], d["reason"] = flagged.dont_trust, flagged.reason
    return d


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=C.ROOT, capture_output=True,
                              text=True, timeout=5).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def release(model: str | None = None) -> dict:
    table = candidates()
    usable = table[table["has sealed-window forecast"]]
    if usable.empty:
        raise SystemExit("no model has a sealed-window forecast yet")
    chosen = model or str(usable.model.iloc[0])
    if chosen not in set(usable.model):
        raise SystemExit(f"{chosen} has no sealed-window forecast; usable: {list(usable.model)}")
    d = _flags(_sealed_file(chosen))
    out = pd.DataFrame({"store_id": d.store_id, "drug_id": d.drug_id, "date": d.sale_date,
                        "forecast": d.forecast.round(2), "low": d.low.round().astype(int),
                        "high": np.maximum(d.high.round(), d.low.round()).astype(int),
                        "expected": d.expected.round(2), "dont_trust": d.dont_trust.astype(bool),
                        "reason": d.reason.fillna("")}).sort_values(["store_id", "drug_id", "date"])
    RELEASE.mkdir(parents=True, exist_ok=True)
    out.to_csv(RELEASE / "forecast.csv", index=False)
    row = table.set_index("model").loc[chosen]
    card = {
        "model": chosen, "about": CANDIDATES[chosen][2], "model_folder": "predictions" if chosen == "level3_mix" else f"outputs/models/{CANDIDATES[chosen][0]}",
        "chosen_by": "lowest WAPE on the 6 backtest windows among models with a sealed-window forecast"
                     + (" (picked by hand)" if model else ""),
        "scores": {k: (None if pd.isna(v) else float(v)) for k, v in row.drop(["about", "has sealed-window forecast"]).items()},
        "candidates": json.loads(table.to_json(orient="records")),
        "window": {"start": str(out.date.min()), "end": str(out.date.max())},
        "trained_through": str((pd.Timestamp(out.date.min()) - pd.Timedelta(days=1)).date()),
        "rows": len(out), "stores": int(out.store_id.nunique()), "drugs": int(out.drug_id.nunique()),
        "flagged_share": float(out.dont_trust.mean()),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "code_commit": _commit(),
    }
    (RELEASE / "model_card.json").write_text(json.dumps(card, indent=2))
    log.info("released %s: %d rows, WAPE %.4f on the backtest windows -> %s", chosen, len(out),
             card["scores"]["WAPE (6 backtest windows)"], RELEASE)
    return card
