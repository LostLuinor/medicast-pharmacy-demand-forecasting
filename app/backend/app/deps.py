"""Shared request dependencies: who is signed in, which stores they may see, which dates they asked for.

Every data endpoint gets its store ids from `store_scope`, so access is enforced in one place.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.permissions import ROLE_PERMISSIONS
from app.security import hash_token

log = logging.getLogger("medicast")
COOKIE_NAME = "medicast_session"
Db = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class Principal:
    user_id: int
    email: str
    role: str
    name: str
    employee_id: int | None
    home_store_id: int | None
    all_stores: bool
    store_ids: frozenset[int]
    session_hash: str

    @property
    def permissions(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, frozenset())

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def load_principal(db: Session, session_hash: str) -> Principal | None:
    row = db.execute(
        text(
            """
            SELECT u.id, u.email, u.role, u.all_stores, u.employee_id, e.full_name, e.store_id
            FROM auth_session s
            JOIN app_user u ON u.id = s.user_id
            LEFT JOIN employee e ON e.id = u.employee_id
            WHERE s.token_hash = :h AND s.expires_at > now() AND u.is_active AND coalesce(e.is_active, true)
            """
        ),
        {"h": session_hash},
    ).first()
    if row is None:
        return None
    if row.all_stores:
        ids = db.execute(text("SELECT id FROM store")).scalars()
    else:
        ids = db.execute(
            text("SELECT store_id FROM user_store_access WHERE user_id = :u"), {"u": row.id}
        ).scalars()
    return Principal(
        user_id=row.id,
        email=row.email,
        role=row.role,
        name=row.full_name or row.email.split("@")[0].title(),
        employee_id=row.employee_id,
        home_store_id=row.store_id,
        all_stores=row.all_stores,
        store_ids=frozenset(ids),
        session_hash=session_hash,
    )


def current_user(request: Request, db: Db) -> Principal:
    token = request.cookies.get(COOKIE_NAME)
    user = load_principal(db, hash_token(token)) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


User = Annotated[Principal, Depends(current_user)]


def require(permission: str):
    def check(user: User) -> Principal:
        if not user.can(permission):
            log.warning("denied: user=%s role=%s needs %s", user.user_id, user.role, permission)
            raise HTTPException(403, "Your role does not allow this.")
        return user

    return check


def check_store(user: Principal, store_id: int) -> None:
    if store_id not in user.store_ids:
        log.warning("denied: user=%s store=%s not in scope", user.user_id, store_id)
        raise HTTPException(403, "You do not have access to this store.")


def store_scope(
    user: User,
    db: Db,
    store_id: Annotated[list[int] | None, Query()] = None,
    region: Annotated[list[str] | None, Query()] = None,
    store_type: Annotated[list[str] | None, Query()] = None,
) -> list[int]:
    """Store ids this request may read: the user's stores, narrowed by the filters.

    Asking for a store outside the user's access is refused, never silently dropped.
    """
    for wanted in store_id or []:
        check_store(user, wanted)
    ids = set(store_id) if store_id else set(user.store_ids)
    if region or store_type:
        ids &= set(
            db.execute(
                text(
                    """
                    SELECT id FROM store
                    WHERE (CAST(:regions AS text[]) IS NULL OR region = ANY(CAST(:regions AS text[])))
                      AND (CAST(:types AS text[]) IS NULL OR store_type = ANY(CAST(:types AS text[])))
                    """
                ),
                {"regions": region, "types": store_type},
            ).scalars()
        )
    return sorted(ids)


Scope = Annotated[list[int], Depends(store_scope)]


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    data_from: date
    data_to: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def previous(self) -> "Period | None":
        """The same number of days just before, if the history reaches that far."""
        start = self.start - timedelta(days=self.days)
        if start < self.data_from:
            return None
        return Period(start, self.start - timedelta(days=1), self.data_from, self.data_to)


def data_range(db: Session) -> tuple[date, date]:
    first, last = db.execute(text("SELECT min(sale_date), max(sale_date) FROM store_day_sales")).one()
    if first is None:
        today = date.today()
        return today, today
    return first, last


def get_period(
    db: Db,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> Period:
    """Requested dates, clipped to the sales history. Default: the last 28 days of data."""
    first, last = data_range(db)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "'from' must be on or before 'to'.")
    end = min(date_to or last, last)
    start = max(date_from or end - timedelta(days=27), first)
    if start > end:
        raise HTTPException(422, f"There is no sales data in that period. Data runs {first} to {last}.")
    return Period(start, end, first, last)


Dates = Annotated[Period, Depends(get_period)]
