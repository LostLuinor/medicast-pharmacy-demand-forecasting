"""MediCast API. Run from app/backend/:  uvicorn app.main:app --reload

In production it also serves the built frontend (app/frontend/build), so one process is the whole app.
"""

import logging
import subprocess

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.config import BACKEND_DIR, settings
from app.deps import Db
from app.routers import auth, customers, dashboard, drugs, forecasts, inventory, stores, team

VERSION = "1.0.0"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("medicast")


def _commit() -> str:
    if settings.git_sha:
        return settings.git_sha
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=BACKEND_DIR,
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


COMMIT = _commit()
app = FastAPI(title="MediCast API", version=VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def protect(request: Request, call_next):
    is_api = request.url.path.startswith("/api/")
    # Other sites cannot add a custom header without a CORS preflight, which we never allow.
    if is_api and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-requested-with") != "medicast":
            return JSONResponse({"detail": "Missing X-Requested-With: medicast header."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if is_api:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(OperationalError)
def database_down(request: Request, exc: OperationalError):
    log.error("database error on %s: %s", request.url.path, exc.orig)
    return JSONResponse({"detail": "The database is not available. Is Docker running?"}, 503)


@app.exception_handler(IntegrityError)
def bad_data(request: Request, exc: IntegrityError):
    log.warning("constraint violation on %s: %s", request.url.path, exc.orig)
    return JSONResponse({"detail": "That change conflicts with existing data."}, 409)


api = APIRouter(prefix="/api")


@api.get("/health", tags=["system"])
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@api.get("/version", tags=["system"])
def version(db: Db):
    """App version, the commit it was built from, and the forecasting model being served."""
    run = db.execute(text("""SELECT id, model, trained_through, window_start, window_end, left(file_sha256, 12) AS file,
                                    model_card ->> 'code_commit' AS model_commit, activated_at
                             FROM forecast_run WHERE is_active""")).mappings().first()
    model = None if run is None else {
        "name": run["model"], "run_id": run["id"], "release_file": run["file"], "model_commit": run["model_commit"],
        "trained_through": run["trained_through"], "window": [run["window_start"], run["window_end"]],
        "activated_at": run["activated_at"]}
    return {"version": VERSION, "commit": COMMIT, "model": model}


for module in (auth, dashboard, inventory, drugs, stores, customers, team, forecasts):
    api.include_router(module.router)
app.include_router(api)


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    """The built single-page app; unknown paths fall back to index.html."""
    root = settings.frontend_path.resolve()
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(404, "Frontend not built. Run `npm run build` in app/frontend, or use `npm run dev`.")
    file = (root / path).resolve()
    if path and file.is_file() and file.is_relative_to(root):
        return FileResponse(file)
    return FileResponse(index)
