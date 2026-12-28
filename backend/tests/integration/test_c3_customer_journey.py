"""Batch C3 Integration & Security Tests — Customer Journey Access Grants & Session Isolation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.customer_portal.models import (
    CustomerJourneyAccessEvent,
    CustomerJourneyAccessGrant,
)
from app.modules.finance.models import FinancialJournalEntry
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.scheduling.models import StudioBooking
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


def _login(client: TestClient, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def _create_package_and_customer(
    client: TestClient, headers: dict[str, str], suffix: str
) -> tuple[str, str]:
    cust_res = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "fullName": f"Khách Hàng C3 {suffix}",
            "phone": f"0908111{suffix[-3:]}",
            "email": f"cust-{suffix}@example.com",
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    customer_id = cust_res.json()["id"]

    pkg_res = client.post(
        "/api/v1/studio/packages",
        headers=headers,
        json={
            "code": f"C3-PKG-{suffix}",
            "name": f"Gói Chụp Editorial {suffix}",
            "category": "wedding_studio",
            "customerDescription": "Gói chụp ánh sáng tự nhiên dành cho cặp đôi.",
            "plannedDurationMinutes": 150,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 25,
            "includedDeliveredPhotosCount": 90,
            "includesMakeup": True,
            "includesCostumeRental": True,
            "costumeAllowanceCount": 2,
            "referencePriceVnd": 11500000,
            "items": [],
        },
    )
    assert pkg_res.status_code == 201, pkg_res.text
    pkg = pkg_res.json()
    ver_id = pkg["versions"][0]["id"]
    pub_res = client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{ver_id}/publish",
        headers=headers,
    )
    assert pub_res.status_code == 200, pub_res.text
    return ver_id, customer_id


def _create_draft_service_booking(
    client: TestClient,
    headers: dict[str, str],
    *,
    customer_id: str,
    package_version_id: str,
    code_suffix: str,
    starts_at: datetime,
) -> dict:
    res = client.post(
        "/api/v1/studio/service-bookings",
        headers=headers,
        json={
            "bookingCode": f"C3-BK-{code_suffix}",
            "customerId": customer_id,
            "packageVersionId": package_version_id,
            "notes": "INTERNAL STAFF NOTE: VIP discount discussion do not show customer",
            "sessions": [
                {
                    "startsAt": starts_at.isoformat(),
                    "endsAt": (starts_at + timedelta(hours=2)).isoformat(),
                    "studioTimezone": "Asia/Ho_Chi_Minh",
                }
            ],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_c3_journey_grant_lifecycle_security_isolation_rbac_and_concurrency(
    migrated_database_url: str,
    clean_db: None,
    tmp_path,
) -> None:
    _ = clean_db
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
    )
    app = create_app(settings)
    SessionLocal: sessionmaker[Session] = app.state.session_factory

    with SessionLocal() as db:
        tenant_a_id = _seed_tenant(db, name="C3 Studio A", prefix="c3a")
        tenant_b_id = _seed_tenant(db, name="C3 Studio B", prefix="c3b")

    with TestClient(app) as client:
        owner_a_h = _login(client, "c3a-owner@studioflow.vn", tenant_a_id)
        staff_a_h = _login(client, "c3a-staff@studioflow.vn", tenant_a_id)
        cashier_a_h = _login(client, "c3a-cashier@studioflow.vn", tenant_a_id)
        owner_b_h = _login(client, "c3b-owner@studioflow.vn", tenant_b_id)

        pkg_ver_a, cust_a1 = _create_package_and_customer(client, owner_a_h, "101")
        base_dt = datetime.now(UTC) + timedelta(days=10)
        bk_a1 = _create_draft_service_booking(
            client,
            owner_a_h,
            customer_id=cust_a1,
            package_version_id=pkg_ver_a,
            code_suffix="A1",
            starts_at=base_dt,
        )
        bk_a2 = _create_draft_service_booking(
            client,
            owner_a_h,
            customer_id=cust_a1,
            package_version_id=pkg_ver_a,
            code_suffix="A2",
            starts_at=base_dt + timedelta(days=2),
        )

        # 1. RBAC: Staff can read (200) but NOT issue (403); Cashier denied all (403)
        assert (
            client.get(
                f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
                headers=staff_a_h,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
                headers=staff_a_h,
                json={"expiresInDays": 14},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
                headers=cashier_a_h,
            ).status_code
            == 403
        )
        # Cross-tenant staff access rejected (404)
        assert (
            client.get(
                f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
                headers=owner_b_h,
            ).status_code
            == 404
        )

        # 2. Owner issues journey grants for Booking A1 & Booking A2 (same customer)
        issue_a1 = client.post(
            f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
            headers=owner_a_h,
            json={"label": "Primary client link", "expiresInDays": 14},
        )
        assert issue_a1.status_code == 201, issue_a1.text
        g1_data = issue_a1.json()
        grant_a1_id = g1_data["grant"]["id"]
        raw_token_a1 = g1_data["accessToken"]
        assert g1_data["portalPath"] == f"/portal/journey/{grant_a1_id}#grant={raw_token_a1}"

        issue_a2 = client.post(
            f"/api/v1/studio/service-bookings/{bk_a2['id']}/journey-access",
            headers=owner_a_h,
            json={"label": "Second booking link", "expiresInDays": 14},
        )
        assert issue_a2.status_code == 201
        grant_a2_id = issue_a2.json()["grant"]["id"]

        # Verify DB stores ONLY SHA-256 hash and zero financial/reservation side effects
        with SessionLocal() as db:
            grant_row = db.scalar(
                select(CustomerJourneyAccessGrant).where(
                    CustomerJourneyAccessGrant.id == UUID(grant_a1_id)
                )
            )
            assert grant_row is not None
            assert grant_row.token_hash != raw_token_a1
            assert len(grant_row.token_hash) == 64

            events = list(
                db.scalars(
                    select(CustomerJourneyAccessEvent).where(
                        CustomerJourneyAccessEvent.service_booking_id == UUID(bk_a1["id"])
                    )
                )
            )
            assert len(events) >= 1
            for ev in events:
                assert raw_token_a1 not in (ev.details or "")

            ledger_rows = list(
                db.scalars(
                    select(FinancialJournalEntry).where(
                        FinancialJournalEntry.tenant_id == tenant_a_id
                    )
                )
            )
            assert len(ledger_rows) == 0
            sbs = list(
                db.scalars(
                    select(StudioBooking).where(StudioBooking.tenant_id == tenant_a_id)
                )
            )
            assert all(sb.status == "draft" for sb in sbs)

        # 3. Invalid token / wrong journeyId rejected (403 JOURNEY_ACCESS_DENIED)
        bad_tok = client.post(
            f"/api/v1/portal/journey/{grant_a1_id}/exchange",
            json={"accessToken": "not-a-valid-secret-token-value-12345"},
        )
        assert bad_tok.status_code == 403
        assert bad_tok.json()["error"]["code"] == "JOURNEY_ACCESS_DENIED"

        wrong_journey = client.post(
            f"/api/v1/portal/journey/{grant_a2_id}/exchange",
            json={"accessToken": raw_token_a1},
        )
        assert wrong_journey.status_code == 403
        assert wrong_journey.json()["error"]["code"] == "JOURNEY_ACCESS_DENIED"

        # 4. Valid exchange sets HttpOnly cookie sf_journey_session & security headers
        exch = client.post(
            f"/api/v1/portal/journey/{grant_a1_id}/exchange",
            json={"accessToken": raw_token_a1},
        )
        assert exch.status_code == 200, exch.text
        assert exch.headers.get("referrer-policy") == "no-referrer"
        assert "no-store" in (exch.headers.get("cache-control") or "")
        assert exch.headers.get("x-content-type-options") == "nosniff"
        journey_cookie = exch.cookies.get("sf_journey_session")
        assert journey_cookie

        # Live session check succeeds on grant_a1_id
        sess_ok = client.get(
            f"/api/v1/portal/journey/{grant_a1_id}/session",
            cookies={"sf_journey_session": journey_cookie},
        )
        assert sess_ok.status_code == 200

        # Cross-booking (same customer!) attempt rejected immediately
        cross_bk = client.get(
            f"/api/v1/portal/journey/{grant_a2_id}/session",
            cookies={"sf_journey_session": journey_cookie},
        )
        assert cross_bk.status_code == 403
        assert cross_bk.json()["error"]["code"] == "JOURNEY_ACCESS_DENIED"

        # Staff JWT rejected on journey portal; journey JWT rejected on photo album portal
        with TestClient(app) as isolated_client:
            staff_on_portal = isolated_client.get(
                f"/api/v1/portal/journey/{grant_a1_id}/session",
                headers={"Authorization": owner_a_h["Authorization"]},
            )
            assert staff_on_portal.status_code == 403

            journey_on_album = isolated_client.get(
                f"/api/v1/portal/albums/{uuid4()}",
                cookies={"sf_portal_session": journey_cookie},
            )
            assert journey_on_album.status_code == 403

        # 5. Immediate revocation invalidates active HttpOnly session on next request
        rev = client.post(
            f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access/{grant_a1_id}/revoke",
            headers=owner_a_h,
        )
        assert rev.status_code == 200
        assert rev.json()["status"] == "revoked"

        after_rev = client.get(
            f"/api/v1/portal/journey/{grant_a1_id}/session",
            cookies={"sf_journey_session": journey_cookie},
        )
        assert after_rev.status_code == 403
        assert after_rev.json()["error"]["code"] == "JOURNEY_ACCESS_REVOKED"

        # 6. Replacement flow atomically revokes previous grant and issues new link
        rep = client.post(
            f"/api/v1/studio/service-bookings/{bk_a2['id']}/journey-access/{grant_a2_id}/replace",
            headers=owner_a_h,
            json={"expiresInDays": 10},
        )
        assert rep.status_code == 201
        rep_grant_id = rep.json()["grant"]["id"]
        rep_raw_token = rep.json()["accessToken"]
        assert rep_grant_id != grant_a2_id

        # Expired grant rejection
        with SessionLocal() as db:
            g_exp = db.scalar(
                select(CustomerJourneyAccessGrant).where(
                    CustomerJourneyAccessGrant.id == UUID(rep_grant_id)
                )
            )
            assert g_exp is not None
            g_exp.expires_at = datetime.now(UTC) - timedelta(minutes=5)
            db.commit()

        exp_res = client.post(
            f"/api/v1/portal/journey/{rep_grant_id}/exchange",
            json={"accessToken": rep_raw_token},
        )
        assert exp_res.status_code == 403
        assert exp_res.json()["error"]["code"] == "JOURNEY_ACCESS_EXPIRED"

        # 7. Concurrent issuance & revocation safety
        def _issue_once(idx: int) -> int:
            with TestClient(app) as tc:
                r = tc.post(
                    f"/api/v1/studio/service-bookings/{bk_a1['id']}/journey-access",
                    headers=owner_a_h,
                    json={"label": f"Concurrent {idx}", "expiresInDays": 7, "replaceActive": True},
                )
                return r.status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            codes = list(pool.map(_issue_once, range(6)))
        assert all(c == 201 for c in codes)

        # 8. Rate-limit enforcement on token exchange
        orig_limit = app.state.settings.customer_journey_rate_limit_per_minute
        try:
            app.state.settings.customer_journey_rate_limit_per_minute = 3
            statuses = []
            for _ in range(5):
                r = client.post(
                    f"/api/v1/portal/journey/{uuid4()}/exchange",
                    headers={"X-Forwarded-For": "203.0.113.77"},
                    json={"accessToken": "aaaaaaaaaaaaaaaaaaaaaaaa"},
                )
                statuses.append(r.status_code)
            assert 429 in statuses
        finally:
            app.state.settings.customer_journey_rate_limit_per_minute = orig_limit

        # 9. Customer preparation notes validation & isolation from internal notes
        bad_prep = client.patch(
            f"/api/v1/studio/service-bookings/{bk_a1['id']}/customer-preparation",
            headers=owner_a_h,
            json={"customerPreparationNotes": "<script>alert(1)</script>"},
        )
        assert bad_prep.status_code == 422

        ok_prep = client.patch(
            f"/api/v1/studio/service-bookings/{bk_a1['id']}/customer-preparation",
            headers=owner_a_h,
            json={"customerPreparationNotes": "Vui lòng đến trước 15 phút và mang giày màu sáng."},
        )
        assert ok_prep.status_code == 200
        assert (
            ok_prep.json()["customerPreparationNotes"]
            == "Vui lòng đến trước 15 phút và mang giày màu sáng."
        )


def test_c3_migration_0029_downgrade_upgrade_roundtrip(
    migrated_database_url: str,
) -> None:
    """Verify Alembic 20261228_0029 cleanly downgrades to 0028 and upgrades back to head."""
    assert EXPECTED_ALEMBIC_HEAD >= "20261228_0029"
    run_alembic_upgrade(migrated_database_url, "head")
    run_alembic_downgrade(migrated_database_url, "20261228_0028")
    run_alembic_upgrade(migrated_database_url, "head")


def _make_tiny_jpeg_bytes() -> bytes:
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    img = Image.new("RGB", (120, 90), color=(180, 155, 130))
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_c3_read_models_state_projection_multi_session_reschedule_and_album_isolation(
    migrated_database_url: str,
    clean_db: None,
    tmp_path,
) -> None:
    """Prove allowlisted projection, multi-session/reschedule/cancel, and strict album isolation."""
    _ = clean_db
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
    )
    app = create_app(settings)
    SessionLocal: sessionmaker[Session] = app.state.session_factory

    with SessionLocal() as db:
        tenant_a_id = _seed_tenant(db, name="Maison C3 Read", prefix="c3r")

    with TestClient(app) as client:
        owner_h = _login(client, "c3r-owner@studioflow.vn", tenant_a_id)

        # Publish public studio profile so published contact info appears in journey portal
        assert (
            client.put(
                "/api/v1/public-site/profile",
                headers=owner_h,
                json={
                    "slug": "maison-c3-read",
                    "displayName": "Maison C3 Studio",
                    "tagline": "Ảnh cưới ánh sáng tự nhiên",
                    "contactPhone": "0901 234 567",
                    "contactEmail": "hello@maisonc3.vn",
                    "businessAddress": "42 Xuân Thủy, Thảo Điền",
                    "openingHours": "09:00 - 20:00",
                    "socialLinks": {"instagram": "https://instagram.com/maisonc3"},
                },
            ).status_code
            == 200
        )
        assert client.post("/api/v1/public-site/publish", headers=owner_h).status_code == 200

        # Create customer, studio location/room/photographer, and 2-session service package
        cust_res = client.post(
            "/api/v1/customers",
            headers=owner_h,
            json={
                "fullName": "Nguyễn Hoàng Mai",
                "phone": "0909888777",
                "email": "hoangmai.private@example.com",
            },
        )
        assert cust_res.status_code == 201
        customer_id = cust_res.json()["id"]

        room_res = client.post(
            "/api/v1/studio/resources",
            headers=owner_h,
            json={
                "code": "RM-C3-01",
                "name": "Phòng Chụp Ánh Sáng 1",
                "resourceType": "studio_room",
            },
        )
        assert room_res.status_code == 201, room_res.text
        room_id = room_res.json()["id"]

        pkg_res = client.post(
            "/api/v1/studio/packages",
            headers=owner_h,
            json={
                "code": "C3-MULTI-2S",
                "name": "Gói Pre-Wedding 2 Buổi",
                "category": "pre_wedding",
                "customerDescription": "Hai buổi chụp ánh sáng tự nhiên và ngoại cảnh.",
                "plannedDurationMinutes": 180,
                "requiredSessionsCount": 2,
                "includedEditedPhotosCount": 2,
                "includedDeliveredPhotosCount": 2,
                "includesMakeup": True,
                "includesCostumeRental": False,
                "costumeAllowanceCount": 0,
                "referencePriceVnd": 18000000,
                "notes": "INTERNAL PRICING MARGIN 45% SECRET",
                "items": [
                    {
                        "itemType": "deliverable",
                        "label": "Album lụa 30x30cm",
                        "quantity": 1,
                        "isRequired": True,
                    },
                    {
                        "itemType": "resource_requirement",
                        "resourceType": "studio_room",
                        "label": "INTERNAL ROOM REQUIREMENT SECRET",
                        "quantity": 1,
                        "isRequired": True,
                    },
                ],
            },
        )
        assert pkg_res.status_code == 201, pkg_res.text
        pkg = pkg_res.json()
        ver_id = pkg["versions"][0]["id"]
        assert (
            client.post(
                f"/api/v1/studio/packages/{pkg['id']}/versions/{ver_id}/publish",
                headers=owner_h,
            ).status_code
            == 200
        )

        # Create 2-session draft service booking with sensitive internal notes
        t1 = datetime.now(UTC) + timedelta(days=5)
        t2 = datetime.now(UTC) + timedelta(days=7)
        bk_res = client.post(
            "/api/v1/studio/service-bookings",
            headers=owner_h,
            json={
                "bookingCode": "C3-MULTI-01",
                "customerId": customer_id,
                "packageVersionId": ver_id,
                "notes": "INTERNAL STAFF NOTE: Customer asked for special internal discount",
                "sessions": [
                    {
                        "startsAt": t1.isoformat(),
                        "endsAt": (t1 + timedelta(hours=2)).isoformat(),
                        "studioTimezone": "Asia/Ho_Chi_Minh",
                        "assignments": [{"resourceId": room_id, "roleLabel": "Phòng chụp"}],
                    },
                    {
                        "startsAt": t2.isoformat(),
                        "endsAt": (t2 + timedelta(hours=2)).isoformat(),
                        "studioTimezone": "Asia/Ho_Chi_Minh",
                        "assignments": [{"resourceId": room_id, "roleLabel": "Phòng chụp"}],
                    },
                ],
            },
        )
        assert bk_res.status_code == 201, bk_res.text
        bk = bk_res.json()
        bk_id = bk["id"]

        # Set explicit customer preparation instructions
        assert (
            client.patch(
                f"/api/v1/studio/service-bookings/{bk_id}/customer-preparation",
                headers=owner_h,
                json={"customerPreparationNotes": "Đến trước 15 phút và mang giày màu kem."},
            ).status_code
            == 200
        )

        # Issue journey grant and exchange for HttpOnly journey cookie
        g_res = client.post(
            f"/api/v1/studio/service-bookings/{bk_id}/journey-access",
            headers=owner_h,
            json={"expiresInDays": 14},
        )
        assert g_res.status_code == 201
        journey_id = g_res.json()["grant"]["id"]
        raw_token = g_res.json()["accessToken"]

        with TestClient(app) as customer_client:
            ex = customer_client.post(
                f"/api/v1/portal/journey/{journey_id}/exchange",
                json={"accessToken": raw_token},
            )
            assert ex.status_code == 200

            # 1. Draft booking state & strict privacy allowlist check
            view_draft = customer_client.get(f"/api/v1/portal/journey/{journey_id}")
            assert view_draft.status_code == 200, view_draft.text
            raw_text = view_draft.text
            assert "INTERNAL STAFF NOTE" not in raw_text
            assert "INTERNAL PRICING MARGIN" not in raw_text
            assert "INTERNAL ROOM REQUIREMENT" not in raw_text
            assert "0909888777" not in raw_text
            assert "hoangmai.private@example.com" not in raw_text
            data_draft = view_draft.json()
            assert data_draft["journeyStage"] == "draft_booking"
            assert data_draft["customer"]["greetingName"] == "Nguyễn Hoàng Mai"
            assert (
                data_draft["booking"]["preparationInstructions"]
                == "Đến trước 15 phút và mang giày màu kem."
            )
            assert "Album lụa 30x30cm" in data_draft["packageSummary"]["highlights"]
            assert len(data_draft["sessions"]) == 2
            assert data_draft["albumAvailability"] == "unavailable"

            # 2. Confirm booking -> scheduled_session; reschedule Session 1 -> superseded excluded
            conf = client.post(
                f"/api/v1/studio/service-bookings/{bk_id}/confirm",
                headers={**owner_h, "Idempotency-Key": "c3-confirm-multi-01"},
                json={"expectedVersion": bk["version"]},
            )
            assert conf.status_code == 200, conf.text
            bk = conf.json()
            s1_link_id = bk["sessions"][0]["id"]

            t1_new = t1 + timedelta(hours=3)
            resched = client.post(
                f"/api/v1/studio/service-bookings/{bk_id}/reschedule",
                headers={**owner_h, "Idempotency-Key": "c3-resched-s1"},
                json={
                    "expectedVersion": bk["version"],
                    "sessionLinkId": s1_link_id,
                    "newStartsAt": t1_new.isoformat(),
                    "newEndsAt": (t1_new + timedelta(hours=2)).isoformat(),
                    "studioTimezone": "Asia/Ho_Chi_Minh",
                    "assignments": [{"resourceId": room_id, "roleLabel": "Phòng chụp"}],
                    "reason": "Khách đổi sang buổi chiều",
                },
            )
            assert resched.status_code == 200, resched.text
            bk = resched.json()

            view_sched = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
            assert view_sched["journeyStage"] == "scheduled_session"
            # Still strictly 2 current sessions (superseded S1 excluded!), S1 marked rescheduled
            assert len(view_sched["sessions"]) == 2
            assert view_sched["sessions"][0]["wasRescheduled"] is True
            assert view_sched["sessions"][1]["wasRescheduled"] is False

            # 3. Complete both sessions -> completed_session
            current_sbs = [s["studioBooking"]["id"] for s in bk["sessions"] if s["isCurrent"]]
            for sb_id in current_sbs:
                comp = client.post(
                    f"/api/v1/studio/service-bookings/{bk_id}/sessions/{sb_id}/complete",
                    headers=owner_h,
                    json={"expectedVersion": bk["version"]},
                )
                assert comp.status_code == 200, comp.text
                bk = comp.json()

            view_comp = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
            assert view_comp["journeyStage"] == "completed_session"

            # 4. Create unlinked private album for the SAME customer -> MUST NOT be exposed!
            unlinked_album = client.post(
                "/api/v1/photo-albums",
                headers=owner_h,
                json={"customerId": customer_id, "title": "Unlinked Other Album"},
            ).json()
            client.post(
                f"/api/v1/photo-albums/{unlinked_album['id']}/assets",
                headers=owner_h,
                files={"file": ("u.jpg", _make_tiny_jpeg_bytes(), "image/jpeg")},
            )
            assert (
                client.post(
                    f"/api/v1/photo-albums/{unlinked_album['id']}/publish", headers=owner_h
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/v1/photo-albums/{unlinked_album['id']}/access-links",
                    headers=owner_h,
                    json={"expiresInHours": 48, "allowDownload": True},
                ).status_code
                == 201
            )

            assert (
                customer_client.post(
                    f"/api/v1/portal/journey/{journey_id}/albums/{unlinked_album['id']}/open-session"
                ).status_code
                == 403
            )
            assert (
                customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()["albums"] == []
            )

            # 5. Start Production -> in_progress -> ready_for_review -> link draft album -> publish
            job_res = client.post(
                "/api/v1/studio/production-jobs",
                headers=owner_h,
                json={
                    "serviceBookingId": bk_id,
                    "notes": "INTERNAL RETOUCH NOTE: fix backdrop shadow",
                },
            )
            assert job_res.status_code == 201, job_res.text
            job = job_res.json()

            tr1 = client.post(
                f"/api/v1/studio/production-jobs/{job['id']}/transition",
                headers=owner_h,
                json={"expectedVersion": job["version"], "targetStatus": "in_progress"},
            )
            assert tr1.status_code == 200
            job = tr1.json()
            v_prod = customer_client.get(f"/api/v1/portal/journey/{journey_id}")
            assert "INTERNAL RETOUCH NOTE" not in v_prod.text
            assert v_prod.json()["journeyStage"] == "production_in_progress"
            assert v_prod.json()["albumAvailability"] == "preparing"

            # Update edited count and move to ready_for_review WITHOUT album authorization yet:
            # MUST NOT advertise customer_review_available or album_ready before real album auth!
            upd_job = client.patch(
                f"/api/v1/studio/production-jobs/{job['id']}",
                headers=owner_h,
                json={"expectedVersion": job["version"], "editedPhotosCompletedCount": 2},
            )
            assert upd_job.status_code == 200
            job = upd_job.json()
            tr2 = client.post(
                f"/api/v1/studio/production-jobs/{job['id']}/transition",
                headers=owner_h,
                json={"expectedVersion": job["version"], "targetStatus": "ready_for_review"},
            )
            assert tr2.status_code == 200
            job = tr2.json()
            v_review_no_auth = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
            assert v_review_no_auth["journeyStage"] == "production_in_progress"
            assert v_review_no_auth["albumAvailability"] == "preparing"

            # Create & link DRAFT album -> still preparing, open-session rejected (403)
            linked_album = client.post(
                "/api/v1/photo-albums",
                headers=owner_h,
                json={"customerId": customer_id, "title": "Bộ Ảnh Pre-Wedding Hoàng Mai"},
            ).json()
            asset1 = client.post(
                f"/api/v1/photo-albums/{linked_album['id']}/assets",
                headers=owner_h,
                files={"file": ("p1.jpg", _make_tiny_jpeg_bytes(), "image/jpeg")},
            ).json()
            asset2 = client.post(
                f"/api/v1/photo-albums/{linked_album['id']}/assets",
                headers=owner_h,
                files={"file": ("p2.jpg", _make_tiny_jpeg_bytes(), "image/jpeg")},
            ).json()
            link_res = client.post(
                f"/api/v1/studio/production-jobs/{job['id']}/link-album",
                headers=owner_h,
                json={"expectedVersion": job["version"], "photoAlbumId": linked_album["id"]},
            )
            assert link_res.status_code == 200, link_res.text
            job = link_res.json()

            assert (
                customer_client.post(
                    f"/api/v1/portal/journey/{journey_id}/albums/{linked_album['id']}/open-session"
                ).status_code
                == 403
            )

            # Publish album & issue an UNRELATED standalone album link:
            # Journey MUST NOT silently hijack the standalone album grant!
            assert (
                client.post(
                    f"/api/v1/photo-albums/{linked_album['id']}/publish", headers=owner_h
                ).status_code
                == 200
            )
            standalone_grant_res = client.post(
                f"/api/v1/photo-albums/{linked_album['id']}/access-links",
                headers=owner_h,
                json={"expiresInHours": 72, "allowDownload": True},
            )
            assert standalone_grant_res.status_code == 201
            standalone_token = standalone_grant_res.json()["accessToken"]

            v_unauth_journey = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
            assert v_unauth_journey["journeyStage"] == "production_in_progress"
            assert v_unauth_journey["albumAvailability"] == "preparing"
            assert v_unauth_journey["albums"] == []
            assert (
                customer_client.post(
                    f"/api/v1/portal/journey/{journey_id}/albums/{linked_album['id']}/open-session"
                ).status_code
                == 403
            )

            # Explicitly authorize album access FOR THIS SPECIFIC JOURNEY GRANT:
            # Now job=ready_for_review + authorized album -> customer_review_available!
            auth_alb_res = client.post(
                f"/api/v1/studio/service-bookings/{bk_id}/journey-access/{journey_id}/authorize-album",
                headers=owner_h,
                json={"allowDownload": True},
            )
            assert auth_alb_res.status_code == 200, auth_alb_res.text
            dedicated_alb_grant_id = auth_alb_res.json()["authorizedAlbumGrantId"]
            assert dedicated_alb_grant_id is not None
            assert dedicated_alb_grant_id != standalone_grant_res.json()["grant"]["id"]

            v_review_ready = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
            assert v_review_ready["journeyStage"] == "customer_review_available"
            assert v_review_ready["albumAvailability"] == "ready"
            assert len(v_review_ready["albums"]) == 1
            assert v_review_ready["albums"][0]["photoCount"] == 2

            # A SECOND journey grant on the same booking does NOT inherit this album authorization!
            g2 = client.post(
                f"/api/v1/studio/service-bookings/{bk_id}/journey-access",
                headers=owner_h,
                json={"expiresInDays": 7},
            ).json()
            with TestClient(app) as second_journey_client:
                assert (
                    second_journey_client.post(
                        f"/api/v1/portal/journey/{g2['grant']['id']}/exchange",
                        json={"accessToken": g2["accessToken"]},
                    ).status_code
                    == 200
                )
                assert (
                    second_journey_client.get(f"/api/v1/portal/journey/{g2['grant']['id']}").json()[
                        "albums"
                    ]
                    == []
                )
                assert (
                    second_journey_client.post(
                        f"/api/v1/portal/journey/{g2['grant']['id']}/albums/{linked_album['id']}/open-session"
                    ).status_code
                    == 403
                )

            # Cover thumbnail streams cleanly for authorized journey
            cov = customer_client.get(
                f"/api/v1/portal/journey/{journey_id}/albums/{linked_album['id']}/cover"
            )
            assert cov.status_code == 200
            assert cov.headers["content-type"] == "image/jpeg"

            # Open album gallery session via journey bridge & favorite asset1
            br = customer_client.post(
                f"/api/v1/portal/journey/{journey_id}/albums/{linked_album['id']}/open-session"
            )
            assert br.status_code == 200, br.text
            assert br.cookies.get("sf_portal_session")

            alb_view = customer_client.get(f"/api/v1/portal/albums/{linked_album['id']}")
            assert alb_view.status_code == 200
            assert (
                customer_client.put(
                    f"/api/v1/portal/albums/{linked_album['id']}/assets/{asset1['id']}/favorite"
                ).status_code
                == 200
            )
            dl = customer_client.get(
                f"/api/v1/portal/albums/{linked_album['id']}/assets/{asset1['id']}/download"
            )
            assert dl.status_code == 200

            # Independent standalone album session favorites asset2 ONLY -> ZERO collision!
            with TestClient(app) as standalone_client:
                assert (
                    standalone_client.post(
                        "/api/v1/portal/photo-sessions/exchange",
                        json={"accessToken": standalone_token},
                    ).status_code
                    == 200
                )
                st_before = standalone_client.get(
                    f"/api/v1/portal/albums/{linked_album['id']}"
                ).json()
                assert st_before["favoriteCount"] == 0
                assert (
                    standalone_client.put(
                        f"/api/v1/portal/albums/{linked_album['id']}/assets/{asset2['id']}/favorite"
                    ).status_code
                    == 200
                )

                # Journey still sees only asset1 favorited (count == 1)
                j_favs = customer_client.get(
                    f"/api/v1/portal/albums/{linked_album['id']}/favorites"
                ).json()
                assert j_favs["assetIds"] == [asset1["id"]]
                st_favs = standalone_client.get(
                    f"/api/v1/portal/albums/{linked_album['id']}/favorites"
                ).json()
                assert st_favs["assetIds"] == [asset2["id"]]

                # Transition to ready_for_delivery -> album_ready; deliver -> delivered
                tr3 = client.post(
                    f"/api/v1/studio/production-jobs/{job['id']}/transition",
                    headers=owner_h,
                    json={"expectedVersion": job["version"], "targetStatus": "ready_for_delivery"},
                )
                assert tr3.status_code == 200
                job = tr3.json()
                assert (
                    customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()[
                        "journeyStage"
                    ]
                    == "album_ready"
                )
                deliv = client.post(
                    f"/api/v1/studio/production-jobs/{job['id']}/deliver",
                    headers=owner_h,
                    json={"expectedVersion": job["version"]},
                )
                assert deliv.status_code == 200, deliv.text
                v_deliv = customer_client.get(f"/api/v1/portal/journey/{journey_id}").json()
                assert v_deliv["journeyStage"] == "delivered"
                assert v_deliv["albumAvailability"] == "delivered"

                # Revoking the JOURNEY GRANT immediately invalidates the journey-derived album
                # session while leaving the unrelated standalone album grant 100% ACTIVE!
                assert (
                    client.post(
                        f"/api/v1/studio/service-bookings/{bk_id}/journey-access/{journey_id}/revoke",
                        headers=owner_h,
                    ).status_code
                    == 200
                )
                assert (
                    customer_client.get(f"/api/v1/portal/journey/{journey_id}").status_code == 403
                )
                assert (
                    customer_client.get(f"/api/v1/portal/albums/{linked_album['id']}").status_code
                    == 403
                )
                # Standalone album session still works with its own independent favorite intact!
                st_after = standalone_client.get(f"/api/v1/portal/albums/{linked_album['id']}")
                assert st_after.status_code == 200
                assert st_after.json()["favoriteCount"] == 1

        # 6. Verify cancelled booking projection
        bk_cancel = _create_draft_service_booking(
            client,
            owner_h,
            customer_id=customer_id,
            package_version_id=ver_id,
            code_suffix="CANCEL",
            starts_at=datetime.now(UTC) + timedelta(days=15),
        )
        assert (
            client.post(
                f"/api/v1/studio/service-bookings/{bk_cancel['id']}/cancel",
                headers=owner_h,
                json={
                    "expectedVersion": bk_cancel["version"],
                    "reason": "Internal staff cancel reason",
                },
            ).status_code
            == 200
        )
        gc = client.post(
            f"/api/v1/studio/service-bookings/{bk_cancel['id']}/journey-access",
            headers=owner_h,
            json={"expiresInDays": 7},
        ).json()
        with TestClient(app) as cancel_client:
            assert (
                cancel_client.post(
                    f"/api/v1/portal/journey/{gc['grant']['id']}/exchange",
                    json={"accessToken": gc["accessToken"]},
                ).status_code
                == 200
            )
            vc = cancel_client.get(f"/api/v1/portal/journey/{gc['grant']['id']}")
            assert vc.status_code == 200
            assert "Internal staff cancel reason" not in vc.text
            assert vc.json()["journeyStage"] == "cancelled"

