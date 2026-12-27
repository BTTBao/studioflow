import json
import logging
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import normalize_postgres_url
from app.core.observability import redact_sensitive_dict
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import Customer
from app.modules.finance.ledger_service import ensure_tenant_accounts
from app.modules.finance.models import FinancialAccountCode
from app.modules.identity.service import create_user
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumStatus,
    PhotoAsset,
)
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import run_alembic_upgrade


def test_secret_redaction_strips_tokens_cookies_and_signed_urls() -> None:
    cleaned = redact_sensitive_dict(
        {
            "request_id": "req-123",
            "Authorization": "Bearer super-secret-jwt",
            "cookie": "sf_refresh_token=secret",
            "presignedUrl": "https://r2.example/bucket/key?X-Amz-Signature=deadbeef",
            "nested": {"accessToken": "raw-token", "status": "ok"},
        }
    )
    assert cleaned["request_id"] == "req-123"
    assert cleaned["Authorization"] == "[REDACTED]"
    assert cleaned["cookie"] == "[REDACTED]"
    assert cleaned["presignedUrl"] == "[REDACTED]"
    assert cleaned["nested"]["accessToken"] == "[REDACTED]"
    assert cleaned["nested"]["status"] == "ok"


def test_health_readiness_metrics_and_structured_logging_headers(
    http_client: httpx.Client,
) -> None:
    captured_messages: list[str] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured_messages.append(record.getMessage())

    http_logger = logging.getLogger("studioflow.http")
    handler = _ListHandler()
    http_logger.disabled = False
    http_logger.setLevel(logging.INFO)
    http_logger.addHandler(handler)
    try:
        # 1. Liveness probe is lightweight & echoes request/correlation IDs
        r_live = http_client.get(
            "/livez?secretToken=do-not-log-this-value",
            headers={
                "X-Request-Id": "req-audit-001",
                "X-Correlation-Id": "corr-audit-001",
            },
        )
    finally:
        http_logger.removeHandler(handler)

    assert r_live.status_code == 200
    assert r_live.json() == {"status": "ok"}
    assert r_live.headers["x-request-id"] == "req-audit-001"
    assert r_live.headers["x-correlation-id"] == "corr-audit-001"

    # Verify structured JSON log captured path WITHOUT query string secrets
    matching = [json.loads(m) for m in captured_messages if "req-audit-001" in m]
    assert len(matching) >= 1
    entry = matching[-1]
    assert entry["request_id"] == "req-audit-001"
    assert entry["correlation_id"] == "corr-audit-001"
    assert entry["path"] == "/livez"
    assert "do-not-log-this-value" not in json.dumps(entry)

    # 2. Readiness probe verifies PostgreSQL, Alembic head, and Photo Storage
    r_ready = http_client.get("/readyz")
    assert r_ready.status_code == 200, r_ready.text
    ready_data = r_ready.json()
    assert ready_data["status"] == "ready"
    assert ready_data["dependencies"]["postgres"]["ok"] is True
    assert ready_data["dependencies"]["postgres"]["migrationUpToDate"] is True
    assert ready_data["dependencies"]["postgres"]["migrationRevision"] == EXPECTED_ALEMBIC_HEAD
    assert ready_data["dependencies"]["photoStorage"]["ok"] is True
    assert ready_data["dependencies"]["photoStorage"]["backend"] == "local"

    # 3. Trigger an auth denial and confirm low-cardinality Prometheus metrics expose it
    assert http_client.get("/api/v1/tenants/current").status_code == 401
    r_metrics = http_client.get("/metrics")
    assert r_metrics.status_code == 200
    body = r_metrics.text
    assert "studioflow_postgres_up 1" in body
    assert "studioflow_migrations_up_to_date 1" in body
    assert 'studioflow_photo_storage_up{backend="local"} 1' in body
    assert 'studioflow_auth_denial_total{category="authentication"}' in body


