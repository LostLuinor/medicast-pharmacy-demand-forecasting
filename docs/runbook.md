# Runbook

Commands are PowerShell, from the repository root unless a `cd` is shown.

## Start and stop

| Task | Command |
|---|---|
| Start the database | `cd app/backend; docker compose up -d` |
| Start the API | `cd app/backend; .\.venv\Scripts\uvicorn app.main:app --port 8000` |
| Start the web app (development) | `cd app/frontend; npm run dev` (http://localhost:5173) |
| Serve as one process | `cd app/frontend; npm run build`, then start the API and open http://localhost:8000 |
| Stop the database | `cd app/backend; docker compose down` (data stays in the `medicast_pgdata` volume) |
| Is it up? | `GET http://localhost:8000/api/health` and `/api/version` (shows the commit and the model served) |

## Data

| Task | Command |
|---|---|
| Rebuild the dataset from scratch | `cd Datasets/ProcessedDataset/code; python -m datagen all` (needs Kaggle credentials, see `.env.example`) |
| Load it into the database | `cd app/backend; .\.venv\Scripts\alembic upgrade head; .\.venv\Scripts\python -m scripts.seed --reset` |
| Schema change | edit `app/models.py`, `alembic revision --autogenerate -m "..."`, `alembic upgrade head`, then `alembic check` |
| Index evidence | `cd app/backend; .\.venv\Scripts\python -m scripts.explain_indexes` (changes nothing; paste into `docs/query-plans.md`) |

Migration `0004` rewrites `daily_sales` in date order once (`CLUSTER`, about 12 s, the table is locked meanwhile).

## Forecasts

| Task | Command |
|---|---|
| Make the final forecast | in `Forecasting/`: `python scripts/backtest_models.py <name> --final` for the three models, then `python -m forecast predict` |
| Pick the best model and write a release | `cd Forecasting; python -m forecast release` |
| Serve it in the app | `cd app/backend; .\.venv\Scripts\python -m scripts.load_forecast` (`--no-activate` to load without serving) |
| Switch back to an older run | admin: `POST /api/forecasts/runs/{id}/activate` |
| Score the sealed month (once, at the end) | `cd Forecasting; python -m forecast score` (needs `FORECAST_SEALED_DIR`, see the Forecasting README) |

Loading is all-or-nothing: the release is checked first (columns, no empty or negative values, low not above high,
one row per store, drug and day, codes known to the database), and loading the same file twice does nothing.

## Tests

```powershell
cd app/backend; .\.venv\Scripts\python -m unittest discover -s tests -v
cd Forecasting; .\.venv\Scripts\python -m pytest -q
cd app/frontend; npx svelte-check
```

## Problems

| Symptom | Cause and fix |
|---|---|
| API logs `connection refused` | The database is not running: `docker compose up -d` |
| Prediction page: "No forecast loaded yet" | No active run: run `scripts.load_forecast` |
| `load_forecast` refuses the release | The message names the problem (missing column, duplicate rows, low above high, unknown codes); rerun `python -m forecast release` |
| "Frontend not built" at :8000 | `npm run build` in `app/frontend`, or use the dev server on :5173 |
| Port 8000 or 5173 busy | Another copy is running: stop it, or use `--port` |
| Everyone is signed out | Sessions expire after `SESSION_TTL_HOURS`; reseeding with `--reset` also clears them |
