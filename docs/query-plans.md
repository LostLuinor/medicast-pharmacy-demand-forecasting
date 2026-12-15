# Query plans: indexes on `daily_sales`

Every number here comes from `EXPLAIN (ANALYZE, BUFFERS)` on the real 3.9M-row table, warm cache, produced by

```powershell
cd app/backend
.\.venv\Scripts\python -m scripts.explain_indexes
```

The script runs the queries the app and the forecasting code actually send, once per index setup. Each setup
is built inside a transaction that is rolled back, so the database is left as it was.

## What we keep, and why

| Index | Kind | Used by | Evidence |
|---|---|---|---|
| `pk_daily_sales (store_id, drug_id, sale_date)` | B-tree, the primary key | one series (`/api/forecasts/daily`), one store + a period (dashboard, drugs), the loader's uniqueness | one series: 14 ms without it, 0.1 ms with it |
| `ix_daily_sales_sale_date_brin (sale_date)` | BRIN, 24 kB | every query over a date window for all stores: chain totals, backtest windows, SQL features | 28-day window: 80 ms without, 23 ms with; same speed as a 26 MB B-tree |
| `ix_daily_sales_drug_id_sale_date` | B-tree | one drug across all stores (`/api/drugs/{code}`) | unchanged here; see the database design |

**Dropped:** the B-tree on `(sale_date)`. BRIN matches its speed at 1/1,000 of the size, and the planner
used the B-tree for the one-store-and-a-period query, where it is *slower* than the primary key
(about 16 ms against 2 ms below).

## Why BRIN needed the table in date order

A BRIN index stores only the lowest and highest date in each block range (128 pages, 1 MB). It can skip a
block range only if its dates are close together. The seed used to load the table sorted by store, drug and
date, so every block range held almost every date (correlation of `sale_date` with the physical order:
−0.01). On that table BRIN was no faster than no index at all:

## Before: table in store, drug, date order

### Chain totals per day over a 28-day window: `GET /api/forecasts/chain` history, backtest windows, SQL features (`Forecasting/sql/features.sql`)

```sql
SELECT sale_date, sum(units_sold) FROM daily_sales
 WHERE sale_date BETWEEN DATE '2025-11-03' AND DATE '2025-11-30' GROUP BY sale_date
```

| Setup | Time | Index size |
|---|---:|---|
| no index on date | 70.2 ms | - |
| B-tree on (sale_date) | 19.7 ms | ix_tmp_btree 26 MB |
| BRIN on (sale_date) | 69.9 ms | ix_tmp_brin 24 kB |




Sales arrive one day after another, so date order is the natural order for this table. `scripts/seed.py` now
loads it in date order, and migration `0004` reorders a database seeded before (`CLUSTER`, about 12 s,
once). New rows are appended in date order, so it stays that way.

## After: table in date order (migration 0004)

Table: `daily_sales`, 3,896,143 rows, 224 MB. Physical order vs `sale_date` (pg_stats correlation): **1.000** (1 = stored in date order). Indexes now: ix_daily_sales_drug_id_sale_date, ix_daily_sales_sale_date_brin, pk_daily_sales.

### Chain totals per day over a 28-day window: `GET /api/forecasts/chain` history, backtest windows, SQL features (`Forecasting/sql/features.sql`)

```sql
SELECT sale_date, sum(units_sold) FROM daily_sales
 WHERE sale_date BETWEEN DATE '2025-11-03' AND DATE '2025-11-30' GROUP BY sale_date
```

| Setup | Time | Index size |
|---|---:|---|
| no index on date | 79.89 ms | - |
| B-tree on (sale_date) | 25.47 ms | ix_tmp_btree 26 MB |
| BRIN on (sale_date) | 23.09 ms | ix_tmp_brin 24 kB |

<details><summary>Plan: no index on date</summary>

```
Finalize GroupAggregate  (cost=54383.68..54568.12 rows=728 width=12) (actual time=77.843..79.822 rows=28 loops=1)
  Group Key: sale_date
  Buffers: shared hit=400 read=28265
  ->  Gather Merge  (cost=54383.68..54553.56 rows=1456 width=12) (actual time=77.837..79.811 rows=75 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=400 read=28265
        ->  Sort  (cost=53383.66..53385.48 rows=728 width=12) (actual time=72.397..72.398 rows=25 loops=3)
              Sort Key: sale_date
              Sort Method: quicksort  Memory: 25kB
              Buffers: shared hit=400 read=28265
              Worker 0:  Sort Method: quicksort  Memory: 26kB
              Worker 1:  Sort Method: quicksort  Memory: 25kB
              ->  Partial HashAggregate  (cost=53341.77..53349.05 rows=728 width=12) (actual time=72.344..72.350 rows=25 loops=3)
                    Group Key: sale_date
                    Batches: 1  Memory Usage: 49kB
                    Buffers: shared hit=384 read=28265
                    Worker 0:  Batches: 1  Memory Usage: 49kB
                    Worker 1:  Batches: 1  Memory Usage: 49kB
                    ->  Parallel Seq Scan on daily_sales  (cost=0.00..52999.89 rows=68375 width=8) (actual time=62.087..66.873 rows=52064 loops=3)
                          Filter: ((sale_date >= '2025-11-03'::date) AND (sale_date <= '2025-11-30'::date))
                          Rows Removed by Filter: 1246650
                          Buffers: shared hit=384 read=28265
Planning Time: 0.072 ms
Execution Time: 79.893 ms
```
</details>

