"""API tests: who can see what, and that the numbers match the data.

Run from app/backend/ (the database container must be up):
    python -m unittest discover -s tests -v

Uses its own database, `medicast_test`, dropped and recreated on every run. The dev data is not touched.
"""

import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.cookiejar import CookieJar

TEST_DB = "medicast_test"
os.environ["POSTGRES_DB"] = TEST_DB  # must happen before app.* is imported
os.environ["SHOW_DEMO_ACCOUNTS"] = "true"

import psycopg  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import BACKEND_DIR, settings  # noqa: E402

PASSWORD = "test-password-123"
FIRST_DAY = date(2025, 1, 6)  # a Monday
DAYS = 70
LAST_DAY = FIRST_DAY + timedelta(days=DAYS - 1)


def recreate_database() -> None:
    assert settings.postgres_db == TEST_DB, "refusing to drop anything but the test database"
    with psycopg.connect(
        dbname="postgres", user=settings.postgres_user, password=settings.postgres_password,
        host=settings.postgres_host, port=settings.postgres_port, autocommit=True,
    ) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DB}")


def units(store: int, drug: int, day: int) -> int:
    """Deterministic sales so tests can compute expected totals. Store 2 / drug 1 runs out on days 60-62."""
    if store == 2 and drug == 1 and 60 <= day <= 62:
        return 0
    return store * 10 + drug + day % 3


def load_old_schema(conn) -> None:
    """Data as it looked before the access-control migration (revision 0001)."""
    from app.security import hash_password

    run = lambda sql, **p: conn.execute(text(sql), p)
    run("INSERT INTO organisation (id, name) VALUES (1, 'Test Org')")
    for sid, region, kind in ((1, "North", "chain"), (2, "North", "hospital"), (3, "South", "chain")):
        run(
            "INSERT INTO store (id, organisation_id, code, name, store_type, region, city, state, lead_time_days) "
            "VALUES (:i, 1, :c, :n, :k, :r, 'City', 'State', 5)",
            i=sid, c=f"S0{sid}", n=f"Store {sid}", k=kind, r=region,
        )
    for did, name, category in ((1, "=Alpha", "Pain"), (2, "Beta", "Pain"), (3, "Gamma", "Cardio")):
        run(
            "INSERT INTO drug (id, code, name, category, list_price_inr, shelf_life_weeks, launch_date) "
            "VALUES (:i, :c, :n, :g, 10, 52, '2020-01-01')",
            i=did, c=f"D00{did}", n=name, g=category,
        )
    for sid in (1, 2, 3):
        for did in (1, 2, 3):
            out = sid == 2 and did == 1
            run(
                "INSERT INTO inventory (store_id, drug_id, current_stock, reorder_level, first_stocked_on) "
                "VALUES (:s, :d, :q, 100, :f)",
                s=sid, d=did, q=0 if out else 500, f=FIRST_DAY,
            )
            for day in range(DAYS):
                sold = units(sid, did, day)
                closing = 0 if (out and 59 <= day <= 62) else 50
                run(
                    "INSERT INTO daily_sales VALUES (:s, :d, :day, :u, :c, 2.00, false, true)",
                    s=sid, d=did, day=FIRST_DAY + timedelta(days=day), u=sold, c=closing,
                )

    pw = hash_password(PASSWORD)
    people = (  # id, store, role, login role
        (1, None, "admin", "admin"),
        (2, 1, "store_manager", "store_manager"),
        (3, 2, "pharmacist", "pharmacist"),
        (4, 3, "assistant", None),
    )
    for eid, store, job, login_role in people:
        email = f"e{eid}@test.example"
        run(
            "INSERT INTO employee (id, organisation_id, store_id, employee_code, full_name, role, email) "
            "VALUES (:i, 1, :s, :c, :n, :r, :m)",
            i=eid, s=store, c=f"E000{eid}", n=f"Person {eid}", r=job, m=email,
        )
        if login_role:
            run(
                "INSERT INTO app_user (employee_id, email, password_hash, role) VALUES (:e, :m, :p, :r)",
                e=eid, m=email, p=pw, r=login_role,
            )
    run("INSERT INTO app_user (email, password_hash, role) VALUES ('viewer@test.example', :p, 'viewer')", p=pw)
    run("SELECT setval(pg_get_serial_sequence('employee', 'id'), 10)")
    for k, sid in enumerate((1, 1, 2, 3), start=1):
        run(
            "INSERT INTO customer (organisation_id, customer_code, full_name, phone, gender, birth_year, home_store_id) "
            "VALUES (1, :c, :n, :p, 'female', 1990, :s)",
            c=f"C{k:05d}", n=f"Customer {k}", p=f"+91 900000000{k}", s=sid,
        )


