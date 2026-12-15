# Architecture

```
Datasets/ProcessedDataset/code (datagen)     seeded generator on public Kaggle data -> parquet files
        |                                     split.py seals 1-28 Dec 2025 before any modelling
        v
app/backend/scripts/seed.py  -------------->  PostgreSQL 16 (docker compose)
                                              store, drug, inventory, daily_sales (3.9M rows, date order, BRIN)
        |                                                       ^
        v                                                       |  load_forecast.py (one transaction)
Forecasting/  (python -m forecast ...)                          |
  backtest on 6 rolling windows + December stress window        |
  models: Level 2 comparison, Level 3 mix, NB GLM/DeepAR/Chronos |
  sql/features.sql: lag + rolling features in the database      |
  release: best model by backtest WAPE -> outputs/release/ -----+  forecast_run, demand_forecast
                                                                   |
app/backend (FastAPI)  <-------------------------------------------+
  /api/...  sign-in, store-scoped data, /api/forecasts/*, /api/health, /api/version
        |
        v
app/frontend (SvelteKit, built to static files and served by the API)
```

## Main decisions

- **Forecasts are made offline and served from the database (batch scoring).** Training takes minutes to hours
  (some models need a GPU, run on Kaggle), and the forecast only changes when new sales arrive. So a release is
  loaded as a *run*, and every request reads stored numbers: no request ever waits for a model, and the app runs
  without PyTorch or LightGBM. One run is active at a time (a partial unique index); an admin can switch back.
- **One PostgreSQL database for the app and the forecasting code.** The access patterns are relational: one
  series by key, date windows across all stores, joins to store and drug attributes, and store-scoped queries.
  The forecasting code can read the sales from it (`--source db`) and computes SQL features there.
- **Store access is enforced in the API**, on every query, not only hidden in the UI.
- **The model is chosen by evidence.** `python -m forecast release` takes the model with the lowest 6-window
  backtest WAPE among those with a sealed-month forecast, and records the choice in `model_card.json`.

More detail: [data model](database-design.md), [query plans](query-plans.md), [API](api.md),
[evaluation](evaluation.md), [runbook](runbook.md), [known limitations](known-limitations.md).
