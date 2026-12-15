# MediCast

Demand forecasting for a 40-store pharmacy chain (ValueHealth hackathon, Track D), served in an operations app.
For each store, drug and day of the next 28 days it gives a forecast with a low and high bound, the units to
expect, a "don't trust" flag with its reason, and a suggested order.

| Part | Folder | Stack |
|---|---|---|
| Forecasting | [Forecasting/](Forecasting/) | Python: LightGBM, PyTorch (neural net, GRU), NB GLM, DeepAR, Chronos ([README](Forecasting/README.md)) |
| Web app | [app/frontend](app/frontend/) | SvelteKit 3, Svelte 5, Chart.js |
| API | [app/backend](app/backend/) | FastAPI, SQLAlchemy, Alembic ([endpoints](app/backend/README.md)) |
| Database | [app/backend/docker-compose.yml](app/backend/docker-compose.yml) | PostgreSQL 16 ([design](docs/database-design.md), [query plans](docs/query-plans.md)) |

## Approach

1. **Data.** Synthetic, from a seeded generator built on a public Kaggle pharmacy dataset
   ([DATA.md](DATA.md)). 3.9M rows: 2 years of daily sales for 40 stores and
   150 drugs, with stock-outs, promotions, regional holidays, illness waves, new drugs and store closures. The
   last 28 days (1–28 Dec 2025) were sealed before any modelling.
2. **Backtest that never sees the future.** Six rolling 28-day windows plus a December stress window. Each model
   gets the data up to the window's start only (`Panel.as_of`, checked by `python -m forecast leakcheck`).
3. **Stock-outs are missing demand, not zero demand.** A day the shelf was empty and nothing sold is left out of
   training and features, so the models don't learn that demand dropped.
4. **Models.** Level 1: same day last week. Level 2: about 30 models compared, six kept (one of each kind).
   Level 3 (served): an equal mix of a neural net, a GRU and LightGBM. Bounds come from the spread of past errors
   per kind of series, tuned to hold 80% of actuals.
5. **Explain and ship.** Store forecasts add up to chain totals, risky series are flagged with a reason, the
   [reorder guide](docs/reorder_guide.md) explains the suggested order, and the app serves it all with store-level
   access control.

## Results (6 backtest windows; the sealed December window is scored with `python -m forecast score`)

| Model | WAPE | vs baseline | Actuals inside the 80% range |
|---|---:|---:|---:|
| Same day last week (baseline) | 0.704 | – | 79.7% |
| **Mix: neural net + GRU + LightGBM (served)** | **0.485** | **31.2% better** | 80.4% |
| LightGBM alone | 0.490 | 30.4% better | 80.1% |
| NB GLM, median (explainable) | 0.494 | 29.8% better | 84.5% |
| DeepAR, median | 0.512 | 27.3% better | – |
| Chronos-2 | 0.514 | 27.0% better | – |

- The mix is best in all 6 windows (0.465–0.498; baseline 0.681–0.743). The floor is about 0.42: forecasting
  the generator's true expected demand still scores 0.422 because daily sales are partly luck.
- **Chain totals add up:** the chain-day WAPE of the summed store forecasts is 0.040, against 0.088 for the baseline.
- **Flags work:** the 13.8% of rows flagged "don't trust" score 0.553, against 0.476 for the rest.
- Full comparison and error analysis: [docs/evaluation.md](docs/evaluation.md).

## Kickoff requirements

- **Illness spike and store closures in the test window.** The sealed month (1–28 Dec 2025) holds a flu wave
  in three regions (analgesics up to ×1.8) and 4 stores closed for 3–10 days. The closures are left out of the
  model inputs on purpose, so they come as a surprise. The December stress window (from 1 Dec 2024) re-evaluates
  every model on a seasonal peak. Details: [DATA.md](DATA.md), "Kickoff requirement"; results:
  [evaluation](docs/evaluation.md).
- **One data-layer change without a rewrite.** The forecasts got two new tables (`forecast_run`,
  `demand_forecast`, migration 0003), and `daily_sales` changed its storage order and swapped its date index
  (0004). Both were done with migrations; no existing table, query or endpoint was rewritten.

## Documentation

| Doc | What |
|---|---|
| [User guide](docs/user-guide.md) | How to use the web app, page by page, including the forecast and orders |
| [Architecture](docs/architecture.md) | How the parts fit, and why forecasts are served from the database |
| [Data model](docs/database-design.md) and [query plans](docs/query-plans.md) | Tables, keys, constraints, index rationale with `EXPLAIN ANALYZE` |
| [API reference](docs/api.md) | Endpoints (live OpenAPI at `/api/docs`) |
| [Evaluation](docs/evaluation.md) | Model comparison, error analysis, where forecasts go wrong |
| [Reorder guide](docs/reorder_guide.md) | One page for the operations team on order quantities |
| [Runbook](docs/runbook.md) | Start, stop, load data and forecasts, tests, problems |
| [Known limitations](docs/known-limitations.md) | What it does not do, and where it is weak |
| [DATA.md](DATA.md), [AI_USAGE.md](AI_USAGE.md) | Data source, generation and split; how we used AI and where it was wrong |

Deployed URL: none (the app runs locally, see below).

## Data layer

- **Schema.** `daily_sales` is the fact table (key: store, drug, date), with `store` and `drug` as separate
  dimension tables. They are kept separate because store attributes (region, type, lead time) and drug
  attributes (category, launch date) change on their own. Repeating them on 3.9M rows
  would multiply every update. Constraints protect the data: units and stock ≥ 0, and every sale belongs to a
  stocked store–drug pair. See the [database design](docs/database-design.md).