class Client:
    """A browser stand-in: keeps cookies and sends the header the web app sends."""

    base = ""

    def __init__(self, email: str | None = None):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        if email:
            status, body = self.post("/api/auth/login", {"email": email, "password": PASSWORD})
            assert status == 200, f"login {email}: {status} {body}"

    def call(self, method, path, body=None, headers=None):
        request = urllib.request.Request(
            self.base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "X-Requested-With": "medicast", **(headers or {})},
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                status, raw, kind = response.status, response.read(), response.headers.get_content_type()
        except urllib.error.HTTPError as error:
            with error:
                status, raw, kind = error.code, error.read(), error.headers.get_content_type()
        if raw and kind == "application/json":
            return status, json.loads(raw)
        return status, raw.decode()

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None):
        return self.call("POST", path, body)

    def put(self, path, body):
        return self.call("PUT", path, body)

    def patch(self, path, body):
        return self.call("PATCH", path, body)


def setUpModule():
    global server, thread
    recreate_database()
    alembic = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(alembic, "0001")
    from app.db import engine

    with engine.begin() as conn:
        load_old_schema(conn)
    command.upgrade(alembic, "head")

    from app.security import hash_password

    with engine.begin() as conn:  # an area manager for the North region (role added by 0002)
        conn.execute(text(
            "INSERT INTO employee (id, organisation_id, employee_code, full_name, role, email) "
            "VALUES (5, 1, 'AM01', 'Area North', 'area_manager', 'area@test.example')"
        ))
        uid = conn.execute(
            text("INSERT INTO app_user (employee_id, email, password_hash, role) "
                 "VALUES (5, 'area@test.example', :p, 'area_manager') RETURNING id"),
            {"p": hash_password(PASSWORD)},
        ).scalar_one()
        conn.execute(text("INSERT INTO user_store_access (user_id, store_id) VALUES (:u, 1), (:u, 2)"), {"u": uid})
        conn.execute(text("REFRESH MATERIALIZED VIEW store_day_sales"))
        conn.execute(text("REFRESH MATERIALIZED VIEW stockout_day"))

    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        assert time.time() < deadline, "server did not start"
        time.sleep(0.05)
    Client.base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"


def tearDownModule():
    from app.db import engine

    server.should_exit = True
    thread.join(timeout=10)
    engine.dispose()


def expected_units(stores, drugs=(1, 2, 3), days=range(DAYS - 28, DAYS)) -> int:
    return sum(units(s, d, day) for s in stores for d in drugs for day in days)


