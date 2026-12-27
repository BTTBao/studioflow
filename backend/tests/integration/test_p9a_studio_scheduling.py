from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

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
from app.modules.rental.models import AssetReservation, RentalAsset, Tenant
from app.modules.tenancy.models import TenantMembership


def _seed_studio(
    db: Session,
    *,
    name: str,
    prefix: str,
) -> dict[str, object]:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()

    roles = {r.code: r for r in db.query(Role).all()}
    users: dict[str, User] = {}
    for role_code in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        user = User(
            email=f"{prefix}-{role_code.value}@studioflow.vn",
            full_name=f"{prefix} {role_code.value.title()}",
            password_hash=hash_password("StudioPass123!"),
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            TenantMembership(
                tenant_id=tenant.id,
                user_id=user.id,
                role_id=roles[role_code.value].id,
                is_active=True,
            )
        )
        users[role_code.value] = user

    customer = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Bride",
        phone="0909123456",
        email=f"{prefix}-bride@studioflow.vn",
    )
    db.add(customer)
    db.commit()
    return {
        "tenant": tenant,
        "users": users,
        "customer": customer,
    }


def _login_headers(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StudioPass123!"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["accessToken"]
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": str(tenant_id)}


def _create_resource(
    client: httpx.Client,
    headers: dict[str, str],
    *,
    resource_type: str,
    code: str,
    name: str,
    staff_user_id: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "resourceType": resource_type,
        "code": code,
        "name": name,
    }
    if staff_user_id is not None:
        payload["staffUserId"] = staff_user_id
    resp = client.post("/api/v1/studio/resources", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_p9a_draft_confirm_adjacent_overlap_cancel_and_complete(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Tests 1-6: draft, confirm, adjacent slots, overlap 409, draft non-blocking, cancel."""
    with db_session_factory() as db_session:
        studio = _seed_studio(db_session, name="Studio Alpha", prefix="p9a-life")
        tenant: Tenant = studio["tenant"]  # type: ignore[assignment]
        customer: Customer = studio["customer"]  # type: ignore[assignment]
        tenant_id = tenant.id
        customer_id = customer.id
    owner_h = _login_headers(http_client, "p9a-life-owner@studioflow.vn", tenant_id)

    room = _create_resource(
        http_client, owner_h, resource_type="studio_room", code="ROOM-A", name="Daylight Loft A"
    )
    photo = _create_resource(
        http_client, owner_h, resource_type="photographer", code="PH-01", name="Minh Photographer"
    )

    # 1. Create draft booking
    draft_resp = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-001",
            "sessionType": "Bridal Portrait",
            "startsAt": "2027-03-01T09:00:00+07:00",
            "endsAt": "2027-03-01T11:00:00+07:00",
            "assignments": [{"resourceId": room["id"]}, {"resourceId": photo["id"]}],
        },
    )
    assert draft_resp.status_code == 201, draft_resp.text
    b1 = draft_resp.json()
    assert b1["status"] == "draft"
    assert b1["version"] == 1

    # 5. Draft booking does NOT reserve availability — another overlapping booking can confirm!
    b_other_resp = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-002",
            "sessionType": "Editorial",
            "startsAt": "2027-03-01T09:30:00+07:00",
            "endsAt": "2027-03-01T10:30:00+07:00",
            "assignments": [{"resourceId": room["id"]}],
        },
    )
    assert b_other_resp.status_code == 201
    b2 = b_other_resp.json()

    # 2. Confirm b2 succeeds even though draft b1 overlaps
    c2 = http_client.post(
        f"/api/v1/studio/bookings/{b2['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": b2["version"]},
    )
    assert c2.status_code == 200, c2.text
    b2 = c2.json()
    assert b2["status"] == "confirmed"
    assert b2["version"] == 2

    # 4. Overlapping confirmed booking b1 is rejected by PostgreSQL 23P01 -> HTTP 409
    c1_conflict = http_client.post(
        f"/api/v1/studio/bookings/{b1['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": b1["version"]},
    )
    assert c1_conflict.status_code == 409, c1_conflict.text
    assert c1_conflict.json()["error"]["code"] == "STUDIO_RESOURCE_CONFLICT"

    # 3. Adjacent interval [10:30, 12:00) right after b2 [09:30, 10:30) does NOT conflict!
    adj_resp = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-ADJ",
            "sessionType": "Lookbook",
            "startsAt": "2027-03-01T10:30:00+07:00",
            "endsAt": "2027-03-01T12:00:00+07:00",
            "assignments": [{"resourceId": room["id"]}],
        },
    )
    assert adj_resp.status_code == 201
    b_adj = adj_resp.json()
    c_adj = http_client.post(
        f"/api/v1/studio/bookings/{b_adj['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": b_adj["version"]},
    )
    assert c_adj.status_code == 200, c_adj.text
    b_adj = c_adj.json()

    # Complete adjacent booking and verify completed history preserved
    comp_adj = http_client.post(
        f"/api/v1/studio/bookings/{b_adj['id']}/complete",
        headers=owner_h,
        json={"expectedVersion": b_adj["version"]},
    )
    assert comp_adj.status_code == 200
    assert comp_adj.json()["status"] == "completed"

    # 6. Cancel b2 with reason -> releases room slot -> now b1 confirms cleanly!
    cancel_b2 = http_client.post(
        f"/api/v1/studio/bookings/{b2['id']}/cancel",
        headers=owner_h,
        json={"expectedVersion": b2["version"], "reason": "Client rescheduled to next week"},
    )
    assert cancel_b2.status_code == 200, cancel_b2.text
    assert cancel_b2.json()["status"] == "cancelled"
    assert cancel_b2.json()["cancellationReason"] == "Client rescheduled to next week"

    c1_ok = http_client.post(
        f"/api/v1/studio/bookings/{b1['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": b1["version"]},
    )
    assert c1_ok.status_code == 200, c1_ok.text
    assert c1_ok.json()["status"] == "confirmed"


def test_p9a_multi_resource_atomicity_rolls_back_all(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Test 7: If 2nd resource conflicts on multi-resource confirm, 1st is rolled back."""
    with db_session_factory() as db_session:
        studio = _seed_studio(db_session, name="Studio Atomic", prefix="p9a-atom")
        tenant: Tenant = studio["tenant"]  # type: ignore[assignment]
        customer: Customer = studio["customer"]  # type: ignore[assignment]
        tenant_id = tenant.id
        customer_id = customer.id
    owner_h = _login_headers(http_client, "p9a-atom-owner@studioflow.vn", tenant_id)

    room = _create_resource(
        http_client, owner_h, resource_type="studio_room", code="RM-1", name="Room 1"
    )
    mua = _create_resource(
        http_client, owner_h, resource_type="makeup_artist", code="MUA-1", name="Linh Makeup"
    )

    # Confirm booking holding ONLY mua from 13:00-15:00
    b_mua = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-MUA",
            "sessionType": "Makeup Trial",
            "startsAt": "2027-03-02T13:00:00+07:00",
            "endsAt": "2027-03-02T15:00:00+07:00",
            "assignments": [{"resourceId": mua["id"]}],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{b_mua['id']}/confirm",
            headers=owner_h,
            json={"expectedVersion": 1},
        ).status_code
        == 200
    )

    # Draft booking wanting BOTH room + mua at 14:00-16:00 -> MUST fail atomically
    b_multi = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-MULTI",
            "sessionType": "Full Bridal",
            "startsAt": "2027-03-02T14:00:00+07:00",
            "endsAt": "2027-03-02T16:00:00+07:00",
            "assignments": [{"resourceId": room["id"]}, {"resourceId": mua["id"]}],
        },
    ).json()
    res = http_client.post(
        f"/api/v1/studio/bookings/{b_multi['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": 1},
    )
    assert res.status_code == 409

    # Verify room is STILL completely free (not partially leaked!)
    b_room_only = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-ROOM-OK",
            "sessionType": "Solo Room",
            "startsAt": "2027-03-02T14:00:00+07:00",
            "endsAt": "2027-03-02T16:00:00+07:00",
            "assignments": [{"resourceId": room["id"]}],
        },
    ).json()
    res_ok = http_client.post(
        f"/api/v1/studio/bookings/{b_room_only['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": 1},
    )
    assert res_ok.status_code == 200, res_ok.text


