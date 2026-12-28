from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.scheduling.models import StudioBooking, StudioBookingStatus
from app.modules.studio_services.models import (
    ServiceBookingStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
)
from app.modules.tenancy.models import TenantMembership


def _seed_tenant(db: Session, *, name: str, prefix: str) -> tuple[UUID, UUID, UUID]:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    owner_user_id: UUID | None = None
    for rc in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        u = User(
            email=f"{prefix}-{rc.value}@studioflow.vn",
            full_name=f"{prefix} {rc.value.title()}",
            password_hash=hash_password("StudioPass123!"),
            is_active=True,
        )
        db.add(u)
        db.flush()
        if rc == RoleCode.OWNER:
            owner_user_id = u.id
        db.add(
            TenantMembership(
                tenant_id=tenant.id,
                user_id=u.id,
                role_id=roles[rc.value].id,
                is_active=True,
            )
        )
    customer = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Customer",
        phone="0909555666",
        email=f"{prefix}-cust@studioflow.vn",
    )
    db.add(customer)
    db.commit()
    assert owner_user_id is not None
    return tenant.id, customer.id, owner_user_id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def _create_published_package(
    client: httpx.Client,
    headers: dict[str, str],
    *,
    code: str,
) -> tuple[str, str]:
    pkg = client.post(
        "/api/v1/studio/packages",
        headers=headers,
        json={
            "code": code,
            "name": "Calendar Query Package",
            "category": "wedding_studio",
            "plannedDurationMinutes": 120,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 10,
            "includedDeliveredPhotosCount": 15,
            "includesMakeup": False,
            "includesCostumeRental": False,
            "costumeAllowanceCount": 0,
            "referencePriceVnd": 4500000,
            "items": [],
        },
    )
    assert pkg.status_code == 201, pkg.text
    pkg_id = pkg.json()["id"]
    ver_id = pkg.json()["versions"][0]["id"]
    pub = client.post(
        f"/api/v1/studio/packages/{pkg_id}/versions/{ver_id}/publish",
        headers=headers,
    )
    assert pub.status_code == 200, pub.text
    return pkg_id, ver_id


def _bulk_insert_bookings(
    db: Session,
    *,
    tenant_id: UUID,
    customer_id: UUID,
    owner_user_id: UUID,
    package_id: UUID,
    package_version_id: UUID,
    prefix: str,
    count: int,
    base_start_utc: datetime,
    step_minutes: int = 30,
    duration_minutes: int = 90,
) -> list[str]:
    codes: list[str] = []
    snapshot = {
        "packageCode": "CAL-PKG",
        "packageName": "Calendar Query Package",
        "versionNumber": 1,
        "includedEditedPhotosCount": 10,
        "includedDeliveredPhotosCount": 15,
        "referencePriceVnd": 4500000,
        "currency": "VND",
        "includesCostumeRental": False,
    }
    for i in range(count):
        code = f"{prefix}-{i:04d}"
        codes.append(code)
        starts_at = base_start_utc + timedelta(minutes=i * step_minutes)
        ends_at = starts_at + timedelta(minutes=duration_minutes)
        svc = StudioServiceBooking(
            id=uuid4(),
            tenant_id=tenant_id,
            booking_code=code,
            customer_id=customer_id,
            package_id=package_id,
            package_version_id=package_version_id,
            package_snapshot_json=snapshot,
            status=ServiceBookingStatus.CONFIRMED.value,
            created_by_user_id=owner_user_id,
            updated_by_user_id=owner_user_id,
        )
        sb = StudioBooking(
            id=uuid4(),
            tenant_id=tenant_id,
            customer_id=customer_id,
            booking_code=f"{code}-S1",
            session_type="Calendar Bulk Session",
            status=StudioBookingStatus.CONFIRMED.value,
            starts_at=starts_at,
            ends_at=ends_at,
            studio_timezone="Asia/Ho_Chi_Minh",
            created_by_user_id=owner_user_id,
            updated_by_user_id=owner_user_id,
        )
        db.add(svc)
        db.add(sb)
        db.flush()
        db.add(
            StudioServiceBookingSession(
                id=uuid4(),
                tenant_id=tenant_id,
                service_booking_id=svc.id,
                studio_booking_id=sb.id,
                session_sequence=1,
                is_current=True,
            )
        )
    db.commit()
    return codes