class Authentication(unittest.TestCase):
    def test_health_and_version_are_public(self):
        self.assertEqual(Client().get("/api/health"), (200, {"status": "ok"}))
        self.assertIn("commit", Client().get("/api/version")[1])

    def test_every_data_endpoint_needs_a_session(self):
        from app.main import app

        anonymous = Client()
        public = {"/api/health", "/api/version", "/api/auth/demo-accounts"}
        for path, operations in app.openapi()["paths"].items():
            url = path.replace("{code}", "S01").replace("{inventory_id}", "1").replace(
                "{user_id}", "1").replace("{employee_id}", "1")
            for method in operations:
                if path in public or path == "/api/auth/login":
                    continue
                body = {} if method != "get" else None
                status, _ = anonymous.call(method.upper(), url, body)
                # 422 = body rejected before the handler; it still reveals nothing.
                self.assertIn(status, (401, 422) if body is not None else (401,), f"{method} {path}")

    def test_wrong_password_then_lockout(self):
        client = Client()
        attempt = {"email": "nobody@test.example", "password": "wrong"}
        for _ in range(5):
            self.assertEqual(client.post("/api/auth/login", attempt)[0], 401)
        self.assertEqual(client.post("/api/auth/login", attempt)[0], 429)

    def test_writes_need_the_app_header(self):
        status, _ = Client().call(
            "POST", "/api/auth/login", {"email": "e1@test.example", "password": PASSWORD},
            headers={"X-Requested-With": "other"},
        )
        self.assertEqual(status, 403)

    def test_logout_ends_the_session(self):
        client = Client("e2@test.example")
        self.assertEqual(client.post("/api/auth/logout")[0], 204)
        self.assertEqual(client.get("/api/auth/me")[0], 401)

    def test_demo_accounts_never_include_passwords(self):
        accounts = Client().get("/api/auth/demo-accounts")[1]
        self.assertEqual({k for a in accounts for k in a}, {"email", "role", "scope"})


class StoreAccess(unittest.TestCase):
    def test_migration_gave_existing_logins_the_right_stores(self):
        cases = {"e1@test.example": [1, 2, 3], "viewer@test.example": [1, 2, 3],
                 "e2@test.example": [1], "e3@test.example": [2], "area@test.example": [1, 2]}
        for email, stores in cases.items():
            me = Client(email).get("/api/auth/me")[1]
            self.assertEqual(sorted(s["id"] for s in me["stores"]), stores, email)

    def test_other_stores_are_refused_everywhere(self):
        pharmacist = Client("e3@test.example")  # store 2 only
        for path in (
            "/api/dashboard?store_id=1",
            "/api/dashboard?store_id=2&store_id=1",
            "/api/inventory?store_id=1",
            "/api/inventory/export.csv?store_id=3",
            "/api/inventory/adjustments?store_id=3",
            "/api/drugs?store_id=1",
            "/api/drugs/D001?store_id=1",
            "/api/stores?store_id=1",
            "/api/stores/S01",
            "/api/customers?store_id=1",
        ):
            self.assertEqual(pharmacist.get(path)[0], 403, path)

    def test_no_filter_means_only_my_stores(self):
        pharmacist = Client("e3@test.example")
        dashboard = pharmacist.get("/api/dashboard")[1]
        self.assertEqual(dashboard["kpis"]["units"], expected_units([2]))
        self.assertEqual([s["code"] for s in dashboard["stores"]], ["S02"])
        self.assertEqual({i["store_code"] for i in pharmacist.get("/api/inventory")[1]["items"]}, {"S02"})
        self.assertEqual({s["store_code"] for s in pharmacist.get("/api/drugs/D001")[1]["stores"]}, {"S02"})
        self.assertEqual([s["code"] for s in pharmacist.get("/api/stores")[1]["items"]], ["S02"])
        self.assertEqual({c["store_id"] for c in pharmacist.get("/api/customers")[1]["items"]}, {2})

    def test_region_and_type_filters_cannot_widen_access(self):
        pharmacist = Client("e3@test.example")
        for query in ("region=South", "store_type=chain"):
            data = pharmacist.get(f"/api/dashboard?{query}")[1]
            self.assertEqual((data["store_count"], data["kpis"]["units"]), (0, 0), query)

    def test_area_manager_sees_the_region(self):
        area = Client("area@test.example")
        self.assertEqual(area.get("/api/dashboard")[1]["kpis"]["units"], expected_units([1, 2]))
        self.assertEqual(area.get("/api/stores/S02")[0], 200)
        self.assertEqual(area.get("/api/stores/S03")[0], 403)


