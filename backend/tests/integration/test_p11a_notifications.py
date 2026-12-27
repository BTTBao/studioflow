"""Batch P11-A integration tests: transactional outbox notifications, workers, security & RBAC."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.catalog.models import Customer, ProductCategory, ProductVariant, RentalProduct
from app.modules.identity.service import create_user
from app.modules.notifications.adapters import (
    NotificationAdapterRegistry,
    NotificationDispatchPayload,
    PermanentDeliveryError,
    SmtpEmailAdapterContract,
)
from app.modules.notifications.models import (
    DeliveryStatus,
    NotificationChannel,
    NotificationDelivery,
    NotificationEventType,
    NotificationOutboxEvent,
    OutboxEventStatus,
)
from app.modules.notifications.service import (
    enqueue_notification_event,
    render_safe_template,
    sanitize_notification_payload,
)
from app.modules.notifications.worker import process_outbox_batch
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetReservation,
    RentalAsset,
    ReservationStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import TEST_JWT_SECRET, run_alembic_downgrade, run_alembic_upgrade

_PW = "P11NotifPass#2026!"


def _make_png(
    width: int = 80, height: int = 60, color: tuple[int, int, int] = (40, 120, 200)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _PW},
        headers={"X-Auth-Transport": "token"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["accessToken"]
    return {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(tenant_id),
    }


def _seed_two_tenants(db_session_factory: sessionmaker[Session]) -> dict[str, UUID]:
    with db_session_factory() as db:
        t1 = Tenant(id=uuid4(), name="Pilot Studio Alpha")
        t2 = Tenant(id=uuid4(), name="Other Studio Beta")
        db.add_all([t1, t2])
        db.commit()

        owner_a = create_user(
            db, email="owner-a@p11.studioflow.vn", full_name="Owner A", plain_password=_PW
        )
        staff_a = create_user(
            db, email="staff-a@p11.studioflow.vn", full_name="Staff A", plain_password=_PW
        )
        owner_b = create_user(
            db, email="owner-b@p11.studioflow.vn", full_name="Owner B", plain_password=_PW
        )

        create_tenant_membership(db, tenant_id=t1.id, user_id=owner_a.id, role_code=RoleCode.OWNER)
        create_tenant_membership(db, tenant_id=t1.id, user_id=staff_a.id, role_code=RoleCode.STAFF)
        create_tenant_membership(db, tenant_id=t2.id, user_id=owner_b.id, role_code=RoleCode.OWNER)

        cust_a = Customer(
            id=uuid4(), tenant_id=t1.id, full_name="Nguyen Khach Hang", phone="0909000111"
        )
        db.add(cust_a)
        db.commit()

        return {
            "t1": t1.id,
            "t2": t2.id,
            "owner_a": owner_a.id,
            "staff_a": staff_a.id,
            "owner_b": owner_b.id,
            "cust_a": cust_a.id,
        }


def test_p11a_booking_lifecycle_notifications_and_no_confirm_on_cancelled_draft(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Confirm -> confirmed event; reschedule -> distinct event; cancel draft -> cancel ONLY."""
    ids = _seed_two_tenants(db_session_factory)
    hdr_a = _login(http_client, "owner-a@p11.studioflow.vn", ids["t1"])

    # Enable mock email for studio_booking_confirmed to verify preference-driven dispatch
    pref_res = http_client.put(
        "/api/v1/notifications/preferences",
        headers=hdr_a,
        json={
            "preferences": [
                {
                    "eventType": "studio_booking_confirmed",
                    "inAppEnabled": True,
                    "emailEnabled": True,
                }
            ]
        },
    )
    assert pref_res.status_code == 200, pref_res.text

    # Create resource + published service package
    res_r = http_client.post(
        "/api/v1/studio/resources",
        headers=hdr_a,
        json={
            "resourceType": "photographer",
            "code": "PH-N1",
            "name": "Photographer N1",
        },
    )
    assert res_r.status_code == 201, res_r.text
    res_id = res_r.json()["id"]

    pkg_r = http_client.post(
        "/api/v1/studio/packages",
        headers=hdr_a,
        json={
            "code": "PKG-N1",
            "name": "Bridal Portrait",
            "category": "wedding_studio",
            "plannedDurationMinutes": 90,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 1,
            "includedDeliveredPhotosCount": 1,
            "includesMakeup": False,
            "includesCostumeRental": False,
            "costumeAllowanceCount": 0,
            "referencePriceVnd": 3000000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "photographer",
                    "label": "Lead Photographer",
                    "quantity": 1,
                    "isRequired": True,
                }
            ],
        },
    )
    assert pkg_r.status_code == 201, pkg_r.text
    pkg = pkg_r.json()
    ver_id = pkg["versions"][0]["id"]
    pub_r = http_client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{ver_id}/publish",
        headers=hdr_a,
    )
    assert pub_r.status_code == 200

    # 1. Draft booking cancelled -> MUST NOT trigger studio_booking_confirmed!
    start_cancel = datetime.now(UTC) + timedelta(days=5)
    b_cancel = http_client.post(
        "/api/v1/studio/bookings",
        headers=hdr_a,
        json={
            "customerId": str(ids["cust_a"]),
            "bookingCode": "SB-CANCEL-ONLY",
            "sessionType": "Portrait",
            "startsAt": start_cancel.isoformat(),
            "endsAt": (start_cancel + timedelta(hours=2)).isoformat(),
            "assignments": [{"resourceId": res_id}],
        },
    )
    assert b_cancel.status_code == 201
    cancel_r = http_client.post(
        f"/api/v1/studio/bookings/{b_cancel.json()['id']}/cancel",
        headers=hdr_a,
        json={"expectedVersion": 1, "reason": "Customer postponed"},
    )
    assert cancel_r.status_code == 200

    # 2. Service booking confirm -> studio_booking_confirmed, then reschedule -> distinct event
    s1 = datetime.now(UTC) + timedelta(days=6)
    sb_r = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=hdr_a,
        json={
            "bookingCode": "SVCB-N1",
            "customerId": str(ids["cust_a"]),
            "packageVersionId": ver_id,
            "sessions": [
                {
                    "startsAt": s1.isoformat(),
                    "endsAt": (s1 + timedelta(hours=2)).isoformat(),
                    "assignments": [{"resourceId": res_id}],
                }
            ],
        },
    )
    assert sb_r.status_code == 201, sb_r.text
    svc_booking = sb_r.json()

    conf_r = http_client.post(
        f"/api/v1/studio/service-bookings/{svc_booking['id']}/confirm",
        headers=hdr_a,
        json={"expectedVersion": svc_booking["version"]},
    )
    assert conf_r.status_code == 200, conf_r.text
    svc_booking = conf_r.json()
    sess_link_id = svc_booking["sessions"][0]["id"]

    resched_r = http_client.post(
        f"/api/v1/studio/service-bookings/{svc_booking['id']}/reschedule",
        headers=hdr_a,
        json={
            "expectedVersion": svc_booking["version"],
            "sessionLinkId": sess_link_id,
            "reason": "Weather shift",
            "newStartsAt": (s1 + timedelta(days=1)).isoformat(),
            "newEndsAt": (s1 + timedelta(days=1, hours=2)).isoformat(),
            "assignments": [{"resourceId": res_id}],
        },
    )
    assert resched_r.status_code == 200, resched_r.text

    # Process outbox via API
    proc_r = http_client.post("/api/v1/notifications/worker/process", headers=hdr_a)
    assert proc_r.status_code == 200, proc_r.text
    assert proc_r.json()["processed"] == 3

    outbox_r = http_client.get("/api/v1/notifications/outbox", headers=hdr_a)
    assert outbox_r.status_code == 200
    event_types = [e["eventType"] for e in outbox_r.json()["items"]]
    assert event_types.count("studio_booking_cancelled") == 1
    assert event_types.count("studio_booking_confirmed") == 1
    assert event_types.count("studio_booking_rescheduled") == 1

    # Verify cancelled booking never generated a confirmed event
    confirmed_events = [
        e for e in outbox_r.json()["items"] if e["eventType"] == "studio_booking_confirmed"
    ]
    assert confirmed_events[0]["sourceEntityId"] == svc_booking["id"]

    # Verify mock email delivery was recorded alongside in_app for studio_booking_confirmed
    deliv_r = http_client.get("/api/v1/notifications/deliveries", headers=hdr_a)
    assert deliv_r.status_code == 200
    channels = [d["channel"] for d in deliv_r.json()["items"]]
    assert "mock_email" in channels
    assert channels.count("in_app") == 3

    # Verify in-app feed unread -> mark read
    feed_r = http_client.get("/api/v1/notifications/in-app", headers=hdr_a)
    assert feed_r.status_code == 200
    assert feed_r.json()["unreadCount"] == 3
    first_id = feed_r.json()["items"][0]["id"]

    read_r = http_client.post(f"/api/v1/notifications/in-app/{first_id}/read", headers=hdr_a)
    assert read_r.status_code == 200
    assert read_r.json()["isRead"] is True
    assert http_client.get("/api/v1/notifications/in-app", headers=hdr_a).json()["unreadCount"] == 2