def test_v03_calendar_date_range_boundaries_multisession_timezone_and_validation(
    clean_db: None,
    db_session_factory: sessionmaker[Session],
    http_client: httpx.Client,
) -> None:
    with db_session_factory() as db_session:
        tenant_a, cust_a, _ = _seed_tenant(db_session, name="Cal Studio A", prefix="cala")
        tenant_b, cust_b, _ = _seed_tenant(db_session, name="Cal Studio B", prefix="calb")
    api_client = http_client

    owner_a = _login(api_client, "cala-owner@studioflow.vn", tenant_a)
    staff_a = _login(api_client, "cala-staff@studioflow.vn", tenant_a)
    cashier_a = _login(api_client, "cala-cashier@studioflow.vn", tenant_a)
    owner_b = _login(api_client, "calb-owner@studioflow.vn", tenant_b)

    _, ver_a = _create_published_package(api_client, owner_a, code="CAL-A-PKG")
    _, ver_b = _create_published_package(api_client, owner_b, code="CAL-B-PKG")

    room_a = api_client.post(
        "/api/v1/studio/resources",
        headers=owner_a,
        json={"resourceType": "studio_room", "code": "RM-CAL-A", "name": "Room A"},
    ).json()["id"]

    # Helper to create booking via API
    def create_bk(
        headers: dict[str, str], cust: UUID, ver: str, code: str, sessions: list[dict[str, object]]
    ) -> dict[str, object]:
        r = api_client.post(
            "/api/v1/studio/service-bookings",
            headers=headers,
            json={
                "bookingCode": code,
                "customerId": str(cust),
                "packageVersionId": ver,
                "sessions": sessions,
            },
        )
        assert r.status_code == 201, r.text
        return r.json()

    # Target window: 2027-03-10 00:00+07:00 to 2027-03-11 00:00+07:00
    # 1. Exact boundary before [2027-03-09 22:00+07:00, 2027-03-10 00:00+07:00) -> MUST BE EXCLUDED
    create_bk(
        owner_a,
        cust_a,
        ver_a,
        "BND-BEFORE",
        [
            {
                "startsAt": "2027-03-09T22:00:00+07:00",
                "endsAt": "2027-03-10T00:00:00+07:00",
                "assignments": [],
            }
        ],
    )
    # 2. Exact boundary after [2027-03-11 00:00+07:00, 2027-03-11 02:00+07:00) -> MUST BE EXCLUDED
    create_bk(
        owner_a,
        cust_a,
        ver_a,
        "BND-AFTER",
        [
            {
                "startsAt": "2027-03-11T00:00:00+07:00",
                "endsAt": "2027-03-11T02:00:00+07:00",
                "assignments": [],
            }
        ],
    )
    # 3. Midnight crossing [2027-03-09 23:00+07:00, 2027-03-10 01:00+07:00) intersects both days
    create_bk(
        owner_a,
        cust_a,
        ver_a,
        "MIDNIGHT-CROSS",
        [
            {
                "startsAt": "2027-03-09T23:00:00+07:00",
                "endsAt": "2027-03-10T01:00:00+07:00",
                "assignments": [],
            }
        ],
    )
    # 4. Multi-session booking with both sessions inside 2027-03-10 -> must appear once
    create_bk(
        owner_a,
        cust_a,
        ver_a,
        "MULTI-SESS",
        [
            {
                "startsAt": "2027-03-10T09:00:00+07:00",
                "endsAt": "2027-03-10T11:00:00+07:00",
                "assignments": [],
            },
            {
                "startsAt": "2027-03-10T14:00:00+07:00",
                "endsAt": "2027-03-10T16:00:00+07:00",
                "assignments": [],
            },
        ],
    )
    # 5. Rescheduled booking: moved from 2027-03-10 to 2027-03-15 -> must not match 03-10
    resched_bk = create_bk(
        owner_a,
        cust_a,
        ver_a,
        "RESCHED-OUT",
        [
            {
                "startsAt": "2027-03-10T12:00:00+07:00",
                "endsAt": "2027-03-10T13:30:00+07:00",
                "assignments": [{"resourceId": room_a}],
            }
        ],
    )
    conf = api_client.post(
        f"/api/v1/studio/service-bookings/{resched_bk['id']}/confirm",
        headers=owner_a,
        json={"expectedVersion": resched_bk["version"]},
    )
    assert conf.status_code == 200, conf.text
    conf_data = conf.json()
    rs = api_client.post(
        f"/api/v1/studio/service-bookings/{conf_data['id']}/reschedule",
        headers=owner_a,
        json={
            "expectedVersion": conf_data["version"],
            "sessionLinkId": conf_data["sessions"][0]["id"],
            "reason": "Move out of March 10",
            "newStartsAt": "2027-03-15T10:00:00+07:00",
            "newEndsAt": "2027-03-15T12:00:00+07:00",
            "assignments": [{"resourceId": room_a}],
        },
    )
    assert rs.status_code == 200, rs.text

    # 6. Tenant B booking in the exact same March 10 window -> MUST NEVER LEAK to Tenant A!
    create_bk(
        owner_b,
        cust_b,
        ver_b,
        "TENANT-B-ONLY",
        [
            {
                "startsAt": "2027-03-10T10:00:00+07:00",
                "endsAt": "2027-03-10T12:00:00+07:00",
                "assignments": [],
            }
        ],
    )

    # Verify PostgreSQL exclusion constraint still blocks overlapping confirmed booking on room_a
    conflict_bk = create_bk(
        owner_a,
        cust_a,
        ver_a,
        "CONFLICT-RM",
        [
            {
                "startsAt": "2027-03-15T10:30:00+07:00",
                "endsAt": "2027-03-15T11:30:00+07:00",
                "assignments": [{"resourceId": room_a}],
            }
        ],
    )
    conflict_resp = api_client.post(
        f"/api/v1/studio/service-bookings/{conflict_bk['id']}/confirm",
        headers=owner_a,
        json={"expectedVersion": conflict_bk["version"]},
    )
    assert conflict_resp.status_code == 409

    # Query March 10 in +07:00
    q_vn = api_client.get(
        "/api/v1/studio/service-bookings",
        headers=owner_a,
        params={
            "startsAt": "2027-03-10T00:00:00+07:00",
            "endsAt": "2027-03-11T00:00:00+07:00",
            "limit": 50,
            "offset": 0,
        },
    )
    assert q_vn.status_code == 200, q_vn.text
    codes_vn = [item["bookingCode"] for item in q_vn.json()["items"]]
    assert q_vn.json()["total"] == 2
    assert set(codes_vn) == {"MIDNIGHT-CROSS", "MULTI-SESS"}

    # Equivalent UTC query (2027-03-09T17:00:00Z to 2027-03-10T17:00:00Z) produces identical results
    q_utc = api_client.get(
        "/api/v1/studio/service-bookings",
        headers=owner_a,
        params={
            "startsAt": "2027-03-09T17:00:00Z",
            "endsAt": "2027-03-10T17:00:00Z",
        },
    )
    assert q_utc.status_code == 200
    assert {i["bookingCode"] for i in q_utc.json()["items"]} == {"MIDNIGHT-CROSS", "MULTI-SESS"}

    # Midnight crossing also appears on March 9!
    q_day9 = api_client.get(
        "/api/v1/studio/service-bookings",
        headers=owner_a,
        params={
            "startsAt": "2027-03-09T00:00:00+07:00",
            "endsAt": "2027-03-10T00:00:00+07:00",
        },
    )
    assert q_day9.status_code == 200
    assert {i["bookingCode"] for i in q_day9.json()["items"]} == {"BND-BEFORE", "MIDNIGHT-CROSS"}

    # Backward compatibility: omitting startsAt/endsAt returns all 6 Tenant A bookings
    q_all = api_client.get("/api/v1/studio/service-bookings", headers=owner_a, params={"limit": 50})
    assert q_all.status_code == 200
    assert q_all.json()["total"] == 6
    assert "TENANT-B-ONLY" not in {i["bookingCode"] for i in q_all.json()["items"]}

    # RBAC & tenant-isolation checks:
    # Staff & Cashier have read-only access (200), Cashier cannot create/manage (403),
    # cross-tenant header forgery is denied (403), and unauthenticated is denied (401).
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=staff_a,
            params={
                "startsAt": "2027-03-10T00:00:00+07:00",
                "endsAt": "2027-03-11T00:00:00+07:00",
            },
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=cashier_a,
            params={
                "startsAt": "2027-03-10T00:00:00+07:00",
                "endsAt": "2027-03-11T00:00:00+07:00",
            },
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            "/api/v1/studio/service-bookings",
            headers=cashier_a,
            json={
                "bookingCode": "CASHIER-DENIED",
                "customerId": str(cust_a),
                "packageVersionId": ver_a,
                "sessions": [
                    {
                        "startsAt": "2027-03-10T10:00:00+07:00",
                        "endsAt": "2027-03-10T11:00:00+07:00",
                        "assignments": [],
                    }
                ],
            },
        ).status_code
        == 403
    )
    forged_cross_tenant = {
        "Authorization": owner_b["Authorization"],
        "X-Tenant-Id": str(tenant_a),
    }
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=forged_cross_tenant,
            params={
                "startsAt": "2027-03-10T00:00:00+07:00",
                "endsAt": "2027-03-11T00:00:00+07:00",
            },
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            params={
                "startsAt": "2027-03-10T00:00:00+07:00",
                "endsAt": "2027-03-11T00:00:00+07:00",
            },
        ).status_code
        == 401
    )

    # Validation checks (422)
    # Only startsAt
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=owner_a,
            params={"startsAt": "2027-03-10T00:00:00+07:00"},
        ).status_code
        == 422
    )
    # Naive timestamp
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=owner_a,
            params={"startsAt": "2027-03-10T00:00:00", "endsAt": "2027-03-11T00:00:00"},
        ).status_code
        == 422
    )
    # endsAt <= startsAt
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=owner_a,
            params={
                "startsAt": "2027-03-10T10:00:00+07:00",
                "endsAt": "2027-03-10T10:00:00+07:00",
            },
        ).status_code
        == 422
    )
    # Exceeds max range (> 93 days)
    assert (
        api_client.get(
            "/api/v1/studio/service-bookings",
            headers=owner_a,
            params={
                "startsAt": "2027-01-01T00:00:00+07:00",
                "endsAt": "2027-06-01T00:00:00+07:00",
            },
        ).status_code
        == 422
    )


