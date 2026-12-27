from __future__ import annotations

import io
import os
import time
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import boto3
import pytest
import redis
from fastapi.testclient import TestClient
from moto import mock_aws
from PIL import Image
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.core.container import DockerContainer
from testcontainers.core.waiting_utils import wait_for_logs

from app.core.config import Settings
from app.core.coordination import RedisCoordinationClient, RedisZipLeaseLimiter
from app.core.errors import ZipExportConcurrencyError
from app.core.security import hash_password
from app.main import create_app
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.photo_delivery.reconciliation import reconcile_tenant_photo_storage
from app.modules.photo_delivery.storage import (
    LocalPrivatePhotoStorage,
    S3CompatiblePhotoStorage,
)
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership


@pytest.fixture(scope="module")
def redis_url() -> Generator[str]:
    container = DockerContainer("redis:7-alpine").with_exposed_ports(6379)
    with container as started:
        wait_for_logs(started, "Ready to accept connections", timeout=30)
        host = started.get_container_host_ip()
        port = started.get_exposed_port(6379)
        yield f"redis://{host}:{port}/0"


def _make_sample_jpeg() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(120, 45, 90))
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _seed_photo_tenant(
    db: Session,
    *,
    name: str,
    prefix: str,
) -> tuple[Tenant, User, User, Customer]:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}

    owner = User(
        email=f"{prefix}-owner@studioflow.vn",
        full_name=f"{prefix} Owner",
        password_hash=hash_password("StudioPass123!"),
        is_active=True,
    )
    manager = User(
        email=f"{prefix}-manager@studioflow.vn",
        full_name=f"{prefix} Manager",
        password_hash=hash_password("StudioPass123!"),
        is_active=True,
    )
    db.add_all([owner, manager])
    db.flush()
    db.add_all(
        [
            TenantMembership(
                tenant_id=tenant.id,
                user_id=owner.id,
                role_id=roles[RoleCode.OWNER.value].id,
                is_active=True,
            ),
            TenantMembership(
                tenant_id=tenant.id,
                user_id=manager.id,
                role_id=roles[RoleCode.MANAGER.value].id,
                is_active=True,
            ),
        ]
    )
    customer = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Client",
        phone="0909555666",
        email=f"{prefix}-client@studioflow.vn",
    )
    db.add(customer)
    db.commit()
    return tenant, owner, manager, customer


def _build_redis_settings(
    *,
    database_url: str,
    redis_url: str,
    storage_dir: Path,
    rate_limit: int = 4,
    zip_max_concurrent: int = 2,
    zip_ttl: int = 60,
    key_prefix: str | None = None,
) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=database_url,
        JWT_SECRET_KEY=SecretStr("test-p9b-jwt-secret-key-at-least-32-chars!!"),
        PHOTO_STORAGE_BACKEND="local",
        PHOTO_STORAGE_LOCAL_DIR=str(storage_dir),
        PHOTO_PORTAL_RATE_LIMIT_PER_MINUTE=rate_limit,
        PHOTO_ZIP_MAX_CONCURRENT_JOBS=zip_max_concurrent,
        PHOTO_ZIP_LEASE_TTL_SECONDS=zip_ttl,
        REDIS_ENABLED=True,
        REDIS_URL=SecretStr(redis_url),
        REDIS_KEY_PREFIX=key_prefix or f"sf_test_{uuid4().hex[:8]}",
    )


