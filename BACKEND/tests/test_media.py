from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from app.auth import AuthIdentity, get_identity
from app.routes import media, posts
from app.services.publishing import _public_media_url
from database.session import get_db


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def identity():
    return AuthIdentity(user_id=uuid4(), tenant_id=uuid4(), role="owner")


@pytest.fixture
async def client(identity, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("MEDIA_SIGNING_SECRET", "test-signing-secret")
    monkeypatch.setenv("PUBLIC_API_BASE_URL", "http://test")
    app = FastAPI()
    app.include_router(media.router)
    app.include_router(posts.router)
    app.dependency_overrides[get_identity] = lambda: identity
    app.dependency_overrides[get_db] = lambda: None
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as api:
        yield api


pytestmark = pytest.mark.anyio


async def test_upload_and_signed_delivery(client, identity):
    response = await client.post(
        "/api/media/upload", files={"file": ("photo.png", b"image", "image/png")}
    )
    assert response.status_code == 200
    data = response.json()
    assert (await client.get(data["media_url"])).content == b"image"
    url = _public_media_url({**data, "tenant_id": str(identity.tenant_id)})
    assert (await client.get(url)).content == b"image"
    assert (await client.get(url + "0")).status_code == 403


@pytest.mark.parametrize(("body", "status"), [(b"", 422), (b"12345", 413)])
async def test_failed_upload_leaves_no_files(client, tmp_path, monkeypatch, body, status):
    monkeypatch.setattr(media, "MAX_UPLOAD_BYTES", 4)
    response = await client.post(
        "/api/media/upload", files={"file": ("photo.jpg", body, "image/jpeg")}
    )
    assert response.status_code == status
    assert not any(path.is_file() for path in tmp_path.rglob("*"))


@pytest.mark.parametrize("case", ["other_workspace", "missing", "wrong_kind"])
async def test_invalid_attachment_rejected_before_insert(client, identity, tmp_path, case):
    tenant = uuid4() if case == "other_workspace" else identity.tenant_id
    folder = tmp_path / str(tenant)
    folder.mkdir()
    if case != "missing":
        (folder / "photo.jpg").write_bytes(b"image")
    response = await client.post(
        "/api/posts",
        json={
            "caption": "Hello",
            "platforms": ["Facebook"],
            "media_name": "photo.jpg",
            "media_kind": "video" if case == "wrong_kind" else "photo",
            "media_url": f"/api/media/{tenant}/photo.jpg",
        },
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