class Numbers(unittest.TestCase):
    def setUp(self):
        self.admin = Client("e1@test.example")

    def test_default_period_and_comparison(self):
        data = self.admin.get("/api/dashboard")[1]
        self.assertEqual(data["period"]["to"], str(LAST_DAY))
        self.assertEqual(data["period"]["days"], 28)
        self.assertEqual(data["kpis"]["units"], expected_units([1, 2, 3]))
        self.assertEqual(data["kpis"]["prev_units"], expected_units([1, 2, 3], days=range(DAYS - 56, DAYS - 28)))
        self.assertEqual(data["kpis"]["value"], 2 * data["kpis"]["units"])
        self.assertEqual(data["kpis"]["stockout_days"], 3)
        self.assertEqual(sum(p["units"] for p in data["trend"]), data["kpis"]["units"])
        self.assertEqual(sum(p["prev_units"] for p in data["trend"]), data["kpis"]["prev_units"])

    def test_category_and_date_filters(self):
        data = self.admin.get(f"/api/dashboard?category=Cardio&from={FIRST_DAY}&to={FIRST_DAY + timedelta(days=6)}")[1]
        self.assertEqual(data["kpis"]["units"], expected_units([1, 2, 3], drugs=(3,), days=range(7)))
        self.assertIsNone(data["kpis"]["prev_units"])  # nothing before the first day
        self.assertEqual([c["category"] for c in data["categories"]], ["Cardio"])

    def test_weekly_buckets_flag_partial_weeks(self):
        start = FIRST_DAY + timedelta(days=2)
        data = self.admin.get(f"/api/dashboard?from={start}&to={FIRST_DAY + timedelta(days=13)}&granularity=week")[1]
        self.assertEqual([p["partial"] for p in data["trend"]], [True, False])

    def test_bad_dates_are_explained(self):
        self.assertEqual(self.admin.get("/api/dashboard?from=2025-03-01&to=2025-02-01")[0], 422)
        self.assertEqual(self.admin.get("/api/dashboard?from=2030-01-01")[0], 422)

    def test_inventory_status_search_and_sort(self):
        data = self.admin.get("/api/inventory?status=out")[1]
        self.assertEqual((data["total"], data["counts"]["out"], data["counts"]["ok"]), (1, 1, 8))
        self.assertEqual(data["items"][0]["stockout_days"], 3)
        self.assertEqual(self.admin.get("/api/inventory?search=bet")[1]["total"], 3)
        self.assertEqual(self.admin.get("/api/inventory?search=%25")[1]["total"], 0)  # % is not a wildcard
        ordered = self.admin.get("/api/inventory?sort=sold&order=desc&page_size=1")[1]["items"][0]
        self.assertEqual((ordered["store_code"], ordered["drug_code"]), ("S03", "D003"))

    def test_csv_export_neutralises_formulas(self):
        status, body = self.admin.get("/api/inventory/export.csv?store_id=1")
        self.assertEqual(status, 200)
        self.assertIn("'=Alpha", body)
        self.assertEqual(len(body.strip().splitlines()), 4)


