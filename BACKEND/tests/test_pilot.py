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
        with monkeypatch.context() as patch:
            await exercise_meta(owner, other, sessions, patch)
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


async def exercise_meta(owner, other, sessions, patch):
    import asyncio
    from urllib.parse import parse_qs, urlparse

    from app.services import publishing

    patch.setenv("META_APP_ID", "123")
    patch.setenv("META_APP_SECRET", "test-only")
    callback = "https://pilot.test/api/integrations/meta/callback"
    patch.setenv("META_REDIRECT_URI", callback)
    patch.setenv("PUBLISHING_ENABLED", "true")
    patch.setattr(publishing, "SessionLocal", sessions)
    calls = []
    links = []

    def graph(request):
        assert request.url.host == "graph.facebook.com"
        endpoint = request.url.path.split("/", 2)[2]
        calls.append(endpoint)
        if endpoint == "oauth/access_token":
            return httpx.Response(200, json={"access_token": "fake-user-token"})
        if endpoint == "me/accounts":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "100",
                            "name": "Test page",
                            "access_token": "fake-page-token",
                            "instagram_business_account": {"id": "200", "username": "test"},
                        }
                    ]
                },
            )
        assert request.method == "POST"
        assert request.url.params["access_token"] == "fake-page-token"
        if endpoint == "100/photos":
            assert b"photo data" in request.content
        elif endpoint == "200/media":
            links.append(request.url.params["image_url"])
        else:
            assert endpoint == "200/media_publish"
            assert request.url.params["creation_id"] == "200/media"
        return httpx.Response(200, json={"id": endpoint})

    client = httpx.AsyncClient
    patch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(graph), **kw)
    )
    result = await owner.get("/api/integrations/meta/authorize")
    query = parse_qs(urlparse(result.json()["authorization_url"]).query)
    assert query["redirect_uri"] == [callback]
    params = {"state": query["state"][0], "code": "local"}
    response = await owner.get(callback, params=params)
    assert "connected" in response.headers["location"]
    replay = await owner.get(callback, params=params)
    assert "error" in replay.headers["location"]
    accounts = "/api/integrations/accounts"
    assert (await other.get(accounts)).json()["accounts"] == []
    connected = (await owner.get(accounts)).json()["accounts"]
    assert {item["platform"] for item in connected} == {"Facebook", "Instagram"}
    upload = await owner.post(
        "/api/media/upload", files={"file": ("photo.jpg", b"photo data", "image/jpeg")}
    )
    assert upload.status_code == 200
    response = await owner.post(
        "/api/posts",
        json={
            **upload.json(),
            "caption": "Test",
            "platforms": ["Facebook", "Instagram"],
            "platform_options": {item["platform"]: item["id"] for item in connected},
        },
    )
    assert response.status_code == 201, response.text
    path = "/api/posts/" + response.json()["id"]
    assert (await owner.patch(path + "/status", json={"status": "approved"})).status_code == 200
    assert await asyncio.to_thread(publishing.run_due_posts) == 2
    assert await asyncio.to_thread(publishing.run_due_posts) == 0
    assert (await owner.get(path)).json()["status"] == "posted"
    assert (await other.get(links[0])).content == b"photo data"
    assert sorted(calls) == sorted(
        ["oauth/access_token"] * 2 + ["me/accounts", "100/photos", "200/media", "200/media_publish"]
    )
