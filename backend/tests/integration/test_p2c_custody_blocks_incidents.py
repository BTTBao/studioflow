from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import ROLE_PERMISSION_MATRIX, RoleCode
from app.modules.rental.models import (
    AssetOperationalBlock,
    AssetReservation,
    OperationalBlockStatus,
    OperationalBlockType,
    ReservationStatus,
    Tenant,
)
from app.modules.rental.order_service import reserve_order_items_technical
from app.modules.tenancy.context import TenantContext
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
) -> tuple[UUID, UUID]:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=name)
        db.add(tenant)
        db.commit()
        tenant_id = tenant.id

    manager_id = uuid4()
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
            if role_code == RoleCode.MANAGER:
                manager_id = user.id
    return tenant_id, manager_id


def _create_confirmed_order_for_asset(
    http_client: httpx.Client,
    session_factory: sessionmaker[Session],
    *,
    tenant_id: UUID,
    manager_id: UUID,
    staff_headers: dict[str, str],
    customer_id: str,
    asset_id: str,
    order_code: str,
    starts_at: str,
    ends_at: str,
) -> tuple[str, str]:
    """Create a draft order via API and confirm it via the internal technical service for tests."""
    order = http_client.post(
        "/api/v1/rental-orders",
        headers=staff_headers,
        json={
            "customerId": customer_id,
            "orderCode": order_code,
            "startsAt": starts_at,
            "endsAt": ends_at,
        },
    ).json()
    added = http_client.post(
        f"/api/v1/rental-orders/{order['id']}/items",
        headers=staff_headers,
        json={"expectedVersion": 1, "assetId": asset_id},
    )
    assert added.status_code == 201
    order_item_id = UUID(added.json()["items"][0]["id"])

    mgr_ctx = TenantContext(
        tenant_id=tenant_id,
        user_id=manager_id,
        membership_id=uuid4(),
        role_code=RoleCode.MANAGER,
        permissions=frozenset(str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.MANAGER]),
    )
    with session_factory() as db:
        reserve_order_items_technical(db, mgr_ctx, UUID(order["id"]), expected_version=2)
        res = db.execute(
            select(AssetReservation).where(
                AssetReservation.tenant_id == tenant_id,
                AssetReservation.order_item_id == order_item_id,
            )
        ).scalar_one()
        return str(order["id"]), str(res.id)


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


def test_handover_requires_confirmed_order_and_cannot_bypass_policy_gate(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """DEFECT-01 regression: handover cannot occur without a valid confirmed order."""
    tenant_a, mgr_a_id = _seed_studio(db_session_factory, name="Gate Alpha", prefix="ga")
    tenant_b, mgr_b_id = _seed_studio(db_session_factory, name="Gate Beta", prefix="gb")

    mgr_a = _login_headers(http_client, "ga-manager@custody.vn")
    staff_a = _login_headers(http_client, "ga-staff@custody.vn")
    mgr_b = _login_headers(http_client, "gb-manager@custody.vn")
    staff_b = _login_headers(http_client, "gb-staff@custody.vn")

    cust_a = http_client.post(
        "/api/v1/customers", headers=staff_a, json={"fullName": "Client A", "phone": "0910000001"}
    ).json()
    asset_a1 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr_a, json={"assetCode": "GATE-A1"}
    ).json()
    asset_a2 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr_a, json={"assetCode": "GATE-A2"}
    ).json()

    # 1. Missing orderId -> 422
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_a1['id']}/handover",
            headers=staff_a,
            json={},
        ).status_code
        == 422
    )

    # 2. Draft order (confirmation blocked by policy gate) -> handover MUST FAIL with 409!
    draft_ord = http_client.post(
        "/api/v1/rental-orders",
        headers=staff_a,
        json={
            "customerId": cust_a["id"],
            "orderCode": "ORD-DRAFT-ONLY",
            "startsAt": "2027-01-10T09:00:00+07:00",
            "endsAt": "2027-01-12T09:00:00+07:00",
        },
    ).json()
    http_client.post(
        f"/api/v1/rental-orders/{draft_ord['id']}/items",
        headers=staff_a,
        json={"expectedVersion": 1, "assetId": asset_a1["id"]},
    )
    assert (
        http_client.post(
            f"/api/v1/rental-orders/{draft_ord['id']}/confirm",
            headers=mgr_a,
            json={"expectedVersion": 2},
        ).status_code
        == 409
    )
    bypass_attempt = http_client.post(
        f"/api/v1/rental/assets/{asset_a1['id']}/handover",
        headers=staff_a,
        json={"orderId": draft_ord["id"]},
    )
    assert bypass_attempt.status_code == 409
    assert bypass_attempt.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

    # 3. Confirmed order for asset_a1 CANNOT hand over unrelated asset_a2 -> 409
    conf_ord_a1, _res_a1 = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_a,
        manager_id=mgr_a_id,
        staff_headers=staff_a,
        customer_id=cust_a["id"],
        asset_id=asset_a1["id"],
        order_code="ORD-CONF-A1",
        starts_at="2027-01-15T09:00:00+07:00",
        ends_at="2027-01-17T09:00:00+07:00",
    )
    wrong_asset_ho = http_client.post(
        f"/api/v1/rental/assets/{asset_a2['id']}/handover",
        headers=staff_a,
        json={"orderId": conf_ord_a1},
    )
    assert wrong_asset_ho.status_code == 409

    # 4. Cross-tenant confirmed order from Tenant B -> 404
    cust_b = http_client.post(
        "/api/v1/customers", headers=staff_b, json={"fullName": "Client B", "phone": "0910000002"}
    ).json()
    asset_b1 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr_b, json={"assetCode": "GATE-B1"}
    ).json()
    conf_ord_b1, _res_b1 = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_b,
        manager_id=mgr_b_id,
        staff_headers=staff_b,
        customer_id=cust_b["id"],
        asset_id=asset_b1["id"],
        order_code="ORD-CONF-B1",
        starts_at="2027-01-15T09:00:00+07:00",
        ends_at="2027-01-17T09:00:00+07:00",
    )
    cross_ho = http_client.post(
        f"/api/v1/rental/assets/{asset_a1['id']}/handover",
        headers=staff_a,
        json={"orderId": conf_ord_b1},
    )
    assert cross_ho.status_code == 404