class Writes(unittest.TestCase):
    def item(self, client, store, drug):
        return next(
            i for i in client.get(f"/api/inventory?store_id={store}&page_size=50")[1]["items"]
            if i["drug_code"] == drug
        )

    def test_stock_count_is_scoped_and_audited(self):
        admin, pharmacist = Client("e1@test.example"), Client("e3@test.example")
        other = self.item(admin, 1, "D002")
        self.assertEqual(pharmacist.patch(f"/api/inventory/{other['id']}", {"count": 1})[0], 403)
        self.assertEqual(Client("viewer@test.example").patch(f"/api/inventory/{other['id']}", {"count": 1})[0], 403)
        mine = self.item(pharmacist, 2, "D002")
        self.assertEqual(pharmacist.patch(f"/api/inventory/{mine['id']}", {"count": -1})[0], 422)
        self.assertEqual(pharmacist.patch(f"/api/inventory/{mine['id']}", {"count": 7, "note": "shelf"})[0], 200)
        self.assertEqual(self.item(pharmacist, 2, "D002")["current_stock"], 7)
        history = pharmacist.get(f"/api/inventory/adjustments?inventory_id={mine['id']}")[1]["items"]
        self.assertEqual((history[0]["old_count"], history[0]["new_count"], history[0]["counted_by"]),
                         (500, 7, "Person 3"))
        self.assertEqual(pharmacist.patch(f"/api/inventory/{mine['id']}", {"count": 500})[0], 200)

    def test_customers(self):
        manager = Client("e2@test.example")  # store 1
        new = {"full_name": "New Person", "phone": "98765 43210", "store_id": 1}
        self.assertEqual(manager.post("/api/customers", {**new, "store_id": 2})[0], 403)
        self.assertEqual(manager.post("/api/customers", {**new, "phone": "123"})[0], 422)
        status, created = manager.post("/api/customers", new)
        self.assertEqual(status, 201, created)
        self.assertEqual(manager.post("/api/customers", new)[0], 409)
        found = manager.get("/api/customers?search=9876543210")[1]
        self.assertEqual([c["code"] for c in found["items"]], [created["code"]])
        self.assertEqual(Client("viewer@test.example").get("/api/customers")[0], 403)
        self.assertEqual(manager.get("/api/customers?joined_to=2020-01-01")[1]["total"], 0)


class Team(unittest.TestCase):
    def test_only_managers_see_staff_and_only_their_own(self):
        self.assertEqual(Client("e3@test.example").get("/api/team")[0], 403)
        items = Client("e2@test.example").get("/api/team")[1]["items"]
        self.assertEqual([i["employee_id"] for i in items], [2])
        self.assertIsNone(items[0]["store_ids"])

    def test_only_admins_change_access(self):
        body = {"role": "admin", "all_stores": True, "store_ids": []}
        for email in ("e2@test.example", "area@test.example"):
            self.assertEqual(Client(email).put("/api/team/logins/1", body)[0], 403, email)

    def test_admin_grants_and_revokes_access(self):
        admin = Client("e1@test.example")
        status, made = admin.post("/api/team/logins", {
            "employee_id": 4, "role": "store_manager", "store_ids": [3], "password": PASSWORD,
        })
        self.assertEqual(status, 201, made)
        person = Client("e4@test.example")
        self.assertEqual(person.get("/api/stores/S01")[0], 403)

        update = {"role": "store_manager", "store_ids": [1, 3]}
        self.assertEqual(admin.put(f"/api/team/logins/{made['id']}", update)[0], 204)
        self.assertEqual(person.get("/api/stores/S01")[0], 200)  # takes effect immediately

        self.assertEqual(admin.put(f"/api/team/logins/{made['id']}", {**update, "store_ids": []})[0], 422)
        self.assertEqual(admin.put(f"/api/team/logins/{made['id']}", {**update, "is_active": False})[0], 204)
        self.assertEqual(person.get("/api/auth/me")[0], 401)

    def test_admin_cannot_lock_themselves_out(self):
        admin = Client("e1@test.example")
        my_id = admin.get("/api/auth/me")[1]["user"]["id"]
        for body in ({"role": "viewer", "all_stores": True}, {"role": "admin", "is_active": False}):
            self.assertEqual(admin.put(f"/api/team/logins/{my_id}", body)[0], 422, body)


FORECAST_START = LAST_DAY + timedelta(days=1)


def daily_forecast(store: int, drug: int, h: int) -> float:
    """Deterministic forecast rows, so tests can check the sums."""
    return float(store * 10 + drug + h % 2)


