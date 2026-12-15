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
| `python scripts/backtest_models.py <variant>` | Runs one Level 2 model on the same 6 months: `lgb_l1_sales` (LightGBM), `nn2_raw56_ens` (neural net), `seq_gru` (GRU). The neural ones need a GPU: we ran them on Kaggle. | 10 min–2 h |
| `python scripts/ts_models.py <group>` | Runs a time-series model: `croston`, `nhits` (N-HiTS), `chronos` (Chronos-Bolt) | 10 min–1 h |
| `python -m forecast backtest --model nb_glm` | Runs a probabilistic model on the 6 months plus a December stress month: `nb_glm`, `deepar`, `chronos2` (see below) | 2 min–1.5 h |
| `python -m forecast predict-model --model nb_glm` | Sealed-month forecast from one probabilistic model: `outputs/models/<model>/test_predictions.csv` | 20 s–15 min |
| `python -m forecast release` | Picks the model with the best backtest WAPE among those with a sealed-month forecast and writes `outputs/release/` (forecast + model card) for the app | ~1 min |
| `python -m forecast compare` | Puts every model in one table: `outputs/level2/level2_all_models.csv` | ~2 min |
| `python -m forecast ablation` | Checks whether treating stock-outs as missing demand helps | ~9 min |
| `python scripts/backtest_models.py <name> --final` | Trains one of the three final models on all history (to 2025-11-30) and forecasts the sealed month into `outputs/final/`. Run it for `nn2_raw56_ens`, `seq_gru` (GPU, we used Kaggle) and `lgb_l1_sales`. | 10–40 min |
| `python -m forecast predict` | Mixes the three into the final forecast for the sealed month: `predictions/test_predictions.csv` | ~3 min |
| `python -m forecast level3` | Level 3 checks on the backtest: chain totals and "don't trust" flags (`outputs/level3/`) | ~1 min |
| `python -m forecast score` | Scores that file against the sealed answers. **Run once, at the very end.** | seconds |
| `python -m pytest` | Runs the tests (backtest logic + API) | seconds |
| `uvicorn forecast.api:app --port 8001` | Starts the API. Docs at http://localhost:8001/docs | |

`score` needs the sealed answers, which are not in git: recreate them with the data generator
(`Datasets/ProcessedDataset/code`: `python -m datagen all`) and set `FORECAST_SEALED_DIR` to its `sealed` folder.

## How it works, in plain words

1. **Clues.** For every store, medicine and day, we build ~50 clues from the past only: recent sales,
   same weekday in recent weeks, last year, holidays, planned promotions and price, illness activity
   in the region, how the medicine sells at other stores, and stock-outs. A day the store had **no stock**
   is treated as "unknown demand", not "zero demand".
2. **Models.** Six, one of each kind, chosen to be as different as possible:
   - **LightGBM** (boosted trees): one model that learns from all stores and medicines together.
   - **Neural net**: the clues plus the raw last 56 days. **GRU**: reads the raw last 112 days as a sequence.
   - **N-HiTS** (deep time series), **Chronos-Bolt** (pre-trained, used as is) and **Croston** (classic, for items
     that often sell 0): one forecast per series from its own history.
   - Each can aim at the **average** or the **middle (median)** day. WAPE rewards the median, so the best scores
     come from median models; totals and ordering need the average.
3. **Range.** We check how far real sales fell from our guesses in the 4 weeks before the forecast date,
   and set the low–high range so that about 8 in 10 actual days land inside it.
4. **Chain totals.** Store forecasts are added up to get chain totals, so they always match. We also tried
   mixing in a direct chain-level forecast; it was less accurate, so we don't use it.
5. **Warnings.** Each forecast can be flagged "don't trust", with a reason: new, stock-outs, erratic, wide range.
6. **Reorders.** Expected demand + safety buffer − stock on the shelf. See `docs/reorder_guide.md`.

