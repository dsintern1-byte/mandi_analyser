import logging
import mimetypes
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import BASE_DIR, settings
from .commodities import normalize_commodity
from .database import SessionLocal, check_connection, engine, get_db
from .models import MandiPrice
from .routes.dashboard import router as dashboard_router
from .scheduler import scheduler, start_scheduler, stop_scheduler
from .services.msp import init_reference_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("mandi")

# Windows can map .js to text/plain through the registry, which makes browsers reject scripts.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

APP_VERSION = "0.6.0"
STARTED_AT = time.time()
FRONTEND_DIR = BASE_DIR / "frontend"
DIST_DIR = FRONTEND_DIR / "dist"
INDEX_FILE = FRONTEND_DIR / "index.html"
SLOW_REQUEST_SECONDS = 1.0

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        check_connection()
        # Older databases predate the msp_rates table: create + seed it (idempotent).
        init_reference_data(engine, SessionLocal)
    except Exception:  # noqa: BLE001 - keep the API up so /health can explain the problem
        logger.exception("MySQL is not reachable (or MSP reference data could not be prepared) at startup")
    start_scheduler()  # optional forecast jobs only (FORECAST_JOBS_ENABLED); no live price refresh
    yield
    stop_scheduler()


app = FastAPI(
    title="Rajasthan Mandi Price API", version=APP_VERSION, lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_list,
    allow_methods=["*"], allow_headers=["*"],
)


# ------------------------------------------------------------------ middleware
@app.middleware("http")
async def production_headers(request: Request, call_next):
    """Request id + timing + security headers + cache policy."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - started

    path = request.url.path
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-ms"] = f"{elapsed * 1000:.0f}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"

    if path == "/" or path.startswith("/static"):
        response.headers["Content-Security-Policy"] = CSP  # not applied to Swagger (/docs)
    if path.startswith("/api") or path.startswith("/health"):
        response.headers["Cache-Control"] = "no-cache"  # always revalidate API responses
    if elapsed > SLOW_REQUEST_SECONDS and not path.startswith("/static"):
        logger.warning("Slow request %s %s took %.2fs", request.method, path, elapsed)
    return response


class CachedStatic(StaticFiles):
    """Static files: long cache in production (URLs carry ?v=<mtime>), revalidate in development."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable"
                if settings.app_env.lower() == "production" else "no-cache"
            )
        return response


# -------------------------------------------------------------- error handling
@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError):
    logger.error("Database error on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable or query failed"})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    rid = getattr(request.state, "request_id", None)
    logger.exception("Unhandled error on %s (request %s)", request.url.path, rid)
    return JSONResponse(status_code=500,
                        content={"detail": "Internal server error", "request_id": rid})


app.include_router(dashboard_router)


# --------------------------------------------------------------------- helpers
def _price_to_dict(p: MandiPrice) -> dict:
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return {
        "id": p.id, "date": p.price_date.isoformat(), "state": p.state,
        "district": p.district, "market": p.market, "commodity": p.commodity,
        "variety": p.variety, "grade": p.grade,
        "min_price": f(p.min_price), "max_price": f(p.max_price), "modal_price": f(p.modal_price),
    }


def _db_ok() -> bool:
    try:
        check_connection()
        return True
    except Exception:  # noqa: BLE001
        return False


# ----------------------------------------------------------------- health checks
@app.get("/health")
def health():
    """Service status. Always HTTP 200 (see /health/ready for probes)."""
    db_ok = _db_ok()
    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "scheduler_running": scheduler.running,
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - STARTED_AT),
    }


@app.get("/health/live")
def health_live():
    """Liveness probe: the process is up. Does not touch MySQL."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """Readiness probe: MySQL reachable and the scheduler running (503 otherwise)."""
    db_ok = _db_ok()
    ready = db_ok and scheduler.running
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready",
                 "database": db_ok, "scheduler_running": scheduler.running},
    )


@app.get("/api/prices/latest")
def latest_prices(limit: int = Query(20, ge=1, le=500), commodity: str | None = None,
                  db: Session = Depends(get_db)):
    stmt = select(MandiPrice).order_by(MandiPrice.price_date.desc(), MandiPrice.id.desc()).limit(limit)
    if commodity:
        stmt = stmt.where(MandiPrice.commodity == (normalize_commodity(commodity) or commodity))
    return [_price_to_dict(p) for p in db.execute(stmt).scalars()]


@app.get("/api/stats")
def stats(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(MandiPrice.id))) or 0
    by_commodity = dict(db.execute(
        select(MandiPrice.commodity, func.count(MandiPrice.id)).group_by(MandiPrice.commodity)
    ).all())
    first, last = db.execute(select(func.min(MandiPrice.price_date), func.max(MandiPrice.price_date))).one()
    return {
        "total_records": total, "by_commodity": by_commodity,
        "first_date": first.isoformat() if first else None,
        "last_date": last.isoformat() if last else None,
    }


# -------------------------------------------------------------------- frontend
def _asset_version() -> str:
    """Changes whenever any frontend file changes, so browsers fetch fresh CSS/JS."""
    newest = 0
    for p in FRONTEND_DIR.rglob("*"):
        if p.is_file() and p.suffix in {".css", ".js", ".html", ".svg"}:
            newest = max(newest, p.stat().st_mtime_ns)
    return str(newest // 1_000_000_000)


@app.get("/", include_in_schema=False)
def index():
    # Prefer the compiled React/Vite application when it has been built.
    # The original static frontend remains available as a safe fallback.
    react_index = DIST_DIR / "index.html"
    if react_index.exists():
        return FileResponse(react_index, headers={"Cache-Control": "no-cache"})
    if not INDEX_FILE.exists():
        return JSONResponse(status_code=404, content={
            "detail": "Frontend build not found. Run `npm run build` in frontend/. The API is running; see /docs."})
    html = INDEX_FILE.read_text(encoding="utf-8").replace("__ASSET_V__", _asset_version())
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    f = FRONTEND_DIR / "favicon.svg"
    if not f.exists():
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    return FileResponse(f, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


# Only these sub-folders are public (so stray files in frontend/ are never exposed).
for _sub in ("css", "js", "vendor"):
    if (FRONTEND_DIR / _sub).is_dir():
        app.mount(f"/static/{_sub}", CachedStatic(directory=str(FRONTEND_DIR / _sub)), name=f"static-{_sub}")

# Vite emits fingerprinted production assets under frontend/dist/assets.
# Mounting this only when the build exists keeps the API usable before frontend compilation.
if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", CachedStatic(directory=str(DIST_DIR / "assets")), name="react-assets")
