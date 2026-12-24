"""Prepare the pilot environment without printing credentials or enabling publishing."""

import argparse
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

import httpx
from cryptography.fernet import Fernet
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "BACKEND"))
from app.config import validate_runtime_config


def addresses(domain, email):
    origin = "https://" + domain
    values = {
        "PUBLIC_DOMAIN": domain,
        "CADDY_EMAIL": email,
        "ALLOWED_HOSTS": domain,
        "CORS_ORIGINS": origin,
        "FRONTEND_URL": origin + "/posts",
        "PUBLIC_API_BASE_URL": origin,
        "META_REDIRECT_URI": origin + "/api/integrations/meta/callback",
    }
    for provider in ("linkedin", "x", "tiktok"):
        values[provider.upper() + "_REDIRECT_URI"] = (
            origin + "/api/integrations/providers/" + provider + "/callback"
        )
    return values


def database_url(env):
    user, password, name = (
        quote(env[key], safe="")
        for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
    )
    return f"postgresql+psycopg://{user}:{password}@db:5432/{name}"


def prepare(path, domain=None, email=None):
    source = path if path.exists() else ROOT / ".env.production.example"
    original = source.read_text(encoding="utf-8-sig")
    env = dotenv_values(source, encoding="utf-8-sig", interpolate=False)
    changes = {}
    if domain and email:
        changes.update(addresses(domain, email))
    for key, size in (
        ("POSTGRES_PASSWORD", 32),
        ("JWT_SECRET", 48),
        ("MEDIA_SIGNING_SECRET", 32),
        ("REGISTRATION_INVITE_CODE", 24),
    ):
        if not env.get(key):
            changes[key] = secrets.token_hex(size)
    if not env.get("TOKEN_ENCRYPTION_KEY"):
        changes["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    url = env.get("DATABASE_URL") or ""
    if not url or ":CHANGE_ME@" in url:
        changes["DATABASE_URL"] = database_url({**env, **changes})
    elif "POSTGRES_PASSWORD" in changes:
        raise SystemExit(
            "Existing DATABASE_URL detected. Set its POSTGRES_PASSWORD manually."
        )
    result = original
    for key, value in changes.items():
        pattern = rf"(?m)^[ \t]*{key}[ \t]*=.*$"
        result, count = re.subn(pattern, f"{key}={value}", result)
        if count > 1:
            raise SystemExit(f"Duplicate {key}. Resolve manually.")
        if not count:
            result += f"\n{key}={value}\n"
    if result != original or not path.exists():
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, prefix=".env.", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(result)
        try:
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def valid_host(host):
    return (
        len(host) <= 253
        and "." in host
        and not host.endswith((".example.com", ".test", ".invalid", ".localhost"))
        and host != "example.com"
        and all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in host.split(".")
        )
    )


def verify_site(client):
    ready = client.get("/api/ready")
    ready.raise_for_status()
    if ready.json().get("status") != "ready":
        raise SystemExit("Database readiness check failed.")
    login = client.get("/login")
    login.raise_for_status()
    if "text/html" not in login.headers.get("content-type", ""):
        raise SystemExit("Expected the HTML login page.")
    if client.get("/docs").status_code != 404:
        raise SystemExit("Check production API documentation settings.")
    print("HTTPS, API readiness, login page and disabled docs verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--domain")
    parser.add_argument("--email")
    parser.add_argument("--require-meta", action="store_true")
    parser.add_argument("--verify-site", action="store_true")
    args = parser.parse_args()
    path = ROOT / ".env.production"
    if args.domain or args.email:
        if not args.init or not args.domain or not args.email:
            parser.error("Use --init --domain HOST --email ADDRESS together.")
        if (
            not valid_host(args.domain)
            or not re.fullmatch(r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+", args.email)
            or not valid_host(args.email.split("@")[1].lower())
        ):
            parser.error("Provide a real hostname and operations email address.")
    if args.init:
        prepare(path, args.domain, args.email)
    if not path.exists():
        parser.error("Run with --init first.")
    env = dotenv_values(path, encoding="utf-8-sig", interpolate=False)
    if env.get("APP_ENV") != "production":
        parser.error("APP_ENV must be production.")
    for key in (
        "JWT_SECRET",
        "TOKEN_ENCRYPTION_KEY",
        "MEDIA_SIGNING_SECRET",
        "REGISTRATION_INVITE_CODE",
        "DATABASE_URL",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "ALLOWED_HOSTS",
        "CORS_ORIGINS",
        "FRONTEND_URL",
        "PUBLIC_API_BASE_URL",
    ):
        if not env.get(key):
            parser.error(f"Missing {key}.")
    os.environ.update({k: v or "" for k, v in env.items()})
    try:
        validate_runtime_config()
    except RuntimeError as exc:
        parser.error(str(exc))
    if env.get("DATABASE_URL") != database_url(env):
        parser.error("DATABASE_URL does not match the Compose database settings.")
    print("Runtime secrets and database settings validated.")
    print("Publishing:", env.get("PUBLISHING_ENABLED", "false"))
    errors = []
    host = env.get("PUBLIC_DOMAIN") or ""
    email = env.get("CADDY_EMAIL") or ""
    if (
        not valid_host(host)
        or not re.fullmatch(r"[^@\s]+@[^@\s]+", email)
        or not valid_host(email.split("@")[1].lower())
    ):
        errors.append("Set the real public domain and operations email.")
    else:
        for key, expected in addresses(host, email).items():
            if env.get(key) != expected:
                errors.append(f"Check {key} against PUBLIC_DOMAIN.")
        print("Meta callback:", addresses(host, email)["META_REDIRECT_URI"])
    for provider, client, secret in (
        ("Meta", "META_APP_ID", "META_APP_SECRET"),
        ("LinkedIn", "LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"),
        ("X", "X_CLIENT_ID", "X_CLIENT_SECRET"),
        ("TikTok", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
    ):
        configured = bool(env.get(client) and env.get(secret))
        print(provider, "credentials present" if configured else "not configured")
        if not configured and (
            env.get(client)
            or env.get(secret)
            or (args.require_meta and provider == "Meta")
        ):
            errors.append(f"Set both {client} and {secret}.")
    if errors:
        raise SystemExit("\n".join(errors))
    if args.verify_site:
        try:
            with httpx.Client(base_url="https://" + host, timeout=15) as client:
                verify_site(client)
        except (httpx.HTTPError, ValueError) as exc:
            raise SystemExit(f"Public site check failed: {exc}") from None


if __name__ == "__main__":
    main()
