"""sql/features.sql: lags and rolling means from window functions, and that they never see the forecast day.

Runs against the team's PostgreSQL (skipped if it is not reachable), on temporary tables that shadow the real
ones for this connection only, so the real data is never read or changed.
"""
from datetime import date, timedelta

import pytest

psycopg = pytest.importorskip("psycopg")

from forecast import sql_features as SF  # noqa: E402
from forecast.db import _settings  # noqa: E402

D0 = date(2025, 1, 1)


@pytest.fixture()
def conn():
    try:
        c = psycopg.connect(**_settings(), connect_timeout=3)
    except Exception as e:  # no database here: the rest of the suite still runs
        pytest.skip(f"PostgreSQL not reachable: {e}")
    with c:
        c.execute("""CREATE TEMP TABLE store (id smallint, code text);
                     CREATE TEMP TABLE drug (id smallint, code text);
                     CREATE TEMP TABLE daily_sales (store_id smallint, drug_id smallint, sale_date date,
                        units_sold int, closing_stock int, is_open bool);
                     INSERT INTO store VALUES (1, 'S01'); INSERT INTO drug VALUES (1, 'D001'), (2, 'D002');""")
        yield c
        c.rollback()


def put(conn, drug: int, units: list[int], stock: list[int] | None = None, closed: set[int] = frozenset()):
    stock = stock or [100] * len(units)
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO daily_sales VALUES (1, %s, %s, %s, %s, %s)",
                        [(drug, D0 + timedelta(days=i), u, s, i not in closed) for i, (u, s) in enumerate(zip(units, stock))])


def row(conn, day: date, drug: str = "D001") -> dict:
    df = SF.features(day, day, conn)
    return df[df.drug_id == drug].iloc[0].to_dict()


def test_lags_and_means_end_the_day_before(conn):
    put(conn, 1, list(range(1, 41)))                      # day i sells i + 1 units
    r = row(conn, D0 + timedelta(days=35))                # forecast day 35: data up to day 34 (35 units)
    assert r["lag_1"] == 35 and r["lag_7"] == 29 and r["lag_14"] == 22 and r["lag_28"] == 8
    assert r["mean_7"] == pytest.approx(sum(range(29, 36)) / 7)      # days 28..34
    assert r["mean_28"] == pytest.approx(sum(range(8, 36)) / 28)     # days 7..34
    assert r["valid_days_28"] == 28


def test_never_sees_the_forecast_day_or_later(conn):
    put(conn, 1, [5] * 40)
    day = D0 + timedelta(days=30)
    before = row(conn, day)
    conn.execute("UPDATE daily_sales SET units_sold = 9999 WHERE sale_date >= %s", (day,))
    after = row(conn, day)
    assert before == after


def test_stock_out_days_are_unknown_not_zero(conn):
    units = [10] * 40
    stock = [100] * 40
    stock[30] = 0                                          # shelf empty at the end of day 30...
    units[31] = 0                                          # ...so selling nothing on day 31 is a stock-out
    put(conn, 1, units, stock)
    r = row(conn, D0 + timedelta(days=32))
    assert r["lag_1"] != r["lag_1"]                        # NaN: unknown demand, not 0
    assert r["mean_7"] == 10 and r["valid_days_28"] == 27


def test_a_closed_day_with_no_sales_is_kept(conn):
    put(conn, 1, [10] * 20 + [0] + [10] * 19, [0] * 40, closed={20})   # empty shelf every night, but closed on day 20
    r = row(conn, D0 + timedelta(days=21))
    assert r["lag_1"] == 0                                 # closed: zero sales are real, not a stock-out


def test_series_are_kept_apart(conn):
    put(conn, 1, [10] * 40)
    put(conn, 2, [1] * 40)
    day = D0 + timedelta(days=35)
    assert row(conn, day, "D001")["mean_28"] == 10 and row(conn, day, "D002")["mean_28"] == 1


def test_bad_range_is_refused(conn):
    with pytest.raises(ValueError):
        SF.features(D0 + timedelta(days=5), D0, conn)
