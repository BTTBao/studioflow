from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.catalog.models import Customer
from app.modules.finance.models import FinancialJournalEntry
from app.modules.identity.models import User
from app.modules.notifications.models import NotificationEventType, NotificationOutboxEvent
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.scheduling.models import StudioBooking, StudioBookingResourceAssignment
from app.modules.studio_services.models import StudioServiceBooking
from app.modules.tenancy.models import TenantMembership
from tests.conftest import TEST_JWT_SECRET, run_alembic_downgrade, run_alembic_upgrade


def _seed_tenant(db: Session, *, name: str, prefix: str) -> UUID:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    for rc in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        u = User(
            email=f"{prefix}-{rc.value}@studioflow.vn",
            full_name=f"{prefix} {rc.value.title()}",
            password_hash=hash_password("StudioPass123!"),
            is_active=True,
        )
        db.add(u)
        db.flush()
        db.add(
            TenantMembership(
                tenant_id=tenant.id,
                user_id=u.id,
                role_id=roles[rc.value].id,
                is_active=True,
            )
        )
    db.commit()
    return tenant.id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def _setup_published_studio_with_service(
    client: httpx.Client,
    headers: dict[str, str],
    *,
    studio_slug: str,
    studio_name: str,
    pkg_code: str,
    service_slug: str,
) -> tuple[str, str]:
    assert (
        client.put(
            "/api/v1/public-site/profile",
            headers=headers,
            json={"slug": studio_slug, "displayName": studio_name, "socialLinks": {}},
        ).status_code
        == 200
    )
    assert client.post("/api/v1/public-site/publish", headers=headers).status_code == 200

    pkg = client.post(
        "/api/v1/studio/packages",
        headers=headers,
        json={
            "code": pkg_code,
            "name": f"Gói {studio_name}",
            "category": "wedding_studio",
            "plannedDurationMinutes": 120,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 20,
            "includedDeliveredPhotosCount": 60,
            "includesMakeup": True,
            "includesCostumeRental": False,
            "costumeAllowanceCount": 0,
            "referencePriceVnd": 7500000,
            "items": [],
        },
    )
    assert pkg.status_code == 201, pkg.text
    pkg_id = pkg.json()["id"]
    ver_id = pkg.json()["versions"][0]["id"]
    assert (
        client.post(
            f"/api/v1/studio/packages/{pkg_id}/versions/{ver_id}/publish",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/v1/public-site/services/{pkg_id}",
            headers=headers,
            json={
                "publicSlug": service_slug,
                "isPublished": True,
                "showReferencePrice": True,
            },
        ).status_code
        == 200
    )
    return pkg_id, ver_id


