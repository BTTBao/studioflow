from __future__ import annotations

import io
import shutil
import subprocess
import time
from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import boto3
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from moto import mock_aws
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.core.container import DockerContainer
from testcontainers.core.waiting_utils import wait_for_logs

from app.core.config import Settings
from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership


@pytest.fixture(scope="module")
def staging_redis_url() -> Generator[str]:
    container = DockerContainer("redis:7-alpine").with_exposed_ports(6379)
    with container as started:
        wait_for_logs(started, "Ready to accept connections", timeout=30)
        host = started.get_container_host_ip()
        port = started.get_exposed_port(6379)
        yield f"redis://{host}:{port}/0"


def _sample_jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(30, 140, 200)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _run_docker(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        check=check,
        timeout=90,
    )


def _wait_pg_ready(
    container_name: str,
    *,
    db_name: str = "studioflow_pitr",
    user: str = "postgres",
    timeout_s: float = 45.0,
) -> int:
    """Wait until PostgreSQL accepts real TCP queries (after initdb temporary server restart)."""
    deadline = time.monotonic() + timeout_s
    port = _get_published_port(container_name)
    probe_url = f"postgresql+psycopg://{user}:pitr_test_pw@127.0.0.1:{port}/{db_name}"
    while time.monotonic() < deadline:
        # Check TCP inside container (initdb temp server does NOT listen on 127.0.0.1!)
        ready = _run_docker(
            [
                "exec",
                container_name,
                "pg_isready",
                "-h",
                "127.0.0.1",
                "-p",
                "5432",
                "-U",
                user,
                "-d",
                db_name,
            ],
            check=False,
        )
        if ready.returncode == 0:
            probe_engine = create_engine(probe_url, future=True)
            try:
                with probe_engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                return port
            except Exception:
                pass
            finally:
                probe_engine.dispose()
        time.sleep(0.5)
    raise RuntimeError(f"PostgreSQL container {container_name} did not become TCP-ready in time.")


def _get_published_port(container_name: str, container_port: int = 5432) -> int:
    out = _run_docker(["port", container_name, f"{container_port}/tcp"]).stdout.strip()
    # Example output: "0.0.0.0:55123\n[::]:55123"
    first_line = out.splitlines()[0].strip()
    return int(first_line.rsplit(":", 1)[-1])