def write_release(folder, model="test_model", stores=(1, 2, 3), extra_store=None) -> None:
    import csv as csv_

    folder.mkdir(parents=True, exist_ok=True)
    codes = [f"S0{s}" for s in stores] + ([extra_store] if extra_store else [])
    with open(folder / "forecast.csv", "w", newline="") as f:
        w = csv_.writer(f)
        w.writerow(["store_id", "drug_id", "date", "forecast", "low", "high", "expected", "dont_trust", "reason"])
        for code in codes:
            s = int(code[1:]) if code[1:].isdigit() else 9
            for d in (1, 2, 3):
                for h in range(28):
                    fc = daily_forecast(s, d, h)
                    flag = s == 1 and d == 3
                    w.writerow([code, f"D00{d}", FORECAST_START + timedelta(days=h), fc, int(fc) - 5, int(fc) + 5,
                                fc + 1, flag, "erratic" if flag else ""])
    card = {"model": model, "about": "test", "chosen_by": "test", "scores": {"WAPE (6 backtest windows)": 0.5},
            "candidates": [], "window": {"start": str(FORECAST_START), "end": str(FORECAST_START + timedelta(days=27))},
            "trained_through": str(LAST_DAY), "flagged_share": 0.1}
    (folder / "model_card.json").write_text(json.dumps(card))


