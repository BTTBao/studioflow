from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import AssetReservation, RentalAsset, ReservationStatus, Tenant
from app.modules.tenancy.service import create_tenant_membership


def _login(client: httpx.Client, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return str(resp.json()["accessToken"])


def _seed_studio(
    session_factory: sessionmaker[Session],
    *,
    tenant_name: str,
    asset_code: str,
    owner_email: str,
) -> tuple[UUID, UUID, UUID]:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=tenant_name)
        db.add(tenant)
        db.flush()
        asset = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code=asset_code)
        db.add(asset)
        db.commit()
        tenant_id, asset_id = tenant.id, asset.id

    with session_factory() as db:
        user = create_user(
            db,
            email=owner_email,
            full_name=f"{tenant_name} Owner",
            plain_password="StrongPassword#2026",
        )
        create_tenant_membership(
            db,
            tenant_id=tenant_id,
            user_id=user.id,
            role_code=RoleCode.OWNER,
        )
        return tenant_id, asset_id, user.id


def test_phase0_spike_endpoint_is_not_exposed_in_production_app(
    http_client: httpx.Client,
) -> None:
    """Production app MUST NOT expose the unauthenticated Phase 0 spike endpoint."""
    resp = http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(uuid4()),
            "assetId": str(uuid4()),
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-07T09:00:00+07:00",
        },
    )
    assert resp.status_code == 404