**The final model (Level 3)** is the best of Level 2: an equal mix of the neural net, the GRU and LightGBM
(WAPE 0.485). Each row of `predictions/test_predictions.csv` has two numbers:
- `forecast`: the mix, the most likely amount. This is what WAPE scores.
- `expected`: the average demand, from LightGBM aimed at the average. Medians add up to too little (−13% in
  total), so chain totals and reorder quantities use `expected`. Chain totals are the sum of the stores'
  `expected`, so store and chain numbers always match.

**No peeking.** Every forecast uses only data up to its forecast date. `python -m forecast leakcheck`
scrambles all later data and confirms the clues don't change.

## Results on 6 past months (June–November 2025)

From `outputs/level2/level2_all_models.csv` (same windows, same scoring):

| Model | WAPE (lower is better) | Better than baseline | Actual sales inside the range |
|---|---|---|---|
| **Mix: neural net + GRU + LightGBM** | **0.485** | **31.2%** | **80.4%** |
| Neural net (clues + raw last 56 days) | 0.486 | 30.9% | 80.2% |
| GRU sequence model | 0.488 | 30.7% | 80.4% |
| LightGBM, median | 0.490 | 30.4% | 80.1% |
| N-HiTS | 0.524 | 25.5% | – |
| Chronos-Bolt (pre-trained, used as is) | 0.524 | 25.5% | – |
| Croston SBA | 0.568 | 19.3% | – |
| Same day last week (**baseline**) | 0.704 | – | 79.7% |

Where it is weak, why, and the other checks: [docs/evaluation.md](../docs/evaluation.md).

## Probabilistic models (notebooks)

Three more models, each in its own notebook in `notebooks/`. Each notebook loads the data, trains, scores and
saves everything to `outputs/models/<model>/`. They use the same 6 months plus a December 2024 stress month.

| Notebook | Model | WAPE (6 months) | December stress | Actual sales inside the range |
|---|---|---|---|---|
| `01_nb_glm.ipynb` | Negative-binomial GLM with shrunk store × medicine levels (CPU, ~20 s a month) | **0.494** (median) / 0.512 (mean) | **0.481** | 84.5% |
| `02_deepar.ipynb` | DeepAR, negative-binomial output (GPU, run on Kaggle) | 0.512 / 0.521 | 0.571 | 78.9% |
| `03_chronos2.ipynb` | Chronos-2, pre-trained, used as is (GPU, run on Kaggle) | 0.513 | 0.500 | 72.7% |

To run a GPU notebook on Kaggle: `python kaggle/build.py`, upload `kaggle/_build/dataset` as a Kaggle dataset,
push `kaggle/_build/<model>` as a kernel, then copy its outputs back with `python kaggle/merge_outputs.py`.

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
| `scripts/` | The Level 2 models (LightGBM, neural net, GRU, N-HiTS, Chronos, Croston), run on Kaggle |
| `forecast/probabilistic/` | The NB GLM, DeepAR and Chronos-2 models used by the notebooks |
| `forecast/backtest.py`, `forecast/report.py` | Backtest runner and result tables for those models |
| `forecast/illness.py`, `forecast/covariates.py`, `forecast/coldstart.py` | Illness projection, future inputs, and forecasts for medicines with no history |
| `notebooks/` | One notebook per probabilistic model, with its outputs |
| `kaggle/` | Builds the Kaggle upload and copies executed notebooks back |
| `forecast/ablation.py` | Stock-out experiment |
| `forecast/reconcile.py` | Chain totals |
| `forecast/flags.py` | "Don't trust" warnings |
| `forecast/reorder.py` | Reorder quantity |
| `forecast/api.py` | The API |
| `forecast/predict.py` | The final mix: forecast and score the sealed month |
| `forecast/level3.py` | Level 3 checks: chain totals and flags |
| `outputs/baseline/`, `outputs/level2/`, `outputs/level3/` | Result tables for each level |
| `outputs/models/<model>/` | Each probabilistic model: saved model, settings, architecture, results, sealed-month forecast |
| `outputs/backtest/` | Prediction files for `compare` (not committed; the commands above recreate them, as do the `*.parquet` files) |
