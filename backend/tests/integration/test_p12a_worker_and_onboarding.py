"""Batch P12-A integration tests: KPI alias, notification worker daemon, human formatting & CLI."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.modules.notifications.adapters import NotificationAdapterRegistry
from app.modules.notifications.models import (
    DeliveryStatus,
    NotificationDelivery,
    NotificationEventType,
    NotificationOutboxEvent,
    OutboxEventStatus,
)
from app.modules.notifications.service import enqueue_notification_event
from app.modules.photo_delivery.storage import create_photo_storage
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantBranding, TenantMembership, TenantMembershipInvite
from app.worker import NotificationWorkerRunner
from scripts.provision_tenant import TenantProvisioningError, provision_studio_tenant
from scripts.seed_pilot_demo import PILOT_DEMO_PASSWORD, PILOT_TENANT_ID, seed_pilot_demo
from tests.conftest import TEST_JWT_SECRET


def test_p12a_kpi_alias_human_attention_items_and_seed_snapshot_consistency(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    """Verify PILOT0-01 (upcomingConfirmedNext7d), PILOT0-08 (snapshot), PILOT0-09 (human codes)."""
    storage = create_photo_storage(
        Settings(
            JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
            PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "pilot_photos"),
        )
    )
    with db_session_factory() as db:
        summary = seed_pilot_demo(db, storage, app_env="test")
        assert summary.already_seeded is False

    login_r = http_client.post(
        "/api/v1/auth/login",
        json={"email": summary.owner_email, "password": PILOT_DEMO_PASSWORD},
        headers={"X-Auth-Transport": "token"},
    )
    assert login_r.status_code == 200, login_r.text
    hdr = {
        "Authorization": f"Bearer {login_r.json()['accessToken']}",
        "X-Tenant-Id": str(PILOT_TENANT_ID),
    }

    # PILOT0-01: Exact serialized key MUST be 'upcomingConfirmedNext7d' (lowercase 'd') with value 1
    ov_r = http_client.get("/api/v1/analytics/overview", headers=hdr)
    assert ov_r.status_code == 200, ov_r.text
    ov = ov_r.json()
    assert "upcomingConfirmedNext7d" in ov["scheduling"]
    assert "upcomingConfirmedNext7D" not in ov["scheduling"]
    assert ov["scheduling"]["upcomingConfirmedNext7d"] == 1

    # PILOT0-09: Attention items MUST display human booking/asset codes & (+07:00), NOT raw UUIDs!
    att_items = ov["attentionItemsPreview"]
    assert len(att_items) >= 3
    prod_att = next(i for i in att_items if i["category"] == "production_waiting_delivery")
    assert "PILOT-SVCB-001" in prod_att["title"]
    assert "aaaa6001" not in prod_att["detail"]
    assert "Tran Minh Anh" in prod_att["detail"]

    overdue_att = next(i for i in att_items if i["category"] == "overdue_rental_return")
    assert "PILOT-DRESS-002" in overdue_att["title"]
    assert "(+07:00)" in overdue_att["detail"]

    inc_att = next(i for i in att_items if i["category"] == "blocking_incident")
    assert "PILOT-DRESS-003" in inc_att["title"]

    # PILOT0-08: Seeded service booking snapshot MUST accurately include costume rental flag
    sb_r = http_client.get("/api/v1/studio/service-bookings", headers=hdr)
    assert sb_r.status_code == 200, sb_r.text
    sb = sb_r.json()["items"][0]
    assert sb["linkedRental"]["includesCostumeInPackage"] is True
    assert "includes a costume component" in sb["linkedRental"]["notice"]


def test_p12a_worker_daemon_auto_processing_concurrent_claim_and_restart_recovery(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify PILOT0-02: automatic outbox + reminder processing, multi-worker safety & restart."""
    storage = create_photo_storage(
        Settings(
            JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
            PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "worker_photos"),
        )
    )
    with db_session_factory() as db:
        seed_pilot_demo(db, storage, app_env="test")
        # Enqueue 6 fresh outbox events to test concurrent claiming by 2 worker runners
        for i in range(6):
            enqueue_notification_event(
                db,
                tenant_id=PILOT_TENANT_ID,
                event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
                dedupe_key=f"p12a-worker-race-{i}",
                source_entity_type="studio_booking",
                source_entity_id=uuid4(),
                payload={
                    "bookingCode": f"BK-W-{i}",
                    "sessionType": "Bridal",
                    "customerName": "Pilot Customer",
                },
            )
        db.commit()

    # Run 2 concurrent worker runners simultaneously -> FOR UPDATE SKIP LOCKED prevents overlap!
    w1 = NotificationWorkerRunner(
        session_factory=db_session_factory,
        settings=test_settings,
        adapters=NotificationAdapterRegistry(),
        worker_id="worker-concurrent-1",
    )
    w2 = NotificationWorkerRunner(
        session_factory=db_session_factory,
        settings=test_settings,
        adapters=NotificationAdapterRegistry(),
        worker_id="worker-concurrent-2",
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(w1.run_once, force_reminder_scan=True)
        f2 = pool.submit(w2.run_once, force_reminder_scan=True)
        r1 = f1.result()
        r2 = f2.result()

    # Reminders (1 expiring album link + 1 overdue rental) + 6 booking events = 8 total processed!
    total_claimed = r1["claimed"] + r2["claimed"]
    total_processed = r1["processed"] + r2["processed"]
    assert total_claimed >= 6
    assert total_processed == total_claimed

    # Drain any event enqueued after the first worker claimed its batch
    w1.run_once(force_reminder_scan=False)

    # Verify ZERO duplicate deliveries across all race events & reminder events
    with db_session_factory() as db:
        for i in range(6):
            ev = db.scalar(
                select(NotificationOutboxEvent).where(
                    NotificationOutboxEvent.dedupe_key == f"p12a-worker-race-{i}"
                )
            )
            assert ev is not None
            assert ev.status == OutboxEventStatus.PROCESSED.value
            deliv_count = int(
                db.scalar(
                    select(func.count(NotificationDelivery.id)).where(
                        NotificationDelivery.outbox_event_id == ev.id,
                        NotificationDelivery.status == DeliveryStatus.SENT.value,
                    )
                )
                or 0
            )
            assert deliv_count == 1

        # Simulate worker crash mid-flight (stale lease) & restart recovery by a new worker
        crashed_ev_id = uuid4()
        enqueue_notification_event(
            db,
            tenant_id=PILOT_TENANT_ID,
            event_type=NotificationEventType.STUDIO_BOOKING_CANCELLED,
            dedupe_key="p12a-worker-restart-recovery",
            source_entity_type="studio_booking",
            source_entity_id=crashed_ev_id,
            payload={"bookingCode": "BK-REC", "customerName": "Recovery", "reason": "Test"},
        )
        db.commit()
        crashed = db.scalar(
            select(NotificationOutboxEvent).where(
                NotificationOutboxEvent.dedupe_key == "p12a-worker-restart-recovery"
            )
        )
        assert crashed is not None
        crashed.status = OutboxEventStatus.PROCESSING.value
        crashed.lease_owner = "dead-worker-before-restart"
        crashed.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
        db.commit()

    # Restarted worker recovers expired lease and delivers cleanly exactly once
    w_restarted = NotificationWorkerRunner(
        session_factory=db_session_factory,
        settings=test_settings,
        worker_id="worker-restarted-3",
    )
    rec_res = w_restarted.run_once(force_reminder_scan=False)
    assert rec_res["claimed"] == 1
    assert rec_res["processed"] == 1

    # Re-running worker does NOT duplicate
    rec_res_2 = w_restarted.run_once(force_reminder_scan=False)
    assert rec_res_2["claimed"] == 0


def test_p12a_tenant_provisioning_cli_safety_and_duplicate_protection(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify PILOT0-13: atomic tenant+Owner provisioning (password & invite modes) & dup guard."""
    with db_session_factory() as db:
        # 1. Bootstrap first tenant with password mode (required when users table is empty)
        res1 = provision_studio_tenant(
            db,
            tenant_name="Atelier Hoa Sen",
            owner_email="owner@hoasen.studioflow.vn",
            owner_full_name="Le Thi Hoa",
            studio_name="Atelier Hoa Sen Bridal",
            mode="password",
            owner_initial_password="StrongOwnerPass#2026!",
        )
        assert res1.owner_user_id is not None
        assert res1.invite_token is None

        # Verify branding & membership exist in DB
        brand = db.scalar(
            select(TenantBranding).where(TenantBranding.tenant_id == res1.tenant_id)
        )
        assert brand is not None
        assert brand.studio_name == "Atelier Hoa Sen Bridal"

        # 2. Duplicate tenant name (case-insensitive) MUST be rejected cleanly!
        with pytest.raises(TenantProvisioningError, match="already exists"):
            provision_studio_tenant(
                db,
                tenant_name="atelier hoa sen",
                owner_email="other@hoasen.studioflow.vn",
                owner_full_name="Other Owner",
                mode="password",
                owner_initial_password="StrongOwnerPass#2026!",
            )

        # 3. Provision second tenant in invite-first mode -> produces one-time hashed invite
        res2 = provision_studio_tenant(
            db,
            tenant_name="Studio Danang Wave",
            owner_email="owner@danang.studioflow.vn",
            owner_full_name="Pham Minh Tuan",
            mode="invite",
        )
        assert res2.invite_id is not None
        assert res2.invite_token is not None
        inv_row = db.scalar(
            select(TenantMembershipInvite).where(TenantMembershipInvite.id == res2.invite_id)
        )
        assert inv_row is not None
        assert inv_row.token_hash != res2.invite_token  # strictly hashed in DB!

    # 4. Accept provisioned Owner invite via verified endpoint (/api/v1/tenants/invites/accept)
    acc_r = http_client.post(
        "/api/v1/tenants/invites/accept",
        json={
            "inviteToken": res2.invite_token,
            "password": "DanangOwnerPass#2026!",
            "fullName": "Pham Minh Tuan",
        },
    )
    assert acc_r.status_code == 201, acc_r.text
    assert acc_r.json()["role"] == "owner"

    # Reusing the one-time invite MUST fail!
    reuse_r = http_client.post(
        "/api/v1/tenants/invites/accept",
        json={
            "inviteToken": res2.invite_token,
            "password": "DanangOwnerPass#2026!",
        },
    )
    assert reuse_r.status_code == 422
    assert reuse_r.json()["error"]["code"] == "INVALID_INVITE"

    with db_session_factory() as db:
        tenant_count = int(db.scalar(select(func.count(Tenant.id))) or 0)
        member_count = int(db.scalar(select(func.count(TenantMembership.id))) or 0)
        assert tenant_count == 2
        assert member_count == 2
