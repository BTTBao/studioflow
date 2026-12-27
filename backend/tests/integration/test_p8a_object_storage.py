import io
import socket
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import boto3
import httpx
import pytest
from moto.server import ThreadedMotoServer
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import (
    InvalidImageUploadError,
    ResourceNotFoundError,
    StorageBackendError,
)
from app.modules.photo_delivery.models import PhotoAsset
from app.modules.photo_delivery.storage import (
    LocalPrivatePhotoStorage,
    PhotoStorageAdapter,
    S3CompatiblePhotoStorage,
    build_tenant_object_key,
    create_photo_storage,
)
from app.modules.rbac.constants import RoleCode
from tests.conftest import TEST_JWT_SECRET, _run_uvicorn_server
from tests.integration.test_p7b_photo_delivery import _login, _seed_photo_studio

MOTO_BUCKET = "studioflow-private-photos-test"
MOTO_ACCESS_KEY = "test-r2-access-key"
MOTO_SECRET_KEY = "test-r2-secret-key"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _synthetic_jpeg() -> bytes:
    img = Image.new("RGB", (640, 480), color=(90, 140, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@pytest.fixture(scope="module")
def moto_s3_endpoint() -> Iterator[str]:
    """Start an isolated local S3-compatible HTTP emulator (no cloud credentials needed)."""
    port = _free_port()
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=port, verbose=False)
    server.start()
    endpoint = f"http://127.0.0.1:{port}"
    try:
        s3 = boto3.client(
            "s3",
            endpoint_url=endpoint,
            region_name="us-east-1",
            aws_access_key_id=MOTO_ACCESS_KEY,
            aws_secret_access_key=MOTO_SECRET_KEY,
        )
        s3.create_bucket(Bucket=MOTO_BUCKET)
        yield endpoint
    finally:
        server.stop()


@pytest.fixture(scope="module")
def s3_presigned_server_url(
    migrated_database_url: str,
    moto_s3_endpoint: str,
) -> Iterator[str]:
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PHOTO_STORAGE_BACKEND="s3",
        PHOTO_S3_ENDPOINT_URL=moto_s3_endpoint,
        PHOTO_S3_BUCKET=MOTO_BUCKET,
        PHOTO_S3_REGION="us-east-1",
        PHOTO_S3_ACCESS_KEY_ID=SecretStr(MOTO_ACCESS_KEY),
        PHOTO_S3_SECRET_ACCESS_KEY=SecretStr(MOTO_SECRET_KEY),
        PHOTO_S3_ADDRESSING_STYLE="path",
        PHOTO_PORTAL_DOWNLOAD_MODE="presigned",
        PHOTO_PRESIGNED_URL_TTL_SECONDS=60,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def _assert_adapter_contract(adapter: PhotoStorageAdapter) -> None:
    tid = uuid4()
    aid = uuid4()
    pid = uuid4()
    key = build_tenant_object_key(
        tenant_id=tid, album_id=aid, variant="original", asset_id=pid, extension="jpg"
    )
    payload = b"studioflow-private-photo-bytes-1234567890"

    assert adapter.exists(key) is False
    with pytest.raises(ResourceNotFoundError):
        adapter.get_bytes(key)

    adapter.put_bytes(key, payload, content_type="image/jpeg")
    assert adapter.exists(key) is True
    assert adapter.get_bytes(key) == payload
    assert b"".join(adapter.open_stream(key, chunk_size=7)) == payload

    ok, _ = adapter.health_check()
    assert ok is True

    # Traversal keys rejected
    with pytest.raises(InvalidImageUploadError):
        adapter.put_bytes("../escape.jpg", b"x", content_type="image/jpeg")

    adapter.delete(key)
    assert adapter.exists(key) is False
    # Idempotent delete on missing key does not raise
    adapter.delete(key)


def test_storage_adapter_contract_local_and_s3_emulator(
    tmp_path: Path,
    moto_s3_endpoint: str,
) -> None:
    local = LocalPrivatePhotoStorage(tmp_path / "local_contract")
    assert local.backend_name == "local"
    _assert_adapter_contract(local)

    s3 = S3CompatiblePhotoStorage(
        bucket=MOTO_BUCKET,
        region="us-east-1",
        endpoint_url=moto_s3_endpoint,
        access_key_id=MOTO_ACCESS_KEY,
        secret_access_key=MOTO_SECRET_KEY,
        addressing_style="path",
    )
    assert s3.backend_name == "s3"
    _assert_adapter_contract(s3)

    # Multipart upload round trip (> 5 MiB)
    large_key = build_tenant_object_key(
        tenant_id=uuid4(),
        album_id=uuid4(),
        variant="original",
        asset_id=uuid4(),
        extension="jpg",
    )
    large_payload = b"A" * (5 * 1024 * 1024 + 4096)
    s3.put_bytes(large_key, large_payload, content_type="image/jpeg")
    assert s3.get_bytes(large_key) == large_payload
    s3.delete(large_key)

    # Non-existent bucket / unreachable endpoint maps cleanly to StorageBackendError
    bad_bucket = S3CompatiblePhotoStorage(
        bucket="does-not-exist-bucket-xyz",
        region="us-east-1",
        endpoint_url=moto_s3_endpoint,
        access_key_id="bad-key",
        secret_access_key="bad-secret",
        max_attempts=1,
    )
    ok, _ = bad_bucket.health_check()
    assert ok is False
    with pytest.raises(StorageBackendError):
        bad_bucket.put_bytes(large_key, b"data", content_type="image/jpeg")


def test_s3_end_to_end_upload_presigned_download_revocation_and_interrupted_cleanup(
    s3_presigned_server_url: str,
    moto_s3_endpoint: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, cust_a, emails_a = _seed_photo_studio(
            db, prefix="s3-a", brand_name="Cloud Studio A", primary_color="#1d4ed8"
        )
        tenant_b, cust_b, emails_b = _seed_photo_studio(
            db, prefix="s3-b", brand_name="Cloud Studio B", primary_color="#065f46"
        )

    orig_bytes = _synthetic_jpeg()
    with httpx.Client(base_url=s3_presigned_server_url, timeout=15.0) as client:
        owner_a = _login(client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        owner_b = _login(client, email=emails_b[RoleCode.OWNER], tenant_id=tenant_b)

        r_alb = client.post(
            "/api/v1/photo-albums",
            headers=owner_a,
            json={"customerId": str(cust_a), "title": "R2 Private Delivery"},
        )
        assert r_alb.status_code == 201
        album_a_id = r_alb.json()["id"]

        r_up = client.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=owner_a,
            files={"file": ("r2_shot.jpg", orig_bytes, "image/jpeg")},
        )
        assert r_up.status_code == 201, r_up.text
        asset_id = r_up.json()["id"]

        assert (
            client.post(f"/api/v1/photo-albums/{album_a_id}/publish", headers=owner_a).status_code
            == 200
        )
        r_link = client.post(
            f"/api/v1/photo-albums/{album_a_id}/access-links",
            headers=owner_a,
            json={"expiresInHours": 24, "allowDownload": True},
        )
        assert r_link.status_code == 201
        raw_token = r_link.json()["accessToken"]
        grant_id = r_link.json()["grant"]["id"]

        # Create Beta album for cross-tenant test
        r_alb_b = client.post(
            "/api/v1/photo-albums",
            headers=owner_b,
            json={"customerId": str(cust_b), "title": "Beta S3 Album"},
        )
        album_b_id = r_alb_b.json()["id"]

    # Verify private object stored in Moto S3 with tenant-scoped key & private Cache-Control
    with db_session_factory() as db:
        asset_row = db.scalar(select(PhotoAsset).where(PhotoAsset.id == UUID(asset_id)))
        assert asset_row is not None
        assert asset_row.original_storage_key.startswith(f"tenants/{tenant_a}/albums/{album_a_id}/")
        s3_raw = boto3.client(
            "s3",
            endpoint_url=moto_s3_endpoint,
            region_name="us-east-1",
            aws_access_key_id=MOTO_ACCESS_KEY,
            aws_secret_access_key=MOTO_SECRET_KEY,
        )
        head = s3_raw.head_object(Bucket=MOTO_BUCKET, Key=asset_row.original_storage_key)
        assert head["CacheControl"] == "private, no-store, max-age=0"

    # Customer exchanges token & requests presigned download URL
    with httpx.Client(base_url=s3_presigned_server_url, timeout=15.0) as cust:
        assert (
            cust.post(
                "/api/v1/portal/photo-sessions/exchange",
                json={"accessToken": raw_token},
            ).status_code
            == 200
        )

        # Cross-tenant album blocked (403)
        assert (
            cust.get(
                f"/api/v1/portal/albums/{album_b_id}/assets/{asset_id}/download-link"
            ).status_code
            == 403
        )

        # Authorized presigned link issued with short TTL and explicit revocation caveat
        r_dl_link = cust.get(
            f"/api/v1/portal/albums/{album_a_id}/assets/{asset_id}/download-link"
        )
        assert r_dl_link.status_code == 200, r_dl_link.text
        desc = r_dl_link.json()
        assert desc["mode"] == "presigned"
        assert desc["expiresInSeconds"] == 60
        assert desc["immediateRevocationGuaranteed"] is False
        assert "X-Amz-Signature=" in desc["url"]

        # Fetching the short-lived presigned URL directly from S3 returns exact original bytes
        r_s3_dl = httpx.get(desc["url"], timeout=10.0)
        assert r_s3_dl.status_code == 200
        assert r_s3_dl.content == orig_bytes

        # Revoke grant -> requesting a new download-link or proxy download is immediately denied!
        with httpx.Client(base_url=s3_presigned_server_url, timeout=15.0) as st:
            owner_h = _login(st, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
            assert (
                st.post(
                    f"/api/v1/photo-albums/{album_a_id}/access-links/{grant_id}/revoke",
                    headers=owner_h,
                ).status_code
                == 200
            )
        assert (
            cust.get(
                f"/api/v1/portal/albums/{album_a_id}/assets/{asset_id}/download-link"
            ).status_code
            == 403
        )
        assert (
            cust.get(
                f"/api/v1/portal/albums/{album_a_id}/assets/{asset_id}/download"
            ).status_code
            == 403
        )

    # Interrupted upload cleanup: if DB commit fails after S3 puts, orphan objects MUST be deleted!
    storage = create_photo_storage(
        Settings(
            PHOTO_STORAGE_BACKEND="s3",
            PHOTO_S3_ENDPOINT_URL=moto_s3_endpoint,
            PHOTO_S3_BUCKET=MOTO_BUCKET,
            PHOTO_S3_REGION="us-east-1",
            PHOTO_S3_ACCESS_KEY_ID=SecretStr(MOTO_ACCESS_KEY),
            PHOTO_S3_SECRET_ACCESS_KEY=SecretStr(MOTO_SECRET_KEY),
        )
    )
    s3_raw = boto3.client(
        "s3",
        endpoint_url=moto_s3_endpoint,
        region_name="us-east-1",
        aws_access_key_id=MOTO_ACCESS_KEY,
        aws_secret_access_key=MOTO_SECRET_KEY,
    )
    before_keys = {
        obj["Key"] for obj in s3_raw.list_objects_v2(Bucket=MOTO_BUCKET).get("Contents", [])
    }

    with db_session_factory() as db:
        from app.modules.photo_delivery.service import upload_photo_asset
        from app.modules.rbac.constants import PermissionCode
        from app.modules.tenancy.context import TenantContext

        owner_uid = db.scalar(select(PhotoAsset.uploaded_by_user_id).limit(1))
        assert owner_uid is not None
        ctx = TenantContext(
            tenant_id=tenant_a,
            user_id=owner_uid,
            membership_id=uuid4(),
            role_code=RoleCode.OWNER,
            permissions=frozenset({PermissionCode.PHOTO_ALBUM_WRITE}),
        )
        with (
            patch.object(db, "commit", side_effect=RuntimeError("Simulated DB crash")),
            pytest.raises(RuntimeError, match="Simulated DB crash"),
        ):
            upload_photo_asset(
                db,
                ctx,
                album_id=UUID(album_a_id),
                raw_bytes=orig_bytes,
                original_filename="orphan_test.jpg",
                is_customer_visible=True,
                allow_download=True,
                storage=storage,
                settings=Settings(),
            )

    after_keys = {
        obj["Key"] for obj in s3_raw.list_objects_v2(Bucket=MOTO_BUCKET).get("Contents", [])
    }
    assert after_keys == before_keys