def test_p9b_multi_worker_redis_rate_limit_and_key_privacy(
    migrated_database_url: str,
    redis_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
    tmp_path: Path,
) -> None:
    """Two API instances share one Redis rate-limit window without storing raw tokens."""
    prefix = f"sf_rl_{uuid4().hex[:8]}"
    s1 = _build_redis_settings(
        database_url=migrated_database_url,
        redis_url=redis_url,
        storage_dir=tmp_path / "storage",
        rate_limit=4,
        key_prefix=prefix,
    )
    s2 = _build_redis_settings(
        database_url=migrated_database_url,
        redis_url=redis_url,
        storage_dir=tmp_path / "storage",
        rate_limit=4,
        key_prefix=prefix,
    )

    app_worker_1 = create_app(s1)
    app_worker_2 = create_app(s2)

    secret_token_probe = "RAW_SECRET_GRANT_TOKEN_NEVER_STORE_IN_REDIS_123456"
    ip_header = {"X-Forwarded-For": "203.0.113.42"}

    with (
        TestClient(app_worker_1) as c1,
        TestClient(app_worker_2) as c2,
    ):
        # /readyz reports Redis connected & required
        ready = c1.get("/readyz")
        assert ready.status_code == 200, ready.text
        assert ready.json()["dependencies"]["redis"]["ok"] is True
        assert ready.json()["dependencies"]["redis"]["required"] is True

        # 2 attempts on worker 1 + 2 attempts on worker 2 = 4 allowed (403 invalid grant, NOT 429)
        for client in (c1, c2, c1, c2):
            resp = client.post(
                "/api/v1/portal/photo-sessions/exchange",
                headers=ip_header,
                json={"accessToken": secret_token_probe},
            )
            assert resp.status_code == 403, resp.text

        # 5th attempt on worker 1 MUST hit shared Redis 429!
        r5 = c1.post(
            "/api/v1/portal/photo-sessions/exchange",
            headers=ip_header,
            json={"accessToken": secret_token_probe},
        )
        assert r5.status_code == 429, r5.text
        assert r5.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

        # 6th attempt on worker 2 MUST also hit shared Redis 429!
        r6 = c2.post(
            "/api/v1/portal/photo-sessions/exchange",
            headers=ip_header,
            json={"accessToken": secret_token_probe},
        )
        assert r6.status_code == 429, r6.text

        # Metrics expose studioflow_redis_up=1 and rate limit denials
        metrics_txt = c1.get("/metrics").text
        assert "studioflow_redis_enabled 1" in metrics_txt
        assert "studioflow_redis_up 1" in metrics_txt
        assert 'portal_rate_limit_denied_total{bucket="portal_exchange"}' in metrics_txt

    # Verify Redis keys contain ZERO raw tokens or client IPs
    r_direct = redis.Redis.from_url(redis_url, decode_responses=True)
    keys: list[str] = list(r_direct.keys(f"{prefix}:*"))  # type: ignore[arg-type]
    assert len(keys) >= 1
    for k in keys:
        assert secret_token_probe not in k
        assert "203.0.113.42" not in k
        members = r_direct.zrange(k, 0, -1)
        for m in members:  # type: ignore[union-attr]
            assert secret_token_probe not in str(m)
    r_direct.close()
    app_worker_1.state.engine.dispose()
    app_worker_2.state.engine.dispose()


def test_p9b_distributed_zip_lease_multi_worker_and_crash_ttl_recovery(
    migrated_database_url: str,
    redis_url: str,
    tmp_path: Path,
) -> None:
    """Distributed ZIP leases enforce global cap across workers and auto-recover after crash TTL."""
    prefix = f"sf_zip_{uuid4().hex[:8]}"
    settings = _build_redis_settings(
        database_url=migrated_database_url,
        redis_url=redis_url,
        storage_dir=tmp_path / "zip_storage",
        zip_max_concurrent=2,
        zip_ttl=5,
        key_prefix=prefix,
    )
    coord_a = RedisCoordinationClient(settings)
    coord_b = RedisCoordinationClient(settings)
    limiter_a = RedisZipLeaseLimiter(coord_a, max_concurrent_jobs=2, default_ttl_seconds=5)
    limiter_b = RedisZipLeaseLimiter(coord_b, max_concurrent_jobs=2, default_ttl_seconds=5)

    try:
        # Worker A acquires 2 leases -> global cap (2) reached
        lease_1 = limiter_a.acquire_lease(ttl_seconds=5)
        lease_2 = limiter_a.acquire_lease(ttl_seconds=5)
        assert limiter_b.active_lease_count() == 2

        # Worker B cannot acquire a 3rd lease!
        with pytest.raises(ZipExportConcurrencyError):
            limiter_b.acquire_lease(ttl_seconds=5)

        # Worker A releases 1 lease -> Worker B can acquire cleanly!
        limiter_a.release_lease(lease_1)
        assert limiter_b.active_lease_count() == 1
        lease_3 = limiter_b.acquire_lease(ttl_seconds=5)
        assert limiter_a.active_lease_count() == 2

        # Release remaining leases
        limiter_a.release_lease(lease_2)
        limiter_b.release_lease(lease_3)
        assert limiter_a.active_lease_count() == 0

        # Crash simulation: Worker A acquires 2 leases with 1-second TTL and NEVER releases them
        limiter_a.acquire_lease(ttl_seconds=1)
        limiter_a.acquire_lease(ttl_seconds=1)
        with pytest.raises(ZipExportConcurrencyError):
            limiter_b.acquire_lease(ttl_seconds=1)

        # Wait past TTL -> expired leases are automatically reaped -> zero permanent leak!
        time.sleep(1.25)
        recovered = limiter_b.acquire_lease(ttl_seconds=5)
        assert limiter_b.active_lease_count() == 1
        limiter_b.release_lease(recovered)
        assert limiter_b.active_lease_count() == 0
    finally:
        coord_a.close()
        coord_b.close()


