import os
from urllib.parse import urlparse

from cryptography.fernet import Fernet


def is_production() -> bool:
    return os.getenv("APP_ENV", "development").lower() == "production"


def publishing_enabled() -> bool:
    return os.getenv("PUBLISHING_ENABLED", "false" if is_production() else "true").lower() == "true"


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or "replace-with" in value.lower():
        raise RuntimeError(f"{name} must be configured for production.")
    return value


def validate_runtime_config() -> None:
    if not is_production():
        return

    jwt_secret = _required("JWT_SECRET")
    if len(jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 characters.")
    for name in ("TOKEN_ENCRYPTION_KEY",):
        try:
            Fernet(_required(name).encode("ascii"))
        except (ValueError, UnicodeEncodeError) as error:
            raise RuntimeError(f"{name} must be a valid Fernet key.") from error
    if len(_required("MEDIA_SIGNING_SECRET")) < 32:
        raise RuntimeError("MEDIA_SIGNING_SECRET must contain at least 32 characters.")
    if len(_required("REGISTRATION_INVITE_CODE")) < 24:
        raise RuntimeError("REGISTRATION_INVITE_CODE must contain at least 24 characters.")
    database = urlparse(_required("DATABASE_URL"))
    if database.scheme not in {"postgresql", "postgresql+psycopg"} or not database.hostname:
        raise RuntimeError("DATABASE_URL must point to a PostgreSQL server in production.")

    urls = {}
    for name in ("FRONTEND_URL", "PUBLIC_API_BASE_URL"):
        url = urlparse(_required(name))
        if url.scheme != "https" or not url.hostname:
            raise RuntimeError(f"{name} must be an HTTPS URL in production.")
        urls[name] = url
    if urls["FRONTEND_URL"].hostname != urls["PUBLIC_API_BASE_URL"].hostname:
        raise RuntimeError("FRONTEND_URL and PUBLIC_API_BASE_URL must use the same public host.")
    if urls["PUBLIC_API_BASE_URL"].path not in {"", "/"}:
        raise RuntimeError("PUBLIC_API_BASE_URL must be the HTTPS origin without a path.")
    origins = [origin.strip() for origin in _required("CORS_ORIGINS").split(",")]
    if (
        not origins
        or "*" in origins
        or any(
            urlparse(origin).scheme != "https"
            or not urlparse(origin).hostname
            or urlparse(origin).path not in {"", "/"}
            for origin in origins
        )
    ):
        raise RuntimeError("CORS_ORIGINS must contain only explicit HTTPS origins in production.")
    hosts = [host.strip() for host in _required("ALLOWED_HOSTS").split(",")]
    if not hosts or "*" in hosts or urls["FRONTEND_URL"].hostname not in hosts:
        raise RuntimeError("ALLOWED_HOSTS must contain explicit hostnames in production.")
