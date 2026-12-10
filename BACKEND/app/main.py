import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.routes.posts import router as posts_router
from app.routes.auth import router as auth_router
from app.routes.integrations import router as integrations_router
from app.routes.media import router as media_router
from app.config import is_production, validate_runtime_config
from app.rate_limit import AuthRateLimitMiddleware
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
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500"
    ).split(",")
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
app.include_router(posts_router)
app.include_router(auth_router)
app.include_router(integrations_router)
app.include_router(media_router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ready", tags=["health"])
def readiness() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response
