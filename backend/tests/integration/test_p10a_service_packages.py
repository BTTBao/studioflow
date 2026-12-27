from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import ProductVariant, RentalProduct
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership


def _seed_tenant_users(db: Session, *, name: str, prefix: str) -> tuple[UUID, UUID]:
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
    prod = RentalProduct(tenant_id=tenant.id, sku=f"{prefix}-GOWN", name="Bridal Gown")
    db.add(prod)
    db.flush()
    variant = ProductVariant(
        tenant_id=tenant.id,
        product_id=prod.id,
        variant_code=f"{prefix}-VAR-M",
        size_label="M",
        color="Ivory",
    )
    db.add(variant)
    db.commit()
    return tenant.id, variant.id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def test_p10a_package_lifecycle_immutability_and_version_history(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Draft -> edit -> publish -> immutable (API & DB trigger) -> v2 draft -> supersede v1."""
    with db_session_factory() as db:
        tenant_id, variant_id = _seed_tenant_users(db, name="Pkg Studio", prefix="p10a-life")
    owner_h = _login(http_client, "p10a-life-owner@studioflow.vn", tenant_id)
    mgr_h = _login(http_client, "p10a-life-manager@studioflow.vn", tenant_id)

    # Create draft package with required resources + costume template component
    create_resp = http_client.post(
        "/api/v1/studio/packages",
        headers=owner_h,
        json={
            "code": "PKG-BRIDAL-01",
            "name": "Bridal Studio Classic",
            "category": "bridal_portrait",
            "customerDescription": "Full studio bridal portrait session",
            "plannedDurationMinutes": 120,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 15,
            "includedDeliveredPhotosCount": 30,
            "includesMakeup": True,
            "includesCostumeRental": True,
            "costumeAllowanceCount": 1,
            "referencePriceVnd": 6500000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "studio_room",
                    "label": "Main Studio Loft",
                    "quantity": 1,
                },
                {
                    "itemType": "resource_requirement",
                    "resourceType": "photographer",
                    "label": "Senior Photographer",
                    "quantity": 1,
                },
                {
                    "itemType": "costume_component",
                    "rentalVariantId": str(variant_id),
                    "label": "Ivory Bridal Gown Entitlement",
                    "quantity": 1,
                },
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    pkg = create_resp.json()
    assert pkg["status"] == "draft"
    v1_id = pkg["versions"][0]["id"]

    # Manager edits draft v1
    edit_resp = http_client.patch(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{v1_id}",
        headers=mgr_h,
        json={"expectedVersion": pkg["version"], "referencePriceVnd": 7000000},
    )
    assert edit_resp.status_code == 200, edit_resp.text
    pkg = edit_resp.json()
    assert pkg["versions"][0]["referencePriceVnd"] == 7000000

    # Publish v1
    pub_resp = http_client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{v1_id}/publish",
        headers=owner_h,
    )
    assert pub_resp.status_code == 200, pub_resp.text
    pkg = pub_resp.json()
    assert pkg["status"] == "active"
    assert pkg["activeVersionId"] == v1_id

    # Preview returns disclaimers and required resources
    prev = http_client.get(f"/api/v1/studio/packages/{pkg['id']}/preview", headers=owner_h)
    assert prev.status_code == 200
    assert prev.json()["referencePriceVnd"] == 7000000
    assert "informational" in prev.json()["priceDisclaimer"].lower()
    assert "do not automatically" in prev.json()["costumeReservationNotice"].lower()
    assert sorted(prev.json()["requiredResourceTypes"]) == ["photographer", "studio_room"]

    # API blocks editing published v1 (409 PACKAGE_VERSION_IMMUTABLE)
    mut_api = http_client.patch(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{v1_id}",
        headers=owner_h,
        json={"expectedVersion": pkg["version"], "referencePriceVnd": 9999999},
    )
    assert mut_api.status_code == 409
    assert mut_api.json()["error"]["code"] == "PACKAGE_VERSION_IMMUTABLE"

    # PostgreSQL trigger ALSO blocks direct SQL mutation of published version!
    with db_session_factory() as db:
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "UPDATE studio_service_package_versions "
                    "SET reference_price_vnd = 1 WHERE id = :vid"
                ),
                {"vid": v1_id},
            )
            db.commit()
        db.rollback()

    # Create v2 draft, edit price to 8,000,000, publish -> v1 superseded & retains 7,000,000!
    v2 = http_client.post(f"/api/v1/studio/packages/{pkg['id']}/drafts", headers=owner_h).json()
    assert v2["versionNumber"] == 2
    detail = http_client.get(f"/api/v1/studio/packages/{pkg['id']}", headers=owner_h).json()
    upd_v2 = http_client.patch(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{v2['id']}",
        headers=owner_h,
        json={"expectedVersion": detail["version"], "referencePriceVnd": 8000000},
    )
    assert upd_v2.status_code == 200
    pub_v2 = http_client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{v2['id']}/publish",
        headers=owner_h,
    )
    assert pub_v2.status_code == 200
    versions_by_num = {v["versionNumber"]: v for v in pub_v2.json()["versions"]}
    assert versions_by_num[1]["status"] == "superseded"
    assert versions_by_num[1]["referencePriceVnd"] == 7000000  # historical snapshot preserved!
    assert versions_by_num[2]["status"] == "published"
    assert versions_by_num[2]["referencePriceVnd"] == 8000000

    # Archive package
    arch = http_client.post(f"/api/v1/studio/packages/{pkg['id']}/archive", headers=owner_h)
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"


def test_p10a_validation_rbac_tenant_isolation_and_concurrent_publish(
    http_client: httpx.Client,
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Verify invalid quantities/prices, RBAC deny, cross-tenant deny, and concurrent publish."""
    with db_session_factory() as db:
        tid_a, var_a = _seed_tenant_users(db, name="Studio A", prefix="p10a-ta")
        tid_b, _var_b = _seed_tenant_users(db, name="Studio B", prefix="p10a-tb")

    owner_a = _login(http_client, "p10a-ta-owner@studioflow.vn", tid_a)
    staff_a = _login(http_client, "p10a-ta-staff@studioflow.vn", tid_a)
    cashier_a = _login(http_client, "p10a-ta-cashier@studioflow.vn", tid_a)
    owner_b = _login(http_client, "p10a-tb-owner@studioflow.vn", tid_b)

    # Validation: delivered < edited rejected (422)
    assert (
        http_client.post(
            "/api/v1/studio/packages",
            headers=owner_a,
            json={
                "code": "BAD-QTY",
                "name": "Bad Deliverables",
                "category": "editorial",
                "plannedDurationMinutes": 60,
                "includedEditedPhotosCount": 20,
                "includedDeliveredPhotosCount": 10,
                "referencePriceVnd": 1000000,
                "items": [],
            },
        ).status_code
        == 422
    )
    # Validation: negative price rejected (422)
    assert (
        http_client.post(
            "/api/v1/studio/packages",
            headers=owner_a,
            json={
                "code": "BAD-PRICE",
                "name": "Negative Price",
                "category": "editorial",
                "plannedDurationMinutes": 60,
                "includedEditedPhotosCount": 5,
                "includedDeliveredPhotosCount": 10,
                "referencePriceVnd": -500,
                "items": [],
            },
        ).status_code
        == 422
    )

    # RBAC: Staff & Cashier cannot create packages (403)
    valid_payload = {
        "code": "PKG-RACE-01",
        "name": "Race Package",
        "category": "lookbook",
        "plannedDurationMinutes": 90,
        "includedEditedPhotosCount": 5,
        "includedDeliveredPhotosCount": 10,
        "referencePriceVnd": 3000000,
        "items": [],
    }
    assert (
        http_client.post("/api/v1/studio/packages", headers=staff_a, json=valid_payload)
        .status_code
        == 403
    )
    assert (
        http_client.post("/api/v1/studio/packages", headers=cashier_a, json=valid_payload)
        .status_code
        == 403
    )

    pkg = http_client.post(
        "/api/v1/studio/packages", headers=owner_a, json=valid_payload
    ).json()
    vid = pkg["versions"][0]["id"]

    # Staff can read, CANNOT publish (403)
    assert (
        http_client.get(f"/api/v1/studio/packages/{pkg['id']}", headers=staff_a).status_code == 200
    )
    assert (
        http_client.post(
            f"/api/v1/studio/packages/{pkg['id']}/versions/{vid}/publish",
            headers=staff_a,
        ).status_code
        == 403
    )

    # Cross-tenant isolation: Tenant B cannot read/publish or link Tenant A variant
    assert (
        http_client.get(f"/api/v1/studio/packages/{pkg['id']}", headers=owner_b).status_code == 404
    )
    assert (
        http_client.post(
            "/api/v1/studio/packages",
            headers=owner_b,
            json={
                "code": "XTENANT-VAR",
                "name": "Cross Tenant Variant",
                "category": "bridal_portrait",
                "plannedDurationMinutes": 60,
                "includedEditedPhotosCount": 5,
                "includedDeliveredPhotosCount": 5,
                "includesCostumeRental": True,
                "costumeAllowanceCount": 1,
                "referencePriceVnd": 1000000,
                "items": [
                    {
                        "itemType": "costume_component",
                        "rentalVariantId": str(var_a),
                        "label": "Stolen Variant",
                        "quantity": 1,
                    }
                ],
            },
        ).status_code
        == 404
    )

    # Concurrent publish race: 10 simultaneous publishes on same draft -> 1x200, 9x409
    def _pub_once(_idx: int) -> int:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as c:
            return c.post(
                f"/api/v1/studio/packages/{pkg['id']}/versions/{vid}/publish",
                headers=owner_a,
            ).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_pub_once, range(10)))
    assert results.count(200) == 1, f"Expected 1 publish winner, got {results}"
    assert results.count(409) == 9, f"Expected 9 conflict rejections, got {results}"


def test_p10a_migration_0020_downgrade_and_upgrade(
    migrated_database_url: str,
    clean_db: None,
) -> None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(cfg, "20261227_0019")
    command.upgrade(cfg, "head")

    engine = create_engine(migrated_database_url, future=True)
    with sessionmaker(bind=engine)() as sess:
        rev = sess.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
    engine.dispose()
