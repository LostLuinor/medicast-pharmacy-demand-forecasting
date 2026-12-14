# MediCast backend

PostgreSQL 16 (Docker) + SQLAlchemy/Alembic, ready for FastAPI. Table design: [../../docs/database-design.md](../../docs/database-design.md).

## First-time setup (from `app/backend/`)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env        # then set POSTGRES_PASSWORD
docker compose up -d               # starts medicast-db on localhost:5432
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed
```

The seed loads the processed dataset (40 stores, 150 drugs, 5,696 inventory rows, 3.9M daily sales) and generates
synthetic employees, users and customers. It takes about 2 minutes. If `SEED_USER_PASSWORD` is empty it generates one
and writes it to `.env`. Every seed user logs in with that password (local development only).

- Reload from scratch: `python -m scripts.seed --reset`
- Schema change: edit `app/models.py`, then `alembic revision --autogenerate -m "..."` and `alembic upgrade head`
- psql shell: `docker exec -it medicast-db psql -U medicast -d medicast`
- Stop: `docker compose down` (data is kept in the `medicast_pgdata` volume)

## Layout

| Path | What |
|---|---|
| `app/config.py` | Settings read from `.env` |
| `app/db.py` | Engine, session, `get_db` FastAPI dependency |
| `app/models.py` | The 8 tables |
| `app/security.py` | Password hashing (scrypt) |
| `alembic/versions/` | Migrations |
| `scripts/seed.py` | Data loader |