def test_v03_calendar_large_dataset_120_historical_and_115_visible_pagination_completeness(
    clean_db: None,
    db_session_factory: sessionmaker[Session],
    http_client: httpx.Client,
) -> None:
    api_client = http_client
    with db_session_factory() as db_session:
        tenant_id, cust_id, owner_id = _seed_tenant(db_session, name="HighVol Studio", prefix="hv")
    owner_h = _login(api_client, "hv-owner@studioflow.vn", tenant_id)
    pkg_id, ver_id = _create_published_package(api_client, owner_h, code="HV-PKG")

    # 120 historical bookings in Jan 2027
    with db_session_factory() as db_session:
        _bulk_insert_bookings(
            db_session,
            tenant_id=tenant_id,
            customer_id=cust_id,
            owner_user_id=owner_id,
            package_id=UUID(pkg_id),
            package_version_id=UUID(ver_id),
            prefix="HIST",
            count=120,
            base_start_utc=datetime(2027, 1, 2, 2, 0, tzinfo=UTC),
            step_minutes=120,
        )
        # 115 bookings intersecting [2027-04-05 00:00+07:00, 2027-04-12 00:00+07:00)
        expected_visible = set(
            _bulk_insert_bookings(
                db_session,
                tenant_id=tenant_id,
                customer_id=cust_id,
                owner_user_id=owner_id,
                package_id=UUID(pkg_id),
                package_version_id=UUID(ver_id),
                prefix="VIS",
                count=115,
                base_start_utc=datetime(2027, 4, 5, 2, 0, tzinfo=UTC),
                step_minutes=60,
            )
        )

    # Paginate across the visible range with limit=50 -> collect all 115 without duplicates or gaps
    collected: list[str] = []
    offset = 0
    while True:
        res = api_client.get(
            "/api/v1/studio/service-bookings",
            headers=owner_h,
            params={
                "startsAt": "2027-04-05T00:00:00+07:00",
                "endsAt": "2027-04-12T00:00:00+07:00",
                "limit": 50,
                "offset": offset,
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == 115
        page_codes = [item["bookingCode"] for item in body["items"]]
        collected.extend(page_codes)
        offset += len(page_codes)
        if offset >= body["total"] or len(page_codes) == 0:
            break

    assert len(collected) == 115
    assert len(set(collected)) == 115  # Zero duplicates across pages
    assert set(collected) == expected_visible


def test_v03_migration_0024_downgrade_and_upgrade_round_trip(
    migrated_database_url: str,
) -> None:
    pg_url = migrated_database_url
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.downgrade(cfg, "20261227_0023")

    idx_query = text(
        "SELECT COUNT(*) FROM pg_indexes WHERE indexname IN ("
        "'ix_studio_bookings_tenant_ends_starts', "
        "'ix_studio_svc_sessions_tenant_current_booking')"
    )
    engine = create_engine(pg_url)
    with sessionmaker(bind=engine)() as s:
        idx_count = s.execute(idx_query).scalar_one()
        assert idx_count == 0

    command.upgrade(cfg, "head")
    with sessionmaker(bind=engine)() as s:
        rev = s.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
        idx_count = s.execute(idx_query).scalar_one()
        assert idx_count == 2
    engine.dispose()


def test_c1_calendar_visible_range_over_200_bookings_completeness(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Section 9 regression: visible range >200 bookings paginates cleanly with limit=200."""
    with db_session_factory() as db_session:
        tenant_id, cust_id, owner_id = _seed_tenant(
            db_session, name="High Volume Studio", prefix="cal200"
        )
    owner_h = _login(http_client, "cal200-owner@studioflow.vn", tenant_id)
    pkg_id, ver_id = _create_published_package(http_client, owner_h, code="CAL-200-PKG")

    with db_session_factory() as db_session:
        expected_codes = set(
            _bulk_insert_bookings(
                db_session,
                tenant_id=tenant_id,
                customer_id=cust_id,
                owner_user_id=owner_id,
                package_id=UUID(pkg_id),
                package_version_id=UUID(ver_id),
                prefix="HV",
                count=215,
                base_start_utc=datetime(2027, 5, 3, 1, 0, tzinfo=UTC),
                step_minutes=30,
            )
        )

    page1 = http_client.get(
        "/api/v1/studio/service-bookings",
        headers=owner_h,
        params={
            "startsAt": "2027-05-03T00:00:00+07:00",
            "endsAt": "2027-05-10T00:00:00+07:00",
            "limit": 200,
            "offset": 0,
        },
    )
    assert page1.status_code == 200, page1.text
    b1 = page1.json()
    assert b1["total"] == 215
    assert len(b1["items"]) == 200

    page2 = http_client.get(
        "/api/v1/studio/service-bookings",
        headers=owner_h,
        params={
            "startsAt": "2027-05-03T00:00:00+07:00",
            "endsAt": "2027-05-10T00:00:00+07:00",
            "limit": 200,
            "offset": 200,
        },
    )
    assert page2.status_code == 200, page2.text
    b2 = page2.json()
    assert b2["total"] == 215
    assert len(b2["items"]) == 15

    all_codes = [item["bookingCode"] for item in b1["items"]] + [
        item["bookingCode"] for item in b2["items"]
    ]
    assert len(all_codes) == 215
    assert set(all_codes) == expected_codes

