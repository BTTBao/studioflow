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
    assert EXPECTED_ALEMBIC_HEAD == "20261228_0029"
    run_alembic_upgrade(migrated_database_url, "head")
    run_alembic_downgrade(migrated_database_url, "20261228_0028")
    run_alembic_upgrade(migrated_database_url, "head")