def test_p9c_isolated_postgres_wal_archiving_and_pitr_drill() -> None:
    """Real physical PITR drill in isolated postgres:16-alpine containers (NOT logical pg_dump).

    Proves:
    1. WAL archiving (`wal_level=replica`, `archive_mode=on`, `archive_command`).
    2. Physical base backup via `pg_basebackup`.
    3. Post-backup committed row `T1_BEFORE_ACCIDENT` is recovered via WAL replay.
    4. Post-target accidental row `T2_AFTER_ACCIDENT` is excluded at `recovery_target_time`.
    5. Alembic revision head and financial immutability triggers remain intact post-recovery.
    """
    if not shutil.which("docker"):
        pytest.skip("Docker CLI is required for isolated PostgreSQL PITR drill.")

    suffix = uuid4().hex[:8]
    wal_vol = f"sf_pitr_wal_{suffix}"
    base_vol = f"sf_pitr_base_{suffix}"
    primary_name = f"sf_pitr_primary_{suffix}"
    recovery_name = f"sf_pitr_recovery_{suffix}"

    try:
        _run_docker(["volume", "create", wal_vol])
        _run_docker(["volume", "create", base_vol])

        # Prepare ownership on ephemeral volumes for postgres UID (70 in postgres:16-alpine)
        _run_docker(
            [
                "run",
                "--rm",
                "-v",
                f"{wal_vol}:/wal_archive",
                "-v",
                f"{base_vol}:/basebackup",
                "postgres:16-alpine",
                "sh",
                "-c",
                "chown -R postgres:postgres /wal_archive /basebackup && chmod 700 /wal_archive",
            ]
        )

        # 1. Start primary PostgreSQL 16 with WAL archiving enabled
        _run_docker(
            [
                "run",
                "-d",
                "--name",
                primary_name,
                "-e",
                "POSTGRES_PASSWORD=pitr_test_pw",
                "-e",
                "POSTGRES_DB=studioflow_pitr",
                "-p",
                "127.0.0.1::5432",
                "-v",
                f"{wal_vol}:/wal_archive",
                "-v",
                f"{base_vol}:/basebackup",
                "postgres:16-alpine",
                "-c",
                "wal_level=replica",
                "-c",
                "archive_mode=on",
                "-c",
                "archive_command=cp %p /wal_archive/%f",
                "-c",
                "max_wal_senders=4",
            ]
        )
        primary_port = _wait_pg_ready(primary_name)
        primary_url = (
            f"postgresql+psycopg://postgres:pitr_test_pw@127.0.0.1:{primary_port}/studioflow_pitr"
        )

        # 2. Apply full Alembic migrations 0001..head on primary
        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", primary_url)
        command.upgrade(cfg, "head")

        # 3. Seed T0 baseline row
        engine = create_engine(primary_url, future=True)
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, :name)"),
                {"id": str(uuid4()), "name": "T0_BASELINE_STUDIO"},
            )

        # 4. Take physical base backup using pg_basebackup (tar + gzip)
        _run_docker(
            [
                "exec",
                "-u",
                "postgres",
                primary_name,
                "pg_basebackup",
                "-U",
                "postgres",
                "-D",
                "/basebackup/backup",
                "-Ft",
                "-z",
                "-X",
                "none",
                "-c",
                "fast",
            ]
        )

        # 5. Insert post-backup row T1_BEFORE_ACCIDENT (only exists in WAL, NOT in base backup!)
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, :name)"),
                {"id": str(uuid4()), "name": "T1_BEFORE_ACCIDENT"},
            )

        time.sleep(1.1)
        # 6. Capture recovery target timestamp AFTER T1 and BEFORE T2
        with engine.connect() as conn:
            target_time = str(
                conn.execute(
                    text(
                        "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', "
                        "'YYYY-MM-DD HH24:MI:SS.US+00')"
                    )
                ).scalar_one()
            )
        time.sleep(1.1)

        # 7. Insert accidental row T2_AFTER_ACCIDENT and force WAL switch so archive receives it
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, :name)"),
                {"id": str(uuid4()), "name": "T2_AFTER_ACCIDENT"},
            )
            conn.execute(text("SELECT pg_switch_wal()"))
        engine.dispose()

        # Wait briefly for archive_command to flush WAL segment to /wal_archive
        time.sleep(1.5)
        wal_files = _run_docker(
            ["exec", primary_name, "sh", "-c", "ls -1 /wal_archive | wc -l"]
        ).stdout.strip()
        assert int(wal_files) >= 1, "Expected at least 1 archived WAL segment."

        # Stop primary cleanly (forces final WAL archive of active segment)
        _run_docker(["stop", primary_name])

        # 8. Start isolated recovery PostgreSQL 16 container replaying WAL up to target_time
        recovery_script = (
            "set -e; "
            "rm -rf /var/lib/postgresql/pitr_data && mkdir -p /var/lib/postgresql/pitr_data; "
            "tar -xzf /basebackup/backup/base.tar.gz -C /var/lib/postgresql/pitr_data; "
            "touch /var/lib/postgresql/pitr_data/recovery.signal; "
            "cat >> /var/lib/postgresql/pitr_data/postgresql.auto.conf <<'EOF'\n"
            "restore_command = 'cp /wal_archive/%f %p'\n"
            f"recovery_target_time = '{target_time}'\n"
            "recovery_target_inclusive = true\n"
            "recovery_target_action = 'promote'\n"
            "EOF\n"
            "chown -R postgres:postgres /var/lib/postgresql/pitr_data; "
            "chmod 700 /var/lib/postgresql/pitr_data; "
            "exec su-exec postgres postgres -D /var/lib/postgresql/pitr_data "
            "-c listen_addresses='*' -c archive_mode=off"
        )
        _run_docker(
            [
                "run",
                "-d",
                "--name",
                recovery_name,
                "-p",
                "127.0.0.1::5432",
                "-v",
                f"{wal_vol}:/wal_archive:ro",
                "-v",
                f"{base_vol}:/basebackup:ro",
                "--entrypoint",
                "sh",
                "postgres:16-alpine",
                "-c",
                recovery_script,
            ]
        )
        rec_port = _wait_pg_ready(recovery_name)

        # Wait until recovery promotes out of read-only standby mode
        rec_url = (
            f"postgresql+psycopg://postgres:pitr_test_pw@127.0.0.1:{rec_port}/studioflow_pitr"
        )
        rec_engine = create_engine(rec_url, future=True)
        promoted = False
        for _ in range(30):
            with rec_engine.connect() as conn:
                in_recovery = bool(conn.execute(text("SELECT pg_is_in_recovery()")).scalar_one())
            if not in_recovery:
                promoted = True
                break
            time.sleep(0.5)
        assert promoted, "PITR recovery container did not promote cleanly."

        # 9. Verify exact Point-in-Time state!
        with rec_engine.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert rev == EXPECTED_ALEMBIC_HEAD

            tenant_names = set(conn.execute(text("SELECT name FROM tenants")).scalars().all())
            assert "T0_BASELINE_STUDIO" in tenant_names
            assert "T1_BEFORE_ACCIDENT" in tenant_names
            assert "T2_AFTER_ACCIDENT" not in tenant_names

            # Confirm ledger immutability trigger is still installed after physical PITR
            trigger_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_trigger "
                    "WHERE tgname LIKE '%financial_journal%'"
                )
            ).scalar_one()
            assert int(trigger_count) >= 1

        rec_engine.dispose()
    finally:
        _run_docker(["rm", "-f", primary_name], check=False)
        _run_docker(["rm", "-f", recovery_name], check=False)
        _run_docker(["volume", "rm", "-f", wal_vol, base_vol], check=False)