def test_c2_public_inquiry_submission_privacy_idempotency_and_guards(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_a = _seed_tenant(db, name="Maison Lụa C2", prefix="c2a")
        tenant_b = _seed_tenant(db, name="Vân Sáng C2", prefix="c2b")

    owner_a = _login(http_client, "c2a-owner@studioflow.vn", tenant_a)
    owner_b = _login(http_client, "c2b-owner@studioflow.vn", tenant_b)

    _setup_published_studio_with_service(
        http_client,
        owner_a,
        studio_slug="maison-c2-a",
        studio_name="Maison Lụa C2",
        pkg_code="C2-PKG-A",
        service_slug="goi-cuoi-a",
    )
    _setup_published_studio_with_service(
        http_client,
        owner_b,
        studio_slug="vansang-c2-b",
        studio_name="Vân Sáng C2",
        pkg_code="C2-PKG-B",
        service_slug="goi-creative-b",
    )

    future_date = ((datetime.now(UTC) + timedelta(hours=7)).date() + timedelta(days=14)).isoformat()
    past_date = ((datetime.now(UTC) + timedelta(hours=7)).date() - timedelta(days=2)).isoformat()

    # Unknown or unpublished studio -> 404
    assert (
        http_client.post(
            "/api/v1/public/studios/unknown-studio-c2/booking-requests",
            json={
                "customerName": "Nguyễn Minh Anh",
                "customerPhone": "0901234567",
                "preferredDate": future_date,
                "privacyConsentAccepted": True,
            },
        ).status_code
        == 404
    )

    # Cross-tenant service slug (Tenant B's service submitted to Tenant A) -> 422
    assert (
        http_client.post(
            "/api/v1/public/studios/maison-c2-a/booking-requests",
            json={
                "serviceSlug": "goi-creative-b",
                "customerName": "Nguyễn Minh Anh",
                "customerPhone": "0901234567",
                "preferredDate": future_date,
                "privacyConsentAccepted": True,
            },
        ).status_code
        == 422
    )

    # Reject past date, HTML/XSS payload, honeypot, and missing privacy consent -> 422
    for bad in (
        {
            "customerName": "Nguyễn Minh Anh",
            "customerPhone": "0901234567",
            "preferredDate": past_date,
            "privacyConsentAccepted": True,
        },
        {
            "customerName": "<script>alert(1)</script>",
            "customerPhone": "0901234567",
            "preferredDate": future_date,
            "privacyConsentAccepted": True,
        },
        {
            "customerName": "Bot User",
            "customerPhone": "0901234567",
            "preferredDate": future_date,
            "privacyConsentAccepted": True,
            "website": "https://spam.example.com",
        },
        {
            "customerName": "No Consent",
            "customerPhone": "0901234567",
            "preferredDate": future_date,
            "privacyConsentAccepted": False,
        },
    ):
        r = http_client.post("/api/v1/public/studios/maison-c2-a/booking-requests", json=bad)
        assert r.status_code == 422, f"Expected 422 for {bad}, got {r.status_code}: {r.text}"

    # Valid anonymous submission with Idempotency-Key -> 201 + PII-free receipt
    valid_payload = {
        "serviceSlug": "goi-cuoi-a",
        "customerName": "Trần Thu Thảo",
        "customerPhone": "0903 555 888",
        "customerEmail": "thuthao@example.com",
        "preferredDate": future_date,
        "preferredTimeSlot": "09:00 - 11:00",
        "customerMessage": "Mình muốn tư vấn thêm về concept ánh sáng tự nhiên.",
        "privacyConsentAccepted": True,
    }
    sub1 = http_client.post(
        "/api/v1/public/studios/maison-c2-a/booking-requests",
        headers={"Idempotency-Key": "pub-inq-idem-001"},
        json=valid_payload,
    )
    assert sub1.status_code == 201, sub1.text
    receipt = sub1.json()
    assert receipt["inquiryCode"].startswith("INQ-")
    assert receipt["status"] == "new"
    assert receipt["studioDisplayName"] == "Maison Lụa C2"
    assert receipt["serviceName"] == "Gói Maison Lụa C2"
    # Strictly PII-free public response
    assert "0903" not in sub1.text
    assert "thuthao@example.com" not in sub1.text
    assert "Trần Thu Thảo" not in sub1.text

    # Idempotent replay returns 200 with exact same inquiryCode
    sub_replay = http_client.post(
        "/api/v1/public/studios/maison-c2-a/booking-requests",
        headers={"Idempotency-Key": "pub-inq-idem-001"},
        json=valid_payload,
    )
    assert sub_replay.status_code == 200
    assert sub_replay.json()["inquiryCode"] == receipt["inquiryCode"]

    # Same Idempotency-Key with different payload -> 409 IDEMPOTENCY_KEY_CONFLICT
    sub_conflict = http_client.post(
        "/api/v1/public/studios/maison-c2-a/booking-requests",
        headers={"Idempotency-Key": "pub-inq-idem-001"},
        json={**valid_payload, "customerName": "Other Name"},
    )
    assert sub_conflict.status_code == 409
    assert sub_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # Duplicate submission without Idempotency-Key inside 10-min window -> 409
    sub_dup = http_client.post(
        "/api/v1/public/studios/maison-c2-a/booking-requests",
        json=valid_payload,
    )
    assert sub_dup.status_code == 409
    assert sub_dup.json()["error"]["code"] == "DUPLICATE_INQUIRY_SUBMISSION"

    # Verify ZERO side effects on customers, bookings, resource assignments, or financial ledger
    # and verify PII-free transactional outbox event was enqueued!
    with db_session_factory() as db:
        assert db.scalar(select(func.count(Customer.id))) == 0
        assert db.scalar(select(func.count(StudioServiceBooking.id))) == 0
        assert db.scalar(select(func.count(StudioBooking.id))) == 0
        assert db.scalar(select(func.count(StudioBookingResourceAssignment.id))) == 0
        assert db.scalar(select(func.count(FinancialJournalEntry.id))) == 0

        outbox_evt = db.scalar(
            select(NotificationOutboxEvent).where(
                NotificationOutboxEvent.tenant_id == tenant_a,
                NotificationOutboxEvent.event_type
                == NotificationEventType.PUBLIC_BOOKING_INQUIRY_RECEIVED.value,
            )
        )
        assert outbox_evt is not None
        outbox_str = str(outbox_evt.payload_json)
        assert receipt["inquiryCode"] in outbox_str
        assert "0903" not in outbox_str
        assert "thuthao@example.com" not in outbox_str


def test_c2_staff_inbox_rbac_isolation_and_concurrent_conversion(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_a = _seed_tenant(db, name="Maison Conv A", prefix="c2ca")
        tenant_b = _seed_tenant(db, name="Vân Sáng Conv B", prefix="c2cb")

    owner_a = _login(http_client, "c2ca-owner@studioflow.vn", tenant_a)
    staff_a = _login(http_client, "c2ca-staff@studioflow.vn", tenant_a)
    cashier_a = _login(http_client, "c2ca-cashier@studioflow.vn", tenant_a)
    owner_b = _login(http_client, "c2cb-owner@studioflow.vn", tenant_b)

    _setup_published_studio_with_service(
        http_client,
        owner_a,
        studio_slug="maison-conv-a",
        studio_name="Maison Conv A",
        pkg_code="C2-CONV-A",
        service_slug="goi-conv-a",
    )

    future_date = ((datetime.now(UTC) + timedelta(hours=7)).date() + timedelta(days=20)).isoformat()
    sub = http_client.post(
        "/api/v1/public/studios/maison-conv-a/booking-requests",
        json={
            "serviceSlug": "goi-conv-a",
            "customerName": "Lê Hoàng Nam",
            "customerPhone": "0912 345 678",
            "customerEmail": "hoangnam@example.com",
            "preferredDate": future_date,
            "preferredTimeSlot": "14:00 - 16:00",
            "customerMessage": "Tư vấn lịch chụp cuối tuần.",
            "privacyConsentAccepted": True,
        },
    )
    assert sub.status_code == 201, sub.text

    # Unauthenticated -> 401; Cashier -> 403
    assert http_client.get("/api/v1/studio/inquiries").status_code == 401
    assert http_client.get("/api/v1/studio/inquiries", headers=cashier_a).status_code == 403

    # Staff A sees inquiry; Tenant B sees 0 inquiries (strict cross-tenant isolation)
    list_a = http_client.get("/api/v1/studio/inquiries", headers=staff_a)
    assert list_a.status_code == 200
    assert list_a.json()["total"] == 1
    inquiry_id = list_a.json()["items"][0]["id"]

    list_b = http_client.get("/api/v1/studio/inquiries", headers=owner_b)
    assert list_b.status_code == 200
    assert list_b.json()["total"] == 0
    assert (
        http_client.get(f"/api/v1/studio/inquiries/{inquiry_id}", headers=owner_b).status_code
        == 404
    )

    # Staff A marks inquiry as contacting + adds consultation notes
    upd = http_client.patch(
        f"/api/v1/studio/inquiries/{inquiry_id}",
        headers=staff_a,
        json={
            "expectedVersion": 1,
            "status": "contacting",
            "consultationNotes": "Đã gọi xác nhận khung giờ chiều 14:00.",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["status"] == "contacting"
    assert upd.json()["version"] == 2

    # Stale expectedVersion -> 409 STALE_VERSION
    assert (
        http_client.patch(
            f"/api/v1/studio/inquiries/{inquiry_id}",
            headers=staff_a,
            json={"expectedVersion": 1, "consultationNotes": "Stale"},
        ).status_code
        == 409
    )

    # 8 concurrent conversion requests against the SAME inquiry -> EXACTLY ONE succeeds!
    base_url = str(http_client.base_url)

    def _fire_convert(idx: int) -> int:
        with httpx.Client(base_url=base_url, timeout=15.0) as worker_client:
            res = worker_client.post(
                f"/api/v1/studio/inquiries/{inquiry_id}/convert",
                headers={**staff_a, "Idempotency-Key": f"conv-race-{idx}"},
                json={
                    "expectedVersion": 2,
                    "startsAt": f"{future_date}T14:00:00+07:00",
                    "endsAt": f"{future_date}T16:00:00+07:00",
                    "studioTimezone": "Asia/Ho_Chi_Minh",
                },
            )
            return res.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_fire_convert, range(8)))

    assert results.count(201) == 1, f"Expected exactly 1 conversion success, got {results}"
    assert results.count(409) == 7, f"Expected 7 conflict rejections, got {results}"

    # Verify DB invariants: EXACTLY 1 draft service booking, 1 customer, 0 reservations, 0 ledger
    with db_session_factory() as db:
        bookings = list(
            db.scalars(
                select(StudioServiceBooking).where(StudioServiceBooking.tenant_id == tenant_a)
            ).all()
        )
        assert len(bookings) == 1
        assert bookings[0].status == "draft"
        studio_bks = list(
            db.scalars(select(StudioBooking).where(StudioBooking.tenant_id == tenant_a)).all()
        )
        assert len(studio_bks) == 1
        assert studio_bks[0].status == "draft"
        assert db.scalar(select(func.count(StudioBookingResourceAssignment.id))) == 0
        assert db.scalar(select(func.count(FinancialJournalEntry.id))) == 0
        customers = list(
            db.scalars(select(Customer).where(Customer.tenant_id == tenant_a)).all()
        )
        assert len(customers) == 1
        existing_customer_id = customers[0].id

    # Second inquiry from the SAME phone -> detail shows matchingCustomers -> explicit reuse works!
    future_date_2 = (
        (datetime.now(UTC) + timedelta(hours=7)).date() + timedelta(days=25)
    ).isoformat()
    sub2 = http_client.post(
        "/api/v1/public/studios/maison-conv-a/booking-requests",
        json={
            "serviceSlug": "goi-conv-a",
            "customerName": "Lê Hoàng Nam",
            "customerPhone": "0912345678",
            "preferredDate": future_date_2,
            "privacyConsentAccepted": True,
        },
    )
    assert sub2.status_code == 201
    list_after = http_client.get("/api/v1/studio/inquiries?status=new", headers=owner_a).json()
    inq2_id = list_after["items"][0]["id"]
    detail2 = http_client.get(f"/api/v1/studio/inquiries/{inq2_id}", headers=owner_a).json()
    assert any(m["id"] == str(existing_customer_id) for m in detail2["matchingCustomers"])

    conv2 = http_client.post(
        f"/api/v1/studio/inquiries/{inq2_id}/convert",
        headers={**owner_a, "Idempotency-Key": "reuse-cust-001"},
        json={
            "expectedVersion": 1,
            "existingCustomerId": str(existing_customer_id),
            "startsAt": f"{future_date_2}T09:00:00+07:00",
            "endsAt": f"{future_date_2}T11:00:00+07:00",
        },
    )
    assert conv2.status_code == 201, conv2.text
    assert conv2.json()["createdNewCustomer"] is False
    assert conv2.json()["customerId"] == str(existing_customer_id)
    assert conv2.json()["bookingStatus"] == "draft"

    # Idempotent replay of conv2 returns exact same booking without creating a duplicate
    conv2_replay = http_client.post(
        f"/api/v1/studio/inquiries/{inq2_id}/convert",
        headers={**owner_a, "Idempotency-Key": "reuse-cust-001"},
        json={
            "expectedVersion": 1,
            "existingCustomerId": str(existing_customer_id),
            "startsAt": f"{future_date_2}T09:00:00+07:00",
            "endsAt": f"{future_date_2}T11:00:00+07:00",
        },
    )
    assert conv2_replay.status_code == 201
    assert conv2_replay.json()["serviceBookingId"] == conv2.json()["serviceBookingId"]


def test_c2_rate_limit_and_migration_0028_roundtrip(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    limited_settings = Settings(
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PUBLIC_INQUIRY_RATE_LIMIT_PER_MINUTE=3,
    )
    app = create_app(settings=limited_settings, include_phase0_spike_router=False)
    future_date = ((datetime.now(UTC) + timedelta(hours=7)).date() + timedelta(days=7)).isoformat()
    with TestClient(app) as tc:
        statuses = [
            tc.post(
                "/api/v1/public/studios/nonexistent-rate/booking-requests",
                json={
                    "customerName": "Rate Test",
                    "customerPhone": "0901234567",
                    "preferredDate": future_date,
                    "privacyConsentAccepted": True,
                },
            ).status_code
            for _ in range(5)
        ]
        assert statuses[:3] == [404, 404, 404]
        assert 429 in statuses[3:]

    # Migration 20261228_0028 downgrade -> upgrade round-trip on PostgreSQL 16
    run_alembic_downgrade(migrated_database_url, "20261228_0027")
    with db_session_factory() as db:
        assert (
            db.execute(text("SELECT to_regclass('public.public_booking_inquiries')")).scalar_one()
            is None
        )
    run_alembic_upgrade(migrated_database_url, EXPECTED_ALEMBIC_HEAD)
    with db_session_factory() as db:
        assert (
            db.execute(text("SELECT to_regclass('public.public_booking_inquiries')")).scalar_one()
            == "public_booking_inquiries"
        )
