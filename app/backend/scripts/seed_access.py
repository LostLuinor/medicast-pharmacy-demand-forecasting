"""Set up who can see which stores, on top of the seeded data. Safe to run again.

Run from app/backend/ after `alembic upgrade head`:
    python -m scripts.seed_access

Adds one synthetic area manager per region (login area.<region>@medicast.example) with access to
that region's stores. `scripts.seed` calls this, so it is only needed for a database seeded earlier.
"""

from datetime import date

from faker import Faker
from sqlalchemy import Connection, text

from app.db import engine
from app.security import hash_password
from scripts.seed import EMAIL_DOMAIN, log, phone_for, seed_password


def apply(conn: Connection) -> None:
    org_id = conn.execute(text("SELECT id FROM organisation ORDER BY id LIMIT 1")).scalar()
    if org_id is None:
        raise SystemExit("No data yet. Run `python -m scripts.seed` first.")

    fake = Faker("en_IN")
    fake.seed_instance(4242)
    regions = conn.execute(text("SELECT DISTINCT region FROM store ORDER BY region")).scalars().all()
    password = None
    added = 0
    for n, region in enumerate(regions, start=1):
        code = f"AM{n:02d}"
        name = fake.name()
        if conn.execute(text("SELECT 1 FROM employee WHERE employee_code = :c"), {"c": code}).first():
            continue
        password = password or seed_password()
        email = f"area.{region.lower()}@{EMAIL_DOMAIN}"
        employee_id = conn.execute(
            text(
                """
                INSERT INTO employee (organisation_id, store_id, employee_code, full_name, role, email, phone, hired_on)
                VALUES (:org, NULL, :code, :name, 'area_manager', :email, :phone, :hired)
                RETURNING id
                """
            ),
            {"org": org_id, "code": code, "name": name, "email": email,
             "phone": phone_for(code), "hired": date(2019, 4, 1)},
        ).scalar_one()
        user_id = conn.execute(
            text(
                """
                INSERT INTO app_user (employee_id, email, password_hash, role)
                VALUES (:e, :email, :pw, 'area_manager') RETURNING id
                """
            ),
            {"e": employee_id, "email": email, "pw": hash_password(password)},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO user_store_access (user_id, store_id) "
                "SELECT :u, id FROM store WHERE region = :r"
            ),
            {"u": user_id, "r": region},
        )
        added += 1

    conn.execute(text("UPDATE app_user SET all_stores = true WHERE role IN ('admin', 'viewer')"))
    # Store staff with no grants yet get their own store.
    conn.execute(
        text(
            """
            INSERT INTO user_store_access (user_id, store_id)
            SELECT u.id, e.store_id FROM app_user u
            JOIN employee e ON e.id = u.employee_id
            WHERE e.store_id IS NOT NULL AND NOT u.all_stores
              AND NOT EXISTS (SELECT 1 FROM user_store_access a WHERE a.user_id = u.id)
            """
        )
    )
    log(f"Store access: added {added} area managers")


def main() -> None:
    with engine.begin() as conn:
        apply(conn)


if __name__ == "__main__":
    main()
