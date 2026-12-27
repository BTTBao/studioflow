from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ReservationConflictError
from app.modules.identity.service import create_user
from app.modules.rbac.constants import ROLE_PERMISSION_MATRIX, RoleCode
from app.modules.rental.models import AssetReservation, RentalOrderStatus, Tenant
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
                email=f"{prefix}-{role_code.value}@orders.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="StrongPassword#2026",
            )
            create_tenant_membership(
                db, tenant_id=tenant_id, user_id=user.id, role_code=role_code
            )
            if role_code == RoleCode.MANAGER:
                manager_id = user.id
    return tenant_id, manager_id


def _count_reservations(session_factory: sessionmaker[Session], tenant_id: UUID) -> int:
    with session_factory() as db:
        return int(
            db.execute(
                select(func.count(AssetReservation.id)).where(
                    AssetReservation.tenant_id == tenant_id
                )
            ).scalar_one()
        )


def test_draft_order_lifecycle_no_inventory_reserved_and_policy_gate(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_id, _mgr_id = _seed_studio(db_session_factory, name="Draft Studio", prefix="d")
    mgr = _login_headers(http_client, "d-manager@orders.vn")
    staff = _login_headers(http_client, "d-staff@orders.vn")
    cashier = _login_headers(http_client, "d-cashier@orders.vn")

    cust = http_client.post(
        "/api/v1/customers",
        headers=staff,
        json={"fullName": "Le Thu Ha", "phone": "0903334444"},
    ).json()
    asset1 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "ORD-A1"}
    ).json()
    asset2 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr, json={"assetCode": "ORD-A2"}
    ).json()

    # Cashier cannot create draft orders (403)
    assert (
        http_client.post(
            "/api/v1/rental-orders",
            headers=cashier,
            json={
                "customerId": cust["id"],
                "orderCode": "ORD-DENIED",
                "startsAt": "2027-11-10T09:00:00+07:00",
                "endsAt": "2027-11-12T09:00:00+07:00",
            },
        ).status_code
        == 403
    )

    # Staff creates draft order -> version 1, 0 reservations created
    order_resp = http_client.post(
        "/api/v1/rental-orders",
        headers=staff,
        json={
            "customerId": cust["id"],
            "orderCode": "ORD-2027-001",
            "startsAt": "2027-11-10T09:00:00+07:00",
            "endsAt": "2027-11-12T09:00:00+07:00",
            "notes": "Wedding ceremony",
        },
    )
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert order["status"] == "draft"
    assert order["version"] == 1
    assert _count_reservations(db_session_factory, tenant_id) == 0

    # Add two items with explicit price snapshot fields (no computed pricing)
    add1 = http_client.post(
        f"/api/v1/rental-orders/{order['id']}/items",
        headers=staff,
        json={
            "expectedVersion": 1,
            "assetId": asset1["id"],
            "unitPriceSnapshotAmount": "1500000.00",
            "priceSnapshotCurrency": "VND",
        },
    )
    assert add1.status_code == 201
    assert add1.json()["version"] == 2
    item1_id = add1.json()["items"][0]["id"]

    add2 = http_client.post(
        f"/api/v1/rental-orders/{order['id']}/items",
        headers=staff,
        json={"expectedVersion": 2, "assetId": asset2["id"]},
    )
    assert add2.status_code == 201
    assert add2.json()["version"] == 3
    item2_id = next(i["id"] for i in add2.json()["items"] if i["id"] != item1_id)

    # Mark item2 cancelled while draft, and edit order dates
    cancel_item2 = http_client.patch(
        f"/api/v1/rental-orders/{order['id']}/items/{item2_id}",
        headers=staff,
        json={"expectedVersion": 3, "status": "cancelled"},
    )
    assert cancel_item2.status_code == 200
    assert cancel_item2.json()["version"] == 4
    statuses = {i["id"]: i["status"] for i in cancel_item2.json()["items"]}
    assert statuses[item2_id] == "cancelled"

    # Remove cancelled item2
    rem2 = http_client.delete(
        f"/api/v1/rental-orders/{order['id']}/items/{item2_id}",
        headers=staff,
        params={"expectedVersion": 4},
    )
    assert rem2.status_code == 200
    assert rem2.json()["version"] == 5
    assert len(rem2.json()["items"]) == 1

    # Draft order MUST STILL have 0 inventory reservations
    assert _count_reservations(db_session_factory, tenant_id) == 0

    # Asset referenced by order item CANNOT be deleted (409 ASSET_IN_USE)
    del_asset = http_client.delete(f"/api/v1/inventory/assets/{asset1['id']}", headers=mgr)
    assert del_asset.status_code == 409
    assert del_asset.json()["error"]["code"] == "ASSET_IN_USE"

    # Staff cannot call confirm (403); Manager hits explicit policy gate (409)
    assert (
        http_client.post(
            f"/api/v1/rental-orders/{order['id']}/confirm",
            headers=staff,
            json={"expectedVersion": 5},
        ).status_code
        == 403
    )
    confirm_gated = http_client.post(
        f"/api/v1/rental-orders/{order['id']}/confirm",
        headers=mgr,
        json={"expectedVersion": 5},
    )
    assert confirm_gated.status_code == 409
    assert confirm_gated.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"
    assert _count_reservations(db_session_factory, tenant_id) == 0