def test_custody_blocks_double_handover_and_reconciles_cleaning_buffer(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Test custody handover guard, cleaning buffer reconciliation (linked & unlinked)."""
    tenant_id, mgr_id = _seed_studio(db_session_factory, name="Custody Studio", prefix="c")
    mgr = _login_headers(http_client, "c-manager@custody.vn")
    staff = _login_headers(http_client, "c-staff@custody.vn")

    cust = http_client.post(
        "/api/v1/customers", headers=staff, json={"fullName": "Cust One", "phone": "0911111111"}
    ).json()
    asset = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "CUST-001"}
    ).json()
    asset_id = asset["id"]

    # Confirmed order 1 (ends 2027-01-05T09:00+07:00) & confirmed order 2 (starts 2027-01-06)
    ord1_id, res1_id = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_id,
        manager_id=mgr_id,
        staff_headers=staff,
        customer_id=cust["id"],
        asset_id=asset_id,
        order_code="CUST-ORD-1",
        starts_at="2027-01-03T09:00:00+07:00",
        ends_at="2027-01-05T09:00:00+07:00",
    )
    ord2_id, _res2_id = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_id,
        manager_id=mgr_id,
        staff_headers=staff,
        customer_id=cust["id"],
        asset_id=asset_id,
        order_code="CUST-ORD-2",
        starts_at="2027-01-06T10:00:00+07:00",
        ends_at="2027-01-08T10:00:00+07:00",
    )

    buf = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/cleaning-buffer",
        headers=staff,
        json={
            "sourceReservationId": res1_id,
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-06T09:00:00+07:00",
            "notes": "Pre-scheduled laundry buffer",
        },
    )
    assert buf.status_code == 201
    buf_id = buf.json()["id"]

    # Second overlapping active cleaning block MUST be rejected (409)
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

    # Handover asset for confirmed order 1 -> custody becomes with_customer
    ho1 = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/handover",
        headers=staff,
        json={
            "orderId": ord1_id,
            "reservationId": res1_id,
            "occurredAt": "2027-01-03T09:00:00+07:00",
        },
    )
    assert ho1.status_code == 200
    assert ho1.json()["toCustodyStatus"] == "with_customer"

    # DEFECT-02 regression: cleaning-complete while with_customer MUST FAIL (409)
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/cleaning-complete",
            headers=staff,
            json={},
        ).status_code
        == 409
    )

    # Even AFTER reservation 1 expired, handover for confirmed order 2 MUST FAIL (409)
    ho_blocked = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/handover",
        headers=staff,
        json={"orderId": ord2_id, "occurredAt": "2027-01-06T10:00:00+07:00"},
    )
    assert ho_blocked.status_code == 409
    assert ho_blocked.json()["error"]["code"] == "ASSET_IN_CUSTODY"

    # Early return: reconciles/reuses the single cleaning block (no duplicate!)
    ret_early = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/return",
        headers=staff,
        json={
            "orderId": ord1_id,
            "reservationId": res1_id,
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
    assert body["cleaningBlock"]["id"] == buf_id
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

    # DEFECT-03 regression: overlapping unlinked manual cleaning block merges cleanly on return
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/handover",
            headers=staff,
            json={"orderId": ord2_id, "occurredAt": "2027-01-06T10:00:00+07:00"},
        ).status_code
        == 200
    )
    unlinked_buf = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/cleaning-buffer",
        headers=staff,
        json={
            "startsAt": "2027-01-08T08:00:00+07:00",
            "endsAt": "2027-01-08T20:00:00+07:00",
            "notes": "Manual unlinked buffer",
        },
    )
    assert unlinked_buf.status_code == 201

    ret_merge = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/return",
        headers=staff,
        json={
            "orderId": ord2_id,
            "returnedAt": "2027-01-08T10:00:00+07:00",
            "cleaningDurationHours": 24,
        },
    )
    assert ret_merge.status_code == 200
    assert (
        _count_active_cleaning_blocks(
            db_session_factory, tenant_id=tenant_id, asset_id=UUID(asset_id)
        )
        == 1
    )


def test_late_return_damage_maintenance_conflicts_and_safe_unlock_rules(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Test late return, damage/maintenance with future bookings, safe unlock & tenant refs."""
    tenant_a, mgr_a_id = _seed_studio(db_session_factory, name="Incident Alpha", prefix="ia")
    tenant_b, mgr_b_id = _seed_studio(db_session_factory, name="Incident Beta", prefix="ib")

    mgr = _login_headers(http_client, "ia-manager@custody.vn")
    staff = _login_headers(http_client, "ia-staff@custody.vn")
    cashier = _login_headers(http_client, "ia-cashier@custody.vn")
    beta_mgr = _login_headers(http_client, "ib-manager@custody.vn")
    beta_staff = _login_headers(http_client, "ib-staff@custody.vn")

    cust_a = http_client.post(
        "/api/v1/customers", headers=staff, json={"fullName": "Inc Client", "phone": "0912223333"}
    ).json()
    asset = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "INC-GOWN-01"}
    ).json()
    asset_id = asset["id"]

    # Confirmed order 1 + upcoming confirmed reservations 2 & 3
    ord1_id, res1_id = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_a,
        manager_id=mgr_a_id,
        staff_headers=staff,
        customer_id=cust_a["id"],
        asset_id=asset_id,
        order_code="INC-ORD-1",
        starts_at="2027-03-01T09:00:00+07:00",
        ends_at="2027-03-03T09:00:00+07:00",
    )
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

    # Create a Tenant B order & reservation to verify cross-tenant ref validation (DEFECT-04)
    cust_b = http_client.post(
        "/api/v1/customers",
        headers=beta_staff,
        json={"fullName": "Beta Client", "phone": "0919998888"},
    ).json()
    asset_b = http_client.post(
        "/api/v1/inventory/assets", headers=beta_mgr, json={"assetCode": "BETA-GOWN"}
    ).json()
    ord_b_id, res_b_id = _create_confirmed_order_for_asset(
        http_client,
        db_session_factory,
        tenant_id=tenant_b,
        manager_id=mgr_b_id,
        staff_headers=beta_staff,
        customer_id=cust_b["id"],
        asset_id=asset_b["id"],
        order_code="BETA-ORD-1",
        starts_at="2027-03-01T09:00:00+07:00",
        ends_at="2027-03-03T09:00:00+07:00",
    )

    # Handover for confirmed order 1
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/handover",
            headers=staff,
            json={
                "orderId": ord1_id,
                "reservationId": res1_id,
                "occurredAt": "2027-03-01T09:00:00+07:00",
            },
        ).status_code
        == 200
    )

    # DEFECT-04 regression: foreign orderId on return or incident returns 404 (not 500)
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/return",
            headers=staff,
            json={
                "orderId": ord_b_id,
                "returnedAt": "2027-03-04T15:00:00+07:00",
            },
        ).status_code
        == 404
    )
    assert (
        http_client.post(
            "/api/v1/rental-incidents",
            headers=staff,
            json={
                "assetId": asset_id,
                "orderId": ord_b_id,
                "reservationId": res_b_id,
                "incidentType": "damage",
                "description": "Cross-tenant ref",
            },
        ).status_code
        == 404
    )

    # Return LATE overlapping res2 -> surfaces late_return incident with affectedReservationIds
    late_ret = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/return",
        headers=staff,
        json={
            "orderId": ord1_id,
            "reservationId": res1_id,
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

    # Record DAMAGE incident despite future bookings -> succeeds and preserves reservations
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
    dmg_id = dmg.json()["id"]
    assert set(dmg.json()["affectedReservationIds"]) >= {res2["id"], res3["id"]}

    # Start MAINTENANCE overlapping res2 -> succeeds and surfaces maintenance_conflict incident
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
    maint_inc_id = maint.json()["conflictIncident"]["id"]
    assert res2["id"] in maint.json()["conflictIncident"]["affectedReservationIds"]

    # Future reservations were NEVER silently deleted
    with db_session_factory() as db:
        r2_db = db.get(AssetReservation, UUID(res2["id"]))
        r3_db = db.get(AssetReservation, UUID(res3["id"]))
        assert r2_db is not None and r2_db.status == ReservationStatus.ACTIVE.value
        assert r3_db is not None and r3_db.status == ReservationStatus.ACTIVE.value

    # Conflicts query surfaces impacted future bookings
    conflicts = http_client.get(f"/api/v1/rental/assets/{asset_id}/conflicts", headers=cashier)
    assert conflicts.status_code == 200
    assert {res2["id"], res3["id"]} <= set(conflicts.json()["impactedFutureReservationIds"])

    # Unauthorized & duplicate resolution checks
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

    # Resolve BOTH incidents while maintenance is STILL active and condition is STILL damaged
    resolved_dmg = http_client.post(
        f"/api/v1/rental-incidents/{dmg_id}/resolve",
        headers=mgr,
        json={"resolutionReason": "Tailor work order approved"},
    )
    assert resolved_dmg.status_code == 200
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{dmg_id}/resolve",
            headers=mgr,
            json={"resolutionReason": "Duplicate resolution"},
        ).status_code
        == 409
    )
    assert (
        http_client.post(
            f"/api/v1/rental-incidents/{maint_inc_id}/resolve",
            headers=mgr,
            json={"resolutionReason": "Customer notified of delay"},
        ).status_code
        == 200
    )

    # DEFECT-02 regression: resolving incidents MUST NOT unlock an asset still in_repair / damaged!
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/mark-available",
            headers=mgr,
            json={"notes": "Premature unlock"},
        ).status_code
        == 409
    )
    assert (
        http_client.patch(
            f"/api/v1/inventory/assets/{asset_id}",
            headers=mgr,
            json={"lifecycleStatus": "available"},
        ).status_code
        == 409
    )
    assert (
        http_client.patch(
            f"/api/v1/inventory/assets/{asset_id}",
            headers=mgr,
            json={"lifecycleStatus": "checked_out"},
        ).status_code
        == 409
    )

    # Complete maintenance WITHOUT restoring condition grade -> still damaged, cannot mark available
    maint_done_still_dmg = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/maintenance-complete",
        headers=mgr,
        json={"notes": "Returned from tailor for inspection"},
    )
    assert maint_done_still_dmg.status_code == 200
    assert maint_done_still_dmg.json()["toCustodyStatus"] == "in_studio"
    assert maint_done_still_dmg.json()["toLifecycleStatus"] != "available"
    assert (
        http_client.post(
            f"/api/v1/rental/assets/{asset_id}/mark-available",
            headers=mgr,
            json={},
        ).status_code
        == 409
    )

    # Update condition grade after QA inspection -> NOW mark-available succeeds cleanly!
    assert (
        http_client.patch(
            f"/api/v1/inventory/assets/{asset_id}",
            headers=mgr,
            json={"conditionGrade": "good"},
        ).status_code
        == 200
    )
    avail = http_client.post(
        f"/api/v1/rental/assets/{asset_id}/mark-available",
        headers=mgr,
        json={"notes": "Repaired and passed QA"},
    )
    assert avail.status_code == 200
    assert avail.json()["toCustodyStatus"] == "in_studio"
    assert avail.json()["toLifecycleStatus"] == "available"