def test_p9b_redis_outage_fails_closed_on_sensitive_exchange_and_readiness(
    migrated_database_url: str,
    tmp_path: Path,
) -> None:
    """When REDIS_ENABLED=true and Redis is down, /readyz=503 and portal exchange fails closed."""
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr("test-p9b-down-jwt-secret-at-least-32-chars!"),
        PHOTO_STORAGE_BACKEND="local",
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "outage_storage"),
        REDIS_ENABLED=True,
        REDIS_URL=SecretStr("redis://127.0.0.1:1/0"),  # guaranteed unreachable
        REDIS_CONNECT_TIMEOUT_SECONDS=0.3,
        REDIS_OPERATION_TIMEOUT_SECONDS=0.3,
    )
    app_down = create_app(settings)
    with TestClient(app_down) as client:
        ready = client.get("/readyz")
        assert ready.status_code == 503
        assert ready.json()["dependencies"]["redis"]["ok"] is False

        exchange = client.post(
            "/api/v1/portal/photo-sessions/exchange",
            json={"accessToken": "some-token-value-1234567890"},
        )
        assert exchange.status_code == 503
        assert exchange.json()["error"]["code"] == "COORDINATION_UNAVAILABLE"

        metrics_txt = client.get("/metrics").text
        assert "studioflow_redis_enabled 1" in metrics_txt
        assert "studioflow_redis_up 0" in metrics_txt
        assert "coordination_redis_error_total" in metrics_txt
    app_down.state.engine.dispose()


def test_p9b_storage_reconciliation_report_only_grace_period_isolation_and_opt_in_delete(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
    tmp_path: Path,
) -> None:
    """Verify report-only default, grace period, tenant isolation, RBAC, and opt-in cleanup."""
    storage_dir = tmp_path / "reconcile_store"
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr("test-p9b-reconcile-jwt-secret-32-chars!!"),
        PHOTO_STORAGE_BACKEND="local",
        PHOTO_STORAGE_LOCAL_DIR=str(storage_dir),
        PHOTO_RECONCILE_GRACE_PERIOD_SECONDS=3600,
    )
    app_inst = create_app(settings)

    with db_session_factory() as db:
        tenant_a, _owner_a, _manager_a, cust_a = _seed_photo_tenant(
            db, name="Studio Rec A", prefix="p9b-ra"
        )
        tenant_b, _owner_b, _, _ = _seed_photo_tenant(db, name="Studio Rec B", prefix="p9b-rb")
        tid_a, tid_b = tenant_a.id, tenant_b.id
        cid_a = cust_a.id

    with TestClient(app_inst) as client:
        tok_owner_a = client.post(
            "/api/v1/auth/login",
            json={"email": "p9b-ra-owner@studioflow.vn", "password": "StudioPass123!"},
        ).json()["accessToken"]
        tok_mgr_a = client.post(
            "/api/v1/auth/login",
            json={"email": "p9b-ra-manager@studioflow.vn", "password": "StudioPass123!"},
        ).json()["accessToken"]

        h_owner_a = {"Authorization": f"Bearer {tok_owner_a}", "X-Tenant-Id": str(tid_a)}
        h_mgr_a = {"Authorization": f"Bearer {tok_mgr_a}", "X-Tenant-Id": str(tid_a)}

        # Non-owner (Manager) is rejected (403)
        assert (
            client.post("/api/v1/photo-albums/reconcile-storage", headers=h_mgr_a, json={})
            .status_code
            == 403
        )

        # Create album + upload 1 valid photo for Tenant A
        album = client.post(
            "/api/v1/photo-albums",
            headers=h_owner_a,
            json={"customerId": str(cid_a), "title": "Reconcile Album"},
        ).json()
        asset = client.post(
            f"/api/v1/photo-albums/{album['id']}/assets",
            headers=h_owner_a,
            files={"file": ("bride.jpg", _make_sample_jpeg(), "image/jpeg")},
        ).json()
        assert asset["id"]

        # Inject 3 synthetic storage anomalies:
        # 1. Aged orphan in Tenant A (older than 1 hour)
        aged_orphan = f"tenants/{tid_a}/albums/{album['id']}/original/{uuid4()}.jpg"
        # 2. Fresh orphan in Tenant A (within grace period — must NOT be deleted!)
        fresh_orphan = f"tenants/{tid_a}/albums/{album['id']}/original/{uuid4()}.jpg"
        # 3. Aged orphan in Tenant B (MUST NEVER be seen or deleted by Tenant A!)
        tenant_b_orphan = f"tenants/{tid_b}/albums/{uuid4()}/original/{uuid4()}.jpg"

        storage = LocalPrivatePhotoStorage(storage_dir)
        for key in (aged_orphan, fresh_orphan, tenant_b_orphan):
            storage.put_bytes(key, b"orphan-bytes", content_type="image/jpeg")

        old_ts = (datetime.now(UTC) - timedelta(hours=3)).timestamp()
        os.utime(storage_dir / aged_orphan, (old_ts, old_ts))
        os.utime(storage_dir / tenant_b_orphan, (old_ts, old_ts))

        # Step 1: Default call is report-only (dryRun=True) -> deletes NOTHING
        dry_resp = client.post(
            "/api/v1/photo-albums/reconcile-storage",
            headers=h_owner_a,
            json={"gracePeriodSeconds": 3600},
        )
        assert dry_resp.status_code == 200, dry_resp.text
        dry = dry_resp.json()
        assert dry["dryRun"] is True
        assert dry["orphanStorageObjects"] == [aged_orphan]
        assert dry["gracePeriodSkippedObjects"] == [fresh_orphan]
        assert dry["deletedOrphanObjects"] == []
        assert tenant_b_orphan not in dry["orphanStorageObjects"]
        assert storage.exists(aged_orphan) is True
        assert storage.exists(fresh_orphan) is True
        assert storage.exists(tenant_b_orphan) is True

        # Step 2: dryRun=False WITHOUT confirmDeleteOrphans=True STILL deletes NOTHING!
        unconfirmed = client.post(
            "/api/v1/photo-albums/reconcile-storage",
            headers=h_owner_a,
            json={"dryRun": False, "confirmDeleteOrphans": False, "gracePeriodSeconds": 3600},
        ).json()
        assert unconfirmed["deletedOrphanObjects"] == []
        assert storage.exists(aged_orphan) is True

        # Step 3: Explicit opt-in deletes ONLY Tenant A's aged orphan!
        cleanup = client.post(
            "/api/v1/photo-albums/reconcile-storage",
            headers=h_owner_a,
            json={"dryRun": False, "confirmDeleteOrphans": True, "gracePeriodSeconds": 3600},
        ).json()
        assert cleanup["deletedOrphanObjects"] == [aged_orphan]
        assert storage.exists(aged_orphan) is False
        assert storage.exists(fresh_orphan) is True  # protected by grace period!
        assert storage.exists(tenant_b_orphan) is True  # cross-tenant untouched!

        # Active DB customer thumbnail & original remain completely intact!
        preview = client.get(
            f"/api/v1/photo-albums/{album['id']}/assets/{asset['id']}/thumbnail",
            headers=h_owner_a,
        )
        assert preview.status_code == 200
        assert len(preview.content) > 0

        # Step 4: Idempotent re-run reports 0 aged orphans and deletes 0!
        rerun = client.post(
            "/api/v1/photo-albums/reconcile-storage",
            headers=h_owner_a,
            json={"dryRun": False, "confirmDeleteOrphans": True, "gracePeriodSeconds": 3600},
        ).json()
        assert rerun["orphanStorageObjects"] == []
        assert rerun["deletedOrphanObjects"] == []

    app_inst.state.engine.dispose()


