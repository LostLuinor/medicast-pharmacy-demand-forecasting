"""Query-plan evidence for the indexes on daily_sales (EXPLAIN ANALYZE, BUFFERS).

Runs the queries the system actually sends to the 3.9M-row table, once per index setup. Each setup is built
inside a transaction that is rolled back, so the database is left exactly as it was (PostgreSQL DDL is
transactional). Prints Markdown: paste it into docs/query-plans.md.

    python -m scripts.explain_indexes            # from app/backend
"""
from __future__ import annotations

import re
import sys
import time

from sqlalchemy import text

from app.db import engine

# The queries, with the endpoint or job that runs them.
CHAIN_DAYS = ("Chain totals per day over a 28-day window: `GET /api/forecasts/chain` history, backtest windows, "
              "SQL features (`Forecasting/sql/features.sql`)",
              """SELECT sale_date, sum(units_sold) FROM daily_sales
                 WHERE sale_date BETWEEN DATE '2025-11-03' AND DATE '2025-11-30' GROUP BY sale_date""")
STORE_PERIOD = ("Top drugs for one store over a month: `GET /api/dashboard`, `GET /api/drugs` (store filter + period)",
                """SELECT drug_id, sum(units_sold) FROM daily_sales
                   WHERE store_id = ANY(ARRAY[7]::smallint[]) AND sale_date BETWEEN DATE '2025-11-01' AND DATE '2025-11-30'
                   GROUP BY drug_id""")
ONE_SERIES = ("One store x drug, last 56 days: `GET /api/forecasts/daily`",
              """SELECT sale_date, units_sold FROM daily_sales
                 WHERE store_id = 7 AND drug_id = 12 AND sale_date > DATE '2025-11-30' - 56 ORDER BY sale_date""")

DATE_INDEXES = ["ix_daily_sales_sale_date", "ix_daily_sales_sale_date_brin"]   # dropped in every setup, then one is added back

SETUPS = {
    "no index on date": [],
    "B-tree on (sale_date)": ["CREATE INDEX ix_tmp_btree ON daily_sales (sale_date)"],
    "BRIN on (sale_date)": ["CREATE INDEX ix_tmp_brin ON daily_sales USING brin (sale_date)"],
}


def _existing(c) -> set[str]:
    return set(c.execute(text("SELECT indexname FROM pg_indexes WHERE tablename = 'daily_sales'")).scalars())


def _plan(c, sql: str) -> tuple[str, float]:
    c.execute(text(sql)).all()                                         # warm the cache: compare plans, not disks
    lines = c.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")).scalars().all()
    ms = float(re.search(r"Execution Time: ([\d.]+)", lines[-1]).group(1))
    return "\n".join(lines), ms


def _run(c, setup: list[str], drop: list[str], query: str) -> tuple[str, float, str]:
    c.rollback(); tx = c.begin()
    try:
        for name in drop:
            c.execute(text(f"DROP INDEX {name}"))
        for ddl in setup:
            c.execute(text(ddl))
        c.execute(text("ANALYZE daily_sales"))
        size = c.execute(text("""SELECT coalesce(string_agg(i.relname || ' ' || pg_size_pretty(pg_relation_size(i.oid)), ', '), '-')
                                 FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid
                                 WHERE x.indrelid = 'daily_sales'::regclass AND i.relname LIKE 'ix_tmp%'""")).scalar()
        plan, ms = _plan(c, query)
        return plan, ms, size
    finally:
        tx.rollback()


def main() -> None:
    out = []
    w = out.append
    with engine.connect() as c:
        c.execute(text("SET SESSION work_mem = '32MB'")); c.commit()
        rows = c.execute(text("SELECT reltuples::bigint FROM pg_class WHERE relname = 'daily_sales'")).scalar()
        corr = c.execute(text("SELECT correlation FROM pg_stats WHERE tablename = 'daily_sales' AND attname = 'sale_date'")).scalar()
        have = _existing(c)
        size = c.execute(text("SELECT pg_size_pretty(pg_relation_size('daily_sales'))")).scalar()
        w(f"Table: `daily_sales`, {rows:,} rows, {size}. "
          f"Physical order vs `sale_date` (pg_stats correlation): **{corr:.3f}** (1 = stored in date order). "
          f"Indexes now: {', '.join(sorted(have))}.\n")

        for title, sql in (CHAIN_DAYS, STORE_PERIOD):
            w(f"### {title}\n\n```sql\n{re.sub(r'  +', ' ', sql)}\n```\n")
            w("| Setup | Time | Index size |\n|---|---:|---|")
            plans = {}
            for name, ddl in SETUPS.items():
                plan, ms, size = _run(c, ddl, [i for i in DATE_INDEXES if i in have], sql)
                plans[name] = plan
                w(f"| {name} | {ms:.2f} ms | {size} |")
            w("")
            for name, plan in plans.items():
                w(f"<details><summary>Plan: {name}</summary>\n\n```\n{plan}\n```\n</details>\n")

        title, sql = ONE_SERIES
        w(f"### {title}\n\n```sql\n{re.sub(r'  +', ' ', sql)}\n```\n")
        w("| Setup | Time |\n|---|---:|")
        no_pk, t1, _ = _run(c, ["ALTER TABLE daily_sales DROP CONSTRAINT pk_daily_sales"],
                           ["ix_daily_sales_drug_id_sale_date"], sql)
        pk, t2, _ = _run(c, [], [], sql)
        w(f"| without the (store_id, drug_id, sale_date) index (and without (drug_id, sale_date)) | {t1:.2f} ms |\n| with it (the primary key) | {t2:.2f} ms |\n")
        for name, plan in (("without", no_pk), ("with", pk)):
            w(f"<details><summary>Plan: {name} the composite index</summary>\n\n```\n{plan}\n```\n</details>\n")
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    t = time.time()
    main()
    print(f"<!-- generated by app/backend/scripts/explain_indexes.py in {time.time() - t:.0f} s -->")
