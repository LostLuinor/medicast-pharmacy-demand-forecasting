"""Load the processed dataset into Postgres and generate synthetic people.

Run from app/backend/ after `alembic upgrade head`:
    python -m scripts.seed            # refuses if the tables already hold data
    python -m scripts.seed --reset    # empties all the tables first, then reloads

Sources (DATASET_DIR): stores.parquet, drugs.parquet, sales_history.parquet, test_inputs.parquet.
Everything about people (employees, users, customers), store addresses and phone numbers is synthetic.
"""

import argparse
import io
import random
import secrets
import time
from datetime import date

import pandas as pd
from faker import Faker
from sqlalchemy import insert, select, text

from app.config import BACKEND_DIR, settings
from app.db import engine
from app.models import AppUser, Customer, Drug, Employee, Inventory, Organisation, Store
from app.security import hash_password

SEED = 42
EMAIL_DOMAIN = "medicast.example"  # reserved domain, never routes to real mailboxes
TABLES = (
    "stock_adjustment, auth_session, user_store_access, daily_sales, inventory, app_user, "
    "customer, employee, store, drug, organisation"
)

# Approximate city centre (lat, lon) and main pincode.
CITY_GEO: dict[str, tuple[float, float, str]] = {
    "Pune": (18.5204, 73.8567, "411001"),
    "Nashik": (19.9975, 73.7898, "422001"),
    "Bengaluru": (12.9716, 77.5946, "560001"),
    "Hubli": (15.3647, 75.1240, "580020"),
    "Kolkata": (22.5726, 88.3639, "700001"),
    "Howrah": (22.5958, 88.2636, "711101"),
    "Chennai": (13.0827, 80.2707, "600001"),
    "Madurai": (9.9252, 78.1198, "625001"),
    "New Delhi": (28.6139, 77.2090, "110001"),
    "Noida": (28.5355, 77.3910, "201301"),
    "Bhubaneswar": (20.2961, 85.8245, "751001"),
    "Cuttack": (20.4625, 85.8830, "753001"),
    "Kochi": (9.9312, 76.2673, "682011"),
    "Kozhikode": (11.2588, 75.7804, "673001"),
    "Jaipur": (26.9124, 75.7873, "302001"),
    "Barmer": (25.7521, 71.3967, "344001"),
    "Mumbai": (19.0760, 72.8777, "400001"),
    "Nagpur": (21.1458, 79.0882, "440001"),
    "Ahmednagar": (19.0948, 74.7480, "414001"),
    "Mysuru": (12.2958, 76.6394, "570001"),
    "Mangaluru": (12.9141, 74.8560, "575001"),
    "Belagavi": (15.8497, 74.4977, "590001"),
    "Siliguri": (26.7271, 88.3953, "734001"),
    "Durgapur": (23.5204, 87.3119, "713201"),
    "Coimbatore": (11.0168, 76.9558, "641001"),
    "Tiruchirappalli": (10.7905, 78.7047, "620001"),
    "Salem": (11.6643, 78.1460, "636001"),
    "Gurugram": (28.4595, 77.0266, "122001"),
    "Lucknow": (26.8467, 80.9462, "226001"),
    "Ghaziabad": (28.6692, 77.4538, "201001"),
    "Rourkela": (22.2604, 84.8536, "769001"),
    "Berhampur": (19.3150, 84.7941, "760001"),
    "Sambalpur": (21.4669, 83.9812, "768001"),
    "Thiruvananthapuram": (8.5241, 76.9366, "695001"),
    "Thrissur": (10.5276, 76.2144, "680001"),
    "Kannur": (11.8745, 75.3704, "670001"),
    "Jodhpur": (26.2389, 73.0243, "342001"),
    "Udaipur": (24.5854, 73.7125, "313001"),
    "Bikaner": (28.0229, 73.3119, "334001"),
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def seed_password() -> str:
    """Shared dev password for synthetic users: from .env, else generated and saved to .env."""
    if settings.seed_user_password:
        return settings.seed_user_password
    pw = secrets.token_urlsafe(12)
    env_path = BACKEND_DIR / ".env"
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    lines = [ln for ln in lines if not ln.startswith("SEED_USER_PASSWORD=")]
    lines.append(f"SEED_USER_PASSWORD={pw}")
    env_path.write_text("\n".join(lines) + "\n")
    log("Generated SEED_USER_PASSWORD and saved it to app/backend/.env")
    return pw


def phone(rng: random.Random) -> str:
    return f"+91 {rng.choice('6789')}{rng.randint(0, 999_999_999):09d}"


def phone_for(key: str) -> str:
    """A stable synthetic phone number for a given key."""
    return phone(random.Random(f"{SEED}:{key}"))


def email_for(name: str, n: int) -> str:
    local = ".".join(p.lower() for p in name.replace(".", " ").split() if p.isalpha())
    return f"{local}.{n}@{EMAIL_DOMAIN}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="empty all MediCast tables before loading")
    args = ap.parse_args()

    from scripts import seed_access  # imported here: it imports helpers from this module

    data = settings.dataset_path
    rng = random.Random(SEED)
    fake = Faker("en_IN")
    Faker.seed(SEED)
    t0 = time.time()

    stores_df = pd.read_parquet(data / "stores.parquet")
    drugs_df = pd.read_parquet(data / "drugs.parquet")
    log(f"Reading sales history from {data}")
    sales = pd.read_parquet(data / "sales_history.parquet")
    test_inputs = pd.read_parquet(data / "test_inputs.parquet", columns=["store_id", "drug_id", "sale_date"])

    with engine.begin() as conn:
        if args.reset:
            conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
            log("Emptied all tables")
        elif conn.execute(select(Organisation.id).limit(1)).first():
            raise SystemExit("Tables already hold data. Re-run with --reset to reload everything.")

        # Organisation (fictional details)
        org_id = conn.execute(
            insert(Organisation).returning(Organisation.id),
            {
                "name": "MediCast",
                "hq_address": "4th Floor, MediCast House, MG Road",
                "hq_city": "Bengaluru",
                "hq_state": "Karnataka",
                "phone": phone(rng),
                "email": f"contact@{EMAIL_DOMAIN}",
                "website": "https://medicast.example",
            },
        ).scalar_one()

        # Stores
        city_count = stores_df["city"].value_counts()
        seen: dict[str, int] = {}
        store_rows = []
        for s in stores_df.itertuples():
            lat, lon, pin = CITY_GEO[s.city]
            seen[s.city] = seen.get(s.city, 0) + 1
            name = f"MediCast {s.city}" + (f" {seen[s.city]}" if city_count[s.city] > 1 else "")
            store_rows.append(
                {
                    "organisation_id": org_id,
                    "code": s.store_id,
                    "name": name,
                    "store_type": s.store_type,
                    "region": s.region,
                    "address_line": f"{fake.building_number()}, {fake.street_name()}",
                    "city": s.city,
                    "state": s.state,
                    "pincode": pin,
                    "latitude": round(lat + rng.uniform(-0.02, 0.02), 6),
                    "longitude": round(lon + rng.uniform(-0.02, 0.02), 6),
                    "phone": phone(rng),
                    "catchment_population": int(s.catchment_population),
                    "lead_time_days": int(s.lead_time_days),
                }
            )
        conn.execute(insert(Store), store_rows)
        store_ids = dict(conn.execute(select(Store.code, Store.id)).all())
        log(f"Stores: {len(store_ids)}")

        # Drugs
        conn.execute(
            insert(Drug),
            [
                {
                    "code": d.drug_id,
                    "name": d.name,
                    "category": d.category,
                    "launch_date": d.launch_date.date(),
                    "shelf_life_weeks": int(d.shelf_life_weeks),
                    "list_price_inr": round(float(d.unit_price_inr), 2),
                }
                for d in drugs_df.itertuples()
            ],
        )
        drug_ids = dict(conn.execute(select(Drug.code, Drug.id)).all())
        log(f"Drugs: {len(drug_ids)}")

        # Inventory: one row per stocked store-drug pair (history + pairs first stocked in the test window)
        sales["store_id"] = sales["store_id"].map(store_ids).astype("int16")
        sales["drug_id"] = sales["drug_id"].map(drug_ids).astype("int16")
        sales = sales.sort_values(["store_id", "drug_id", "sale_date"], ignore_index=True)
        g = sales.groupby(["store_id", "drug_id"], sort=False)
        last_date = sales["sale_date"].max()
        recent = sales[sales["sale_date"] > last_date - pd.Timedelta(days=28)]
        avg_28d = recent.groupby(["store_id", "drug_id"])["units_sold"].mean()
        inv = pd.DataFrame(
            {"first_stocked_on": g["sale_date"].min(), "current_stock": g["closing_stock"].last()}
        ).join(avg_28d.rename("avg_28d"))
        lead = {store_ids[c]: int(v) for c, v in zip(stores_df.store_id, stores_df.lead_time_days)}
        inv = inv.reset_index()
        inv["reorder_level"] = [
            int(round((a if pd.notna(a) else 0) * lead[s])) for s, a in zip(inv.store_id, inv.avg_28d)
        ]

        ti = test_inputs.assign(
            store_id=test_inputs["store_id"].map(store_ids), drug_id=test_inputs["drug_id"].map(drug_ids)
        )
        ti = ti.groupby(["store_id", "drug_id"], as_index=False)["sale_date"].min()
        ti = ti.merge(inv[["store_id", "drug_id"]], how="left", indicator=True)
        new_pairs = ti[ti["_merge"] == "left_only"]
        inv_rows = [
            {
                "store_id": int(r.store_id),
                "drug_id": int(r.drug_id),
                "first_stocked_on": r.first_stocked_on.date(),
                "current_stock": int(r.current_stock),
                "reorder_level": r.reorder_level,
            }
            for r in inv.itertuples()
        ] + [
            {
                "store_id": int(r.store_id),
                "drug_id": int(r.drug_id),
                "first_stocked_on": r.sale_date.date(),
                "current_stock": 0,
                "reorder_level": 0,
            }
            for r in new_pairs.itertuples()
        ]
        conn.execute(insert(Inventory), inv_rows)
        log(f"Inventory: {len(inv_rows)} store-drug pairs ({len(new_pairs)} first stocked in Dec 2025)")

        # Daily sales: bulk COPY in chunks, in date order (the order sales arrive in). Rows for the same few days
        # then sit together on disk, which is what lets the BRIN index on sale_date skip the rest (migration 0004).
        sales = sales.sort_values(["sale_date", "store_id", "drug_id"], ignore_index=True)
        cols = ["store_id", "drug_id", "sale_date", "units_sold", "closing_stock", "unit_price", "promo_flag", "is_open"]
        sales["sale_date"] = sales["sale_date"].dt.strftime("%Y-%m-%d")
        sales["unit_price"] = sales["unit_price"].round(2)
        raw = conn.connection.driver_connection
        chunk = 500_000
        with raw.cursor() as cur:
            with cur.copy(f"COPY daily_sales ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv)") as cp:
                for start in range(0, len(sales), chunk):
                    buf = io.StringIO()
                    sales.iloc[start : start + chunk][cols].to_csv(buf, header=False, index=False)
                    cp.write(buf.getvalue())
                    log(f"  daily_sales: {min(start + chunk, len(sales)):,} / {len(sales):,}")

        # Employees (synthetic)
        password = seed_password()
        employees = []
        n = 0

        def add_employee(store_id: int | None, role: str) -> None:
            nonlocal n
            n += 1
            name = fake.name()
            employees.append(
                {
                    "organisation_id": org_id,
                    "store_id": store_id,
                    "employee_code": f"E{n:04d}",
                    "full_name": name,
                    "role": role,
                    "email": email_for(name, n),
                    "phone": phone(rng),
                    "hired_on": fake.date_between(date(2015, 1, 1), date(2025, 6, 30)),
                }
            )

        for _ in range(2):
            add_employee(None, "admin")
        for sid in sorted(store_ids.values()):
            add_employee(sid, "store_manager")
            for _ in range(rng.randint(1, 2)):
                add_employee(sid, "pharmacist")
            for _ in range(rng.randint(0, 2)):
                add_employee(sid, "assistant")
        conn.execute(insert(Employee), employees)
        log(f"Employees: {len(employees)}")

        # App users: every admin, store manager and pharmacist gets a login; assistants don't.
        emp = conn.execute(select(Employee.id, Employee.email, Employee.role)).all()
        users = [
            {"employee_id": e.id, "email": e.email, "role": e.role, "password_hash": hash_password(password)}
            for e in emp
            if e.role != "assistant"
        ]
        users.append(
            {"employee_id": None, "email": f"viewer@{EMAIL_DOMAIN}", "role": "viewer",
             "password_hash": hash_password(password)}
        )
        conn.execute(insert(AppUser), users)
        log(f"App users: {len(users)}")

        # Customers (synthetic): about 50 per store
        store_city = {store_ids[c]: city for c, city in zip(stores_df.store_id, stores_df.city)}
        customers = []
        for sid in sorted(store_ids.values()):
            for _ in range(rng.randint(40, 60)):
                k = len(customers) + 1
                gender = rng.choices(["female", "male", "other"], weights=[49, 49, 2])[0]
                name = fake.name_female() if gender == "female" else fake.name_male()
                customers.append(
                    {
                        "organisation_id": org_id,
                        "customer_code": f"C{k:05d}",
                        "full_name": name,
                        "phone": phone(rng),
                        "email": email_for(name, k) if rng.random() < 0.6 else None,
                        "gender": gender,
                        "birth_year": rng.randint(1940, 2008),
                        "city": store_city[sid],
                        "home_store_id": sid,
                        "registered_on": fake.date_between(date(2023, 12, 4), date(2025, 11, 30)),
                    }
                )
        conn.execute(insert(Customer), customers)
        log(f"Customers: {len(customers)}")

        seed_access.apply(conn)
        conn.execute(text("REFRESH MATERIALIZED VIEW store_day_sales"))
        conn.execute(text("REFRESH MATERIALIZED VIEW stockout_day"))
        log("Refreshed sales rollups")

    with engine.begin() as conn:
        conn.execute(text("ANALYZE"))
    log(f"Done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
