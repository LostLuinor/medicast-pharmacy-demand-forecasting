"""Customers of the stores the user may see."""

import logging
import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

from app import queries as q
from app.deps import Db, Principal, Scope, check_store, require
from app.permissions import CUSTOMERS_READ, CUSTOMERS_WRITE

router = APIRouter(prefix="/customers", tags=["customers"])
log = logging.getLogger("medicast")

AGE_BANDS = {"0-24": (0, 24), "25-34": (25, 34), "35-44": (35, 44), "45-54": (45, 54),
             "55-64": (55, 64), "65+": (65, 200)}
SORTS = {"newest": "registered_on DESC, id DESC", "oldest": "registered_on, id",
         "name": "full_name, id", "age": "birth_year DESC NULLS LAST, id"}

WHERE = """
    c.home_store_id = ANY(CAST(:stores AS smallint[]))
    AND (CAST(:gender AS text) IS NULL OR c.gender = CAST(:gender AS text))
    AND (CAST(:min_age AS int) IS NULL
         OR CAST(:year AS int) - c.birth_year BETWEEN CAST(:min_age AS int) AND CAST(:max_age AS int))
    AND (CAST(:joined_from AS date) IS NULL OR c.registered_on >= CAST(:joined_from AS date))
    AND (CAST(:joined_to AS date) IS NULL OR c.registered_on <= CAST(:joined_to AS date))
    AND (CAST(:q AS text) IS NULL OR c.full_name ILIKE CAST(:q AS text)
         OR c.customer_code ILIKE CAST(:q AS text) OR replace(c.phone, ' ', '') ILIKE CAST(:phone AS text))
"""


@router.get("", dependencies=[Depends(require(CUSTOMERS_READ))])
def list_customers(
    db: Db,
    stores: Scope,
    search: Annotated[str | None, Query(max_length=80)] = None,
    gender: Literal["female", "male", "other"] | None = None,
    age: Literal["0-24", "25-34", "35-44", "45-54", "55-64", "65+"] | None = None,
    joined_from: date | None = None,
    joined_to: date | None = None,
    sort: Literal["newest", "oldest", "name", "age"] = "newest",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    term = search.strip() if search else ""
    low, high = AGE_BANDS[age] if age else (None, None)
    year = date.today().year
    params = {
        "stores": stores, "gender": gender, "min_age": low, "max_age": high, "year": year,
        "joined_from": joined_from, "joined_to": joined_to,
        "q": q.like(term) if term else None,
        "phone": q.like(term.replace(" ", "")) if term else None,
    }
    stats = q.one(
        db,
        f"""SELECT count(*) AS total,
                   percentile_disc(0.5) WITHIN GROUP (ORDER BY CAST(:year AS int) - c.birth_year) AS median_age,
                   count(*) FILTER (WHERE c.gender = 'female') AS female,
                   count(*) FILTER (WHERE c.gender = 'male') AS male,
                   count(*) FILTER (WHERE c.gender = 'other') AS other,
                   count(c.email) AS with_email
            FROM customer c WHERE {WHERE}""",
        **params,
    )
    ages = q.rows(
        db,
        f"SELECT CAST(:year AS int) - c.birth_year AS age, count(*) AS n FROM customer c "
        f"WHERE {WHERE} AND c.birth_year IS NOT NULL GROUP BY 1",
        **params,
    )
    stats["age_bands"] = [
        {"band": band, "count": sum(r["n"] for r in ages if lo <= r["age"] <= hi)}
        for band, (lo, hi) in AGE_BANDS.items()
    ]
    items = q.rows(
        db,
        f"""SELECT c.id, c.customer_code AS code, c.full_name, c.phone, c.email, c.gender, c.birth_year,
                   c.city, c.home_store_id AS store_id, s.name AS store_name, c.registered_on
            FROM customer c JOIN store s ON s.id = c.home_store_id
            WHERE {WHERE}
            ORDER BY {SORTS[sort]} LIMIT :limit OFFSET :offset""",
        limit=page_size, offset=(page - 1) * page_size, **params,
    )
    return {"total": stats["total"], "stats": stats, "items": items}


class NewCustomer(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(max_length=20)
    email: str | None = Field(default=None, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    gender: Literal["female", "male", "other"] | None = None
    birth_year: int | None = Field(default=None, ge=1900)
    city: str | None = Field(default=None, max_length=80)
    store_id: int

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Enter the customer's full name.")
        return v

    @field_validator("phone")
    @classmethod
    def indian_mobile(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise ValueError("Enter a valid 10-digit Indian mobile number.")
        return f"+91 {digits}"

    @field_validator("birth_year")
    @classmethod
    def not_in_future(cls, v: int | None) -> int | None:
        if v is not None and v > date.today().year:
            raise ValueError("Birth year cannot be in the future.")
        return v


@router.post("", status_code=201)
def add_customer(
    body: NewCustomer,
    db: Db,
    user: Annotated[Principal, Depends(require(CUSTOMERS_WRITE))],
):
    check_store(user, body.store_id)
    org = db.execute(text("SELECT organisation_id FROM store WHERE id = :s"), {"s": body.store_id}).scalar()
    if org is None:
        raise HTTPException(422, "Unknown store.")
    duplicate = db.execute(
        text("SELECT customer_code FROM customer WHERE phone = :p AND home_store_id = :s LIMIT 1"),
        {"p": body.phone, "s": body.store_id},
    ).scalar()
    if duplicate:
        raise HTTPException(409, f"This store already has a customer with that number ({duplicate}).")
    new_id = db.execute(text("SELECT nextval(pg_get_serial_sequence('customer', 'id'))")).scalar_one()
    code = f"C{new_id:05d}"
    db.execute(
        text(
            """
            INSERT INTO customer (id, organisation_id, customer_code, full_name, phone, email, gender,
                                  birth_year, city, home_store_id)
            VALUES (:id, :org, :code, :full_name, :phone, :email, :gender, :birth_year, :city, :store_id)
            """
        ),
        {"id": new_id, "org": org, "code": code, **body.model_dump()},
    )
    db.commit()
    log.info("customer added: user=%s customer=%s store=%s", user.user_id, code, body.store_id)
    return {"id": new_id, "code": code, "full_name": body.full_name}
