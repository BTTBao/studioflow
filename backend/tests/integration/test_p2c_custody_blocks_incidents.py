from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetOperationalBlock,
    AssetReservation,
    OperationalBlockStatus,
    OperationalBlockType,
    ReservationStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership


def _login_headers(client: httpx.Client, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword#2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['accessToken']}"}


def _seed_studio(
    session_factory: sessionmaker[Session],
    *,
    name: str,
    prefix: str,
) -> UUID:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=name)
        db.add(tenant)
        db.commit()
        tenant_id = tenant.id

    with session_factory() as db:
        for role_code in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
            user = create_user(
                db,
                email=f"{prefix}-{role_code.value}@custody.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="StrongPassword#2026",
            )
            create_tenant_membership(
                db, tenant_id=tenant_id, user_id=user.id, role_code=role_code
            )
    return tenant_id


def _count_active_cleaning_blocks(
    session_factory: sessionmaker[Session],
    *,
    tenant_id: UUID,
    asset_id: UUID,
) -> int:
    with session_factory() as db:
        return int(
            db.execute(
                select(func.count(AssetOperationalBlock.id)).where(
                    AssetOperationalBlock.tenant_id == tenant_id,
                    AssetOperationalBlock.asset_id == asset_id,
                    AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                    AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                )
            ).scalar_one()
        )


