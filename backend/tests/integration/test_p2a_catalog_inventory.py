from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.service import create_tenant_membership


def _login_headers(client: httpx.Client, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword#2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['accessToken']}"}


def _seed_tenant_with_users(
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
                email=f"{prefix}-{role_code.value}@studioflow.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="StrongPassword#2026",
            )
            create_tenant_membership(
                db,
                tenant_id=tenant_id,
                user_id=user.id,
                role_code=role_code,
            )
    return tenant_id


def test_catalog_product_variant_physical_assets_and_pagination(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Product != Physical Asset: one product variant owns multiple physical units."""
    _seed_tenant_with_users(db_session_factory, name="Atelier A", prefix="a")
    mgr = _login_headers(http_client, "a-manager@studioflow.vn")
    staff = _login_headers(http_client, "a-staff@studioflow.vn")
    cashier = _login_headers(http_client, "a-cashier@studioflow.vn")

    # Customer CRUD & authorization (Staff can create, Cashier read-only)
    assert (
        http_client.post(
            "/api/v1/customers",
            headers=cashier,
            json={"fullName": "Denied", "phone": "0900000001"},
        ).status_code
        == 403
    )
    c1 = http_client.post(
        "/api/v1/customers",
        headers=staff,
        json={"fullName": "Tran Minh Anh", "phone": "0901112222", "email": "anh@example.com"},
    )
    assert c1.status_code == 201
    c1_id = c1.json()["id"]

    # Duplicate customer phone in same tenant -> 409
    dup_cust = http_client.post(
        "/api/v1/customers",
        headers=staff,
        json={"fullName": "Another", "phone": "0901112222"},
    )
    assert dup_cust.status_code == 409

    patched_cust = http_client.patch(
        f"/api/v1/customers/{c1_id}",
        headers=staff,
        json={"notes": "VIP bridal client"},
    )
    assert patched_cust.status_code == 200
    assert patched_cust.json()["notes"] == "VIP bridal client"

    # Category -> Product -> Variant (Manager allowed, Staff denied 403)
    assert (
        http_client.post(
            "/api/v1/catalog/categories",
            headers=staff,
            json={"name": "Ao Dai", "slug": "ao-dai"},
        ).status_code
        == 403
    )

    cat = http_client.post(
        "/api/v1/catalog/categories",
        headers=mgr,
        json={"name": "Bridal Gowns", "slug": "bridal-gowns"},
    )
    assert cat.status_code == 201
    cat_id = cat.json()["id"]

    prod = http_client.post(
        "/api/v1/catalog/products",
        headers=mgr,
        json={
            "categoryId": cat_id,
            "sku": "GOWN-ROYAL-01",
            "name": "Royal Lace Ballgown",
            "description": "Hand-stitched ivory silk ballgown",
        },
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]

    var = http_client.post(
        "/api/v1/catalog/variants",
        headers=mgr,
        json={
            "productId": prod_id,
            "variantCode": "GOWN-ROYAL-01-M-IVORY",
            "sizeLabel": "M",
            "color": "Ivory",
        },
    )
    assert var.status_code == 201
    var_id = var.json()["id"]

    # Create 3 distinct physical assets under the SAME product variant
    created_ids: list[str] = []
    for code in ("UNIT-001", "UNIT-002", "UNIT-003"):
        resp = http_client.post(
            "/api/v1/inventory/assets",
            headers=mgr,
            json={
                "assetCode": code,
                "variantId": var_id,
                "sizeLabel": "M",
                "conditionGrade": "excellent",
            },
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    # Duplicate assetCode per tenant -> 409
    dup_asset = http_client.post(
        "/api/v1/inventory/assets",
        headers=mgr,
        json={"assetCode": "UNIT-001", "variantId": var_id},
    )
    assert dup_asset.status_code == 409
    assert dup_asset.json()["error"]["code"] == "ASSET_CODE_CONFLICT"

    # Update physical asset preserves stable UUID identity
    patch_asset = http_client.patch(
        f"/api/v1/inventory/assets/{created_ids[0]}",
        headers=mgr,
        json={"conditionGrade": "fair", "notes": "Hem re-stitched"},
    )
    assert patch_asset.status_code == 200
    assert patch_asset.json()["id"] == created_ids[0]
    assert patch_asset.json()["conditionGrade"] == "fair"

    # Pagination works cleanly (Cashier has read access)
    page1 = http_client.get(
        "/api/v1/inventory/assets",
        headers=cashier,
        params={"variantId": var_id, "limit": 2, "offset": 0},
    )
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2

    page2 = http_client.get(
        "/api/v1/inventory/assets",
        headers=cashier,
        params={"variantId": var_id, "limit": 2, "offset": 2},
    )
    assert page2.status_code == 200
    assert len(page2.json()["items"]) == 1


def test_cross_tenant_catalog_and_historical_asset_delete_protection(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Prevent cross-tenant references and block deleting assets referenced by history."""
    _seed_tenant_with_users(db_session_factory, name="Studio Alpha", prefix="alpha")
    _seed_tenant_with_users(db_session_factory, name="Studio Beta", prefix="beta")

    alpha_mgr = _login_headers(http_client, "alpha-manager@studioflow.vn")
    beta_mgr = _login_headers(http_client, "beta-manager@studioflow.vn")

    # Tenant Alpha creates product -> variant -> 2 physical assets
    p_a = http_client.post(
        "/api/v1/catalog/products",
        headers=alpha_mgr,
        json={"sku": "SHARED-SKU-01", "name": "Alpha Gown"},
    )
    assert p_a.status_code == 201
    v_a = http_client.post(
        "/api/v1/catalog/variants",
        headers=alpha_mgr,
        json={
            "productId": p_a.json()["id"],
            "variantCode": "VAR-A-01",
            "sizeLabel": "S",
            "color": "White",
        },
    )
    assert v_a.status_code == 201
    v_a_id = v_a.json()["id"]

    # Tenant Beta CANNOT create variant under Alpha's product or asset under Alpha's variant
    assert (
        http_client.post(
            "/api/v1/catalog/variants",
            headers=beta_mgr,
            json={
                "productId": p_a.json()["id"],
                "variantCode": "HIJACK-VAR",
                "sizeLabel": "S",
                "color": "Red",
            },
        ).status_code
        == 404
    )
    assert (
        http_client.post(
            "/api/v1/inventory/assets",
            headers=beta_mgr,
            json={"assetCode": "HIJACK-ASSET", "variantId": v_a_id},
        ).status_code
        == 404
    )

    # Tenant Beta CAN reuse the same SKU/assetCode within its own tenant
    assert (
        http_client.post(
            "/api/v1/catalog/products",
            headers=beta_mgr,
            json={"sku": "SHARED-SKU-01", "name": "Beta Gown"},
        ).status_code
        == 201
    )

    # Historical asset deletion guard
    used_asset = http_client.post(
        "/api/v1/inventory/assets",
        headers=alpha_mgr,
        json={"assetCode": "HIST-001", "variantId": v_a_id},
    )
    unused_asset = http_client.post(
        "/api/v1/inventory/assets",
        headers=alpha_mgr,
        json={"assetCode": "TEMP-001", "variantId": v_a_id},
    )
    assert used_asset.status_code == 201
    assert unused_asset.status_code == 201
    used_id = used_asset.json()["id"]
    unused_id = unused_asset.json()["id"]

    # Create a reservation referencing used_asset
    res = http_client.post(
        "/api/v1/rental/reservations",
        headers=alpha_mgr,
        json={
            "assetId": used_id,
            "startsAt": "2027-11-01T09:00:00+07:00",
            "endsAt": "2027-11-03T09:00:00+07:00",
        },
    )
    assert res.status_code == 201

    # Deleting referenced asset MUST fail with 409 ASSET_IN_USE
    del_used = http_client.delete(f"/api/v1/inventory/assets/{used_id}", headers=alpha_mgr)
    assert del_used.status_code == 409
    assert del_used.json()["error"]["code"] == "ASSET_IN_USE"

    # Retiring referenced asset instead of deleting succeeds
    retire = http_client.patch(
        f"/api/v1/inventory/assets/{used_id}",
        headers=alpha_mgr,
        json={"lifecycleStatus": "retired"},
    )
    assert retire.status_code == 200
    assert retire.json()["lifecycleStatus"] == "retired"

    # Deleting unreferenced asset succeeds
    del_unused = http_client.delete(f"/api/v1/inventory/assets/{unused_id}", headers=alpha_mgr)
    assert del_unused.status_code == 204