def test_p9b_s3_reconciliation_detects_and_aborts_stale_multipart_uploads(
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Verify S3CompatiblePhotoStorage reconciliation detects and aborts stale multipart uploads."""
    with mock_aws():
        s3_client = boto3.client("s3", region_name="us-east-1")
        s3_client.create_bucket(Bucket="studioflow-p9b-test")

        s3_storage = S3CompatiblePhotoStorage(
            bucket="studioflow-p9b-test",
            region="us-east-1",
            access_key_id="testing",
            secret_access_key="testing",
        )

        with db_session_factory() as db:
            tenant, owner, _, _ = _seed_photo_tenant(db, name="S3 Rec Studio", prefix="p9b-s3")
            ctx = TenantContext(
                tenant_id=tenant.id,
                user_id=owner.id,
                membership_id=uuid4(),
                role_code=RoleCode.OWNER,
                permissions=frozenset(),
            )
            stale_key = f"tenants/{tenant.id}/albums/{uuid4()}/original/{uuid4()}.jpg"
            s3_client.create_multipart_upload(Bucket="studioflow-p9b-test", Key=stale_key)

            # Report-only detects stale multipart upload (using future now_override past grace)
            future_now = datetime.now(UTC) + timedelta(hours=2)
            dry = reconcile_tenant_photo_storage(
                db,
                ctx,
                storage=s3_storage,
                dry_run=True,
                grace_period_seconds=3600,
                now_override=future_now,
            )
            assert dry.stale_multipart_upload_keys == [stale_key]
            assert dry.aborted_multipart_uploads == 0

            # Explicit cleanup aborts it
            cleaned = reconcile_tenant_photo_storage(
                db,
                ctx,
                storage=s3_storage,
                dry_run=False,
                confirm_delete_orphans=True,
                grace_period_seconds=3600,
                now_override=future_now,
            )
            assert cleaned.aborted_multipart_uploads == 1
            assert s3_storage.list_multipart_uploads(f"tenants/{tenant.id}/") == []