def test_custody_blocks_double_handover_and_reconciles_cleaning_buffer(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Test custody handover guard, cleaning buffer reconciliation, and completion."""
    tenant_id = _seed_studio(db_session_factory, name="Custody Studio", prefix="c")
    mgr = _login_headers(http_client, "c-manager@custody.vn")
    staff = _login_headers(http_client, "c-staff@custody.vn")

    asset = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "CUST-001"}
    ).json()
    asset_id = asset["id"]

    # Create reservation 1 (ends 2027-01-05T09:00+07:00) and pre-scheduled cleaning buffer
    res1 = http_client.post(
        "/api/v1/rental/reservations",
        headers=staff,
        json={
            "assetId": asset_id,
            "startsAt": "2027-01-03T09:00:00+07:00",
            "endsAt": "2027-01-05T09:00:00+07:00",
        },
    ).json()

    buf = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/cleaning-buffer",
        headers=staff,
        json={
            "sourceReservationId": res1["id"],
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-06T09:00:00+07:00",
            "notes": "Pre-scheduled laundry buffer",
        },
    )
    assert buf.status_code == 201
    buf_id = buf.json()["id"]

    # Attempting to insert a second overlapping active cleaning block MUST be rejected (409)
    dup_buf = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/cleaning-buffer",
        headers=staff,
        json={
            "startsAt": "2027-01-05T12:00:00+07:00",
            "endsAt": "2027-01-06T12:00:00+07:00",
        },
    )
    assert dup_buf.status_code == 409
    assert dup_buf.json()["error"]["code"] == "CLEANING_BLOCK_CONFLICT"

    # Handover asset for reservation 1 -> custody becomes with_customer
    ho1 = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/handover",
        headers=staff,
        json={
            "reservationId": res1["id"],
            "occurredAt": "2027-01-03T09:00:00+07:00",
        },
    )
    assert ho1.status_code == 200
    assert ho1.json()["toCustodyStatus"] == "with_customer"

    # Even AFTER reservation 1 expired (2027-01-06), handover to next customer MUST FAIL
    # because asset is still physically with_customer!
    ho_blocked = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/handover",
        headers=staff,
        json={"occurredAt": "2027-01-06T10:00:00+07:00"},
    )
    assert ho_blocked.status_code == 409
    assert ho_blocked.json()["error"]["code"] == "ASSET_IN_CUSTODY"

    # Early return (2027-01-04T18:00+07:00): MUST reconcile/reuse the single cleaning block (no dup)
    ret_early = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/return",
        headers=staff,
        json={
            "reservationId": res1["id"],
            "returnedAt": "2027-01-04T18:00:00+07:00",
            "cleaningDurationHours": 18,
            "notes": "Returned early in great condition",
        },
    )
    assert ret_early.status_code == 200
    body = ret_early.json()
    assert body["custodyEvent"]["eventType"] == "return_early"
    assert body["asset"]["custodyStatus"] == "in_laundry"
    assert body["asset"]["lifecycleStatus"] == "cleaning"
    assert body["cleaningBlock"]["id"] == buf_id  # Reused same canonical block!
    assert body["incident"] is None
    assert (
        _count_active_cleaning_blocks(
            db_session_factory, tenant_id=tenant_id, asset_id=UUID(asset_id)
        )
        == 1
    )

    # Cleaning completed -> custody in_studio, lifecycle available, 0 active cleaning blocks
    done = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/cleaning-complete",
        headers=staff,
        json={"completedAt": "2027-01-05T12:00:00+07:00", "notes": "Steamed and inspected"},
    )
    assert done.status_code == 200
    assert done.json()["toCustodyStatus"] == "in_studio"
    assert done.json()["toLifecycleStatus"] == "available"
    assert (
        _count_active_cleaning_blocks(
            db_session_factory, tenant_id=tenant_id, asset_id=UUID(asset_id)
        )
        == 0
    )


def test_late_return_damage_maintenance_conflicts_and_resolution_rules(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Test late return, damage/maintenance with future bookings, and resolution guards."""
    _seed_studio(db_session_factory, name="Incident Alpha", prefix="ia")
    _seed_studio(db_session_factory, name="Incident Beta", prefix="ib")

    mgr = _login_headers(http_client, "ia-manager@custody.vn")
    staff = _login_headers(http_client, "ia-staff@custody.vn")
    cashier = _login_headers(http_client, "ia-cashier@custody.vn")
    beta_mgr = _login_headers(http_client, "ib-manager@custody.vn")

    asset = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "INC-GOWN-01"}
    ).json()
    asset_id = asset["id"]

    # Create reservation 1 and upcoming reservation 2 (starting 1 day after res1 ends)
    res1 = http_client.post(
        "/api/v1/rental/reservations",
        headers=staff,
        json={
            "assetId": asset_id,
            "startsAt": "2027-03-01T09:00:00+07:00",
            "endsAt": "2027-03-03T09:00:00+07:00",
        },
    ).json()
    res2 = http_client.post(
        "/api/v1/rental/reservations",
        headers=staff,
        json={
            "assetId": asset_id,
            "startsAt": "2027-03-04T09:00:00+07:00",
            "endsAt": "2027-03-06T09:00:00+07:00",
        },
    ).json()
    res3 = http_client.post(
        "/api/v1/rental/reservations",
        headers=staff,
        json={
            "assetId": asset_id,
            "startsAt": "2027-03-10T09:00:00+07:00",
            "endsAt": "2027-03-12T09:00:00+07:00",
        },
    ).json()

    # Handover for res1, then return LATE overlapping res2!
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/handover",
            headers=staff,
            json={"reservationId": res1["id"], "occurredAt": "2027-03-01T09:00:00+07:00"},
        ).status_code
        == 200
    )

    late_ret = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/return",
        headers=staff,
        json={
            "reservationId": res1["id"],
            "returnedAt": "2027-03-04T15:00:00+07:00",
            "cleaningDurationHours": 24,
            "notes": "Customer returned 30h late",
        },
    )
    assert late_ret.status_code == 200
    late_body = late_ret.json()
    assert late_body["custodyEvent"]["eventType"] == "return_late"
    assert late_body["incident"] is not None
    assert late_body["incident"]["incidentType"] == "late_return"
    assert res2["id"] in late_body["incident"]["affectedReservationIds"]

    # Record DAMAGE incident despite future bookings -> MUST SUCCEED and preserve reservations!
    dmg = http_client.post(
        "/api/v1/rental-incidents",
        headers=staff,
        json={
            "assetId": asset_id,
            "incidentType": "damage",
            "severity": "critical",
            "description": "Torn lace hem requires tailor repair",
            "reportedAt": "2027-03-04T16:00:00+07:00",
        },
    )
    assert dmg.status_code == 201
    dmg_body = dmg.json()
    dmg_id = dmg_body["id"]
    assert set(dmg_body["affectedReservationIds"]) >= {res2["id"], res3["id"]}

    # Start MAINTENANCE overlapping res2 -> MUST SUCCEED and surface maintenance_conflict incident!
    maint = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/maintenance",
        headers=staff,
        json={
            "startsAt": "2027-03-04T17:00:00+07:00",
            "endsAt": "2027-03-07T17:00:00+07:00",
            "severity": "high",
            "notes": "Tailor lace replacement",
        },
    )
    assert maint.status_code == 201
    maint_body = maint.json()
    assert maint_body["asset"]["lifecycleStatus"] == "maintenance"
    assert maint_body["conflictIncident"] is not None
    assert maint_body["conflictIncident"]["incidentType"] == "maintenance_conflict"
    assert res2["id"] in maint_body["conflictIncident"]["affectedReservationIds"]
    maint_inc_id = maint_body["conflictIncident"]["id"]

    # Verify future reservations res2 and res3 were NEVER silently deleted
    with db_session_factory() as db:
        r2_db = db.get(AssetReservation, UUID(res2["id"]))
        r3_db = db.get(AssetReservation, UUID(res3["id"]))
        assert r2_db is not None and r2_db.status == ReservationStatus.ACTIVE.value
        assert r3_db is not None and r3_db.status == ReservationStatus.ACTIVE.value

    # Conflicts query surfaces active blocks, open incidents, and impacted future bookings
    conflicts = http_client.get(f"/api/v1/rental/assets/{asset_id}/conflicts", headers=cashier)
    assert conflicts.status_code == 200
    assert res2["id"] in conflicts.json()["impactedFutureReservationIds"]
    assert res3["id"] in conflicts.json()["impactedFutureReservationIds"]

    # Marking asset available while open blocking incidents exist MUST BE REJECTED (409)
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/mark-available",
            headers=mgr,
            json={"notes": "Premature"},
        ).status_code
        == 409
    )

    # Unauthorized resolution: Staff (403), Cashier (403), and cross-tenant Manager (404)
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{dmg_id}/resolve",
            headers=staff,
            json={"resolutionReason": "Staff attempt"},
        ).status_code
        == 403
    )
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{dmg_id}/resolve",
            headers=cashier,
            json={"resolutionReason": "Cashier attempt"},
        ).status_code
        == 403
    )
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{dmg_id}/resolve",
            headers=beta_mgr,
            json={"resolutionReason": "Cross-tenant attempt"},
        ).status_code
        == 404
    )

    # Authorized Manager resolves damage incident -> 200 with actor, reason, timestamp
    resolved = http_client.post(
        f"/api/v1/rental-incidents/{dmg_id}/resolve",
        headers=mgr,
        json={"resolutionReason": "Lace replaced and QA passed"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolvedByUserId"] is not None
    assert resolved.json()["resolutionReason"] == "Lace replaced and QA passed"
    assert resolved.json()["resolvedAt"] is not None

    # Duplicate incident resolution MUST FAIL with 409 INCIDENT_ALREADY_RESOLVED
    dup_resolve = http_client.post(
        f"/api/v1/rental-incidents/{dmg_id}/resolve",
        headers=mgr,
        json={"resolutionReason": "Second attempt"},
    )
    assert dup_resolve.status_code == 409
    assert dup_resolve.json()["error"]["code"] == "INCIDENT_ALREADY_RESOLVED"

    # Resolve remaining open maintenance_conflict incident, then mark asset available -> 200!
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{maint_inc_id}/resolve",
            headers=mgr,
            json={"resolutionReason": "Maintenance completed ahead of res3"},
        ).status_code
        == 200
    )
    avail = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/mark-available",
        headers=mgr,
        json={"notes": "Back on rack"},
    )
    assert avail.status_code == 200
    assert avail.json()["toCustodyStatus"] == "in_studio"
    assert avail.json()["toLifecycleStatus"] == "available"
