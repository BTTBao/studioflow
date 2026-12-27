from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.errors import (
    InvalidImageUploadError,
    ResourceNotFoundError,
    StorageBackendError,
)

logger = logging.getLogger(__name__)

_SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]{1,480}(\.[a-z0-9]{2,6})?$")
_MULTIPART_PART_SIZE = 5 * 1024 * 1024  # 5 MiB minimum part size for S3/R2 multipart uploads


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


@dataclass(frozen=True, slots=True)
class StoredObjectInfo:
    key: str
    size_bytes: int
    last_modified: datetime


@dataclass(frozen=True, slots=True)
class StaleMultipartUploadInfo:
    key: str
    upload_id: str
    initiated_at: datetime


class PhotoStorageAdapter(Protocol):
    """Storage abstraction supporting local private dev/test storage and S3/R2-compatible stores."""

    @property
    def backend_name(self) -> str: ...

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def open_stream(self, key: str, *, chunk_size: int = 65536) -> Iterator[bytes]: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...

    def list_objects(self, prefix: str) -> list[StoredObjectInfo]: ...

    def list_multipart_uploads(self, prefix: str) -> list[StaleMultipartUploadInfo]: ...

    def abort_multipart_upload(self, key: str, upload_id: str) -> None: ...

    def generate_presigned_get_url(
        self,
        key: str,
        *,
        expires_in_seconds: int,
        download_filename: str | None = None,
        content_type: str | None = None,
    ) -> str | None: ...

    def health_check(self) -> tuple[bool, str]: ...