def test_isolated_postgres_pg_dump_and_pg_restore_preserves_schema_data_and_triggers() -> None:
    """Real pg_dump / pg_restore verification inside an isolated PostgreSQL 16 container.

    Note: This verifies logical backup/restore integrity. Continuous WAL archiving / PITR
    remains NOT VERIFIED until managed WAL archive infrastructure is provisioned.
    """
    with PostgresContainer("postgres:16-alpine") as container:
        raw_url = container.get_connection_url()
        db_url = normalize_postgres_url(raw_url)
        run_alembic_upgrade(db_url, "head")

        engine = create_engine(db_url, pool_pre_ping=True)
        try:
            session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            with session_factory() as db:
                tenant = Tenant(id=uuid4(), name="Backup Verify Studio")
                db.add(tenant)
                db.commit()

                owner = create_user(
                    db,
                    email="backup-owner@studioflow.vn",
                    full_name="Backup Owner",
                    plain_password="BackupPass#2026!",
                )
                create_tenant_membership(
                    db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER
                )
                accounts = ensure_tenant_accounts(db, tenant.id)
                customer = Customer(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    full_name="Backup Bride",
                    phone="0901239999",
                )
                db.add(customer)
                db.flush()

                album = PhotoAlbum(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    customer_id=customer.id,
                    title="Backup Verified Album",
                    status=PhotoAlbumStatus.PUBLISHED.value,
                    created_by_user_id=owner.id,
                )
                db.add(album)
                db.flush()

                asset = PhotoAsset(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    album_id=album.id,
                    display_filename="backup_shot.jpg",
                    detected_mime_type="image/jpeg",
                    width=800,
                    height=600,
                    byte_size=12345,
                    sha256_checksum="b" * 64,
                    original_storage_key=f"tenants/{tenant.id}/albums/{album.id}/original/a.jpg",
                    preview_storage_key=f"tenants/{tenant.id}/albums/{album.id}/preview/a.jpg",
                    thumbnail_storage_key=f"tenants/{tenant.id}/albums/{album.id}/thumb/a.jpg",
                    uploaded_by_user_id=owner.id,
                )
                db.add(asset)

                entry_id = uuid4()
                db.execute(
                    text(
                        "INSERT INTO financial_journal_entries "
                        "(id, tenant_id, entry_number, operation_type, business_reference, "
                        "verification_status, currency, total_debit_vnd, total_credit_vnd, "
                        "description, posted_by_user_id) VALUES "
                        "(:eid, :tid, 'JE-BK-001', 'record_security_deposit_receipt', 'BK-1', "
                        "'manually_recorded_unverified', 'VND', 500000, 500000, "
                        "'Backup test', :uid)"
                    ),
                    {"eid": entry_id, "tid": tenant.id, "uid": owner.id},
                )
                db.execute(
                    text(
                        "INSERT INTO financial_journal_lines "
                        "(id, tenant_id, journal_entry_id, account_id, line_index, direction, "
                        "amount_vnd, financial_category) VALUES "
                        "(:l1, :tid, :eid, :cash, 1, 'debit', 500000, 'security_deposit'), "
                        "(:l2, :tid, :eid, :liab, 2, 'credit', 500000, 'security_deposit')"
                    ),
                    {
                        "l1": uuid4(),
                        "l2": uuid4(),
                        "tid": tenant.id,
                        "eid": entry_id,
                        "cash": accounts[FinancialAccountCode.CASH_CLEARING.value].id,
                        "liab": accounts[FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value].id,
                    },
                )
                db.commit()
        finally:
            engine.dispose()

        pg_user = container.username
        pg_db = container.dbname

        # 1. Execute real pg_dump (-Fc custom format) inside PostgreSQL 16 container
        dump_res = container.exec(
            f"pg_dump -U {pg_user} -Fc -f /tmp/studioflow_backup.dump {pg_db}"
        )
        assert dump_res.exit_code == 0, dump_res.output.decode("utf-8", errors="replace")

        # 2. Create fresh empty target database & restore via pg_restore
        create_res = container.exec(
            f"psql -U {pg_user} -d postgres -c 'CREATE DATABASE studioflow_restored;'"
        )
        assert create_res.exit_code == 0, create_res.output.decode("utf-8", errors="replace")

        restore_res = container.exec(
            f"pg_restore -U {pg_user} -d studioflow_restored --no-owner "
            "/tmp/studioflow_backup.dump"
        )
        assert restore_res.exit_code == 0, restore_res.output.decode("utf-8", errors="replace")

        # 3. Validate restored Alembic version, data rows, AND immutability trigger!
        verify_rev = container.exec(
            f"psql -U {pg_user} -d studioflow_restored -tAc "
            "'SELECT version_num FROM alembic_version;'"
        )
        assert verify_rev.exit_code == 0
        assert verify_rev.output.decode().strip() == EXPECTED_ALEMBIC_HEAD

        verify_counts = container.exec(
            f"psql -U {pg_user} -d studioflow_restored -tAc "
            "'SELECT (SELECT count(*) FROM photo_albums), "
            "(SELECT count(*) FROM financial_journal_entries);'"
        )
        assert verify_counts.exit_code == 0
        assert verify_counts.output.decode().strip() == "1|1"

        # Immutability trigger MUST survive pg_dump/pg_restore and still block UPDATE!
        verify_trigger = container.exec(
            f"psql -U {pg_user} -d studioflow_restored -c "
            "\"UPDATE financial_journal_entries SET total_debit_vnd = 1;\""
        )
        assert verify_trigger.exit_code != 0
        assert "append-only" in verify_trigger.output.decode("utf-8", errors="replace").lower()
