from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.models import ProductVariant, RentalProduct
from app.modules.identity.models import User
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalIncident,
    RentalIncidentAffectedReservation,
    ReservationStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership


def _seed_tenant_user(
    db: Session,
    *,
    tenant_name: str,
    email: str,
    role: RoleCode,
    password: str = "CalendarPass123!",
) -> tuple[Tenant, User]:
    tenant = Tenant(id=uuid4(), name=tenant_name)
    db.add(tenant)
    db.commit()
    user = create_user(
        db,
        email=email,
        full_name=f"{tenant_name} {role.value}",
        plain_password=password,
    )
    create_tenant_membership(db, tenant_id=tenant.id, user_id=user.id, role_code=role)
    return tenant, user


def _login(client: httpx.Client, email: str, password: str = "CalendarPass123!") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["accessToken"])


def test_p3a_calendar_distinguishes_all_four_states_and_surfaces_conflicts(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify booked, custody_unavailable, cleaning, and maintenance are never collapsed
    and that future bookings remain visible with explicit conflict references."""
    now = datetime.now(UTC)
    window_start = now - timedelta(days=1)
    window_end = now + timedelta(days=15)

    with db_session_factory() as db:
        tenant_a, owner_a = _seed_tenant_user(
            db, tenant_name="Studio Alpha", email="owner-cal-a@studio.vn", role=RoleCode.OWNER
        )
        tenant_b, _owner_b = _seed_tenant_user(
            db, tenant_name="Studio Beta", email="owner-cal-b@studio.vn", role=RoleCode.OWNER
        )

        # Product + Variant for variantId filter verification
        prod_a = RentalProduct(
            id=uuid4(), tenant_id=tenant_a.id, sku="GOWN-CAL-1", name="Calendar Silk Gown"
        )
        db.add(prod_a)
        db.flush()
        var_a = ProductVariant(
            id=uuid4(),
            tenant_id=tenant_a.id,
            product_id=prod_a.id,
            variant_code="GOWN-CAL-1-M",
            size_label="M",
            color="Ivory",
        )
        db.add(var_a)
        db.flush()

        # Asset 1: Booked + Cleaning buffer (adjacent) + Maintenance overlapping future booking
        asset_1 = RentalAsset(
            id=uuid4(),
            tenant_id=tenant_a.id,
            variant_id=var_a.id,
            asset_code="CAL-A1",
            size_label="M",
        )
        # Asset 2: Overdue customer custody (reservation ended in the past, still with_customer!)
        #          PLUS an upcoming reservation that must stay visible & flagged as conflicted.
        asset_2 = RentalAsset(
            id=uuid4(),
            tenant_id=tenant_a.id,
            variant_id=var_a.id,
            asset_code="CAL-A2-OVERDUE",
            size_label="M",
            custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
            lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
        )
        # Asset 3: Damaged asset with open damage incident + future booking (must stay visible!)
        asset_3 = RentalAsset(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_code="CAL-A3-DAMAGED",
            size_label="S",
            condition_grade="damaged",
            lifecycle_status=AssetLifecycleStatus.DAMAGED.value,
            custody_status=AssetCustodyStatus.IN_STUDIO.value,
        )
        # Asset B: Belongs to Tenant B (must never leak into Tenant A calendar)
        asset_b = RentalAsset(
            id=uuid4(),
            tenant_id=tenant_b.id,
            asset_code="CAL-B1-SECRET",
        )
        db.add_all([asset_1, asset_2, asset_3, asset_b])
        db.flush()

        # Asset 1 reservations & blocks
        res_a1_first = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_1.id,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=3),
            status=ReservationStatus.ACTIVE.value,
        )
        res_a1_future = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_1.id,
            starts_at=now + timedelta(days=6),
            ends_at=now + timedelta(days=9),
            status=ReservationStatus.ACTIVE.value,
        )
        # Adjacent reservation outside [window_start, window_end) — starts right at window_end
        res_a1_outside_adjacent = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_1.id,
            starts_at=window_end,
            ends_at=window_end + timedelta(days=2),
            status=ReservationStatus.ACTIVE.value,
        )
        cleaning_a1 = AssetOperationalBlock(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_1.id,
            source_reservation_id=res_a1_first.id,
            block_type=OperationalBlockType.CLEANING.value,
            status=OperationalBlockStatus.ACTIVE.value,
            starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=4),
            created_by_user_id=owner_a.id,
            notes="Post-return cleaning",
        )
        maint_a1 = AssetOperationalBlock(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_1.id,
            block_type=OperationalBlockType.MAINTENANCE.value,
            status=OperationalBlockStatus.ACTIVE.value,
            starts_at=now + timedelta(days=5),
            ends_at=now + timedelta(days=7),
            created_by_user_id=owner_a.id,
            notes="Hem repair overlapping future booking",
        )

        # Asset 2: Past reservation whose ends_at already passed, yet custody is still with_customer
        res_a2_past = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_2.id,
            starts_at=now - timedelta(days=5),
            ends_at=now - timedelta(days=2),
            status=ReservationStatus.ACTIVE.value,
        )
        res_a2_upcoming = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_2.id,
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=4),
            status=ReservationStatus.ACTIVE.value,
        )

        # Asset 3: Future reservation + open damage incident
        res_a3_future = AssetReservation(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_3.id,
            starts_at=now + timedelta(days=4),
            ends_at=now + timedelta(days=6),
            status=ReservationStatus.ACTIVE.value,
        )
        inc_a3_damage = RentalIncident(
            id=uuid4(),
            tenant_id=tenant_a.id,
            asset_id=asset_3.id,
            incident_type=IncidentType.DAMAGE.value,
            status=IncidentStatus.OPEN.value,
            severity=IncidentSeverity.CRITICAL.value,
            description="Torn lace sleeve",
            reported_by_user_id=owner_a.id,
            reported_at=now - timedelta(hours=2),
        )
        db.add_all(
            [
                res_a1_first,
                res_a1_future,
                res_a1_outside_adjacent,
                res_a2_past,
                res_a2_upcoming,
                res_a3_future,
            ]
        )
        db.flush()
        db.add_all([cleaning_a1, maint_a1, inc_a3_damage])
        db.flush()
        db.add(
            RentalIncidentAffectedReservation(
                tenant_id=tenant_a.id,
                incident_id=inc_a3_damage.id,
                reservation_id=res_a3_future.id,
            )
        )
        db.commit()

        a1_id = str(asset_1.id)
        a2_id = str(asset_2.id)
        a3_id = str(asset_3.id)
        asset_b_id = str(asset_b.id)
        var_a_id = str(var_a.id)
        res_a1_future_id = str(res_a1_future.id)
        res_a1_outside_id = str(res_a1_outside_adjacent.id)
        res_a2_upcoming_id = str(res_a2_upcoming.id)
        res_a3_future_id = str(res_a3_future.id)

    token_a = _login(http_client, "owner-cal-a@studio.vn")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    resp = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={"startsAt": window_start.isoformat(), "endsAt": window_end.isoformat()},
        headers=headers_a,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["informationalOnly"] is True
    assert body["total"] == 3
    rows_by_id = {row["assetId"]: row for row in body["items"]}
    assert asset_b_id not in rows_by_id

    # Asset 1: booked + cleaning + maintenance all distinct; adjacent outside booking excluded
    row1 = rows_by_id[a1_id]
    assert set(row1["activeStates"]) == {"booked", "cleaning", "maintenance"}
    res_ids_1 = {r["id"] for r in row1["reservations"]}
    assert res_a1_future_id in res_ids_1
    assert res_a1_outside_id not in res_ids_1  # half-open [start, end) excludes starts_at == endsAt
    assert any(
        c["conflictType"] == "maintenance_overlap"
        and c["affectedReservationId"] == res_a1_future_id
        for c in row1["conflicts"]
    )

    # Asset 2: Overdue custody (no known end date) + upcoming reservation visible & conflicted
    row2 = rows_by_id[a2_id]
    assert "custody_unavailable" in row2["activeStates"]
    assert "booked" in row2["activeStates"]
    assert row2["isPhysicallyAvailable"] is False
    assert row2["custodyUnavailability"]["isOverdue"] is True
    assert row2["custodyUnavailability"]["knownEndAt"] is None
    assert "overdue_custody" in row2["custodyUnavailability"]["reasons"]
    assert any(r["id"] == res_a2_upcoming_id for r in row2["reservations"])
    assert any(
        c["conflictType"] == "custody_unavailable_overlap"
        and c["affectedReservationId"] == res_a2_upcoming_id
        for c in row2["conflicts"]
    )

    # Asset 3: Open damage incident makes custody_unavailable, future booking NOT deleted/hidden
    row3 = rows_by_id[a3_id]
    assert set(row3["activeStates"]) == {"booked", "custody_unavailable"}
    assert row3["isPhysicallyAvailable"] is False
    assert any(r["id"] == res_a3_future_id for r in row3["reservations"])
    assert any(
        c["conflictType"] == "open_incident_impact"
        and c["affectedReservationId"] == res_a3_future_id
        for c in row3["conflicts"]
    )

    # Variant filter returns only assets linked to var_a (Asset 1 & Asset 2)
    var_resp = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={
            "startsAt": window_start.isoformat(),
            "endsAt": window_end.isoformat(),
            "variantId": var_a_id,
        },
        headers=headers_a,
    )
    assert var_resp.status_code == 200
    assert {r["assetId"] for r in var_resp.json()["items"]} == {a1_id, a2_id}

    # Tenant isolation: querying Tenant B's assetId returns empty list (no cross-tenant leakage)
    cross_resp = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={
            "startsAt": window_start.isoformat(),
            "endsAt": window_end.isoformat(),
            "assetId": asset_b_id,
        },
        headers=headers_a,
    )
    assert cross_resp.status_code == 200
    assert cross_resp.json()["total"] == 0
    assert cross_resp.json()["items"] == []


def test_p3a_calendar_validation_pagination_and_auth(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(UTC)
    with db_session_factory() as db:
        tenant, _cashier = _seed_tenant_user(
            db, tenant_name="Studio Gamma", email="cashier-cal@studio.vn", role=RoleCode.CASHIER
        )
        for idx in range(3):
            db.add(RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code=f"PAG-{idx:02d}"))
        db.commit()

    # Unauthenticated request rejected with 401
    unauth = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={
            "startsAt": now.isoformat(),
            "endsAt": (now + timedelta(days=5)).isoformat(),
        },
    )
    assert unauth.status_code == 401

    # Cashier has RENTAL_RESERVATION_READ and can view calendar with pagination
    token = _login(http_client, "cashier-cal@studio.vn")
    headers = {"Authorization": f"Bearer {token}"}

    paginated = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={
            "startsAt": now.isoformat(),
            "endsAt": (now + timedelta(days=5)).isoformat(),
            "limit": 2,
            "offset": 1,
        },
        headers=headers,
    )
    assert paginated.status_code == 200
    assert paginated.json()["total"] == 3
    assert len(paginated.json()["items"]) == 2
    assert paginated.json()["items"][0]["assetCode"] == "PAG-01"

    # Invalid range (endsAt <= startsAt) -> 422
    bad_range = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={"startsAt": now.isoformat(), "endsAt": now.isoformat()},
        headers=headers,
    )
    assert bad_range.status_code == 422

    # Excessively wide range (> 93 days) -> 422
    too_wide = http_client.get(
        "/api/v1/rental/availability/calendar",
        params={
            "startsAt": now.isoformat(),
            "endsAt": (now + timedelta(days=120)).isoformat(),
        },
        headers=headers,
    )
    assert too_wide.status_code == 422
    assert UUID(paginated.json()["tenantId"])
