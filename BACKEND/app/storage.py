import os
from pathlib import Path


def media_directory() -> Path:
    configured = Path(os.getenv("MEDIA_DIR", "uploads"))
    if configured.is_absolute():
        return configured.resolve()
    return (Path(__file__).resolve().parents[1] / configured).resolve()


def tenant_media_path(tenant_id: str, stored_name: str) -> Path | None:
    tenant_dir = (media_directory() / tenant_id).resolve()
    path = (tenant_dir / stored_name).resolve()
    if tenant_dir.parent != media_directory() or path.parent != tenant_dir or not path.is_file():
        return None
    return path