def test_two_simultaneous_draft_order_updates_optimistic_concurrency(
    live_server_url: str,
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Two simultaneous PATCH updates with expectedVersion=1 -> exactly 1 HTTP 200, 1 HTTP 409."""
    _seed_studio(db_session_factory, name="Race Studio", prefix="r")
    staff_headers = _login_headers(http_client, "r-staff@orders.vn")

    cust = http_client.post(
        "/api/v1/customers",
        headers=staff_headers,
        json={"fullName": "Race Client", "phone": "0905556666"},
    ).json()
    order = http_client.post(
        "/api/v1/rental-orders",
        headers=staff_headers,
        json={
            "customerId": cust["id"],
            "orderCode": "ORD-RACE-01",
            "startsAt": "2027-12-01T09:00:00+07:00",
            "endsAt": "2027-12-03T09:00:00+07:00",
        },
    ).json()
    assert order["version"] == 1

    barrier = Barrier(2)

    def patch_notes(note_value: str) -> tuple[int, str]:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as client:
            barrier.wait(timeout=10.0)
            resp = client.patch(
                f"/api/v1/rental-orders/{order['id']}",
                headers=staff_headers,
                json={"expectedVersion": 1, "notes": note_value},
            )
            return resp.status_code, resp.text

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(patch_notes, ["Update A", "Update B"]))

    counts = Counter(code for code, _ in results)
    assert counts[200] == 1, f"Expected 1 success, got {dict(counts)}"
    assert counts[409] == 1, f"Expected 1 STALE_VERSION conflict, got {dict(counts)}"
    conflict_body = next(text for code, text in results if code == 409)
    assert "STALE_VERSION" in conflict_body


def test_technical_order_reservation_service_atomic_rollback_and_cross_tenant(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Technical reservation service reserves atomically and rolls back all items on conflict."""
    tenant_a, mgr_a_id = _seed_studio(db_session_factory, name="Tech Alpha", prefix="ta")
    _tenant_b, _mgr_b_id = _seed_studio(db_session_factory, name="Tech Beta", prefix="tb")

    mgr_a = _login_headers(http_client, "ta-manager@orders.vn")
    mgr_b = _login_headers(http_client, "tb-manager@orders.vn")

    cust_a = http_client.post(
        "/api/v1/customers",
        headers=mgr_a,
        json={"fullName": "Client A", "phone": "0907778888"},
    ).json()
    a1 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr_a, json={"assetCode": "TECH-1"}
    ).json()
    a2 = http_client.post(
        "/api/v1/inventory/assets", headers=mgr_a, json={"assetCode": "TECH-2"}
    ).json()

    # Pre-book a2 so Order 1 will hit exclusion conflict on its second item
    pre_res = http_client.post(
        "/api/v1/rental/reservations",
        headers=mgr_a,
        json={
            "assetId": a2["id"],
            "startsAt": "2027-12-10T09:00:00+07:00",
            "endsAt": "2027-12-12T09:00:00+07:00",
        },
    )
    assert pre_res.status_code == 201

    # Draft Order 1 contains both a1 (free) and a2 (conflicting)
    ord1 = http_client.post(
        "/api/v1/rental-orders",
        headers=mgr_a,
        json={
            "customerId": cust_a["id"],
            "orderCode": "ORD-TECH-CONFLICT",
            "startsAt": "2027-12-10T09:00:00+07:00",
            "endsAt": "2027-12-12T09:00:00+07:00",
        },
    ).json()
    http_client.post(
        f"/api/v1/rental-orders/{ord1['id']}/items",
        headers=mgr_a,
        json={"expectedVersion": 1, "assetId": a1["id"]},
    )
    http_client.post(
        f"/api/v1/rental-orders/{ord1['id']}/items",
        headers=mgr_a,
        json={"expectedVersion": 2, "assetId": a2["id"]},
    )

    # Cross-tenant check: Tenant B cannot read or mutate Tenant A's order
    assert http_client.get(f"/api/v1/rental-orders/{ord1['id']}", headers=mgr_b).status_code == 404
    assert (
        http_client.patch(
            f"/api/v1/rental-orders/{ord1['id']}",
            headers=mgr_b,
            json={"expectedVersion": 3, "notes": "Hijack"},
        ).status_code
        == 404
    )

    mgr_ctx = TenantContext(
        tenant_id=tenant_a,
        user_id=mgr_a_id,
        membership_id=uuid4(),
        role_code=RoleCode.MANAGER,
        permissions=frozenset(str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.MANAGER]),
    )

    # Technical reservation fails atomically on a2 -> a1 MUST NOT remain reserved (still only 1 row)
    with db_session_factory() as db, pytest.raises(ReservationConflictError):
        reserve_order_items_technical(db, mgr_ctx, UUID(ord1["id"]), expected_version=3)
    assert _count_reservations(db_session_factory, tenant_a) == 1

    # Cancel conflicting item a2, then technical reservation succeeds for a1!
    ord1_detail = http_client.get(f"/api/v1/rental-orders/{ord1['id']}", headers=mgr_a).json()
    assert ord1_detail["status"] == "draft"
    a2_item_id = next(i["id"] for i in ord1_detail["items"] if i["assetId"] == a2["id"])
    http_client.patch(
        f"/api/v1/rental-orders/{ord1['id']}/items/{a2_item_id}",
        headers=mgr_a,
        json={"expectedVersion": 3, "status": "cancelled"},
    )

    with db_session_factory() as db:
        confirmed_order, confirmed_items = reserve_order_items_technical(
            db, mgr_ctx, UUID(ord1["id"]), expected_version=4
        )
        assert confirmed_order.status == RentalOrderStatus.CONFIRMED.value
        item_statuses = {i.asset_id: i.status for i in confirmed_items}
        assert item_statuses[UUID(a1["id"])] == "reserved"
        assert item_statuses[UUID(a2["id"])] == "cancelled"

    assert _count_reservations(db_session_factory, tenant_a) == 2

    # Confirmed order can no longer be edited as draft (409 ORDER_NOT_EDITABLE)
    edit_confirmed = http_client.patch(
        f"/api/v1/rental-orders/{ord1['id']}",
        headers=mgr_a,
        json={"expectedVersion": 5, "notes": "Late edit"},
    )
    assert edit_confirmed.status_code == 409
    assert edit_confirmed.json()["error"]["code"] == "ORDER_NOT_EDITABLE"