- **SQL features.** Lags (1, 7, 14, 28 days) and 7- and 28-day mean demand from window functions in
  [Forecasting/sql/features.sql](Forecasting/sql/features.sql). Every frame ends the day *before* the forecast
  day (`ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING`), and stock-out days count as unknown demand.
  `python -m forecast sql-features --as-of 2025-11-30 --check` matches the numpy features on all 5,618 series
  (lags exact, means within 0.00004). Tests (`Forecasting/tests/test_sql_features.py`) prove that changing
  sales on or after the forecast day changes nothing.
- **Indexes** (evidence: [docs/query-plans.md](docs/query-plans.md), from `EXPLAIN (ANALYZE, BUFFERS)` on the
  3.9M rows):
  - **Composite `(store_id, drug_id, sale_date)`:** the primary key. One series' last 56 days takes 0.12 ms
    with it, 14 ms without.
  - **BRIN on `sale_date` (24 kB):** a 28-day window over all stores takes 23 ms with it, 80 ms without. That
    matches a 26 MB B-tree, which was dropped.
  - **Why the table is in date order:** BRIN only helps if rows sit in date order. The seed used to load them in
    store, drug, date order, where BRIN was no faster than no index (70 ms either way). The seed now loads them in
    date order, the order sales arrive in, and migration `0004` reorders older databases.

## Repository layout

| Folder | What |
|---|---|
| [app/](app/) | The web app: `frontend/` (SvelteKit) and `backend/` (FastAPI, database) |
| [Forecasting/](Forecasting/) | Demand forecasting: code, notebooks, saved models and results ([README](Forecasting/README.md)) |
| [Datasets/](Datasets/) | `IndianPharmacyDemandAndStockoutForecasting/`: the source Kaggle data. `ProcessedDataset/`: the data generator (`code/`, see [DATA.md](DATA.md)) and the dataset it writes (`dataset/`) |
| [docs/](docs/) | [Database design](docs/database-design.md), [query plans](docs/query-plans.md), [evaluation](docs/evaluation.md), [reorder guide](docs/reorder_guide.md), and the problem statement (`problem-statement/`) |

## First-time setup

Needs Docker Desktop, Python 3.11+ and Node 22+.

```powershell
cd app/backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env        # then set POSTGRES_PASSWORD
docker compose up -d
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed
.\.venv\Scripts\python -m scripts.load_forecast   # demand forecasts from Forecasting/outputs/release
```

```powershell
cd app/frontend
npm install
```

**Already have a seeded database from before store access was added?** No reload needed:

```powershell
cd app/backend
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_access
```

**Serving a new forecast** (a better model, or a newer run): in `Forecasting/`, `python -m forecast release`
picks the model with the best backtest score and writes `outputs/release/`; then in `app/backend`,
`.\.venv\Scripts\python -m scripts.load_forecast`. The app switches to it in one transaction, and admins can switch
back with `POST /api/forecasts/runs/{id}/activate`.

## Run

Development (two terminals), then open http://localhost:5173:

```powershell
cd app/backend
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

```powershell
cd app/frontend
npm run dev
```

As one process: `npm run build` in `app/frontend`, start the API as above, and open http://localhost:8000.
The API documentation is at http://localhost:8000/api/docs.

## Signing in

All seeded logins use the password in `SEED_USER_PASSWORD` in `app/backend/.env`. With
`SHOW_DEMO_ACCOUNTS=true` in that file, the sign-in page lists one account per role.

| Role | Stores | Can |
|---|---|---|
| Admin | all | everything, including logins and store access |
| Area manager | a chosen set (seeded: one region) | dashboards, stock counts, customers, view staff |
| Store manager | a chosen set (seeded: own store) | dashboards, stock counts, customers, view staff |
| Pharmacist | a chosen set (seeded: own store) | dashboards, stock counts, customers |
| Viewer | chosen or all | read-only sales and stock |

The role decides what someone may do. The stores are set separately, per login, under **Team & access**.

## Tests

```powershell
cd app/backend
.\.venv\Scripts\python -m unittest discover -s tests -v
```

```powershell
cd Forecasting
.\.venv\Scripts\python -m pytest -q
```

The database container must be running. API tests use their own `medicast_test` database. The SQL feature tests
use temporary tables and are skipped if PostgreSQL is not reachable.

## Known limitations

- The data is synthetic. The generator assumes how promotions, holidays and illness waves move demand, and the
  models learn those same assumptions, so real data will score worse.
- Promotion days improve less than other days, because the size of a promotion's boost varies by drug.
  New drugs (under 8 weeks of history) are the weakest group (WAPE 0.67): they are flagged.
- Forecasts are made offline and loaded as a run. The app does not retrain, and stock on hand is the snapshot
  from the last day of data.
- The ensemble of all models (`Forecasting/forecast/ensemble.py`, `notebooks/04_ensemble.ipynb`) is not finished.
- More in [docs/known-limitations.md](docs/known-limitations.md).

## Who built what

From the commit history (team: please check this before the freeze):

| Member | Built |
|---|---|
| Dewang (devvv27) | Data generator and processed dataset; dataset clean-up; Level 1 baseline; Level 2 comparison (about 30 models); Level 3 final mix, chain totals, flags and reorders |
| Lishanthan | Database and data load; web app and API; probabilistic models (NB GLM, DeepAR, Chronos) and ensemble; forecast serving; BRIN index and query plans; SQL window features; forecast UI |

## Security notes

- Passwords are hashed with scrypt. Sessions are HttpOnly, SameSite cookies; only a hash is stored.
- Store access is checked by the API on every request, not just hidden in the UI.
- Before deploying: serve over HTTPS with `COOKIE_SECURE=true`, set `SHOW_DEMO_ACCOUNTS=false`, and give
  each user their own password. The sign-in rate limit is kept in memory, so it is per server process.
