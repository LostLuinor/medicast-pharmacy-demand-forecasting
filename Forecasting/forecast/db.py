"""Read the sales history from the team's PostgreSQL database (app/backend).

Connection settings come from POSTGRES_* environment variables, or else from the backend's .env file
(FORECAST_DB_ENV_FILE, default: ../app/backend/.env next to this package's folder).
"""
from __future__ import annotations

import io
import os
from pathlib import Path

import pandas as pd

from . import config as C

SALES_SQL = """
COPY (
    SELECT s.code AS store_id, d.code AS drug_id, ds.sale_date, ds.units_sold, ds.closing_stock,
           ds.unit_price::float8 AS unit_price, ds.promo_flag, ds.is_open
    FROM daily_sales ds
    JOIN store s ON s.id = ds.store_id
    JOIN drug  d ON d.id = ds.drug_id
    ORDER BY s.code, d.code, ds.sale_date
) TO STDOUT WITH (FORMAT csv, HEADER true)
"""


def _settings() -> dict:
    env_file = Path(os.environ.get("FORECAST_DB_ENV_FILE") or C.ROOT.parent / "app" / "backend" / ".env")
    vals = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip()
    get = lambda k, d=None: os.environ.get(k) or vals.get(k) or d
    return {"dbname": get("POSTGRES_DB", "medicast"), "user": get("POSTGRES_USER", "medicast"),
            "password": get("POSTGRES_PASSWORD"), "host": get("POSTGRES_HOST", "localhost"),
            "port": int(get("POSTGRES_PORT", "5432"))}


def load_sales() -> pd.DataFrame:
    import psycopg
    buf = io.BytesIO()
    with psycopg.connect(**_settings()) as conn, conn.cursor() as cur:
        with cur.copy(SALES_SQL) as cp:
            for chunk in cp:
                buf.write(chunk)
    buf.seek(0)
    df = pd.read_csv(buf, parse_dates=["sale_date"],
                     dtype={"units_sold": "int32", "closing_stock": "int32", "unit_price": "float64"})
    for c in ("promo_flag", "is_open"):
        df[c] = df[c].map({"t": True, "f": False, True: True, False: False}).astype(bool)
    return df
