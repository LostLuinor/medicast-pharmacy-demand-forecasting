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


if __name__ == "__main__":
    unittest.main()
