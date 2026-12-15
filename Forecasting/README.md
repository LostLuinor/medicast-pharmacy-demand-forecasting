# Forecasting

This folder guesses how many units of each medicine each store will sell over the next 28 days, gives a
low–high range for every guess, flags the guesses not to trust, and turns them into reorder quantities.

## Setup (one time)

```powershell
pip install -r requirements.txt
```

## Commands

Run from this folder.

| Command | What it does | Time |
|---|---|---|
| `python -m forecast baseline` | Scores the simple guess (Level 1). Add `--source db` to read sales from the database. | seconds |
| `python -m forecast level2` | Trains and scores the in-house models on the 6 past test months | ~13 min |
| `python models/backtest_models.py <variant>` | Runs one more model on the same 6 months (LightGBM / XGBoost / CatBoost / neural net / GRU / Transformer variants). The neural ones need a GPU: we ran them on Kaggle. | 10 min–3 h |
| `python models/ts_models.py <group>` | Runs classic and deep time-series models: `stats`, `arima`, `neural` (N-HiTS, TiDE), `tft`, `chronos` | 10 min–2 h |
| `python -m forecast compare` | Puts every model in one table: `outputs/level2_all_models.csv` | ~2 min |
| `python -m forecast ablation` | Checks whether treating stock-outs as missing demand helps | ~9 min |
| `python -m forecast predict` | Trains on all history and writes the forecast for the sealed month: `predictions/test_predictions.csv` | ~3 min |
| `python -m forecast score` | Scores that file against the sealed answers. **Run once, at the very end.** | seconds |
| `python -m pytest` | Runs the tests (backtest logic + API) | seconds |
| `uvicorn forecast.api:app --port 8001` | Starts the API. Docs at http://localhost:8001/docs | |

`score` needs the sealed answers, which are not in git: recreate them with the data generator
(`ProcessedDataset/code`: `python -m datagen all`) and set `FORECAST_SEALED_DIR` to its `sealed` folder.

## How it works, in plain words

1. **Clues.** For every store, medicine and day, we build ~50 clues from the past only: recent sales,
   same weekday in recent weeks, last year, holidays, planned promotions and price, illness activity
   in the region, how the medicine sells at other stores, and stock-outs. A day the store had **no stock**
   is treated as "unknown demand", not "zero demand".
2. **Models.** About 30, from simple rules to neural networks (full list below). The main kinds:
   - **Boosted trees** (LightGBM, XGBoost, CatBoost): one model that learns from all stores and medicines together.
   - **Neural networks**: an MLP over the clues, plus a GRU and a Transformer that read the raw last 112 days.
   - **Classic time-series models** (ETS, Theta, Croston, ARIMA) and **deep time-series models** (N-HiTS, TiDE,
     TFT, and the pre-trained Chronos), one forecast per series from its own history.
   - Each can aim at the **average** or the **middle (median)** day. WAPE rewards the median, so the best scores
     come from median models; totals and ordering need the average.
3. **Range.** We check how far real sales fell from our guesses in the 4 weeks before the forecast date,
   and set the low–high range so that about 8 in 10 actual days land inside it.
4. **Chain totals.** Store forecasts are added up to get chain totals, so they always match. We also tried
   mixing in a direct chain-level forecast; it was less accurate, so we don't use it.
5. **Warnings.** Each forecast can be flagged "don't trust", with a reason: new, stock-outs, erratic, wide range.
6. **Reorders.** Forecast + safety buffer − stock on the shelf (Level 3, being finalised).

**No peeking.** Every forecast uses only data up to its forecast date. `python -m forecast leakcheck`
scrambles all later data and confirms the clues don't change.

## Results on 6 past months (June–November 2025)

Top of `outputs/level2_all_models.csv` (all models, same windows, same scoring):

| Model | WAPE (lower is better) | Better than baseline | Actual sales inside the range |
|---|---|---|---|
| **Mix: neural net v2 + GRU + LightGBM (median)** | **0.485** | **31.2%** | **80.4%** |
| Neural net v2 (raw last 56 days, 5 seeds) | 0.486 | 30.9% | 80.2% |
| GRU sequence model | 0.488 | 30.7% | 80.4% |
| Transformer sequence model | 0.489 | 30.6% | 79.9% |
| LightGBM, median sales | 0.490 | 30.4% | 80.1% |
| XGBoost, median sales | 0.491 | 30.2% | 80.1% |
| LightGBM, mean demand (the first Level 2 model) | 0.508 | 27.9% | 79.9% |
| N-HiTS / Chronos-Bolt (zero-shot) | 0.524 | 25.5% | – |
| Average of last 4 same weekdays | 0.567 | 19.4% | 80.1% |
| Croston SBA / Theta / ETS | 0.57–0.60 | 15–19% | – |
| Same day last week (**baseline**) | 0.704 | – | 79.7% |

Where it is weak, why, and the other checks: [docs/evaluation.md](../docs/evaluation.md).

## API

| Endpoint | Returns |
|---|---|
| `GET /health` | Service up, forecasts loaded |
| `GET /version` | Git commit and model version |
| `GET /forecast?store_id=S01&drug_id=D001` | 28 days: forecast, low, high, dont_trust, reason |
| `GET /forecast/chain?drug_id=D001` | Chain-wide daily total for one medicine |
| `GET /reorder?store_id=S01&drug_id=D001` | Suggested order quantity, with how it was worked out |

Bad input gets a clear error (422 for a malformed id, 404 for an unknown one). Stock on hand is read from the
database with a parameterised query. If the database is down, it falls back to the sales history and logs a warning.
Database settings come from `../app/backend/.env`.

## Files

| Path | What |
|---|---|
| `forecast/data.py` | Loads the data into a store × medicine × day grid; marks stock-out days |
| `forecast/features.py` | The clues |
| `forecast/baseline.py` | The simple guess (Level 1) |
| `forecast/models.py` | LightGBM, smoothing, blend, low–high ranges |
| `forecast/evaluate.py` | The backtest on 6 past months (in-house models) |
| `forecast/compare.py` | The Level 2 table across every model |
| `models/` | The other models (trees, neural nets, time-series models), run on Kaggle |
| `forecast/ablation.py` | Stock-out experiment |
| `forecast/reconcile.py` | Chain totals |
| `forecast/flags.py` | "Don't trust" warnings |
| `forecast/reorder.py` | Reorder quantity |
| `forecast/api.py` | The API |
| `forecast/predict.py` | Forecast and score the sealed month |
| `outputs/` | Result tables. The prediction files (`outputs/backtest/`, `*.parquet`) are not committed: the commands above recreate them |