def test_p9a_unavailability_blocks_new_booking_and_surfaces_existing_conflicts(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Test 8: Unavailability blocks new confirmations and surfaces existing bookings."""
    with db_session_factory() as db_session:
        studio = _seed_studio(db_session, name="Studio Leave", prefix="p9a-unav")
        tenant: Tenant = studio["tenant"]  # type: ignore[assignment]
        customer: Customer = studio["customer"]  # type: ignore[assignment]
        tenant_id = tenant.id
        customer_id = customer.id
    owner_h = _login_headers(http_client, "p9a-unav-owner@studioflow.vn", tenant_id)

    photo = _create_resource(
        http_client, owner_h, resource_type="photographer", code="PH-LEAVE", name="An Photo"
    )

    # Existing confirmed booking [09:00, 11:00)
    b_exist = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-EXISTING",
            "sessionType": "Wedding Shoot",
            "startsAt": "2027-03-03T09:00:00+07:00",
            "endsAt": "2027-03-03T11:00:00+07:00",
            "assignments": [{"resourceId": photo["id"]}],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{b_exist['id']}/confirm",
            headers=owner_h,
            json={"expectedVersion": 1},
        ).status_code
        == 200
    )

    # Record photographer sick leave [08:00, 17:00) -> MUST NOT delete SB-EXISTING, MUST surface it!
    unav_resp = http_client.post(
        f"/api/v1/studio/resources/{photo['id']}/unavailability",
        headers=owner_h,
        json={
            "reasonType": "leave",
            "startsAt": "2027-03-03T08:00:00+07:00",
            "endsAt": "2027-03-03T17:00:00+07:00",
            "notes": "Medical leave",
        },
    )
    assert unav_resp.status_code == 201, unav_resp.text
    unav = unav_resp.json()
    assert len(unav["affectedBookings"]) == 1
    assert unav["affectedBookings"][0]["bookingCode"] == "SB-EXISTING"

    # Calendar endpoint also surfaces hasConflicts=True and preserves the confirmed booking!
    cal_resp = http_client.get(
        "/api/v1/studio/availability",
        headers=owner_h,
        params={
            "startsAt": "2027-03-03T00:00:00+07:00",
            "endsAt": "2027-03-04T00:00:00+07:00",
            "resourceId": str(photo["id"]),
        },
    )
    assert cal_resp.status_code == 200, cal_resp.text
    cal = cal_resp.json()
    assert cal["resources"][0]["hasConflicts"] is True
    kinds = {s["kind"] for s in cal["resources"][0]["slots"]}
    assert kinds == {"confirmed_booking", "unavailability"}

    # New booking overlapping the leave window [13:00, 15:00) is BLOCKED (409)!
    b_new = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-BLOCKED",
            "sessionType": "Portrait",
            "startsAt": "2027-03-03T13:00:00+07:00",
            "endsAt": "2027-03-03T15:00:00+07:00",
            "assignments": [{"resourceId": photo["id"]}],
        },
    ).json()
    conf_blocked = http_client.post(
        f"/api/v1/studio/bookings/{b_new['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": 1},
    )
    assert conf_blocked.status_code == 409
    assert conf_blocked.json()["error"]["code"] == "STUDIO_RESOURCE_UNAVAILABLE"


def test_p9a_cross_tenant_isolation_and_rbac_including_photographer_staff(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Tests 9 & 10: Cross-tenant isolation, RBAC matrix, and photographer-staff separation."""
    with db_session_factory() as db_session:
        studio_a = _seed_studio(db_session, name="Studio A", prefix="p9a-ta")
        studio_b = _seed_studio(db_session, name="Studio B", prefix="p9a-tb")
        tenant_a_id: UUID = studio_a["tenant"].id  # type: ignore[union-attr]
        tenant_b_id: UUID = studio_b["tenant"].id  # type: ignore[union-attr]
        staff_a_uid: UUID = studio_a["users"]["staff"].id  # type: ignore[index]
        cust_a_id: UUID = studio_a["customer"].id  # type: ignore[union-attr]
        cust_b_id: UUID = studio_b["customer"].id  # type: ignore[union-attr]

    owner_a = _login_headers(http_client, "p9a-ta-owner@studioflow.vn", tenant_a_id)
    staff_a = _login_headers(http_client, "p9a-ta-staff@studioflow.vn", tenant_a_id)
    cashier_a = _login_headers(http_client, "p9a-ta-cashier@studioflow.vn", tenant_a_id)
    owner_b = _login_headers(http_client, "p9a-tb-owner@studioflow.vn", tenant_b_id)

    # Link staff_a user as a schedulable photographer resource
    photo_a = _create_resource(
        http_client,
        owner_a,
        resource_type="photographer",
        code="PH-STAFF",
        name="Staff Photographer",
        staff_user_id=str(staff_a_uid),
    )

    # Staff (even though assigned as photographer!) CANNOT manage resources or confirm bookings!
    assert (
        http_client.post(
            "/api/v1/studio/resources",
            headers=staff_a,
            json={"resourceType": "studio_room", "code": "RM-NO", "name": "Unauthorized"},
        ).status_code
        == 403
    )

    # Staff CAN create a draft booking, but CANNOT confirm it (403)
    draft_by_staff = http_client.post(
        "/api/v1/studio/bookings",
        headers=staff_a,
        json={
            "customerId": str(cust_a_id),
            "bookingCode": "SB-STAFF",
            "sessionType": "Family",
            "startsAt": "2027-03-04T09:00:00+07:00",
            "endsAt": "2027-03-04T11:00:00+07:00",
            "assignments": [{"resourceId": photo_a["id"]}],
        },
    )
    assert draft_by_staff.status_code == 201
    b_staff = draft_by_staff.json()
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{b_staff['id']}/confirm",
            headers=staff_a,
            json={"expectedVersion": 1},
        ).status_code
        == 403
    )

    # Cashier can read bookings/resources, but CANNOT create or confirm (403)
    assert http_client.get("/api/v1/studio/bookings", headers=cashier_a).status_code == 200
    assert (
        http_client.post(
            "/api/v1/studio/bookings",
            headers=cashier_a,
            json={
                "customerId": str(cust_a_id),
                "bookingCode": "SB-CASHIER",
                "sessionType": "Blocked",
                "startsAt": "2027-03-04T13:00:00+07:00",
                "endsAt": "2027-03-04T14:00:00+07:00",
                "assignments": [],
            },
        ).status_code
        == 403
    )

    # Cross-tenant: Tenant B CANNOT assign Tenant A's resource or confirm Tenant A's booking!
    assert (
        http_client.post(
            "/api/v1/studio/bookings",
            headers=owner_b,
            json={
                "customerId": str(cust_b_id),
                "bookingCode": "SB-XTENANT",
                "sessionType": "Attack",
                "startsAt": "2027-03-04T09:00:00+07:00",
                "endsAt": "2027-03-04T11:00:00+07:00",
                "assignments": [{"resourceId": photo_a["id"]}],
            },
        ).status_code
        == 404
    )
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{b_staff['id']}/confirm",
            headers=owner_b,
            json={"expectedVersion": 1},
        ).status_code
        == 404
    )


