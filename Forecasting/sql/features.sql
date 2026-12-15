-- Lags and rolling means for each store x drug and forecast day, computed in PostgreSQL with window functions.
--
-- Leakage rule: every frame ends the day BEFORE the row's own day ("... AND 1 PRECEDING", lag >= 1), so a row
-- never sees its forecast day or anything after it, and the query never reads daily_sales on or after %(end)s.
-- Forecasting from origin o (data known up to and including o): use the row for day o + 1.
--
-- Stock-outs are not demand (same rule as forecast/data.py): a day the store was open, the shelf was empty from
-- the day before and nothing sold is unknown demand (NULL), so the means skip it instead of reading it as 0.
--
-- Parameters: %(start)s, %(end)s = first and last forecast day of the rows wanted (dates).
WITH sales AS (
    SELECT store_id, drug_id, sale_date, units_sold, is_open,
           lag(closing_stock) OVER s AS prev_close,
           lag(sale_date)     OVER s AS prev_date
    FROM daily_sales
    WHERE sale_date BETWEEN CAST(%(start)s AS date) - 29 AND CAST(%(end)s AS date) - 1   -- BRIN on sale_date
    WINDOW s AS (PARTITION BY store_id, drug_id ORDER BY sale_date)
),
demand AS (
    SELECT store_id, drug_id, sale_date,
           CASE WHEN is_open AND units_sold = 0 AND prev_close = 0 AND prev_date = sale_date - 1
                THEN NULL ELSE units_sold END AS demand
    FROM sales
    WHERE sale_date >= CAST(%(start)s AS date) - 28          -- the extra day before only supplied prev_close
),
grid AS (   -- one row per series and day, so a ROWS frame of 7 rows is exactly 7 days even if a day is missing
    SELECT s.store_id, s.drug_id, CAST(g.day AS date) AS day
    FROM (SELECT DISTINCT store_id, drug_id FROM demand) s
    CROSS JOIN generate_series(CAST(%(start)s AS date) - 28, CAST(%(end)s AS date), interval '1 day') AS g(day)
),
f AS (
    SELECT g.store_id, g.drug_id, g.day AS forecast_day,
           lag(d.demand, 1)  OVER w AS lag_1,
           lag(d.demand, 7)  OVER w AS lag_7,
           lag(d.demand, 14) OVER w AS lag_14,
           lag(d.demand, 28) OVER w AS lag_28,
           avg(d.demand)   OVER (w ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING)  AS mean_7,
           avg(d.demand)   OVER (w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING) AS mean_28,
           count(d.demand) OVER (w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING) AS valid_days_28
    FROM grid g
    LEFT JOIN demand d ON d.store_id = g.store_id AND d.drug_id = g.drug_id AND d.sale_date = g.day
    WINDOW w AS (PARTITION BY g.store_id, g.drug_id ORDER BY g.day)
)
SELECT st.code AS store_id, dr.code AS drug_id, f.forecast_day,
       f.lag_1, f.lag_7, f.lag_14, f.lag_28,
       CAST(f.mean_7 AS float8) AS mean_7, CAST(f.mean_28 AS float8) AS mean_28, f.valid_days_28
FROM f
JOIN store st ON st.id = f.store_id
JOIN drug  dr ON dr.id = f.drug_id
WHERE f.forecast_day BETWEEN CAST(%(start)s AS date) AND CAST(%(end)s AS date)
ORDER BY 1, 2, 3
