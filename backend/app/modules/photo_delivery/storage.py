from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.core.errors import InvalidImageUploadError, ResourceNotFoundError

_SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]{1,480}(\.[a-z0-9]{2,6})?$")


def validate_storage_key(key: str) -> str:
    """Strictly validate tenant-scoped object keys and block all path traversal patterns."""
    if not key or ".." in key or "\\" in key or "\x00" in key or key.startswith("/"):
        raise InvalidImageUploadError("Invalid object storage key.")
    if not _SAFE_KEY_RE.match(key):
        raise InvalidImageUploadError("Object storage key contains disallowed characters.")
    if "//" in key:
        raise InvalidImageUploadError("Object storage key contains empty path segments.")
    return key


def build_tenant_object_key(
    *,
    tenant_id: UUID,
    album_id: UUID,
    variant: str,
    asset_id: UUID,
    extension: str,
) -> str:
    ext = extension.lower().lstrip(".")
    if ext not in ("jpg", "png", "webp"):
        raise InvalidImageUploadError("Unsupported object key file extension.")
    if variant not in ("original", "preview", "thumb"):
        raise InvalidImageUploadError("Unsupported photo storage variant.")
    key = f"tenants/{tenant_id}/albums/{album_id}/{variant}/{asset_id}.{ext}"
    return validate_storage_key(key)


class PhotoStorageAdapter(Protocol):
    """Storage abstraction supporting local private dev/test storage and future S3/R2 adapters."""

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


class LocalPrivatePhotoStorage:
    """Private filesystem object storage adapter with strict root containment."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, key: str) -> Path:
        validated = validate_storage_key(key)
        target = (self._base_dir / validated).resolve()
        if not target.is_relative_to(self._base_dir):
            raise InvalidImageUploadError("Storage key escapes private storage root.")
        return target

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None:
        _ = content_type
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve_safe_path(key)
        if not target.is_file():
            raise ResourceNotFoundError("Stored photo object could not be located.")
        return target.read_bytes()

    def delete(self, key: str) -> None:
        target = self._resolve_safe_path(key)
        if target.is_file():
            target.unlink(missing_ok=True)