def test_p9a_20_way_concurrent_booking_confirmation_race(
    http_client: httpx.Client,
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Test 11: 20 concurrent confirmations for same resource/slot -> 1x200, 19x409."""
    with db_session_factory() as db_session:
        studio = _seed_studio(db_session, name="Studio Race", prefix="p9a-race")
        tenant_id: UUID = studio["tenant"].id  # type: ignore[union-attr]
        customer_id: UUID = studio["customer"].id  # type: ignore[union-attr]
    owner_h = _login_headers(http_client, "p9a-race-owner@studioflow.vn", tenant_id)

    room = _create_resource(
        http_client, owner_h, resource_type="studio_room", code="ROOM-RACE", name="Main Loft"
    )

    booking_ids: list[str] = []
    for idx in range(20):
        resp = http_client.post(
            "/api/v1/studio/bookings",
            headers=owner_h,
            json={
                "customerId": str(customer_id),
                "bookingCode": f"SB-RACE-{idx:02d}",
                "sessionType": "Concurrent Shoot",
                "startsAt": "2027-03-05T10:00:00+07:00",
                "endsAt": "2027-03-05T12:00:00+07:00",
                "assignments": [{"resourceId": room["id"]}],
            },
        )
        assert resp.status_code == 201
        booking_ids.append(resp.json()["id"])

    def _confirm_one(bid: str) -> int:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as local_client:
            r = local_client.post(
                f"/api/v1/studio/bookings/{bid}/confirm",
                headers=owner_h,
                json={"expectedVersion": 1},
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(_confirm_one, booking_ids))

    assert statuses.count(200) == 1, f"Expected exactly 1 winner, got: {statuses}"
    assert statuses.count(409) == 19, f"Expected exactly 19 conflicts, got: {statuses}"


def test_p9a_timezone_optimistic_version_and_dressrent_regression(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Tests 12, 13, 14a: UTC timezone normalization, stale version 409, DressRent unaffected."""
    with db_session_factory() as db_session:
        studio = _seed_studio(db_session, name="Studio TZ", prefix="p9a-tz")
        tenant_id: UUID = studio["tenant"].id  # type: ignore[union-attr]
        customer_id: UUID = studio["customer"].id  # type: ignore[union-attr]
    owner_h = _login_headers(http_client, "p9a-tz-owner@studioflow.vn", tenant_id)

    # Invalid timezone rejected with 422
    bad_tz = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-BADTZ",
            "sessionType": "Portrait",
            "startsAt": "2027-03-06T09:00:00+07:00",
            "endsAt": "2027-03-06T11:00:00+07:00",
            "studioTimezone": "Mars/Olympus_Mons",
            "assignments": [],
        },
    )
    assert bad_tz.status_code == 422

    # Valid +07:00 stored in UTC (02:00Z - 04:00Z)
    ok_tz = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_h,
        json={
            "customerId": str(customer_id),
            "bookingCode": "SB-TZ",
            "sessionType": "Portrait",
            "startsAt": "2027-03-06T09:00:00+07:00",
            "endsAt": "2027-03-06T11:00:00+07:00",
            "studioTimezone": "Asia/Ho_Chi_Minh",
            "assignments": [],
        },
    )
    assert ok_tz.status_code == 201
    booking = ok_tz.json()
    assert datetime.fromisoformat(booking["startsAt"]).astimezone(UTC).hour == 2

    # Optimistic concurrency: stale expectedVersion -> 409 STALE_VERSION
    upd_ok = http_client.patch(
        f"/api/v1/studio/bookings/{booking['id']}",
        headers=owner_h,
        json={"expectedVersion": 1, "notes": "Updated lighting"},
    )
    assert upd_ok.status_code == 200
    assert upd_ok.json()["version"] == 2

    upd_stale = http_client.patch(
        f"/api/v1/studio/bookings/{booking['id']}",
        headers=owner_h,
        json={"expectedVersion": 1, "notes": "Stale write"},
    )
    assert upd_stale.status_code == 409
    assert upd_stale.json()["error"]["code"] == "STALE_VERSION"

    # Existing DressRent asset reservations continue working independently
    now = datetime.now(UTC)
    with db_session_factory() as db_session:
        asset = RentalAsset(tenant_id=tenant_id, asset_code="DRESS-P9-01")
        db_session.add(asset)
        db_session.flush()
        db_session.add(
            AssetReservation(
                tenant_id=tenant_id,
                asset_id=asset.id,
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=2),
            )
        )
        db_session.commit()
    cal = http_client.get(
        "/api/v1/rental/availability/calendar",
        headers=owner_h,
        params={
            "startsAt": now.isoformat(),
            "endsAt": (now + timedelta(days=5)).isoformat(),
        },
    )
    assert cal.status_code == 200


def test_p9a_fresh_migration_0019_downgrade_and_upgrade(
    migrated_database_url: str,
    clean_db: None,
) -> None:
    """Test 14b: Verify Alembic migration 0019 downgrades cleanly and re-upgrades to head."""
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(cfg, "20261227_0018")
    command.upgrade(cfg, "head")

    engine = create_engine(migrated_database_url, future=True)
    with sessionmaker(bind=engine)() as sess:
        rev = sess.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
    engine.dispose()
