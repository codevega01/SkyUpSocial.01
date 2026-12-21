import os
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.auth import SESSION_COOKIE_NAME
from app.config import is_production, validate_runtime_config
from app.rate_limit import AuthRateLimitMiddleware
from app.routes.auth import router as auth_router
from app.routes.integrations import router as integrations_router
from app.routes.media import router as media_router
from app.routes.pages import router as pages_router
from app.routes.posts import router as posts_router
from app.routes.workspace import router as workspace_router
from database.session import engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_config()
    yield


app = FastAPI(
    title="SKYUPSOCIAL API",
    version="0.1.0",
    docs_url=None if is_production() else "/docs",
    redoc_url=None if is_production() else "/redoc",
    openapi_url=None if is_production() else "/openapi.json",
    lifespan=lifespan,
)
cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500").split(
        ","
    )
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(AuthRateLimitMiddleware)
if is_production():
    hosts = [host.strip() for host in os.environ["ALLOWED_HOSTS"].split(",") if host.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts + ["127.0.0.1", "localhost"])
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
    name="static",
)
app.include_router(pages_router)
app.include_router(posts_router)
app.include_router(auth_router)
app.include_router(integrations_router)
app.include_router(media_router)
app.include_router(workspace_router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


SCHEMA_HEAD = ScriptDirectory(
    str(Path(__file__).resolve().parents[1] / "migrations")
).get_current_head()


@app.get("/api/ready", tags=["health"])
def readiness() -> dict[str, str]:
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database is unavailable or not migrated.") from exc
    if revision != SCHEMA_HEAD:
        raise HTTPException(503, "Database migrations are pending.")
    return {"status": "ready"}


@app.middleware("http")
async def csrf_and_security_headers(request, call_next):
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and SESSION_COOKIE_NAME in request.cookies
        and not request.headers.get("authorization")
    ):
        sec_fetch_site = request.headers.get("sec-fetch-site")
        if sec_fetch_site == "cross-site":
            return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
        origin = request.headers.get("origin")
        if origin:
            host = request.headers.get("host", "")
            allowed = {f"{request.url.scheme}://{host}", *cors_origins}
            if origin not in allowed:
                return JSONResponse({"detail": "Origin mismatch."}, status_code=403)

    response = await call_next(request)
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response
