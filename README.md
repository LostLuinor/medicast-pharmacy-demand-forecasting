# MediCast

Pharmacy operations app for a 40-store chain: sales dashboard, inventory, drugs, stores, customers and
store-level access control. Demand forecasting is developed separately in [Forecasting/](Forecasting/).

| Part | Folder | Stack |
|---|---|---|
| Web app | [app/frontend](app/frontend/) | SvelteKit 3, Svelte 5, Chart.js |
| API | [app/backend](app/backend/) | FastAPI, SQLAlchemy, Alembic |
| Database | [app/backend/docker-compose.yml](app/backend/docker-compose.yml) | PostgreSQL 16 ([design](docs/database-design.md)) |

## Repository layout

| Folder | What |
|---|---|
| [app/](app/) | The web app: `frontend/` (SvelteKit) and `backend/` (FastAPI, database) |
| [Forecasting/](Forecasting/) | Demand forecasting: code, notebooks, saved models and results ([README](Forecasting/README.md)) |
| [Datasets/](Datasets/) | `IndianPharmacyDemandAndStockoutForecasting/`: the source Kaggle data. `ProcessedDataset/`: the data generator (`code/`, see [DATA.md](Datasets/ProcessedDataset/code/DATA.md)) and the dataset it writes (`dataset/`) |
| [docs/](docs/) | Database design, forecast evaluation, and the hackathon problem statement (`problem-statement/`) |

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

The database container must be running. Tests use their own `medicast_test` database.

## Security notes

- Passwords are hashed with scrypt. Sessions are HttpOnly, SameSite cookies; only a hash is stored.
- Store access is checked by the API on every request, not just hidden in the UI.
- Before deploying: serve over HTTPS with `COOKIE_SECURE=true`, set `SHOW_DEMO_ACCOUNTS=false`, and give
  each user their own password. The sign-in rate limit is kept in memory, so it is per server process.