class Forecasts(unittest.TestCase):
    """Loading a forecast release, serving it to the right stores only, and the reorder arithmetic."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path

        from app.db import engine
        from app.forecast_release import load_release

        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_release(root / "first", "first_model")
        write_release(root / "second", "second_model", stores=(1, 2))
        write_release(root / "bad", "bad_model", extra_store="S99")
        cls.root = root
        with engine.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM forecast_run")).scalar() == 0
        cls.no_run = Client("e1@test.example").get("/api/forecasts/model")
        with engine.begin() as conn:
            cls.first = load_release(conn, root / "first")
            cls.again = load_release(conn, root / "first")
            cls.second = load_release(conn, root / "second", activate=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nothing_loaded_is_explained(self):
        self.assertEqual(self.no_run[0], 404)
        self.assertIn("load_forecast", self.no_run[1]["detail"])

    def test_loading_twice_does_not_duplicate(self):
        from app.db import engine

        self.assertEqual(self.first["run_id"], self.again["run_id"])
        with engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT count(*) FROM forecast_run")).scalar(), 2)
            self.assertEqual(conn.execute(text(
                "SELECT count(*) FROM demand_forecast WHERE run_id = :r"), {"r": self.first["run_id"]}).scalar(), 3 * 3 * 28)

    def test_bad_release_is_refused_and_changes_nothing(self):
        from app.db import engine
        from app.forecast_release import ReleaseError, load_release

        with self.assertRaises(ReleaseError):
            with engine.begin() as conn:
                load_release(conn, self.root / "bad")
        status, body = Client("e1@test.example").get("/api/forecasts/model")
        self.assertEqual((status, body["model"]), (200, "first_model"))

    def test_model_card(self):
        status, body = Client("viewer@test.example").get("/api/forecasts/model")
        self.assertEqual(status, 200)
        self.assertEqual(body["window_start"], str(FORECAST_START))
        self.assertEqual(body["scores"]["WAPE (6 backtest windows)"], 0.5)
        self.assertNotIn("model_card", body)
        status, version = Client().get("/api/version")                    # public: commit + model being served
        self.assertEqual(status, 200)
        self.assertEqual(version["model"]["name"], body["model"])
        self.assertEqual(version["model"]["run_id"], body["id"])

    def test_list_is_scoped_and_adds_up(self):
        status, body = Client("e2@test.example").get("/api/forecasts?days=7&page_size=200")   # store 1 only
        self.assertEqual(status, 200, body)
        self.assertEqual({i["store_id"] for i in body["items"]}, {1})
        expected = sum(daily_forecast(1, d, h) + 1 for d in (1, 2, 3) for h in range(7))
        self.assertAlmostEqual(body["totals"]["expected"], expected, places=1)
        self.assertEqual(body["period"]["days"], 7)
        flagged = [i for i in body["items"] if i["dont_trust"]]
        self.assertEqual([(i["drug_id"], i["reason"]) for i in flagged], [(3, "erratic")])
        self.assertEqual(Client("e2@test.example").get("/api/forecasts?store_id=3")[0], 403)

    def test_list_filters(self):
        c = Client("e1@test.example")
        body = c.get("/api/forecasts?category=Cardio&page_size=200")[1]
        self.assertEqual({i["drug_id"] for i in body["items"]}, {3})
        body = c.get("/api/forecasts?runs_out=true&days=7&page_size=200")[1]
        self.assertEqual({(i["store_id"], i["drug_id"]) for i in body["items"]}, {(2, 1)})   # the only empty shelf
        self.assertEqual(c.get("/api/forecasts?days=29")[0], 422)

    def test_daily_series_and_access(self):
        status, body = Client("e3@test.example").get("/api/forecasts/daily?store_id=2&drug_id=2&history_days=14")
        self.assertEqual(status, 200, body)
        self.assertEqual(len(body["forecast"]), 28)
        self.assertEqual(len(body["history"]), 14)
        self.assertEqual(body["forecast"][0]["date"], str(FORECAST_START))
        self.assertIsNone(body["forecast"][0]["reason"])                 # no warning: empty, not "nan"
        self.assertEqual(Client("e3@test.example").get("/api/forecasts/daily?store_id=1&drug_id=2")[0], 403)

    def test_chain_totals_cover_only_my_stores(self):
        body = Client("area@test.example").get("/api/forecasts/chain?drug_id=1")[1]        # stores 1 and 2
        self.assertEqual(len(body["forecast"]), 28)
        day0 = body["forecast"][0]
        self.assertAlmostEqual(day0["expected"], daily_forecast(1, 1, 0) + 1 + daily_forecast(2, 1, 0) + 1)

    def test_reorder_arithmetic(self):
        import math

        body = Client("e1@test.example").get("/api/forecasts/reorder?needed_only=false&page_size=200")[1]
        item = next(i for i in body["items"] if i["store_id"] == 2 and i["drug_id"] == 1)
        days = 5 + 7                                       # lead time 5 + weekly review
        need = sum(daily_forecast(2, 1, h) + 1 for h in range(days))
        safety = math.sqrt(sum(((int(daily_forecast(2, 1, h)) + 5) - daily_forecast(2, 1, h)) ** 2 for h in range(days)))
        self.assertEqual(item["cover_days"], days)
        self.assertAlmostEqual(item["expected_need"], round(need, 1))
        self.assertEqual(item["order_quantity"], math.ceil(need + safety - 0))           # nothing on the shelf
        stocked = next(i for i in body["items"] if i["store_id"] == 1 and i["drug_id"] == 1)
        self.assertEqual(stocked["order_quantity"], 0)                                   # 500 on hand is plenty
        self.assertTrue(next(i for i in body["items"] if i["store_id"] == 1 and i["drug_id"] == 3)["check_before_ordering"])
        status, text_ = Client("e1@test.example").get("/api/forecasts/reorder/export.csv")
        self.assertEqual(status, 200)
        self.assertIn("Order quantity", text_.splitlines()[0])

    def test_only_admins_switch_runs(self):
        self.assertEqual(Client("e2@test.example").get("/api/forecasts/runs")[0], 403)
        self.assertEqual(Client("e2@test.example").post(f"/api/forecasts/runs/{self.second['run_id']}/activate")[0], 403)
        admin = Client("e1@test.example")
        self.assertEqual(len(admin.get("/api/forecasts/runs")[1]), 2)
        try:
            self.assertEqual(admin.post(f"/api/forecasts/runs/{self.second['run_id']}/activate")[0], 200)
            self.assertEqual(admin.get("/api/forecasts/model")[1]["model"], "second_model")
            self.assertEqual(admin.get("/api/forecasts/daily?store_id=3&drug_id=1")[0], 404)  # not in that run
        finally:
            admin.post(f"/api/forecasts/runs/{self.first['run_id']}/activate")
        self.assertEqual(admin.post("/api/forecasts/runs/999/activate")[0], 404)


if __name__ == "__main__":
    unittest.main()
