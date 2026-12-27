from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_refresh_token
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembershipInvite
from app.modules.tenancy.service import create_tenant_membership


def _seed_studio(
    session_factory: sessionmaker[Session],
    *,
    name: str,
    prefix: str,
) -> tuple[UUID, dict[RoleCode, UUID]]:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=name)
        db.add(tenant)
        db.commit()
        tenant_id = tenant.id

    memberships: dict[RoleCode, UUID] = {}
    with session_factory() as db:
        for role_code in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
            user = create_user(
                db,
                email=f"{prefix}-{role_code.value}@staff.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="StaffPassword#2026",
            )
            m = create_tenant_membership(
                db, tenant_id=tenant_id, user_id=user.id, role_code=role_code
            )
            memberships[role_code] = m.id
    return tenant_id, memberships


def _login_headers(
    client: httpx.Client,
    email: str,
    password: str = "StaffPassword#2026",
    tenant_id: UUID | None = None,
) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['accessToken']}"}
    if tenant_id is not None:
        headers["X-Tenant-Id"] = str(tenant_id)
    return headers


def test_p4b_staff_provisioning_invites_rbac_audit_and_cross_tenant_isolation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_a, memberships_a = _seed_studio(db_session_factory, name="Studio A", prefix="st-a")
    tenant_b, memberships_b = _seed_studio(db_session_factory, name="Studio B", prefix="st-b")

    owner_a = _login_headers(http_client, "st-a-owner@staff.vn")
    manager_a = _login_headers(http_client, "st-a-manager@staff.vn")
    staff_a = _login_headers(http_client, "st-a-staff@staff.vn")
    cashier_a = _login_headers(http_client, "st-a-cashier@staff.vn")

    # 1. Manager, Staff, Cashier CANNOT provision, invite, change roles, or disable
    for forbidden_hdr in (manager_a, staff_a, cashier_a):
        assert (
            http_client.post(
                "/api/v1/tenants/current/members",
                json={
                    "email": "unauth@staff.vn",
                    "fullName": "Unauth",
                    "role": "staff",
                    "initialPassword": "LongPassword#2026",
                },
                headers=forbidden_hdr,
            ).status_code
            == 403
        )
        assert (
            http_client.patch(
                f"/api/v1/tenants/current/members/{memberships_a[RoleCode.STAFF]}/role",
                json={"role": "owner"},
                headers=forbidden_hdr,
            ).status_code
            == 403
        )
        assert (
            http_client.post(
                f"/api/v1/tenants/current/members/{memberships_a[RoleCode.CASHIER]}/disable",
                headers=forbidden_hdr,
            ).status_code
            == 403
        )

    # 2. Cross-tenant attack: Owner A cannot modify or disable Owner B / Staff B
    assert (
        http_client.patch(
            f"/api/v1/tenants/current/members/{memberships_b[RoleCode.STAFF]}/role",
            json={"role": "cashier"},
            headers=owner_a,
        ).status_code
        == 404
    )
    assert (
        http_client.post(
            f"/api/v1/tenants/current/members/{memberships_b[RoleCode.STAFF]}/disable",
            headers=owner_a,
        ).status_code
        == 404
    )

    # 3. Last active Owner cannot be disabled or demoted (409 LAST_OWNER_PROTECTED)
    demote_last = http_client.patch(
        f"/api/v1/tenants/current/members/{memberships_a[RoleCode.OWNER]}/role",
        json={"role": "manager"},
        headers=owner_a,
    )
    assert demote_last.status_code == 409
    assert demote_last.json()["error"]["code"] == "LAST_OWNER_PROTECTED"

    disable_last = http_client.post(
        f"/api/v1/tenants/current/members/{memberships_a[RoleCode.OWNER]}/disable",
        headers=owner_a,
    )
    assert disable_last.status_code == 409
    assert disable_last.json()["error"]["code"] == "LAST_OWNER_PROTECTED"

    # 4. Owner provisions a new staff member and creates/accepts an invite (hash stored only!)
    prov = http_client.post(
        "/api/v1/tenants/current/members",
        json={
            "email": "new-staff@staff.vn",
            "fullName": "New Staff Member",
            "role": "cashier",
            "initialPassword": "NewStaffPass#2026",
        },
        headers=owner_a,
    )
    assert prov.status_code == 201, prov.text
    new_membership_id = prov.json()["membershipId"]

    inv_res = http_client.post(
        "/api/v1/tenants/current/members/invites",
        json={"email": "invited-mgr@staff.vn", "fullName": "Invited Manager", "role": "manager"},
        headers=owner_a,
    )
    assert inv_res.status_code == 201, inv_res.text
    raw_invite_token = inv_res.json()["inviteToken"]
    assert inv_res.json()["emailDeliveryStatus"] == "manual_share_required"

    with db_session_factory() as db:
        inv_row = db.execute(
            select(TenantMembershipInvite).where(
                TenantMembershipInvite.email == "invited-mgr@staff.vn"
            )
        ).scalar_one()
        assert inv_row.token_hash == hash_refresh_token(raw_invite_token)
        assert inv_row.token_hash != raw_invite_token

    acc_res = http_client.post(
        "/api/v1/tenants/invites/accept",
        json={"inviteToken": raw_invite_token, "password": "InvitedPassword#2026"},
    )
    assert acc_res.status_code == 201, acc_res.text
    assert acc_res.json()["role"] == "manager"

    # 5. Role change updates effective permissions promptly & disable blocks tenant access
    #    (while leaving independent membership in Studio B unaffected)
    new_staff_headers = _login_headers(http_client, "new-staff@staff.vn", "NewStaffPass#2026")
    ctx_before = http_client.get("/api/v1/tenants/current", headers=new_staff_headers)
    assert ctx_before.status_code == 200
    assert ctx_before.json()["role"] == "cashier"
    assert "rental.asset:write" not in ctx_before.json()["permissions"]

    # Upgrade to manager -> effective permissions update after re-login (session was revoked)
    role_upd = http_client.patch(
        f"/api/v1/tenants/current/members/{new_membership_id}/role",
        json={"role": "manager", "reason": "Promoted to floor manager"},
        headers=owner_a,
    )
    assert role_upd.status_code == 200
    # Old token revoked promptly after role mutation
    assert http_client.get("/api/v1/tenants/current", headers=new_staff_headers).status_code == 401

    upgraded_headers = _login_headers(http_client, "new-staff@staff.vn", "NewStaffPass#2026")
    ctx_after = http_client.get("/api/v1/tenants/current", headers=upgraded_headers)
    assert ctx_after.status_code == 200
    assert ctx_after.json()["role"] == "manager"
    assert "rental.asset:write" in ctx_after.json()["permissions"]

    # Also attach this user to Tenant B; disabling in Tenant A MUST NOT block Tenant B
    owner_b = _login_headers(http_client, "st-b-owner@staff.vn")
    attach_b = http_client.post(
        "/api/v1/tenants/current/members",
        json={"email": "new-staff@staff.vn", "fullName": "New Staff Member", "role": "staff"},
        headers=owner_b,
    )
    assert attach_b.status_code == 201

    dis_res = http_client.post(
        f"/api/v1/tenants/current/members/{new_membership_id}/disable",
        json={"reason": "Left Studio A"},
        headers=owner_a,
    )
    assert dis_res.status_code == 200 and dis_res.json()["isActive"] is False

    # Access to Tenant A fails with 403, Tenant B succeeds with 200
    multi_a = _login_headers(
        http_client, "new-staff@staff.vn", "NewStaffPass#2026", tenant_id=tenant_a
    )
    multi_b = _login_headers(
        http_client, "new-staff@staff.vn", "NewStaffPass#2026", tenant_id=tenant_b
    )
    assert http_client.get("/api/v1/tenants/current", headers=multi_a).status_code == 403
    assert http_client.get("/api/v1/tenants/current", headers=multi_b).status_code == 200

    # Reactivate restores access
    react_res = http_client.post(
        f"/api/v1/tenants/current/members/{new_membership_id}/reactivate",
        json={"reason": "Returned to Studio A"},
        headers=owner_a,
    )
    assert react_res.status_code == 200 and react_res.json()["isActive"] is True
    assert http_client.get("/api/v1/tenants/current", headers=multi_a).status_code == 200

    # 6. Audit logs recorded every sensitive membership action
    audit_resp = http_client.get("/api/v1/tenants/current/members/audit", headers=owner_a)
    assert audit_resp.status_code == 200
    actions = {entry["action"] for entry in audit_resp.json()}
    assert {
        "member_provisioned",
        "invite_created",
        "invite_accepted",
        "role_updated",
        "membership_disabled",
        "membership_reactivated",
    }.issubset(actions)