<details><summary>Plan: B-tree on (sale_date)</summary>

```
GroupAggregate  (cost=0.43..5723.81 rows=728 width=12) (actual time=0.635..25.424 rows=28 loops=1)
  Group Key: sale_date
  Buffers: shared hit=1286
  ->  Index Scan using ix_tmp_btree on daily_sales  (cost=0.43..4918.31 rows=159644 width=8) (actual time=0.012..13.980 rows=156192 loops=1)
        Index Cond: ((sale_date >= '2025-11-03'::date) AND (sale_date <= '2025-11-30'::date))
        Buffers: shared hit=1286
Planning:
  Buffers: shared hit=4
Planning Time: 0.130 ms
Execution Time: 25.470 ms
```
</details>

<details><summary>Plan: BRIN on (sale_date)</summary>

```
Finalize GroupAggregate  (cost=31172.27..31356.71 rows=728 width=12) (actual time=20.004..22.972 rows=28 loops=1)
  Group Key: sale_date
  Buffers: shared hit=1275
  ->  Gather Merge  (cost=31172.27..31342.15 rows=1456 width=12) (actual time=19.959..22.906 rows=72 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=1275
        ->  Sort  (cost=30172.24..30174.06 rows=728 width=12) (actual time=13.509..13.513 rows=24 loops=3)
              Sort Key: sale_date
              Sort Method: quicksort  Memory: 26kB
              Buffers: shared hit=1275
              Worker 0:  Sort Method: quicksort  Memory: 25kB
              Worker 1:  Sort Method: quicksort  Memory: 25kB
              ->  Partial HashAggregate  (cost=30130.36..30137.64 rows=728 width=12) (actual time=13.457..13.464 rows=24 loops=3)
                    Group Key: sale_date
                    Batches: 1  Memory Usage: 49kB
                    Buffers: shared hit=1259
                    Worker 0:  Batches: 1  Memory Usage: 49kB
                    Worker 1:  Batches: 1  Memory Usage: 49kB
                    ->  Parallel Bitmap Heap Scan on daily_sales  (cost=53.24..29789.34 rows=68204 width=8) (actual time=0.397..6.601 rows=52064 loops=3)
                          Recheck Cond: ((sale_date >= '2025-11-03'::date) AND (sale_date <= '2025-11-30'::date))
                          Rows Removed by Index Recheck: 4880
                          Heap Blocks: lossy=473
                          Buffers: shared hit=1259
                          ->  Bitmap Index Scan on ix_tmp_brin  (cost=0.00..12.32 rows=173935 width=0) (actual time=0.211..0.211 rows=12570 loops=1)
                                Index Cond: ((sale_date >= '2025-11-03'::date) AND (sale_date <= '2025-11-30'::date))
                                Buffers: shared hit=2
Planning:
  Buffers: shared hit=1
Planning Time: 0.093 ms
Execution Time: 23.089 ms
```
</details>

### Top drugs for one store over a month: `GET /api/dashboard`, `GET /api/drugs` (store filter + period)

```sql
SELECT drug_id, sum(units_sold) FROM daily_sales
 WHERE store_id = ANY(ARRAY[7]::smallint[]) AND sale_date BETWEEN DATE '2025-11-01' AND DATE '2025-11-30'
 GROUP BY drug_id
```

| Setup | Time | Index size |
|---|---:|---|
| no index on date | 2.85 ms | - |
| B-tree on (sale_date) | 16.14 ms | ix_tmp_btree 26 MB |
| BRIN on (sale_date) | 1.83 ms | ix_tmp_brin 24 kB |

<details><summary>Plan: no index on date</summary>

```
HashAggregate  (cost=14066.51..14067.98 rows=147 width=10) (actual time=2.730..2.751 rows=148 loops=1)
  Group Key: drug_id
  Batches: 1  Memory Usage: 48kB
  Buffers: shared hit=343
  ->  Bitmap Heap Scan on daily_sales  (cost=2328.17..14044.69 rows=4364 width=6) (actual time=1.823..2.142 rows=4392 loops=1)
        Recheck Cond: ((store_id = ANY ('{7}'::smallint[])) AND (sale_date >= '2025-11-01'::date) AND (sale_date <= '2025-11-30'::date))
        Heap Blocks: exact=64
        Buffers: shared hit=343
        ->  Bitmap Index Scan on pk_daily_sales  (cost=0.00..2327.08 rows=4364 width=0) (actual time=1.809..1.809 rows=4392 loops=1)
              Index Cond: ((store_id = ANY ('{7}'::smallint[])) AND (sale_date >= '2025-11-01'::date) AND (sale_date <= '2025-11-30'::date))
              Buffers: shared hit=279
Planning Time: 0.078 ms
Execution Time: 2.851 ms
```
</details>