class LocalPrivatePhotoStorage:
    """Private filesystem object storage adapter with strict root containment."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def backend_name(self) -> str:
        return "local"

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
        try:
            tmp.write_bytes(data)
            tmp.replace(target)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise StorageBackendError("Local photo storage failed to persist object.") from exc

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve_safe_path(key)
        if not target.is_file():
            raise ResourceNotFoundError("Stored photo object could not be located.")
        return target.read_bytes()

    def open_stream(self, key: str, *, chunk_size: int = 65536) -> Iterator[bytes]:
        target = self._resolve_safe_path(key)
        if not target.is_file():
            raise ResourceNotFoundError("Stored photo object could not be located.")

        def _gen() -> Iterator[bytes]:
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk

        return _gen()

    def delete(self, key: str) -> None:
        target = self._resolve_safe_path(key)
        if target.is_file():
            target.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        target = self._resolve_safe_path(key)
        return target.is_file()

    def list_objects(self, prefix: str) -> list[StoredObjectInfo]:
        cleaned = prefix.strip("/")
        if ".." in cleaned or "\\" in cleaned or "\x00" in cleaned:
            raise InvalidImageUploadError("Invalid object storage prefix.")
        root = (self._base_dir / cleaned).resolve()
        if not root.is_relative_to(self._base_dir):
            raise InvalidImageUploadError("Storage prefix escapes private storage root.")
        if not root.exists():
            return []

        results: list[StoredObjectInfo] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel_key = path.relative_to(self._base_dir).as_posix()
            stat = path.stat()
            results.append(
                StoredObjectInfo(
                    key=rel_key,
                    size_bytes=stat.st_size,
                    last_modified=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                )
            )
        return results

    def list_multipart_uploads(self, prefix: str) -> list[StaleMultipartUploadInfo]:
        _ = prefix
        return []

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        _ = (key, upload_id)

    def generate_presigned_get_url(
        self,
        key: str,
        *,
        expires_in_seconds: int,
        download_filename: str | None = None,
        content_type: str | None = None,
    ) -> str | None:
        validate_storage_key(key)
        _ = (expires_in_seconds, download_filename, content_type)
        return None

    def health_check(self) -> tuple[bool, str]:
        if self._base_dir.is_dir():
            return True, "local_storage_accessible"
        return False, "local_storage_unavailable"


class S3CompatiblePhotoStorage:
    """Private S3/R2-compatible object storage adapter (no public-read ACLs).

    - Supports AWS S3, Cloudflare R2, MinIO, and local S3 emulators via custom endpoint_url.
    - Uses explicit connect/read timeouts and bounded retries.
    - Uses S3 multipart upload above multipart_threshold_bytes with abort cleanup on failure.
    - Never logs credentials or presigned URLs.
    """

    def __init__(
        self,
        *,
        bucket: str,
        region: str = "auto",
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        addressing_style: str = "path",
        signature_version: str = "s3v4",
        connect_timeout_seconds: float = 5.0,
        read_timeout_seconds: float = 15.0,
        max_attempts: int = 3,
        multipart_threshold_bytes: int = _MULTIPART_PART_SIZE,
    ) -> None:
        cleaned_bucket = bucket.strip()
        if not cleaned_bucket:
            raise StorageBackendError("PHOTO_S3_BUCKET must be configured for S3 photo storage.")
        self._bucket = cleaned_bucket
        self._multipart_threshold = max(1024, multipart_threshold_bytes)

        boto_config = BotoConfig(
            region_name=region,
            signature_version=signature_version,
            connect_timeout=connect_timeout_seconds,
            read_timeout=read_timeout_seconds,
            retries={"max_attempts": max_attempts, "mode": "standard"},
            s3={"addressing_style": addressing_style},
        )
        client_kwargs: dict[str, Any] = {
            "service_name": "s3",
            "region_name": region,
            "config": boto_config,
        }
        if endpoint_url:
            client_kwargs["endpoint_url"] = endpoint_url
        if access_key_id is not None:
            client_kwargs["aws_access_key_id"] = access_key_id
        if secret_access_key is not None:
            client_kwargs["aws_secret_access_key"] = secret_access_key

        self._client: Any = boto3.client(**client_kwargs)

    @property
    def backend_name(self) -> str:
        return "s3"

    def _map_client_error(self, exc: ClientError, *, operation: str) -> Exception:
        err = exc.response.get("Error", {}) if isinstance(exc.response, dict) else {}
        code = str(err.get("Code", ""))
        status_code = (
            exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if isinstance(exc.response, dict)
            else None
        )
        if code == "NoSuchBucket":
            return StorageBackendError(
                f"Configured object storage bucket was not found during {operation}."
            )
        if code in ("NoSuchKey", "NotFound") or (
            status_code == 404 and operation in ("get_object", "head_object", "delete_object")
        ):
            return ResourceNotFoundError("Stored photo object could not be located.")
        if code in (
            "InvalidAccessKeyId",
            "SignatureDoesNotMatch",
            "AccessDenied",
            "ExpiredToken",
            "403",
        ) or status_code in (401, 403):
            return StorageBackendError(
                f"Object storage authentication/authorization failed during {operation}."
            )
        return StorageBackendError(f"Object storage error during {operation}.")

    def _put_multipart(self, key: str, data: bytes, *, content_type: str) -> None:
        create_resp = self._client.create_multipart_upload(
            Bucket=self._bucket,
            Key=key,
            ContentType=content_type,
            CacheControl="private, no-store, max-age=0",
        )
        upload_id = str(create_resp["UploadId"])
        part_size = max(_MULTIPART_PART_SIZE, self._multipart_threshold)
        parts: list[dict[str, Any]] = []
        try:
            offset = 0
            part_number = 1
            while offset < len(data):
                chunk = data[offset : offset + part_size]
                resp = self._client.upload_part(
                    Bucket=self._bucket,
                    Key=key,
                    UploadId=upload_id,
                    PartNumber=part_number,
                    Body=chunk,
                )
                parts.append({"ETag": resp["ETag"], "PartNumber": part_number})
                offset += part_size
                part_number += 1
            self._client.complete_multipart_upload(
                Bucket=self._bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
            )
        except Exception:
            try:
                self._client.abort_multipart_upload(
                    Bucket=self._bucket,
                    Key=key,
                    UploadId=upload_id,
                )
            except Exception:
                logger.warning("Failed to abort incomplete S3 multipart upload.")
            raise

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None:
        validated = validate_storage_key(key)
        try:
            if len(data) >= self._multipart_threshold and len(data) > _MULTIPART_PART_SIZE:
                self._put_multipart(validated, data, content_type=content_type)
                return
            self._client.put_object(
                Bucket=self._bucket,
                Key=validated,
                Body=data,
                ContentType=content_type,
                CacheControl="private, no-store, max-age=0",
            )
        except ClientError as exc:
            raise self._map_client_error(exc, operation="put_object") from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during upload.") from exc

    def get_bytes(self, key: str) -> bytes:
        validated = validate_storage_key(key)
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=validated)
            body = resp["Body"]
            try:
                return bytes(body.read())
            finally:
                body.close()
        except ClientError as exc:
            raise self._map_client_error(exc, operation="get_object") from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during download.") from exc

    def open_stream(self, key: str, *, chunk_size: int = 65536) -> Iterator[bytes]:
        validated = validate_storage_key(key)
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=validated)
            body = resp["Body"]
        except ClientError as exc:
            raise self._map_client_error(exc, operation="get_object") from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during stream.") from exc

        def _gen() -> Iterator[bytes]:
            try:
                while True:
                    chunk = body.read(chunk_size)
                    if not chunk:
                        break
                    yield bytes(chunk)
            finally:
                body.close()

        return _gen()

    def delete(self, key: str) -> None:
        validated = validate_storage_key(key)
        try:
            self._client.delete_object(Bucket=self._bucket, Key=validated)
        except ClientError as exc:
            mapped = self._map_client_error(exc, operation="delete_object")
            if isinstance(mapped, ResourceNotFoundError):
                return
            raise mapped from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during delete.") from exc

    def exists(self, key: str) -> bool:
        validated = validate_storage_key(key)
        try:
            self._client.head_object(Bucket=self._bucket, Key=validated)
            return True
        except ClientError as exc:
            mapped = self._map_client_error(exc, operation="head_object")
            if isinstance(mapped, ResourceNotFoundError):
                return False
            raise mapped from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during head.") from exc

    def list_objects(self, prefix: str) -> list[StoredObjectInfo]:
        cleaned = prefix.lstrip("/")
        if ".." in cleaned or "\\" in cleaned or "\x00" in cleaned:
            raise InvalidImageUploadError("Invalid object storage prefix.")
        results: list[StoredObjectInfo] = []
        continuation_token: str | None = None
        try:
            while True:
                kwargs: dict[str, Any] = {"Bucket": self._bucket, "Prefix": cleaned}
                if continuation_token:
                    kwargs["ContinuationToken"] = continuation_token
                resp = self._client.list_objects_v2(**kwargs)
                for obj in resp.get("Contents", []):
                    key = str(obj["Key"])
                    last_mod = obj["LastModified"]
                    if last_mod.tzinfo is None:
                        last_mod = last_mod.replace(tzinfo=UTC)
                    results.append(
                        StoredObjectInfo(
                            key=key,
                            size_bytes=int(obj.get("Size", 0)),
                            last_modified=last_mod.astimezone(UTC),
                        )
                    )
                if not resp.get("IsTruncated"):
                    break
                continuation_token = resp.get("NextContinuationToken")
            return results
        except ClientError as exc:
            raise self._map_client_error(exc, operation="list_objects_v2") from exc
        except BotoCoreError as exc:
            raise StorageBackendError("Object storage transport error during list.") from exc

    def list_multipart_uploads(self, prefix: str) -> list[StaleMultipartUploadInfo]:
        cleaned = prefix.lstrip("/")
        if ".." in cleaned or "\\" in cleaned or "\x00" in cleaned:
            raise InvalidImageUploadError("Invalid object storage prefix.")
        results: list[StaleMultipartUploadInfo] = []
        try:
            resp = self._client.list_multipart_uploads(Bucket=self._bucket, Prefix=cleaned)
            for item in resp.get("Uploads", []):
                initiated = item["Initiated"]
                if initiated.tzinfo is None:
                    initiated = initiated.replace(tzinfo=UTC)
                results.append(
                    StaleMultipartUploadInfo(
                        key=str(item["Key"]),
                        upload_id=str(item["UploadId"]),
                        initiated_at=initiated.astimezone(UTC),
                    )
                )
            return results
        except ClientError as exc:
            raise self._map_client_error(exc, operation="list_multipart_uploads") from exc
        except BotoCoreError as exc:
            raise StorageBackendError(
                "Object storage transport error listing multipart uploads."
            ) from exc

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        validated = validate_storage_key(key)
        try:
            self._client.abort_multipart_upload(
                Bucket=self._bucket,
                Key=validated,
                UploadId=upload_id,
            )
        except ClientError as exc:
            mapped = self._map_client_error(exc, operation="abort_multipart_upload")
            if isinstance(mapped, ResourceNotFoundError):
                return
            raise mapped from exc
        except BotoCoreError as exc:
            raise StorageBackendError(
                "Object storage transport error aborting multipart upload."
            ) from exc

    def generate_presigned_get_url(
        self,
        key: str,
        *,
        expires_in_seconds: int,
        download_filename: str | None = None,
        content_type: str | None = None,
    ) -> str | None:
        validated = validate_storage_key(key)
        bounded_ttl = max(30, min(300, int(expires_in_seconds)))
        params: dict[str, Any] = {
            "Bucket": self._bucket,
            "Key": validated,
            "ResponseCacheControl": "private, no-store, max-age=0",
        }
        if download_filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_filename}"'
        if content_type:
            params["ResponseContentType"] = content_type

        try:
            url = self._client.generate_presigned_url(
                ClientMethod="get_object",
                Params=params,
                ExpiresIn=bounded_ttl,
            )
            return str(url)
        except (ClientError, BotoCoreError) as exc:
            raise StorageBackendError("Failed to generate presigned download URL.") from exc

    def health_check(self) -> tuple[bool, str]:
        try:
            self._client.head_bucket(Bucket=self._bucket)
            return True, "s3_bucket_accessible"
        except (ClientError, BotoCoreError):
            return False, "s3_bucket_unreachable"


def create_photo_storage(settings: Settings) -> PhotoStorageAdapter:
    """Build the configured private photo storage adapter from application settings."""
    if settings.photo_storage_backend == "s3":
        if not settings.photo_s3_bucket:
            raise RuntimeError(
                "PHOTO_S3_BUCKET must be configured when PHOTO_STORAGE_BACKEND='s3'."
            )
        return S3CompatiblePhotoStorage(
            bucket=settings.photo_s3_bucket,
            region=settings.photo_s3_region,
            endpoint_url=settings.photo_s3_endpoint_url,
            access_key_id=(
                settings.photo_s3_access_key_id.get_secret_value()
                if settings.photo_s3_access_key_id
                else None
            ),
            secret_access_key=(
                settings.photo_s3_secret_access_key.get_secret_value()
                if settings.photo_s3_secret_access_key
                else None
            ),
            addressing_style=settings.photo_s3_addressing_style,
            signature_version=settings.photo_s3_signature_version,
            connect_timeout_seconds=settings.photo_s3_connect_timeout_seconds,
            read_timeout_seconds=settings.photo_s3_read_timeout_seconds,
            max_attempts=settings.photo_s3_max_attempts,
            multipart_threshold_bytes=settings.photo_s3_multipart_threshold_bytes,
        )
    return LocalPrivatePhotoStorage(Path(settings.photo_storage_local_dir))