def test_p4b_concurrent_owner_disables_preserve_last_owner_invariant(
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Two active Owners concurrently attempting to disable each other:
    PostgreSQL tenant-row lock serializes them so EXACTLY ONE succeeds (200)
    and ONE fails (409 LAST_OWNER_PROTECTED)."""
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="Concurrent Owner Studio")
        db.add(tenant)
        db.commit()
        owner1 = create_user(
            db,
            email="co-owner1@staff.vn",
            full_name="Owner One",
            plain_password="StaffPassword#2026",
        )
        owner2 = create_user(
            db,
            email="co-owner2@staff.vn",
            full_name="Owner Two",
            plain_password="StaffPassword#2026",
        )
        m1 = create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner1.id, role_code=RoleCode.OWNER
        )
        m2 = create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner2.id, role_code=RoleCode.OWNER
        )
        m1_id, m2_id = m1.id, m2.id

    with httpx.Client(base_url=live_server_url, timeout=15.0) as tmp:
        hdr1 = _login_headers(tmp, "co-owner1@staff.vn")
        hdr2 = _login_headers(tmp, "co-owner2@staff.vn")

    barrier = Barrier(2)

    def _disable_target(headers: dict[str, str], target_membership_id: UUID) -> int:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as cli:
            barrier.wait()
            resp = cli.post(
                f"/api/v1/tenants/current/members/{target_membership_id}/disable",
                headers=headers,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_disable_target, hdr1, m2_id)
        f2 = pool.submit(_disable_target, hdr2, m1_id)
        statuses = sorted([f1.result(), f2.result()])

    # First transaction disables the other owner (200) and revokes their sessions;
    # the losing concurrent request is blocked either by last-owner lock (409)
    # or immediately at auth/tenancy because its session/membership was revoked (401/403).
    assert statuses[0] == 200
    assert statuses[1] in (401, 403, 409)

    with db_session_factory() as db:
        from sqlalchemy import func

        from app.modules.rbac.models import Role
        from app.modules.tenancy.models import TenantMembership

        owner_role = db.execute(select(Role).where(Role.code == RoleCode.OWNER.value)).scalar_one()
        active_owners = int(
            db.execute(
                select(func.count(TenantMembership.id)).where(
                    TenantMembership.tenant_id == tenant.id,
                    TenantMembership.role_id == owner_role.id,
                    TenantMembership.is_active.is_(True),
                )
            ).scalar_one()
        )
    assert active_owners == 1
