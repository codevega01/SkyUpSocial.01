import hashlib
import hmac
import os
import re
from pathlib import Path

MEDIA_LINK_TTL = 3600
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}


def media_directory() -> Path:
    configured = Path(os.getenv("MEDIA_DIR", "uploads"))
    if configured.is_absolute():
        return configured.resolve()
    return (Path(__file__).resolve().parents[1] / configured).resolve()


def media_signature(secret: str, tenant_id: str, stored_name: str, expires: int) -> str:
    message = f"{tenant_id}/{stored_name}:{expires}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def tenant_media_path(tenant_id: str, stored_name: str) -> Path | None:
    root = media_directory()
    tenant_dir = root / tenant_id
    path = tenant_dir / stored_name
    if tenant_dir.parent != root or path.parent != tenant_dir:
        return None
    if path.resolve() != path or not path.is_file():
        return None
    return path


def resolve_attachment(tenant_id: str, media_url: str) -> Path:
    """Only accept canonical upload URLs owned by this workspace."""
    prefix = f"/api/media/{tenant_id}/"
    name = media_url.removeprefix(prefix)
    if not media_url.startswith(prefix) or not re.fullmatch(r"[a-zA-Z0-9_-]+[.][a-z0-9]+", name):
        raise ValueError("Invalid workspace media URL.")
    path = tenant_media_path(tenant_id, name)
    if path is None or path.suffix not in MEDIA_TYPES:
        raise ValueError("Workspace attachment is missing or unsupported.")
    return path