def test_p9c_automated_staging_readiness_smoke_suite(
    migrated_database_url: str,
    staging_redis_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
    tmp_path: Path,
) -> None:
    """End-to-end staging smoke suite against isolated Postgres 16 + Redis 7 + Moto S3."""
    _ = tmp_path
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="studioflow-staging-smoke")

        settings = Settings(
            APP_ENV="staging",
            DATABASE_URL=migrated_database_url,
            JWT_SECRET_KEY=SecretStr("staging-smoke-jwt-secret-key-at-least-32-chars!!"),
            AUTH_COOKIE_SECURE=False,  # TestClient runs over HTTP
            REDIS_ENABLED=True,
            REDIS_URL=SecretStr(staging_redis_url),
            REDIS_KEY_PREFIX=f"sf_smoke_{uuid4().hex[:8]}",
            PHOTO_STORAGE_BACKEND="s3",
            PHOTO_S3_BUCKET="studioflow-staging-smoke",
            PHOTO_S3_REGION="us-east-1",
            PHOTO_S3_ACCESS_KEY_ID=SecretStr("testing"),
            PHOTO_S3_SECRET_ACCESS_KEY=SecretStr("testing"),
            METRICS_BEARER_TOKEN=SecretStr("staging-metrics-bearer-secret-token"),
            RENTAL_CONFIRMATION_POLICY_APPROVED=False,
            RENTAL_SANDBOX_CONFIRMATION_ENABLED=False,
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=False,
        )
        staging_app = create_app(settings)

        # Seed tenant, owner, customer
        with db_session_factory() as db:
            tenant = Tenant(name="Staging Smoke Studio")
            db.add(tenant)
            db.flush()
            owner_role = db.query(Role).filter_by(code=RoleCode.OWNER.value).one()
            owner = User(
                email="smoke-owner@studioflow.vn",
                full_name="Smoke Owner",
                password_hash=hash_password("StudioPass123!"),
                is_active=True,
            )
            db.add(owner)
            db.flush()
            db.add(
                TenantMembership(
                    tenant_id=tenant.id,
                    user_id=owner.id,
                    role_id=owner_role.id,
                    is_active=True,
                )
            )
            customer = Customer(
                tenant_id=tenant.id,
                full_name="Smoke Customer",
                phone="0909000111",
                email="smoke-customer@studioflow.vn",
            )
            db.add(customer)
            db.commit()
            tenant_id = tenant.id
            customer_id = customer.id

        with TestClient(staging_app) as client:
            # 1. /livez & /readyz (PostgreSQL + head 0019 + Redis + Private S3)
            assert client.get("/livez").status_code == 200
            ready = client.get("/readyz")
            assert ready.status_code == 200, ready.text
            deps = ready.json()["dependencies"]
            assert deps["postgres"]["ok"] is True
            assert deps["postgres"]["migrationUpToDate"] is True
            assert deps["redis"]["ok"] is True
            assert deps["photoStorage"]["ok"] is True
            assert deps["photoStorage"]["backend"] == "s3"

            # 2. Restricted /metrics requires METRICS_BEARER_TOKEN
            assert client.get("/metrics").status_code == 401
            m_ok = client.get(
                "/metrics",
                headers={"Authorization": "Bearer staging-metrics-bearer-secret-token"},
            )
            assert m_ok.status_code == 200
            assert 'studioflow_photo_storage_up{backend="s3"} 1' in m_ok.text
            assert "studioflow_redis_up 1" in m_ok.text

            # 3. Auth login
            login = client.post(
                "/api/v1/auth/login",
                json={"email": "smoke-owner@studioflow.vn", "password": "StudioPass123!"},
            )
            assert login.status_code == 200
            headers = {
                "Authorization": f"Bearer {login.json()['accessToken']}",
                "X-Tenant-Id": str(tenant_id),
            }

            # 4. Studio Booking full lifecycle
            room = client.post(
                "/api/v1/studio/resources",
                headers=headers,
                json={"resourceType": "studio_room", "code": "SMK-RM", "name": "Smoke Studio"},
            ).json()
            booking = client.post(
                "/api/v1/studio/bookings",
                headers=headers,
                json={
                    "customerId": str(customer_id),
                    "bookingCode": "SB-SMK-1",
                    "sessionType": "Smoke Shoot",
                    "startsAt": "2027-04-01T09:00:00+07:00",
                    "endsAt": "2027-04-01T11:00:00+07:00",
                    "assignments": [{"resourceId": room["id"]}],
                },
            ).json()
            conf = client.post(
                f"/api/v1/studio/bookings/{booking['id']}/confirm",
                headers=headers,
                json={"expectedVersion": 1},
            )
            assert conf.status_code == 200
            comp = client.post(
                f"/api/v1/studio/bookings/{booking['id']}/complete",
                headers=headers,
                json={"expectedVersion": 2},
            )
            assert comp.status_code == 200
            assert comp.json()["status"] == "completed"

            # 5. Photo Delivery on Private S3 + Portal + Favorites + Bounded ZIP
            album = client.post(
                "/api/v1/photo-albums",
                headers=headers,
                json={"customerId": str(customer_id), "title": "Smoke S3 Album"},
            ).json()
            asset = client.post(
                f"/api/v1/photo-albums/{album['id']}/assets",
                headers=headers,
                files={"file": ("smoke.jpg", _sample_jpeg(), "image/jpeg")},
            ).json()
            assert (
                client.post(f"/api/v1/photo-albums/{album['id']}/publish", headers=headers)
                .status_code
                == 200
            )
            link = client.post(
                f"/api/v1/photo-albums/{album['id']}/access-links",
                headers=headers,
                json={"label": "Smoke Link", "expiresInHours": 24, "allowDownload": True},
            ).json()

            exch = client.post(
                "/api/v1/portal/photo-sessions/exchange",
                json={"accessToken": link["accessToken"]},
            )
            assert exch.status_code == 200
            fav = client.put(
                f"/api/v1/portal/albums/{album['id']}/assets/{asset['id']}/favorite"
            )
            assert fav.status_code == 200
            zip_res = client.post(
                f"/api/v1/portal/albums/{album['id']}/download-zip",
                json={"mode": "favorites"},
            )
            assert zip_res.status_code == 200
            assert zip_res.content[:2] == b"PK"

            # 6. DressRent rental draft & financial safety gate remains CLOSED!
            order = client.post(
                "/api/v1/rental-orders",
                headers=headers,
                json={
                    "customerId": str(customer_id),
                    "orderCode": "ORD-SMK-1",
                    "startsAt": "2027-04-02T09:00:00+07:00",
                    "endsAt": "2027-04-04T09:00:00+07:00",
                },
            )
            assert order.status_code == 201
            confirm_blocked = client.post(
                f"/api/v1/rental-orders/{order.json()['id']}/confirm",
                headers=headers,
                json={"expectedVersion": 1},
            )
            assert confirm_blocked.status_code == 409
            assert confirm_blocked.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"

        staging_app.state.engine.dispose()
