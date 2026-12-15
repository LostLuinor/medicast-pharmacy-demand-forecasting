"""Staff, their home store, and which stores each login may see.

Managers can view the staff of their stores. Only admins can change logins and store access.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import queries as q
from app.deps import Db, Principal, Scope, require
from app.permissions import STAFF_READ, USERS_MANAGE
from app.security import hash_password

router = APIRouter(prefix="/team", tags=["team"])
log = logging.getLogger("medicast")

UserRole = Literal["admin", "area_manager", "store_manager", "pharmacist", "viewer"]
Manager = Annotated[Principal, Depends(require(STAFF_READ))]
Admin = Annotated[Principal, Depends(require(USERS_MANAGE))]

# Employees, plus logins that belong to no employee (such as the read-only viewer account).
PEOPLE = """
    people AS (
        SELECT e.id AS employee_id, e.employee_code AS code, e.full_name, e.role AS job, e.email, e.phone,
               e.is_active AS employed, e.store_id AS home_store_id, u.id AS user_id, u.role AS user_role,
               u.is_active AS login_active, u.all_stores, u.last_login_at
        FROM employee e LEFT JOIN app_user u ON u.employee_id = e.id
        UNION ALL
        SELECT NULL, NULL, u.email, NULL, u.email, NULL, true, NULL, u.id, u.role,
               u.is_active, u.all_stores, u.last_login_at
        FROM app_user u WHERE u.employee_id IS NULL
    )