def test_unauthorized_role_access_across_owner_manager_staff_cashier(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_id, asset_id, _owner_id = _seed_studio(
        db_session_factory,
        tenant_name="Studio Roles",
        asset_code="ROLE-001",
        owner_email="owner@roles.vn",
    )
    with db_session_factory() as db:
        manager = create_user(
            db, email="manager@roles.vn", full_name="Mgr", plain_password="StrongPassword#2026"
        )
        staff = create_user(
            db, email="staff@roles.vn", full_name="Stf", plain_password="StrongPassword#2026"
        )
        cashier = create_user(
            db, email="cashier@roles.vn", full_name="Csh", plain_password="StrongPassword#2026"
        )
        create_tenant_membership(
            db, tenant_id=tenant_id, user_id=manager.id, role_code=RoleCode.MANAGER
        )
        create_tenant_membership(
            db, tenant_id=tenant_id, user_id=staff.id, role_code=RoleCode.STAFF
        )
        create_tenant_membership(
            db, tenant_id=tenant_id, user_id=cashier.id, role_code=RoleCode.CASHIER
        )

    manager_token = _login(http_client, "manager@roles.vn", "StrongPassword#2026")
    staff_token = _login(http_client, "staff@roles.vn", "StrongPassword#2026")
    cashier_token = _login(http_client, "cashier@roles.vn", "StrongPassword#2026")
    manager_headers = {"Authorization": f"Bearer {manager_token}"}
    staff_headers = {"Authorization": f"Bearer {staff_token}"}
    cashier_headers = {"Authorization": f"Bearer {cashier_token}"}

    # Cashier: read allowed, reservation write & asset write & member read denied (403)
    assert http_client.get("/api/v1/rental/assets", headers=cashier_headers).status_code == 200
    assert (
        http_client.post(
            "/api/v1/rental/assets",
            headers=cashier_headers,
            json={"assetCode": "CASHIER-DENIED"},
        ).status_code
        == 403
    )
    assert (
        http_client.post(
            "/api/v1/rental/reservations",
            headers=cashier_headers,
            json={
                "assetId": str(asset_id),
                "startsAt": "2027-08-01T09:00:00+07:00",
                "endsAt": "2027-08-02T09:00:00+07:00",
            },
        ).status_code
        == 403
    )
    assert (
        http_client.get("/api/v1/tenants/current/members", headers=cashier_headers).status_code
        == 403
    )

    # Staff: can create reservation, CANNOT create assets, CANNOT release, CANNOT read members
    staff_res = http_client.post(
        "/api/v1/rental/reservations",
        headers=staff_headers,
        json={
            "assetId": str(asset_id),
            "startsAt": "2027-08-01T09:00:00+07:00",
            "endsAt": "2027-08-02T09:00:00+07:00",
        },
    )
    assert staff_res.status_code == 201
    reservation_id = staff_res.json()["id"]

    assert (
        http_client.post(
            "/api/v1/rental/assets",
            headers=staff_headers,
            json={"assetCode": "STAFF-DENIED"},
        ).status_code
        == 403
    )
    assert (
        http_client.post(
            f"/api/v1/rental/reservations/{reservation_id}/release",
            headers=staff_headers,
        ).status_code
        == 403
    )
    assert (
        http_client.get("/api/v1/tenants/current/members", headers=staff_headers).status_code == 403
    )

    # Manager: can create asset, read members, and release reservation
    assert (
        http_client.post(
            "/api/v1/rental/assets",
            headers=manager_headers,
            json={"assetCode": "MGR-OK"},
        ).status_code
        == 201
    )
    assert (
        http_client.get("/api/v1/tenants/current/members", headers=manager_headers).status_code
        == 200
    )
    release_resp = http_client.post(
        f"/api/v1/rental/reservations/{reservation_id}/release",
        headers=manager_headers,
    )
    assert release_resp.status_code == 200
    assert release_resp.json()["status"] == "released"


def test_cross_tenant_read_write_and_idor_attacks_blocked(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Tenant A cannot read, book, release, or spoof Tenant B's valid UUID resources."""
    tenant_a, asset_a, _user_a = _seed_studio(
        db_session_factory,
        tenant_name="Tenant Alpha",
        asset_code="ALPHA-01",
        owner_email="owner@alpha.vn",
    )
    tenant_b, asset_b, _user_b = _seed_studio(
        db_session_factory,
        tenant_name="Tenant Beta",
        asset_code="BETA-01",
        owner_email="owner@beta.vn",
    )

    token_a = _login(http_client, "owner@alpha.vn", "StrongPassword#2026")
    token_b = _login(http_client, "owner@beta.vn", "StrongPassword#2026")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Tenant B creates a valid reservation on asset_b
    res_b_resp = http_client.post(
        "/api/v1/rental/reservations",
        headers=headers_b,
        json={
            "assetId": str(asset_b),
            "startsAt": "2027-09-01T09:00:00+07:00",
            "endsAt": "2027-09-03T09:00:00+07:00",
        },
    )
    assert res_b_resp.status_code == 201
    res_b_id = res_b_resp.json()["id"]

    # 1. Cross-tenant list isolation: Tenant A sees only ALPHA-01 and 0 reservations
    assets_a = http_client.get("/api/v1/rental/assets", headers=headers_a)
    assert assets_a.status_code == 200
    assert [a["id"] for a in assets_a.json()] == [str(asset_a)]

    res_list_a = http_client.get("/api/v1/rental/reservations", headers=headers_a)
    assert res_list_a.status_code == 200
    assert res_list_a.json() == []

    # 2. Direct Object Reference (IDOR) cross-tenant READ with valid UUIDs -> 404
    assert http_client.get(f"/api/v1/rental/assets/{asset_b}", headers=headers_a).status_code == 404
    assert (
        http_client.get(f"/api/v1/rental/reservations/{res_b_id}", headers=headers_a).status_code
        == 404
    )

    # 3. Cross-tenant WRITE: Tenant A tries to book Tenant B's valid asset UUID -> 404
    cross_book = http_client.post(
        "/api/v1/rental/reservations",
        headers=headers_a,
        json={
            "assetId": str(asset_b),
            "startsAt": "2027-09-10T09:00:00+07:00",
            "endsAt": "2027-09-12T09:00:00+07:00",
        },
    )
    assert cross_book.status_code == 404

    # 4. Cross-tenant WRITE (IDOR): Tenant A tries to release Tenant B's reservation -> 404
    cross_release = http_client.post(
        f"/api/v1/rental/reservations/{res_b_id}/release",
        headers=headers_a,
    )
    assert cross_release.status_code == 404

    # 5. Header spoofing: Tenant A sends X-Tenant-Id for Tenant B -> 403 FORBIDDEN
    spoof_headers = {**headers_a, "X-Tenant-Id": str(tenant_b)}
    assert http_client.get("/api/v1/rental/assets", headers=spoof_headers).status_code == 403
    assert http_client.get("/api/v1/tenants/current", headers=spoof_headers).status_code == 403

    # 6. Body smuggling: sending client tenantId in reservation payload is rejected (422)
    smuggle_resp = http_client.post(
        "/api/v1/rental/reservations",
        headers=headers_a,
        json={
            "tenantId": str(tenant_b),
            "assetId": str(asset_a),
            "startsAt": "2027-09-15T09:00:00+07:00",
            "endsAt": "2027-09-16T09:00:00+07:00",
        },
    )
    assert smuggle_resp.status_code == 422

    # Confirm Tenant B's reservation remained untouched and Tenant A has 0 reservations
    with db_session_factory() as db:
        row_b = db.get(AssetReservation, UUID(res_b_id))
        assert row_b is not None
        assert row_b.status == ReservationStatus.ACTIVE.value
        count_a = db.execute(
            select(func.count(AssetReservation.id)).where(AssetReservation.tenant_id == tenant_a)
        ).scalar_one()
        assert count_a == 0


def test_missing_and_disabled_tenant_membership_blocked(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_id, _asset_id, _owner_id = _seed_studio(
        db_session_factory,
        tenant_name="Studio Membership",
        asset_code="MEM-001",
        owner_email="owner@mem.vn",
    )

    with db_session_factory() as db:
        orphan = create_user(
            db,
            email="orphan@mem.vn",
            full_name="No Tenant",
            plain_password="StrongPassword#2026",
        )
        disabled_member_user = create_user(
            db,
            email="disabled-member@mem.vn",
            full_name="Disabled Member",
            plain_password="StrongPassword#2026",
        )
        create_tenant_membership(
            db,
            tenant_id=tenant_id,
            user_id=disabled_member_user.id,
            role_code=RoleCode.STAFF,
            is_active=False,
        )
        assert orphan.id != disabled_member_user.id

    orphan_headers = {
        "Authorization": f"Bearer {_login(http_client, 'orphan@mem.vn', 'StrongPassword#2026')}"
    }
    disabled_headers = {
        "Authorization": (
            f"Bearer {_login(http_client, 'disabled-member@mem.vn', 'StrongPassword#2026')}"
        )
    }

    # Missing tenant membership -> 403
    assert http_client.get("/api/v1/tenants/current", headers=orphan_headers).status_code == 403
    assert http_client.get("/api/v1/rental/assets", headers=orphan_headers).status_code == 403

    # Disabled tenant membership -> 403 (even with explicit X-Tenant-Id)
    assert http_client.get("/api/v1/tenants/current", headers=disabled_headers).status_code == 403
    assert (
        http_client.get(
            "/api/v1/rental/assets",
            headers={**disabled_headers, "X-Tenant-Id": str(tenant_id)},
        ).status_code
        == 403
    )


def test_authenticated_tenant_endpoint_enforces_concurrent_exclusion(
    live_server_url: str,
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Production authenticated endpoint also enforces PostgreSQL 1-win / 19-conflict safety."""
    tenant_id, asset_id, _owner_id = _seed_studio(
        db_session_factory,
        tenant_name="Concurrent Auth Studio",
        asset_code="AUTH-CONC-01",
        owner_email="concurrent@studio.vn",
    )
    token = _login(http_client, "concurrent@studio.vn", "StrongPassword#2026")
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "assetId": str(asset_id),
        "startsAt": "2027-10-01T09:00:00+07:00",
        "endsAt": "2027-10-03T09:00:00+07:00",
    }

    concurrency = 20
    barrier = Barrier(concurrency)

    def book(_idx: int) -> int:
        with httpx.Client(base_url=live_server_url, timeout=30.0) as client:
            barrier.wait(timeout=15.0)
            resp = client.post("/api/v1/rental/reservations", headers=headers, json=payload)
            return resp.status_code

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        codes = list(executor.map(book, range(concurrency)))

    counts = Counter(codes)
    assert counts[201] == 1, f"Expected 1 HTTP 201, got: {dict(counts)}"
    assert counts[409] == 19, f"Expected 19 HTTP 409, got: {dict(counts)}"

    with db_session_factory() as db:
        active_rows = db.execute(
            select(func.count(AssetReservation.id)).where(
                AssetReservation.tenant_id == tenant_id,
                AssetReservation.asset_id == asset_id,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
            )
        ).scalar_one()
        assert active_rows == 1
