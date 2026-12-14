import hashlib
import hmac
import os
from pathlib import Path
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthIdentity, get_identity
from app.models import Post
from app.storage import media_directory, tenant_media_path
from database.session import get_db


router = APIRouter(prefix="/api/media", tags=["media"])

PHOTO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _signature(tenant_id: str, stored_name: str, expires: str) -> str:
    secret = os.getenv("MEDIA_SIGNING_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="Media delivery is not configured.")
    value = f"{tenant_id}/{stored_name}:{expires}".encode()
    return hmac.new(secret.encode(), value, hashlib.sha256).hexdigest()


@router.post("/upload")
async def upload_media(
    file: UploadFile,
    identity: AuthIdentity = Depends(get_identity),
) -> dict[str, str]:
    content_type = file.content_type or ""
    if content_type in PHOTO_TYPES:
        media_kind = "photo"
        extension = PHOTO_TYPES[content_type]
    elif content_type in VIDEO_TYPES:
        media_kind = "video"
        extension = VIDEO_TYPES[content_type]
    else:
        raise HTTPException(
            status_code=415,
            detail="Upload a JPG, PNG, WebP, MP4, or WebM file.",
        )

    tenant_dir = media_directory() / str(identity.tenant_id)
    tenant_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{extension}"
    destination = tenant_dir / stored_name

    size = 0
    with destination.open("wb") as target:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                destination.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail="Media files must be 25 MB or smaller.",
                )
            target.write(chunk)

    media_url = f"/api/media/{identity.tenant_id}/{stored_name}"
    return {
        "media_name": file.filename or stored_name,
        "media_kind": media_kind,
        "media_url": media_url,
    }


@router.get("/{tenant_id}/{stored_name}")
def get_media(
    tenant_id: str,
    stored_name: str,
    identity: AuthIdentity = Depends(get_identity),
) -> FileResponse:
    if tenant_id != str(identity.tenant_id):
        raise HTTPException(status_code=403, detail="Media belongs to another tenant.")
    path = tenant_media_path(tenant_id, stored_name)
    if path is None:
        raise HTTPException(status_code=404, detail="Media not found.")
    return FileResponse(path)


@router.delete("/{tenant_id}/{stored_name}", status_code=204)
def delete_media(
    tenant_id: str,
    stored_name: str,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> None:
    if tenant_id != str(identity.tenant_id):
        raise HTTPException(status_code=403, detail="Media belongs to another tenant.")
    media_url = f"/api/media/{tenant_id}/{stored_name}"
    in_use = db.scalar(select(Post).where(Post.media_url == media_url).limit(1))
    if in_use is not None:
        raise HTTPException(status_code=409, detail="Media is attached to an existing post.")
    path = tenant_media_path(tenant_id, stored_name)
    if path is not None:
        path.unlink(missing_ok=True)


@router.get("/public/{tenant_id}/{stored_name}")
def get_public_media(
    tenant_id: str,
    stored_name: str,
    expires: int,
    signature: str,
) -> FileResponse:
    now = int(time.time())
    if expires < now or expires > now + 3600:
        raise HTTPException(status_code=403, detail="Media link expired.")
    expected = _signature(tenant_id, stored_name, str(expires))
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=403, detail="Invalid media link.")
    path = tenant_media_path(tenant_id, stored_name)
    if path is None:
        raise HTTPException(status_code=404, detail="Media not found.")
    return FileResponse(path)


@router.delete("/{tenant_id}/{stored_name}", status_code=204)
def delete_media(
    tenant_id: str,
    stored_name: str,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> None:
    if tenant_id != str(identity.tenant_id):
        raise HTTPException(status_code=403, detail="Media belongs to another tenant.")
    media_url = f"/api/media/{tenant_id}/{stored_name}"
    in_use = db.scalar(select(Post).where(Post.media_url == media_url).limit(1))
    if in_use is not None:
        raise HTTPException(status_code=409, detail="Media is attached to an existing post.")
    path = tenant_media_path(tenant_id, stored_name)
    if path is not None:
        path.unlink(missing_ok=True)