<details><summary>Plan: B-tree on (sale_date)</summary>

```
HashAggregate  (cost=5281.91..5283.39 rows=148 width=10) (actual time=16.050..16.064 rows=148 loops=1)
  Group Key: drug_id
  Batches: 1  Memory Usage: 48kB
  Buffers: shared hit=1376
  ->  Index Scan using ix_tmp_btree on daily_sales  (cost=0.43..5261.02 rows=4178 width=6) (actual time=0.078..15.149 rows=4392 loops=1)
        Index Cond: ((sale_date >= '2025-11-01'::date) AND (sale_date <= '2025-11-30'::date))
        Filter: (store_id = ANY ('{7}'::smallint[]))
        Rows Removed by Filter: 162885
        Buffers: shared hit=1376
Planning:
  Buffers: shared hit=4
Planning Time: 0.187 ms
Execution Time: 16.142 ms
```
</details>

<details><summary>Plan: BRIN on (sale_date)</summary>

```
HashAggregate  (cost=14107.55..14109.02 rows=147 width=10) (actual time=1.728..1.739 rows=148 loops=1)
  Group Key: drug_id
  Batches: 1  Memory Usage: 48kB
  Buffers: shared hit=343
  ->  Bitmap Heap Scan on daily_sales  (cost=2324.93..14085.61 rows=4387 width=6) (actual time=1.071..1.318 rows=4392 loops=1)
        Recheck Cond: ((store_id = ANY ('{7}'::smallint[])) AND (sale_date >= '2025-11-01'::date) AND (sale_date <= '2025-11-30'::date))
        Heap Blocks: exact=64
        Buffers: shared hit=343
        ->  Bitmap Index Scan on pk_daily_sales  (cost=0.00..2323.83 rows=4387 width=0) (actual time=1.059..1.059 rows=4392 loops=1)
              Index Cond: ((store_id = ANY ('{7}'::smallint[])) AND (sale_date >= '2025-11-01'::date) AND (sale_date <= '2025-11-30'::date))
              Buffers: shared hit=279
Planning:
  Buffers: shared hit=1
Planning Time: 0.092 ms
Execution Time: 1.827 ms
```
</details>

### One store x drug, last 56 days: `GET /api/forecasts/daily`

```sql
SELECT sale_date, units_sold FROM daily_sales
 WHERE store_id = 7 AND drug_id = 12 AND sale_date > DATE '2025-11-30' - 56 ORDER BY sale_date
```

| Setup | Time |
|---|---:|
| without the (store_id, drug_id, sale_date) index (and without (drug_id, sale_date)) | 14.47 ms |
| with it (the primary key) | 0.12 ms |

<details><summary>Plan: without the composite index</summary>

```
Gather Merge  (cost=32072.01..32078.31 rows=54 width=8) (actual time=12.258..14.400 rows=56 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=2427
  ->  Sort  (cost=31071.99..31072.05 rows=27 width=8) (actual time=8.175..8.179 rows=19 loops=3)
        Sort Key: sale_date
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2427
        Worker 0:  Sort Method: quicksort  Memory: 25kB
        Worker 1:  Sort Method: quicksort  Memory: 25kB
        ->  Parallel Bitmap Heap Scan on daily_sales  (cost=12.62..31071.35 rows=27 width=8) (actual time=0.526..8.126 rows=19 loops=3)
              Recheck Cond: (sale_date > '2025-10-05'::date)
              Rows Removed by Index Recheck: 5527
              Filter: ((store_id = 7) AND (drug_id = 12))
              Rows Removed by Filter: 103622
              Heap Blocks: lossy=1160
              Buffers: shared hit=2411
              ->  Bitmap Index Scan on ix_daily_sales_sale_date_brin  (cost=0.00..12.61 rows=330476 width=0) (actual time=0.243..0.244 rows=24090 loops=1)
                    Index Cond: (sale_date > '2025-10-05'::date)
                    Buffers: shared hit=2
Planning:
  Buffers: shared hit=1
Planning Time: 0.070 ms
Execution Time: 14.468 ms
```
</details>

<details><summary>Plan: with the composite index</summary>

```
Sort  (cost=259.07..259.23 rows=65 width=8) (actual time=0.081..0.083 rows=56 loops=1)
  Sort Key: sale_date
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=59
  ->  Bitmap Heap Scan on daily_sales  (cost=5.26..257.11 rows=65 width=8) (actual time=0.024..0.072 rows=56 loops=1)
        Recheck Cond: ((store_id = 7) AND (drug_id = 12) AND (sale_date > '2025-10-05'::date))
        Heap Blocks: exact=56
        Buffers: shared hit=59
        ->  Bitmap Index Scan on pk_daily_sales  (cost=0.00..5.24 rows=65 width=0) (actual time=0.017..0.017 rows=56 loops=1)
              Index Cond: ((store_id = 7) AND (drug_id = 12) AND (sale_date > '2025-10-05'::date))
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=1
Planning Time: 0.050 ms
Execution Time: 0.121 ms
```
</details>

