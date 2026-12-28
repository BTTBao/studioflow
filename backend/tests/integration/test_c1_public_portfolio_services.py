from __future__ import annotations

import io
from uuid import UUID

import httpx
from PIL import Image
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership
from tests.conftest import run_alembic_downgrade, run_alembic_upgrade


def _make_jpeg_with_exif_gps(
    width: int = 800,
    height: int = 600,
    color: tuple[int, int, int] = (180, 155, 130),
) -> bytes:
    img = Image.new("RGB", (width, height), color)
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"  # Make
    exif[0x0110] = "SecretModelX"  # Model
    exif[0x013B] = "Private Photographer Name"  # Artist
    exif[0x8825] = {  # GPSInfo IFD tag
        1: "N",
        2: (10.0, 46.0, 12.0),
        3: "E",
        4: (106.0, 42.0, 0.0),
    }
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=90)
    return buf.getvalue()


def _seed_tenant(db: Session, *, name: str, prefix: str) -> tuple[UUID, UUID]:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    for rc in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF):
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
        full_name=f"{prefix} Private Client",
        phone="0908111222",
        email=f"{prefix}-client@studioflow.vn",
    )
    db.add(customer)
    db.commit()
    return tenant.id, customer.id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def test_c1_portfolio_exif_strip_isolation_and_private_album_separation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_a, customer_a = _seed_tenant(db, name="Maison Lụa", prefix="pfa")
        tenant_b, _ = _seed_tenant(db, name="Vân Sáng", prefix="pfb")

    owner_a = _login(http_client, "pfa-owner@studioflow.vn", tenant_a)
    staff_a = _login(http_client, "pfa-staff@studioflow.vn", tenant_a)
    owner_b = _login(http_client, "pfb-owner@studioflow.vn", tenant_b)

    # Create & publish both studio profiles
    for hdrs, slug, name in (
        (owner_a, "maison-lua-pf", "Maison Lụa"),
        (owner_b, "van-sang-pf", "Vân Sáng"),
    ):
        assert (
            http_client.put(
                "/api/v1/public-site/profile",
                headers=hdrs,
                json={"slug": slug, "displayName": name, "socialLinks": {}},
            ).status_code
            == 200
        )
        assert http_client.post("/api/v1/public-site/publish", headers=hdrs).status_code == 200

    # Staff cannot upload portfolio images (403)
    exif_jpeg = _make_jpeg_with_exif_gps()
    assert (
        http_client.post(
            "/api/v1/public-site/assets",
            headers=staff_a,
            files={"file": ("shoot.jpg", exif_jpeg, "image/jpeg")},
            data={"title": "Unauthorized"},
        ).status_code
        == 403
    )

    # Malicious HTML disguised as JPEG is rejected (422)
    assert (
        http_client.post(
            "/api/v1/public-site/assets",
            headers=owner_a,
            files={"file": ("evil.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
            data={"title": "Bad file"},
        ).status_code
        == 422
    )

    # Oversized >10 MiB payload is rejected (413)
    oversized_bytes = b"\xff\xd8" + (b"\x00" * (10 * 1024 * 1024 + 10))
    assert (
        http_client.post(
            "/api/v1/public-site/assets",
            headers=owner_a,
            files={"file": ("huge.jpg", oversized_bytes, "image/jpeg")},
            data={"title": "Too big"},
        ).status_code
        == 413
    )

    # Upload an EXIF+GPS JPEG as unpublished first
    up_res = http_client.post(
        "/api/v1/public-site/assets",
        headers=owner_a,
        files={"file": ("bridal_hero.jpg", exif_jpeg, "image/jpeg")},
        data={
            "title": "Ánh nắng sớm",
            "caption": "Bộ ảnh cưới tối giản tại Thảo Điền",
            "category": "wedding",
            "altText": "Cô dâu trong ánh sáng tự nhiên",
            "isPublished": "false",
            "displayOrder": "1",
        },
    )
    assert up_res.status_code == 201, up_res.text
    asset_a = up_res.json()
    asset_a_id = asset_a["id"]
    # Storage keys MUST NEVER be exposed in JSON
    assert "storageKey" not in asset_a
    assert "thumbStorageKey" not in asset_a
    assert "public-portfolio/" not in up_res.text

    # Unpublished asset is NOT accessible publicly (404), but accessible to owner preview
    assert (
        http_client.get(f"/api/v1/public/studios/maison-lua-pf/assets/{asset_a_id}").status_code
        == 404
    )
    owner_img = http_client.get(
        f"/api/v1/public-site/assets/{asset_a_id}/content", headers=owner_a
    )
    assert owner_img.status_code == 200
    assert owner_img.headers["x-robots-tag"] == "noindex, nofollow, noarchive"

    # Publish asset + select as hero and republish profile
    pub_asset = http_client.patch(
        f"/api/v1/public-site/assets/{asset_a_id}",
        headers=owner_a,
        json={"isPublished": True},
    )
    assert pub_asset.status_code == 200
    assert (
        http_client.put(
            "/api/v1/public-site/profile",
            headers=owner_a,
            json={
                "slug": "maison-lua-pf",
                "displayName": "Maison Lụa",
                "heroAssetId": asset_a_id,
                "socialLinks": {},
            },
        ).status_code
        == 200
    )
    assert http_client.post("/api/v1/public-site/publish", headers=owner_a).status_code == 200

    # Public studio returns published asset & heroImageUrl without storage keys
    site_a = http_client.get("/api/v1/public/studios/maison-lua-pf")
    assert site_a.status_code == 200
    site_json = site_a.json()
    assert site_json["heroImageUrl"] == f"/api/v1/public/studios/maison-lua-pf/assets/{asset_a_id}"
    assert len(site_json["portfolio"]) == 1
    assert "storageKey" not in site_json["portfolio"][0]

    # Public image bytes MUST have zero EXIF/GPS metadata
    pub_img = http_client.get(site_json["heroImageUrl"])
    assert pub_img.status_code == 200
    assert pub_img.headers["content-type"].startswith("image/jpeg")
    with Image.open(io.BytesIO(pub_img.content)) as decoded:
        assert len(decoded.getexif()) == 0
        assert b"SecretCameraMake" not in pub_img.content
        assert b"Private Photographer Name" not in pub_img.content

    # Cross-tenant asset access via Tenant B's published slug MUST return 404
    assert (
        http_client.get(f"/api/v1/public/studios/van-sang-pf/assets/{asset_a_id}").status_code
        == 404
    )
    # Tenant B cannot reference Tenant A's asset as hero (422)
    assert (
        http_client.put(
            "/api/v1/public-site/profile",
            headers=owner_b,
            json={
                "slug": "van-sang-pf",
                "displayName": "Vân Sáng",
                "heroAssetId": asset_a_id,
                "socialLinks": {},
            },
        ).status_code
        == 422
    )

    # Private customer photo album remains completely isolated from public portfolio
    alb = http_client.post(
        "/api/v1/photo-albums",
        headers=owner_a,
        json={"customerId": str(customer_a), "title": "Private Bridal Album"},
    )
    assert alb.status_code == 201, alb.text
    alb_id = alb.json()["id"]
    priv_up = http_client.post(
        f"/api/v1/photo-albums/{alb_id}/assets",
        headers=owner_a,
        files={"file": ("private_shot.jpg", exif_jpeg, "image/jpeg")},
    )
    assert priv_up.status_code == 201, priv_up.text
    priv_asset_id = priv_up.json()["id"]

    # Private album photo does NOT appear in public portfolio and returns 404 on public asset route
    site_after_priv = http_client.get("/api/v1/public/studios/maison-lua-pf").json()
    assert len(site_after_priv["portfolio"]) == 1
    assert site_after_priv["portfolio"][0]["id"] == asset_a_id
    assert (
        http_client.get(
            f"/api/v1/public/studios/maison-lua-pf/assets/{priv_asset_id}"
        ).status_code
        == 404
    )

    # Unpublishing asset immediately revokes public asset access (404) and hides heroImageUrl
    assert (
        http_client.patch(
            f"/api/v1/public-site/assets/{asset_a_id}",
            headers=owner_a,
            json={"isPublished": False},
        ).status_code
        == 200
    )
    assert (
        http_client.get(f"/api/v1/public/studios/maison-lua-pf/assets/{asset_a_id}").status_code
        == 404
    )
    assert http_client.get("/api/v1/public/studios/maison-lua-pf").json()["heroImageUrl"] is None

    # Republish asset then delete it -> hero FK cleared cleanly, live site stays 200 with null hero
    assert (
        http_client.patch(
            f"/api/v1/public-site/assets/{asset_a_id}",
            headers=owner_a,
            json={"isPublished": True},
        ).status_code
        == 200
    )
    del_res = http_client.delete(f"/api/v1/public-site/assets/{asset_a_id}", headers=owner_a)
    assert del_res.status_code == 204
    site_after_del = http_client.get("/api/v1/public/studios/maison-lua-pf")
    assert site_after_del.status_code == 200
    assert site_after_del.json()["heroImageUrl"] is None
    assert site_after_del.json()["portfolio"] == []


def test_c1_public_service_packages_strict_allowlist_and_visibility(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_id, _ = _seed_tenant(db, name="Maison Service Studio", prefix="pfsvc")

    owner = _login(http_client, "pfsvc-owner@studioflow.vn", tenant_id)
    assert (
        http_client.put(
            "/api/v1/public-site/profile",
            headers=owner,
            json={"slug": "maison-svc", "displayName": "Maison Service Studio", "socialLinks": {}},
        ).status_code
        == 200
    )
    assert http_client.post("/api/v1/public-site/publish", headers=owner).status_code == 200

    # Create a DRAFT (unpublished) package -> cannot be published to website
    draft_pkg = http_client.post(
        "/api/v1/studio/packages",
        headers=owner,
        json={
            "code": "PKG-DRAFT-ONLY",
            "name": "Secret Draft Package",
            "category": "wedding_studio",
            "plannedDurationMinutes": 90,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 10,
            "includedDeliveredPhotosCount": 20,
            "includesMakeup": False,
            "includesCostumeRental": False,
            "costumeAllowanceCount": 0,
            "referencePriceVnd": 3000000,
            "notes": "INTERNAL MARGIN 65% DO NOT EXPOSE",
            "items": [],
        },
    )
    assert draft_pkg.status_code == 201, draft_pkg.text
    draft_pkg_id = draft_pkg.json()["id"]
    assert (
        http_client.put(
            f"/api/v1/public-site/services/{draft_pkg_id}",
            headers=owner,
            json={"isPublished": True, "showReferencePrice": True},
        ).status_code
        == 422
    )

    # Create & publish a real package containing BOTH public deliverables AND internal items/notes
    pub_pkg = http_client.post(
        "/api/v1/studio/packages",
        headers=owner,
        json={
            "code": "PKG-SIGNATURE-01",
            "name": "Gói Chụp Ảnh Cưới Studio Signature",
            "category": "wedding_studio",
            "description": "Internal description",
            "customerDescription": "Trọn gói chụp ảnh cưới tối giản với ánh sáng tự nhiên.",
            "plannedDurationMinutes": 180,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 25,
            "includedDeliveredPhotosCount": 80,
            "includesMakeup": True,
            "includesCostumeRental": True,
            "costumeAllowanceCount": 2,
            "referencePriceVnd": 8900000,
            "notes": "PRIVATE INTERNAL COST: 2.1M VND — Photographer Minh",
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "studio_room",
                    "label": "INTERNAL ROOM A-01 ASSIGNMENT",
                    "quantity": 1,
                    "isRequired": True,
                    "notes": "Staff internal note",
                },
                {
                    "itemType": "deliverable",
                    "label": "Album photobook 25x35cm bọc vải linen",
                    "quantity": 1,
                    "isRequired": True,
                    "notes": "PRIVATE SUPPLIER COST 450K",
                },
                {
                    "itemType": "makeup_service",
                    "label": "Trang điểm & làm tóc cô dâu theo concept",
                    "quantity": 1,
                    "isRequired": True,
                },
            ],
        },
    )
    assert pub_pkg.status_code == 201, pub_pkg.text
    pub_pkg_id = pub_pkg.json()["id"]
    pub_ver_id = pub_pkg.json()["versions"][0]["id"]
    assert (
        http_client.post(
            f"/api/v1/studio/packages/{pub_pkg_id}/versions/{pub_ver_id}/publish",
            headers=owner,
        ).status_code
        == 200
    )

    # By default, even published packages are NOT publicly visible until explicitly opted in
    site_before = http_client.get("/api/v1/public/studios/maison-svc").json()
    assert site_before["services"] == []

    # Opt in WITHOUT showing reference price
    opt_no_price = http_client.put(
        f"/api/v1/public-site/services/{pub_pkg_id}",
        headers=owner,
        json={
            "publicSlug": "goi-studio-signature",
            "isPublished": True,
            "showReferencePrice": False,
            "displayOrder": 1,
        },
    )
    assert opt_no_price.status_code == 200, opt_no_price.text

    site_no_price = http_client.get("/api/v1/public/studios/maison-svc").json()
    assert len(site_no_price["services"]) == 1
    svc = site_no_price["services"][0]
    assert svc["slug"] == "goi-studio-signature"
    assert svc["name"] == "Gói Chụp Ảnh Cưới Studio Signature"
    assert svc["referencePriceVnd"] is None
    assert svc["currency"] is None
    assert svc["estimatedDurationMinutes"] == 180
    assert svc["deliverables"]["editedPhotosCount"] == 25
    assert "Album photobook 25x35cm bọc vải linen" in svc["deliverables"]["highlights"]
    # Strict allowlist privacy assertions — zero internal leaks!
    raw_public_text = str(site_no_price)
    assert "INTERNAL ROOM A-01" not in raw_public_text
    assert "PRIVATE INTERNAL COST" not in raw_public_text
    assert "PRIVATE SUPPLIER COST" not in raw_public_text
    assert "packageId" not in svc
    assert "versionId" not in svc
    assert "notes" not in svc

    # Enable reference price display and verify service detail endpoint
    assert (
        http_client.put(
            f"/api/v1/public-site/services/{pub_pkg_id}",
            headers=owner,
            json={
                "publicSlug": "goi-studio-signature",
                "isPublished": True,
                "showReferencePrice": True,
                "displayOrder": 1,
            },
        ).status_code
        == 200
    )
    detail = http_client.get("/api/v1/public/studios/maison-svc/services/goi-studio-signature")
    assert detail.status_code == 200
    assert detail.json()["referencePriceVnd"] == 8900000
    assert detail.json()["currency"] == "VND"


def test_c1_portfolio_services_migration_roundtrip(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    run_alembic_downgrade(migrated_database_url, "20261228_0026")
    with db_session_factory() as db:
        assert (
            db.execute(text("SELECT to_regclass('public.public_portfolio_assets')")).scalar_one()
            is None
        )
        assert (
            db.execute(text("SELECT to_regclass('public.public_service_listings')")).scalar_one()
            is None
        )
    run_alembic_upgrade(migrated_database_url, EXPECTED_ALEMBIC_HEAD)
    with db_session_factory() as db:
        assert (
            db.execute(text("SELECT to_regclass('public.public_portfolio_assets')")).scalar_one()
            == "public_portfolio_assets"
        )
        assert (
            db.execute(text("SELECT to_regclass('public.public_service_listings')")).scalar_one()
            == "public_service_listings"
        )
