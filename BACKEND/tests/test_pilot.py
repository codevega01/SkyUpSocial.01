"""Exercise a separately migrated, disposable PostgreSQL database."""

import os
import secrets
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.skipif(not os.getenv("PILOT_TEST_URL"), reason="requires disposable PostgreSQL")
async def test_pilot(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.session import get_db

    url = os.environ["PILOT_TEST_URL"]
    test_engine = create_engine(url)
    sessions = sessionmaker(test_engine, expire_on_commit=False)

    def db():
        with sessions() as session:
            yield session

    code = secrets.token_hex(24)
    for key, value in {
        "APP_ENV": "production",
        "PUBLISHING_ENABLED": "false",
        "DATABASE_URL": url,
        "MEDIA_DIR": str(tmp_path),
        "MEDIA_SIGNING_SECRET": secrets.token_hex(32),
        "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "REGISTRATION_INVITE_CODE": code,
        "ALLOWED_HOSTS": "pilot.test",
        "CORS_ORIGINS": "https://pilot.test",
        "FRONTEND_URL": "https://pilot.test/posts",
        "PUBLIC_API_BASE_URL": "https://pilot.test",
    }.items():
        monkeypatch.setenv(key, value)
    # Import after configuring production so middleware and docs follow deployment settings.
    from app import main

    monkeypatch.setattr(main, "engine", test_engine)
    monkeypatch.setitem(main.app.dependency_overrides, get_db, db)
    params = dict(transport=httpx.ASGITransport(app=main.app), base_url="https://pilot.test")
    password = secrets.token_hex(16)
    async with (
        main.app.router.lifespan_context(main.app),
        httpx.AsyncClient(**params) as owner,
        httpx.AsyncClient(**params) as other,
    ):
        assert (await owner.get("/api/ready")).status_code == 200
        assert (await owner.get("/docs")).status_code == 404
        assert (await owner.get("/api/health", headers={"host": "unknown.test"})).status_code == 400
        assert (await owner.get("/login")).status_code == 200
        for client in [owner, other]:
            account = dict(
                email=f"{uuid4().hex}@example.org", password=password, tenant_name="Pilot"
            )
            assert (await client.post("/api/auth/register", json=account)).status_code == 403
            result = await client.post("/api/auth/register", json={**account, "invite_code": code})
            assert result.status_code == 201
            assert "Secure" in result.headers["set-cookie"]
            assert result.headers["cache-control"] == "no-store"
        for path in ["/", "/settings", "/posts", "/login?join=1"]:
            assert (await owner.get(path)).status_code == 200
        payload = {"caption": "Pilot draft", "platforms": ["Facebook"]}
        response = await owner.post("/api/posts", json=payload)
        assert response.status_code == 201
        blocked = await owner.post(
            "/api/posts", json=payload, headers={"origin": "https://other.test"}
        )
        assert blocked.status_code == 403
        path = "/api/posts/" + response.json()["id"]
        assert (await other.get(path)).status_code == 404
        assert (await owner.get("/posts")).status_code == 200
        approval = await owner.patch(path + "/status", json={"status": "approved"})
        assert approval.status_code == 409
        assert (await owner.get(path)).json()["status"] == "pending_approval"
        assert (await owner.delete(path)).status_code == 204
        invite = await owner.post("/api/workspace/invites", json={"email": account["email"]})
        assert invite.status_code == 201
        token = invite.json()["invite_token"]
        assert (await other.post("/api/auth/logout")).status_code == 204
        assert (await other.get("/api/auth/me")).status_code == 401
        assert (
            await other.post(
                "/api/auth/login", json={"email": account["email"], "password": password}
            )
        ).status_code == 200
        for pw, status in [(secrets.token_hex(16), 403), (password, 200), (password, 404)]:
            result = await other.post(
                "/api/workspace/accept-invite", json={"invite_token": token, "password": pw}
            )
            assert result.status_code == status
    test_engine.dispose()
