from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership


def _seed_studio_env(db: Session, *, name: str, prefix: str) -> tuple[UUID, UUID]:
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
    customer = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Customer",
        phone="0909333444",
        email=f"{prefix}-cust@studioflow.vn",
    )
    db.add(customer)
    db.commit()
    return tenant.id, customer.id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def _create_published_package(
    client: httpx.Client,
    headers: dict[str, str],
    *,
    code: str,
    includes_costume: bool = True,
) -> tuple[str, str]:
    pkg = client.post(
        "/api/v1/studio/packages",
        headers=headers,
        json={
            "code": code,
            "name": "Bridal Full Package",
            "category": "bridal_portrait",
            "plannedDurationMinutes": 120,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 10,
            "includedDeliveredPhotosCount": 20,
            "includesMakeup": True,
            "includesCostumeRental": includes_costume,
            "costumeAllowanceCount": 1 if includes_costume else 0,
            "referencePriceVnd": 5500000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "studio_room",
                    "label": "Studio Room",
                    "quantity": 1,
                },
                {
                    "itemType": "resource_requirement",
                    "resourceType": "photographer",
                    "label": "Photographer",
                    "quantity": 1,
                },
            ],
        },
    ).json()
    vid = pkg["versions"][0]["id"]
    pub = client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{vid}/publish",
        headers=headers,
    )
    assert pub.status_code == 200
    return pkg["id"], vid