"""


@router.get("")
def list_team(
    user: Manager,
    db: Db,
    stores: Scope,
    search: Annotated[str | None, Query(max_length=80)] = None,
    role: str | None = None,
    login: Literal["yes", "no"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    admin = user.can(USERS_MANAGE)
    # An admin looking at all stores also sees head office people.
    everyone = admin and user.all_stores and len(stores) == len(user.store_ids)
    access = "OR EXISTS (SELECT 1 FROM user_store_access a WHERE a.user_id = p.user_id AND a.store_id = ANY(CAST(:stores AS smallint[])))"
    where = f"""
        (:everyone OR p.home_store_id = ANY(CAST(:stores AS smallint[])) {access if admin else ""})
        AND (CAST(:role AS text) IS NULL OR coalesce(p.job, p.user_role) = CAST(:role AS text))
        AND (CAST(:login AS text) IS NULL OR (p.user_id IS NOT NULL) = (CAST(:login AS text) = 'yes'))
        AND (CAST(:q AS text) IS NULL OR p.full_name ILIKE CAST(:q AS text)
             OR p.email ILIKE CAST(:q AS text) OR p.code ILIKE CAST(:q AS text))
    """
    params = {
        "everyone": everyone, "stores": stores, "role": role, "login": login,
        "q": q.like(search) if search and search.strip() else None,
    }
    total = q.one(db, f"WITH {PEOPLE} SELECT count(*) AS n FROM people p WHERE {where}", **params)["n"]
    items = q.rows(
        db,
        f"""WITH {PEOPLE}
        SELECT p.*, s.name AS home_store,
               ARRAY(SELECT a.store_id FROM user_store_access a WHERE a.user_id = p.user_id ORDER BY 1) AS store_ids
        FROM people p LEFT JOIN store s ON s.id = p.home_store_id
        WHERE {where}
        ORDER BY p.code NULLS FIRST
        LIMIT :limit OFFSET :offset""",
        limit=page_size, offset=(page - 1) * page_size, **params,
    )
    if not admin:  # managers see who has a login, not what it can open
        for item in items:
            for key in ("user_role", "login_active", "all_stores", "last_login_at", "store_ids"):
                item[key] = None
    return {"total": total, "items": items}


class Access(BaseModel):
    role: UserRole
    all_stores: bool = False
    store_ids: list[int] = Field(default_factory=list, max_length=500)
    is_active: bool = True


class NewLogin(Access):
    employee_id: int
    password: str = Field(min_length=8, max_length=128)


class LoginUpdate(Access):
    password: str | None = Field(default=None, min_length=8, max_length=128)


def _save_access(db: Session, user_id: int, body: Access) -> None:
    all_stores = body.all_stores or body.role == "admin"
    wanted = set() if all_stores else set(body.store_ids)
    if not all_stores and not wanted:
        raise HTTPException(422, "Choose at least one store, or give access to all stores.")
    known = set(db.execute(text("SELECT id FROM store")).scalars())
    if not wanted <= known:
        raise HTTPException(422, "Unknown store selected.")
    db.execute(
        text(
            "UPDATE app_user SET role = :r, all_stores = :a, is_active = :x, updated_at = now() WHERE id = :u"
        ),
        {"r": body.role, "a": all_stores, "x": body.is_active, "u": user_id},
    )
    db.execute(text("DELETE FROM user_store_access WHERE user_id = :u"), {"u": user_id})
    for store_id in sorted(wanted):
        db.execute(
            text("INSERT INTO user_store_access (user_id, store_id) VALUES (:u, :s)"),
            {"u": user_id, "s": store_id},
        )


@router.post("/logins", status_code=201)
def create_login(body: NewLogin, admin: Admin, db: Db):
    employee = db.execute(
        text(
            "SELECT e.email, u.id AS user_id FROM employee e "
            "LEFT JOIN app_user u ON u.employee_id = e.id WHERE e.id = :e"
        ),
        {"e": body.employee_id},
    ).first()
    if employee is None:
        raise HTTPException(404, "Employee not found.")
    if employee.user_id:
        raise HTTPException(409, "This employee already has a login.")
    if db.execute(text("SELECT 1 FROM app_user WHERE lower(email) = lower(:m)"), {"m": employee.email}).first():
        raise HTTPException(409, "Another login already uses this email address.")
    user_id = db.execute(
        text(
            "INSERT INTO app_user (employee_id, email, password_hash, role) "
            "VALUES (:e, :m, :p, :r) RETURNING id"
        ),
        {"e": body.employee_id, "m": employee.email, "p": hash_password(body.password), "r": body.role},
    ).scalar_one()
    _save_access(db, user_id, body)
    db.commit()
    log.info("login created: by=%s user=%s role=%s", admin.user_id, user_id, body.role)
    return {"id": user_id}


@router.put("/logins/{user_id}", status_code=204)
def update_login(user_id: int, body: LoginUpdate, admin: Admin, db: Db):
    if not db.execute(text("SELECT 1 FROM app_user WHERE id = :u FOR UPDATE"), {"u": user_id}).first():
        raise HTTPException(404, "Login not found.")
    if user_id == admin.user_id and (body.role != "admin" or not body.is_active):
        raise HTTPException(422, "You cannot remove your own admin access.")
    _save_access(db, user_id, body)
    if body.password:
        db.execute(
            text("UPDATE app_user SET password_hash = :p WHERE id = :u"),
            {"p": hash_password(body.password), "u": user_id},
        )
    if (body.password or not body.is_active) and user_id != admin.user_id:
        db.execute(text("DELETE FROM auth_session WHERE user_id = :u"), {"u": user_id})
    db.commit()
    log.info(
        "access changed: by=%s user=%s role=%s all=%s stores=%s active=%s",
        admin.user_id, user_id, body.role, body.all_stores, body.store_ids, body.is_active,
    )


class HomeStore(BaseModel):
    store_id: int | None


@router.put("/employees/{employee_id}/home-store", status_code=204)
def set_home_store(employee_id: int, body: HomeStore, admin: Admin, db: Db):
    if body.store_id is not None and not db.execute(
        text("SELECT 1 FROM store WHERE id = :s"), {"s": body.store_id}
    ).first():
        raise HTTPException(422, "Unknown store selected.")
    changed = db.execute(
        text("UPDATE employee SET store_id = :s, updated_at = now() WHERE id = :e"),
        {"s": body.store_id, "e": employee_id},
    )
    if changed.rowcount == 0:
        raise HTTPException(404, "Employee not found.")
    db.commit()
    log.info("home store changed: by=%s employee=%s store=%s", admin.user_id, employee_id, body.store_id)