def test_p11a_delivery_gate_no_token_leak_reminders_rbac_and_tenant_isolation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify delivery-gated events, zero token leakage, operational reminders, RBAC & isolation."""
    ids = _seed_two_tenants(db_session_factory)
    hdr_owner_a = _login(http_client, "owner-a@p11.studioflow.vn", ids["t1"])
    hdr_staff_a = _login(http_client, "staff-a@p11.studioflow.vn", ids["t1"])
    hdr_owner_b = _login(http_client, "owner-b@p11.studioflow.vn", ids["t2"])

    # Create resource + package + confirmed service booking + production job
    res_id = http_client.post(
        "/api/v1/studio/resources",
        headers=hdr_owner_a,
        json={"resourceType": "photographer", "code": "PH-D1", "name": "Photo D1"},
    ).json()["id"]
    pkg = http_client.post(
        "/api/v1/studio/packages",
        headers=hdr_owner_a,
        json={
            "code": "PKG-D1",
            "name": "Delivery Gate Pkg",
            "category": "bridal_portrait",
            "plannedDurationMinutes": 60,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 1,
            "includedDeliveredPhotosCount": 1,
            "includesMakeup": False,
            "includesCostumeRental": False,
            "costumeAllowanceCount": 0,
            "referencePriceVnd": 1500000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "photographer",
                    "label": "Photographer",
                    "quantity": 1,
                    "isRequired": True,
                }
            ],
        },
    ).json()
    ver_id = pkg["versions"][0]["id"]
    http_client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{ver_id}/publish",
        headers=hdr_owner_a,
    )
    start = datetime.now(UTC) + timedelta(days=3)
    sb = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=hdr_owner_a,
        json={
            "bookingCode": "SVCB-DELIV",
            "customerId": str(ids["cust_a"]),
            "packageVersionId": ver_id,
            "sessions": [
                {
                    "startsAt": start.isoformat(),
                    "endsAt": (start + timedelta(hours=1)).isoformat(),
                    "assignments": [{"resourceId": res_id}],
                }
            ],
        },
    ).json()
    sb = http_client.post(
        f"/api/v1/studio/service-bookings/{sb['id']}/confirm",
        headers=hdr_owner_a,
        json={"expectedVersion": sb["version"]},
    ).json()

    job = http_client.post(
        "/api/v1/studio/production-jobs",
        headers=hdr_owner_a,
        json={"serviceBookingId": sb["id"]},
    ).json()

    # Attempt premature delivery -> MUST fail 409 and produce ZERO photo_delivery_completed event
    premature = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/deliver",
        headers=hdr_owner_a,
        json={"expectedVersion": job["version"]},
    )
    assert premature.status_code == 409

    # Progress job to ready_for_delivery + create published album + access grant expiring in 24h
    for target in ("in_progress", "ready_for_review", "ready_for_delivery"):
        job = http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/transition",
            headers=hdr_owner_a,
            json={"expectedVersion": job["version"], "targetStatus": target},
        ).json()

    job = http_client.patch(
        f"/api/v1/studio/production-jobs/{job['id']}",
        headers=hdr_owner_a,
        json={"expectedVersion": job["version"], "editedPhotosCompletedCount": 1},
    ).json()

    album = http_client.post(
        "/api/v1/photo-albums",
        headers=hdr_owner_a,
        json={"customerId": str(ids["cust_a"]), "title": "Wedding <script>alert(1)</script>"},
    ).json()
    up_r = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/assets",
        headers=hdr_owner_a,
        files={"file": ("photo1.png", _make_png(), "image/png")},
    )
    assert up_r.status_code == 201
    assert (
        http_client.post(
            f"/api/v1/photo-albums/{album['id']}/publish", headers=hdr_owner_a
        ).status_code
        == 200
    )
    grant_res = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/access-links",
        headers=hdr_owner_a,
        json={"label": "Primary Customer", "expiresInHours": 24, "allowDownload": True},
    )
    assert grant_res.status_code == 201
    raw_secret_token = grant_res.json()["accessToken"]

    job = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/link-album",
        headers=hdr_owner_a,
        json={"expectedVersion": job["version"], "photoAlbumId": album["id"]},
    ).json()

    # Now valid delivery succeeds and enqueues photo_delivery_completed!
    deliv_ok = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/deliver",
        headers=hdr_owner_a,
        json={"expectedVersion": job["version"], "deliveryNotes": "Final delivery"},
    )
    assert deliv_ok.status_code == 200, deliv_ok.text

    # Seed an overdue rental return asset and run operational reminder scanner
    with db_session_factory() as db:
        cat = ProductCategory(id=uuid4(), tenant_id=ids["t1"], name="Gowns", slug="gowns-p11")
        db.add(cat)
        db.flush()
        prod = RentalProduct(
            id=uuid4(), tenant_id=ids["t1"], category_id=cat.id, sku="G-P11", name="Lace Gown"
        )
        db.add(prod)
        db.flush()
        var = ProductVariant(
            id=uuid4(),
            tenant_id=ids["t1"],
            product_id=prod.id,
            variant_code="G-P11-S",
            size_label="S",
            color="Ivory",
        )
        db.add(var)
        db.flush()
        asset = RentalAsset(
            id=uuid4(),
            tenant_id=ids["t1"],
            variant_id=var.id,
            asset_code="ASSET-OVERDUE-1",
            lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
            custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
        )
        db.add(asset)
        db.flush()
        db.add(
            AssetReservation(
                id=uuid4(),
                tenant_id=ids["t1"],
                asset_id=asset.id,
                starts_at=datetime.now(UTC) - timedelta(days=3),
                ends_at=datetime.now(UTC) - timedelta(hours=6),
                status=ReservationStatus.ACTIVE.value,
            )
        )
        db.commit()

    scan_r = http_client.post("/api/v1/studio/notifications/scan-reminders", headers=hdr_owner_a)
    assert scan_r.status_code == 200, scan_r.text
    assert scan_r.json()["enqueuedExpiringAlbumLinks"] == 1
    assert scan_r.json()["enqueuedOverdueRentals"] == 1
    # Re-scanning is idempotent (0 duplicates)
    scan_r2 = http_client.post("/api/v1/studio/notifications/scan-reminders", headers=hdr_owner_a)
    assert scan_r2.json()["enqueuedExpiringAlbumLinks"] == 0
    assert scan_r2.json()["enqueuedOverdueRentals"] == 0

    # Process outbox
    proc = http_client.post("/api/v1/notifications/worker/process", headers=hdr_owner_a)
    assert proc.status_code == 200

    # Security check: raw access token MUST NEVER appear in outbox or deliveries, HTML is escaped!
    deliveries = http_client.get("/api/v1/notifications/deliveries", headers=hdr_owner_a).json()[
        "items"
    ]
    event_types = {d["eventType"] for d in deliveries}
    assert {
        "studio_booking_confirmed",
        "photo_production_ready_for_delivery",
        "photo_album_access_link_issued",
        "photo_album_access_expiring",
        "photo_delivery_completed",
        "rental_return_overdue",
    }.issubset(event_types)

    for d in deliveries:
        assert raw_secret_token not in d["body"]
        assert raw_secret_token not in d["subject"]
        assert "#grant=" not in d["body"]
        assert "<script>" not in d["body"]
        assert "<script>" not in d["subject"]

    # RBAC checks: Staff can read in-app feed, CANNOT manage preferences/outbox/worker/reminders
    assert http_client.get("/api/v1/notifications/in-app", headers=hdr_staff_a).status_code == 200
    assert (
        http_client.get("/api/v1/notifications/preferences", headers=hdr_staff_a).status_code
        == 403
    )
    assert http_client.get("/api/v1/notifications/outbox", headers=hdr_staff_a).status_code == 403
    assert (
        http_client.post("/api/v1/notifications/worker/process", headers=hdr_staff_a).status_code
        == 403
    )
    assert (
        http_client.post(
            "/api/v1/studio/notifications/scan-reminders", headers=hdr_staff_a
        ).status_code
        == 403
    )

    # Cross-tenant isolation: Tenant B sees 0 notifications & gets 404 marking Tenant A's read
    feed_b = http_client.get("/api/v1/notifications/in-app", headers=hdr_owner_b)
    assert feed_b.status_code == 200
    assert feed_b.json()["total"] == 0

    a_delivery_id = deliveries[0]["id"]
    assert (
        http_client.post(
            f"/api/v1/notifications/in-app/{a_delivery_id}/read", headers=hdr_owner_b
        ).status_code
        == 404
    )


def test_p11a_worker_retry_crash_recovery_dead_letter_and_sanitization(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify idempotent deduplication, crash-safe lease recovery, backoff, dead-letter & SMTP."""
    ids = _seed_two_tenants(db_session_factory)

    # Pure sanitization & template safety checks
    cleaned = sanitize_notification_payload(
        {
            "bookingCode": "<b>BK-1</b>",
            "accessToken": "secret-tok-123",
            "customerEmail": "private@example.com",
            "customerPhone": "0909123456",
            "presignedUrl": "https://r2.example.com/x?X-Amz-Signature=abc",
            "notes": "Link /portal/albums/1#grant=supersecret",
        }
    )
    assert "accessToken" not in cleaned
    assert "customerEmail" not in cleaned
    assert "customerPhone" not in cleaned
    assert "presignedUrl" not in cleaned
    assert cleaned["bookingCode"] == "&lt;b&gt;BK-1&lt;/b&gt;"
    assert cleaned["notes"] == "[REDACTED]"
    assert render_safe_template("{bookingCode} {__class__}", cleaned) == "&lt;b&gt;BK-1&lt;/b&gt; "

    # Disabled SMTP contract refuses real external send
    smtp_contract = SmtpEmailAdapterContract()
    with pytest.raises(PermanentDeliveryError):
        smtp_contract.send(
            NotificationDispatchPayload(
                tenant_id=ids["t1"],
                outbox_event_id=uuid4(),
                event_type="studio_booking_confirmed",
                channel=NotificationChannel.SMTP_EMAIL,
                idempotency_key="k1",
                recipient_label="Studio",
                subject="Subj",
                body="Body",
            )
        )

    # Enqueue duplicate event -> deduplicated to 1 row
    with db_session_factory() as db:
        entity_id = uuid4()
        first = enqueue_notification_event(
            db,
            tenant_id=ids["t1"],
            event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
            dedupe_key="dedupe-worker-test-1",
            source_entity_type="studio_booking",
            source_entity_id=entity_id,
            payload={"bookingCode": "BK-W1", "sessionType": "Test", "customerName": "Tester"},
            max_attempts=2,
        )
        second = enqueue_notification_event(
            db,
            tenant_id=ids["t1"],
            event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
            dedupe_key="dedupe-worker-test-1",
            source_entity_type="studio_booking",
            source_entity_id=entity_id,
            payload={"bookingCode": "BK-W1", "sessionType": "Test", "customerName": "Tester"},
            max_attempts=2,
        )
        assert first is True
        assert second is False

        # Enable email channel so both in_app and mock_email run
        from app.modules.notifications.models import TenantNotificationPreference

        db.add(
            TenantNotificationPreference(
                tenant_id=ids["t1"],
                event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED.value,
                in_app_enabled=True,
                email_enabled=True,
            )
        )
        db.commit()

        # Simulate flaky email failing once then succeeding: in_app MUST NOT duplicate on retry!
        reg = NotificationAdapterRegistry()
        reg.mock_email.fail_next_transient_count = 1

        t0 = datetime.now(UTC) + timedelta(seconds=1)
        r1 = process_outbox_batch(db, adapters=reg, worker_id="w1", now_override=t0)
        assert r1.claimed == 1 and r1.retried == 1 and r1.processed == 0

        ev = db.scalar(
            select(NotificationOutboxEvent).where(
                NotificationOutboxEvent.dedupe_key == "dedupe-worker-test-1"
            )
        )
        assert ev is not None
        assert ev.status == OutboxEventStatus.FAILED_RETRYABLE.value
        assert ev.last_error is not None

        # Advance time past exponential backoff -> retry succeeds without duplicating in_app
        r2 = process_outbox_batch(
            db, adapters=reg, worker_id="w2", now_override=t0 + timedelta(seconds=60)
        )
        assert r2.claimed == 1 and r2.processed == 1
        assert len(reg.mock_email.sent_messages) == 1
        assert "BK-W1" in reg.mock_email.sent_messages[0].subject
        deliveries = list(
            db.scalars(
                select(NotificationDelivery).where(
                    NotificationDelivery.outbox_event_id == ev.id
                )
            ).all()
        )
        assert len(deliveries) == 2
        assert all(d.status == DeliveryStatus.SENT.value for d in deliveries)

        # Simulate worker crash (PROCESSING with expired lease) + dead-letter exhaustion
        crashed_id = uuid4()
        enqueue_notification_event(
            db,
            tenant_id=ids["t1"],
            event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
            dedupe_key="dedupe-crash-test-2",
            source_entity_type="studio_booking",
            source_entity_id=crashed_id,
            payload={"bookingCode": "BK-CRASH", "sessionType": "Test", "customerName": "Crash"},
            max_attempts=2,
        )
        db.commit()

        crashed_ev = db.scalar(
            select(NotificationOutboxEvent).where(
                NotificationOutboxEvent.dedupe_key == "dedupe-crash-test-2"
            )
        )
        assert crashed_ev is not None
        crashed_ev.status = OutboxEventStatus.PROCESSING.value
        crashed_ev.lease_owner = "dead-worker-0"
        crashed_ev.lease_expires_at = t0 - timedelta(seconds=10)
        crashed_ev.attempt_count = 1
        db.commit()

        reg_fail = NotificationAdapterRegistry()
        reg_fail.mock_email.fail_next_transient_count = 99

        r3 = process_outbox_batch(db, adapters=reg_fail, worker_id="recovery-w1", now_override=t0)
        assert r3.claimed == 1 and r3.dead_lettered == 1
        db.refresh(crashed_ev)
        assert crashed_ev.status == OutboxEventStatus.DEAD_LETTER.value


def test_p11a_migration_0023_round_trip_and_readyz_notifications(
    migrated_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify migration 0023 downgrade/upgrade and /readyz notification backlog check."""
    run_alembic_downgrade(migrated_database_url, "20261227_0022")
    run_alembic_upgrade(migrated_database_url, "head")

    settings = Settings(
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "photos"),
    )
    app = create_app(settings=settings)
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        res = tc.get("/readyz")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["dependencies"]["postgres"]["expectedHead"] == EXPECTED_ALEMBIC_HEAD
        assert data["dependencies"]["notifications"]["ok"] is True
        assert data["dependencies"]["notifications"]["pendingBacklog"] >= 0
