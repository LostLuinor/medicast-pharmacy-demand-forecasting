"""Sign in, sign out, the current session, password change."""

import logging
import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import queries as q
from app.config import settings
from app.deps import COOKIE_NAME, Db, Principal, User, data_range, load_principal
from app.security import hash_password, new_session_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("medicast")

MAX_FAILURES, LOCK_SECONDS = 5, 300
_failures: dict[str, list[float]] = {}  # per process; enough for a single-server deployment
# Compared against when the email is unknown, so a miss takes as long as a wrong password.
_DUMMY_HASH = hash_password("not-a-real-password")


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


def session_payload(db, user: Principal) -> dict:
    """Everything the UI needs to draw itself: identity, permissions and the filter options."""
    first, last = data_range(db)
    stores = q.rows(
        db,
        "SELECT id, code, name, city, state, region, store_type FROM store "
        "WHERE id = ANY(CAST(:ids AS smallint[])) ORDER BY region, name",
        ids=sorted(user.store_ids),
    )
    categories = db.execute(text("SELECT DISTINCT category FROM drug ORDER BY 1")).scalars().all()
    return {
        "user": {
            "id": user.user_id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "home_store_id": user.home_store_id,
            "all_stores": user.all_stores,
        },
        "permissions": sorted(user.permissions),
        "stores": stores,
        "categories": categories,
        "data": {"from": first, "to": last},
    }


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: Db):
    email = body.email.strip().lower()
    key = f"{request.client.host if request.client else ''}|{email}"
    now = time.monotonic()
    recent = [t for t in _failures.get(key, []) if now - t < LOCK_SECONDS]
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")

    row = db.execute(
        text(
            """
            SELECT u.id, u.password_hash, u.is_active AND coalesce(e.is_active, true) AS active
            FROM app_user u LEFT JOIN employee e ON e.id = u.employee_id
            WHERE lower(u.email) = :email
            """
        ),
        {"email": email},
    ).first()
    ok = verify_password(body.password, row.password_hash if row else _DUMMY_HASH)
    if not (row and ok and row.active):
        _failures[key] = recent + [now]
        log.warning("login failed: %s", email)
        raise HTTPException(401, "Incorrect email or password.")

    _failures.pop(key, None)
    token, token_hash = new_session_token()
    ttl = timedelta(hours=settings.session_ttl_hours)
    db.execute(text("DELETE FROM auth_session WHERE user_id = :u AND expires_at <= now()"), {"u": row.id})
    db.execute(
        text("INSERT INTO auth_session (token_hash, user_id, expires_at) VALUES (:h, :u, :x)"),
        {"h": token_hash, "u": row.id, "x": datetime.now(UTC) + ttl},
    )
    db.execute(text("UPDATE app_user SET last_login_at = now() WHERE id = :u"), {"u": row.id})
    db.commit()
    response.set_cookie(
        COOKIE_NAME, token, max_age=int(ttl.total_seconds()), path="/",
        httponly=True, samesite="lax", secure=settings.cookie_secure,
    )
    log.info("login: user=%s", row.id)
    return session_payload(db, load_principal(db, token_hash))


@router.post("/logout", status_code=204)
def logout(user: User, response: Response, db: Db):
    db.execute(text("DELETE FROM auth_session WHERE token_hash = :h"), {"h": user.session_hash})
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me")
def me(user: User, db: Db):
    return session_payload(db, user)


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, user: User, db: Db):
    stored = db.execute(
        text("SELECT password_hash FROM app_user WHERE id = :u"), {"u": user.user_id}
    ).scalar_one()
    if not verify_password(body.current_password, stored):
        raise HTTPException(422, "Your current password is not correct.")
    db.execute(
        text("UPDATE app_user SET password_hash = :p, updated_at = now() WHERE id = :u"),
        {"p": hash_password(body.new_password), "u": user.user_id},
    )
    # Sign out every other browser.
    db.execute(
        text("DELETE FROM auth_session WHERE user_id = :u AND token_hash <> :h"),
        {"u": user.user_id, "h": user.session_hash},
    )
    db.commit()
    log.info("password changed: user=%s", user.user_id)


@router.get("/demo-accounts")
def demo_accounts(db: Db):
    """One sample login per role for local development. Never returns a password."""
    if not settings.show_demo_accounts:
        return []
    return q.rows(
        db,
        """
        SELECT DISTINCT ON (u.role) u.email, u.role,
               CASE WHEN u.all_stores THEN 'All stores'
                    ELSE (SELECT count(*) FROM user_store_access a WHERE a.user_id = u.id)::text || ' store(s)'
               END AS scope
        FROM app_user u WHERE u.is_active
        ORDER BY u.role, u.id
        """,
    )