def test_p10b_snapshot_stability_idempotency_reschedule_cancel_and_dressrent_gate(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Verify package snapshot stability, idempotency, atomic reschedule, cancel, and DressRent."""
    with db_session_factory() as db:
        tid, cid = _seed_studio_env(db, name="Studio P10B", prefix="p10b-main")
    owner_h = _login(http_client, "p10b-main-owner@studioflow.vn", tid)
    staff_h = _login(http_client, "p10b-main-staff@studioflow.vn", tid)

    pkg_id, v1_id = _create_published_package(http_client, owner_h, code="PKG-10B")
    room = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_h,
        json={"resourceType": "studio_room", "code": "RM-10B", "name": "Loft 10B"},
    ).json()
    photo = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_h,
        json={"resourceType": "photographer", "code": "PH-10B", "name": "Photo 10B"},
    ).json()

    # Create a draft DressRent rental order to link (must NEVER auto-confirm!)
    rental_order = http_client.post(
        "/api/v1/rental-orders",
        headers=owner_h,
        json={
            "customerId": str(cid),
            "orderCode": "DR-LINK-01",
            "startsAt": "2027-06-01T09:00:00+07:00",
            "endsAt": "2027-06-02T09:00:00+07:00",
        },
    ).json()

    # Staff creates service booking draft with idempotency key
    create_body = {
        "bookingCode": "SVCBK-001",
        "customerId": str(cid),
        "packageVersionId": v1_id,
        "linkedRentalOrderId": rental_order["id"],
        "sessions": [
            {
                "startsAt": "2027-06-01T09:00:00+07:00",
                "endsAt": "2027-06-01T11:00:00+07:00",
                "assignments": [{"resourceId": room["id"]}, {"resourceId": photo["id"]}],
            }
        ],
    }
    r1 = http_client.post(
        "/api/v1/studio/service-bookings",
        headers={**staff_h, "Idempotency-Key": "idem-create-1"},
        json=create_body,
    )
    assert r1.status_code == 201, r1.text
    bk = r1.json()
    assert bk["status"] == "draft"
    assert bk["linkedRental"]["costumeSecured"] is False
    assert bk["linkedRental"]["rentalOrderStatus"] == "draft"

    # Idempotency replay with SAME payload returns same booking ID without duplicate
    r_replay = http_client.post(
        "/api/v1/studio/service-bookings",
        headers={**staff_h, "Idempotency-Key": "idem-create-1"},
        json=create_body,
    )
    assert r_replay.status_code == 201
    assert r_replay.json()["id"] == bk["id"]

    # Idempotency conflict with DIFFERENT payload -> 409 IDEMPOTENCY_KEY_CONFLICT
    r_conflict = http_client.post(
        "/api/v1/studio/service-bookings",
        headers={**staff_h, "Idempotency-Key": "idem-create-1"},
        json={**create_body, "bookingCode": "SVCBK-DIFFERENT"},
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # Staff CANNOT confirm (403)
    assert (
        http_client.post(
            f"/api/v1/studio/service-bookings/{bk['id']}/confirm",
            headers=staff_h,
            json={"expectedVersion": bk["version"]},
        ).status_code
        == 403
    )

    # Owner confirms with idempotency key
    conf = http_client.post(
        f"/api/v1/studio/service-bookings/{bk['id']}/confirm",
        headers={**owner_h, "Idempotency-Key": "idem-conf-1"},
        json={"expectedVersion": bk["version"]},
    )
    assert conf.status_code == 200, conf.text
    bk = conf.json()
    assert bk["status"] == "confirmed"
    assert bk["financialSettlementStatus"] == "unbilled_reference_only"
    # Linked DressRent order MUST STILL be draft (policy gate closed!)
    assert bk["linkedRental"]["rentalOrderStatus"] == "draft"
    assert bk["linkedRental"]["costumeSecured"] is False
    assert (
        http_client.post(
            f"/api/v1/rental-orders/{rental_order['id']}/confirm",
            headers=owner_h,
            json={"expectedVersion": 1},
        ).status_code
        == 409
    )

    # Package snapshot stability: publish v2 at 9,900,000 -> booking keeps 5,500,000!
    v2 = http_client.post(f"/api/v1/studio/packages/{pkg_id}/drafts", headers=owner_h).json()
    pkg_detail = http_client.get(f"/api/v1/studio/packages/{pkg_id}", headers=owner_h).json()
    http_client.patch(
        f"/api/v1/studio/packages/{pkg_id}/versions/{v2['id']}",
        headers=owner_h,
        json={"expectedVersion": pkg_detail["version"], "referencePriceVnd": 9900000},
    )
    http_client.post(
        f"/api/v1/studio/packages/{pkg_id}/versions/{v2['id']}/publish", headers=owner_h
    )
    bk_after = http_client.get(
        f"/api/v1/studio/service-bookings/{bk['id']}", headers=owner_h
    ).json()
    assert bk_after["packageSnapshot"]["referencePriceVnd"] == 5500000
    assert bk_after["packageSnapshot"]["versionNumber"] == 1

    # Optimistic concurrency: stale version rejected (409 STALE_VERSION)
    stale = http_client.post(
        f"/api/v1/studio/service-bookings/{bk['id']}/cancel",
        headers=owner_h,
        json={"expectedVersion": 1, "reason": "Stale cancel"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "STALE_VERSION"

    # Confirm a blocker booking on [14:00, 16:00) so we can test failed reschedule rollback!
    b_block = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=owner_h,
        json={
            "bookingCode": "SVCBK-BLOCKER",
            "customerId": str(cid),
            "packageVersionId": v2["id"],
            "sessions": [
                {
                    "startsAt": "2027-06-01T14:00:00+07:00",
                    "endsAt": "2027-06-01T16:00:00+07:00",
                    "assignments": [{"resourceId": room["id"]}, {"resourceId": photo["id"]}],
                }
            ],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/service-bookings/{b_block['id']}/confirm",
            headers=owner_h,
            json={"expectedVersion": 1},
        ).status_code
        == 200
    )

    # Attempt reschedule of SVCBK-001 onto blocked [14:00, 16:00) -> 409 AND prior slot intact!
    sess_link_id = bk["sessions"][0]["id"]
    bad_resched = http_client.post(
        f"/api/v1/studio/service-bookings/{bk['id']}/reschedule",
        headers=owner_h,
        json={
            "expectedVersion": bk["version"],
            "sessionLinkId": sess_link_id,
            "reason": "Move afternoon",
            "newStartsAt": "2027-06-01T14:30:00+07:00",
            "newEndsAt": "2027-06-01T16:30:00+07:00",
            "assignments": [{"resourceId": room["id"]}, {"resourceId": photo["id"]}],
        },
    )
    assert bad_resched.status_code == 409
    # Verify original session is STILL confirmed and NOT destroyed!
    bk_check = http_client.get(
        f"/api/v1/studio/service-bookings/{bk['id']}", headers=owner_h
    ).json()
    assert bk_check["sessions"][0]["isCurrent"] is True
    assert bk_check["sessions"][0]["studioBooking"]["status"] == "confirmed"

    # Reschedule onto free [16:00, 18:00) -> succeeds & preserves old cancelled session for audit!
    ok_resched = http_client.post(
        f"/api/v1/studio/service-bookings/{bk['id']}/reschedule",
        headers=owner_h,
        json={
            "expectedVersion": bk["version"],
            "sessionLinkId": sess_link_id,
            "reason": "Evening light preference",
            "newStartsAt": "2027-06-01T16:00:00+07:00",
            "newEndsAt": "2027-06-01T18:00:00+07:00",
            "assignments": [{"resourceId": room["id"]}, {"resourceId": photo["id"]}],
        },
    )
    assert ok_resched.status_code == 200, ok_resched.text
    bk = ok_resched.json()
    assert len(bk["sessions"]) == 2
    assert sum(1 for s in bk["sessions"] if s["isCurrent"]) == 1
    old_sess = next(s for s in bk["sessions"] if not s["isCurrent"])
    assert old_sess["studioBooking"]["status"] == "cancelled"
    assert "Evening light preference" in old_sess["studioBooking"]["cancellationReason"]

    # Cancel SVCBK-001 -> releases [16:00, 18:00) cleanly
    canc = http_client.post(
        f"/api/v1/studio/service-bookings/{bk['id']}/cancel",
        headers=owner_h,
        json={"expectedVersion": bk["version"], "reason": "Client cancelled"},
    )
    assert canc.status_code == 200
    assert canc.json()["status"] == "cancelled"


def test_p10b_multi_resource_rollback_tenant_isolation_and_15_way_race(
    http_client: httpx.Client,
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Verify multi-resource rollback, cross-tenant denial, and 15-way concurrent confirmation."""
    with db_session_factory() as db:
        tid_a, cid_a = _seed_studio_env(db, name="Studio Race A", prefix="p10b-ra")
        tid_b, cid_b = _seed_studio_env(db, name="Studio Race B", prefix="p10b-rb")

    owner_a = _login(http_client, "p10b-ra-owner@studioflow.vn", tid_a)
    owner_b = _login(http_client, "p10b-rb-owner@studioflow.vn", tid_b)

    _, v1_a = _create_published_package(http_client, owner_a, code="PKG-RA", includes_costume=False)
    room_a = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_a,
        json={"resourceType": "studio_room", "code": "RM-RA", "name": "Room A"},
    ).json()
    photo_a = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_a,
        json={"resourceType": "photographer", "code": "PH-RA", "name": "Photo A"},
    ).json()
    room_a2 = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_a,
        json={"resourceType": "studio_room", "code": "RM-RA2", "name": "Room A2"},
    ).json()

    # Cross-tenant: Tenant B cannot create a service booking using Tenant A's package version
    assert (
        http_client.post(
            "/api/v1/studio/service-bookings",
            headers=owner_b,
            json={
                "bookingCode": "XT-01",
                "customerId": str(cid_b),
                "packageVersionId": v1_a,
                "sessions": [
                    {
                        "startsAt": "2027-06-05T09:00:00+07:00",
                        "endsAt": "2027-06-05T11:00:00+07:00",
                        "assignments": [],
                    }
                ],
            },
        ).status_code
        == 404
    )

    # Multi-resource atomic rollback: confirm photo_a at 09:00-11:00 via direct P9 booking,
    # then confirm service booking needing room_a2 + photo_a -> 409, and room_a2 stays free!
    direct = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_a,
        json={
            "customerId": str(cid_a),
            "bookingCode": "DIRECT-PH",
            "sessionType": "Solo",
            "startsAt": "2027-06-05T09:00:00+07:00",
            "endsAt": "2027-06-05T11:00:00+07:00",
            "assignments": [{"resourceId": photo_a["id"]}],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{direct['id']}/confirm",
            headers=owner_a,
            json={"expectedVersion": 1},
        ).status_code
        == 200
    )

    svc_fail = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=owner_a,
        json={
            "bookingCode": "SVCBK-ROLLBACK",
            "customerId": str(cid_a),
            "packageVersionId": v1_a,
            "sessions": [
                {
                    "startsAt": "2027-06-05T09:00:00+07:00",
                    "endsAt": "2027-06-05T11:00:00+07:00",
                    "assignments": [{"resourceId": room_a2["id"]}, {"resourceId": photo_a["id"]}],
                }
            ],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/service-bookings/{svc_fail['id']}/confirm",
            headers=owner_a,
            json={"expectedVersion": 1},
        ).status_code
        == 409
    )

    # Verify room_a2 is NOT leaked — another P9 booking can confirm room_a2 on that exact window!
    direct_room = http_client.post(
        "/api/v1/studio/bookings",
        headers=owner_a,
        json={
            "customerId": str(cid_a),
            "bookingCode": "DIRECT-RM-OK",
            "sessionType": "Check Free",
            "startsAt": "2027-06-05T09:00:00+07:00",
            "endsAt": "2027-06-05T11:00:00+07:00",
            "assignments": [{"resourceId": room_a2["id"]}],
        },
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/bookings/{direct_room['id']}/confirm",
            headers=owner_a,
            json={"expectedVersion": 1},
        ).status_code
        == 200
    )

    # 15-way concurrent service booking confirmation race on [13:00, 15:00) -> 1x200, 14x409!
    ids: list[str] = []
    for i in range(15):
        b = http_client.post(
            "/api/v1/studio/service-bookings",
            headers=owner_a,
            json={
                "bookingCode": f"SVCBK-RACE-{i:02d}",
                "customerId": str(cid_a),
                "packageVersionId": v1_a,
                "sessions": [
                    {
                        "startsAt": "2027-06-06T13:00:00+07:00",
                        "endsAt": "2027-06-06T15:00:00+07:00",
                        "assignments": [
                            {"resourceId": room_a["id"]},
                            {"resourceId": photo_a["id"]},
                        ],
                    }
                ],
            },
        )
        assert b.status_code == 201
        ids.append(b.json()["id"])

    def _confirm(bid: str) -> int:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as c:
            return c.post(
                f"/api/v1/studio/service-bookings/{bid}/confirm",
                headers=owner_a,
                json={"expectedVersion": 1},
            ).status_code

    with ThreadPoolExecutor(max_workers=15) as pool:
        statuses = list(pool.map(_confirm, ids))
    assert statuses.count(200) == 1, f"Expected 1 winner, got {statuses}"
    assert statuses.count(409) == 14, f"Expected 14 conflicts, got {statuses}"


def test_p10b_migration_0021_downgrade_and_upgrade(
    migrated_database_url: str,
    clean_db: None,
) -> None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(cfg, "20261227_0020")
    command.upgrade(cfg, "head")

    engine = create_engine(migrated_database_url, future=True)
    with sessionmaker(bind=engine)() as sess:
        rev = sess.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
    engine.dispose()
