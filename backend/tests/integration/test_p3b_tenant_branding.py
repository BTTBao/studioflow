from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.service import create_tenant_membership


def _seed_studio_roles(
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
                email=f"{prefix}-{role_code.value}@brand.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="BrandPassword#2026",
            )
            create_tenant_membership(
                db, tenant_id=tenant_id, user_id=user.id, role_code=role_code
            )
    return tenant_id


def _login(
    client: httpx.Client,
    email: str,
    *,
    tenant_id: UUID | None = None,
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "BrandPassword#2026"},
    )
    assert resp.status_code == 200, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['accessToken']}"}
    if tenant_id is not None:
        headers["X-Tenant-Id"] = str(tenant_id)
    return headers


def test_p3b_branding_defaults_owner_update_rbac_and_persistence(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_a = _seed_studio_roles(db_session_factory, name="Lumina Bridal", prefix="br-a")

    owner_headers = _login(http_client, "br-a-owner@brand.vn")
    manager_headers = _login(http_client, "br-a-manager@brand.vn")
    staff_headers = _login(http_client, "br-a-staff@brand.vn")
    cashier_headers = _login(http_client, "br-a-cashier@brand.vn")

    # 1. Default branding exists even without DB row, readable by any active tenant member
    for headers in (owner_headers, manager_headers, staff_headers, cashier_headers):
        res = http_client.get("/api/v1/tenants/current/branding", headers=headers)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["tenantId"] == str(tenant_a)
        assert data["studioName"] == "Lumina Bridal"
        assert data["primaryColor"] == "#1f3a5f"
        assert data["isDefault"] is True
        assert data["primaryForegroundColor"] == "#ffffff"

    # 2. Manager, Staff, Cashier MUST be forbidden (403) from PATCH
    for forbidden_headers in (manager_headers, staff_headers, cashier_headers):
        res = http_client.patch(
            "/api/v1/tenants/current/branding",
            json={"studioName": "Hijacked Name"},
            headers=forbidden_headers,
        )
        assert res.status_code == 403, res.text

    # 3. Owner update succeeds and persists across subsequent reads
    updated = http_client.patch(
        "/api/v1/tenants/current/branding",
        json={
            "studioName": "Lumina Couture Atelier",
            "logoUrl": "/assets/demo-logo.png",
            "primaryColor": "#4c1d95",
            "accentColor": "#be185d",
            "surfaceColor": "#faf5ff",
        },
        headers=owner_headers,
    )
    assert updated.status_code == 200, updated.text
    upd_body = updated.json()
    assert upd_body["studioName"] == "Lumina Couture Atelier"
    assert upd_body["logoUrl"] == "/assets/demo-logo.png"
    assert upd_body["primaryColor"] == "#4c1d95"
    assert upd_body["accentColor"] == "#be185d"
    assert upd_body["surfaceColor"] == "#faf5ff"
    assert upd_body["isDefault"] is False
    assert upd_body["updatedAt"] is not None

    # Staff sees persisted branding
    reloaded = http_client.get("/api/v1/tenants/current/branding", headers=staff_headers)
    assert reloaded.status_code == 200
    assert reloaded.json()["studioName"] == "Lumina Couture Atelier"
    assert reloaded.json()["primaryColor"] == "#4c1d95"


def test_p3b_branding_security_validation_and_tenant_isolation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_a = _seed_studio_roles(db_session_factory, name="Studio A", prefix="sec-a")
    tenant_b = _seed_studio_roles(db_session_factory, name="Studio B", prefix="sec-b")

    owner_a = _login(http_client, "sec-a-owner@brand.vn")
    owner_b = _login(http_client, "sec-b-owner@brand.vn")

    # Invalid colors, arbitrary CSS/HTML, low contrast, extra fields, and malicious URLs rejected
    invalid_payloads = [
        {"primaryColor": "red"},
        {"primaryColor": "#fff"},
        {"primaryColor": "#1f3a5f; background:url(javascript:alert(1))"},
        {"studioName": "<script>alert(1)</script>"},
        {"logoUrl": "javascript:alert(1)"},
        {"logoUrl": "data:image/svg+xml,<svg onload=alert(1)>"},
        {"logoUrl": "https://untrusted-attacker.example.com/logo.png"},
        {"logoUrl": "http://cdn.studioflow.vn/logo.png"},
        {"primaryColor": "#ffffff", "surfaceColor": "#f8fafc"},  # illegible contrast
        {"customCss": "body { display: none; }"},  # extra="forbid"
        {"tenantId": str(tenant_b), "studioName": "Cross Tenant"},  # extra="forbid"
    ]
    for payload in invalid_payloads:
        resp = http_client.patch(
            "/api/v1/tenants/current/branding",
            json=payload,
            headers=owner_a,
        )
        assert resp.status_code == 422, f"Expected 422 for {payload}, got {resp.status_code}"

    # Trusted storage HTTPS origin works
    trusted_ok = http_client.patch(
        "/api/v1/tenants/current/branding",
        json={
            "studioName": "Studio A Verified",
            "logoUrl": "https://cdn.studioflow.vn/studios/a/logo.png",
            "primaryColor": "#0f766e",
        },
        headers=owner_a,
    )
    assert trusted_ok.status_code == 200, trusted_ok.text

    # Tenant A cannot switch to Tenant B via X-Tenant-Id header (403)
    cross_attempt = http_client.patch(
        "/api/v1/tenants/current/branding",
        json={"studioName": "Pwned Studio B"},
        headers={**owner_a, "X-Tenant-Id": str(tenant_b)},
    )
    assert cross_attempt.status_code == 403

    # Tenant B branding remains completely untouched
    b_brand = http_client.get("/api/v1/tenants/current/branding", headers=owner_b)
    assert b_brand.status_code == 200
    assert b_brand.json()["studioName"] == "Studio B"
    assert b_brand.json()["primaryColor"] == "#1f3a5f"
    assert b_brand.json()["isDefault"] is True

    # Multi-tenant user switching between Tenant A and Tenant B gets isolated branding per tenant
    with db_session_factory() as db:
        multi_user = create_user(
            db,
            email="multi-owner@brand.vn",
            full_name="Multi Tenant Owner",
            plain_password="BrandPassword#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant_a, user_id=multi_user.id, role_code=RoleCode.OWNER
        )
        create_tenant_membership(
            db, tenant_id=tenant_b, user_id=multi_user.id, role_code=RoleCode.OWNER
        )

    multi_a = _login(http_client, "multi-owner@brand.vn", tenant_id=tenant_a)
    multi_b = _login(http_client, "multi-owner@brand.vn", tenant_id=tenant_b)

    res_a = http_client.get("/api/v1/tenants/current/branding", headers=multi_a)
    res_b = http_client.get("/api/v1/tenants/current/branding", headers=multi_b)
    assert res_a.status_code == 200 and res_b.status_code == 200
    assert res_a.json()["studioName"] == "Studio A Verified"
    assert res_a.json()["primaryColor"] == "#0f766e"
    assert res_b.json()["studioName"] == "Studio B"
    assert res_b.json()["primaryColor"] == "#1f3a5f"
