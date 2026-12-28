from __future__ import annotations

import io
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.service import create_tenant_membership

TEST_JWT_SECRET = "c4-costume-catalog-jwt-secret-key-minimum-32-chars"
TEST_PASSWORD = "C4CatalogPass#2026!"


def _make_jpeg_bytes(color: tuple[int, int, int] = (180, 160, 140)) -> bytes:
    img = Image.new("RGB", (64, 64), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _seed_tenant(db: Session, *, name: str, prefix: str) -> UUID:
    tenant = Tenant(id=uuid4(), name=name)
    db.add(tenant)
    db.flush()
    for role in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        u = create_user(
            db,
            email=f"{prefix}-{role.value}@studioflow.vn",
            full_name=f"{name} {role.value.title()}",
            plain_password=TEST_PASSWORD,
        )
        create_tenant_membership(db, tenant_id=tenant.id, user_id=u.id, role_code=role)
    db.commit()
    return tenant.id


def _login(client: TestClient, email: str, tenant_id: UUID) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert res.status_code == 200, res.text
    token = res.json()["accessToken"]
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": str(tenant_id)}


def test_c4_public_costume_catalog_privacy_search_pagination_and_isolation(
    migrated_database_url: str,
    clean_db: None,
    tmp_path,
) -> None:
    """Prove product-vs-asset privacy, image authorization, search/pagination, and isolation."""
    _ = clean_db
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
    )
    app = create_app(settings)
    SessionLocal: sessionmaker[Session] = app.state.session_factory

    with SessionLocal() as db:
        tenant_a = _seed_tenant(db, name="Maison DressRent A", prefix="c4a")
        tenant_b = _seed_tenant(db, name="Studio Photo Only B", prefix="c4b")

    with TestClient(app) as client:
        owner_a = _login(client, "c4a-owner@studioflow.vn", tenant_a)
        staff_a = _login(client, "c4a-staff@studioflow.vn", tenant_a)
        owner_b = _login(client, "c4b-owner@studioflow.vn", tenant_b)

        # Publish both studios (Studio B stays photography-only with ZERO costumes)
        for hdr, slug, title in (
            (owner_a, "maison-dressrent-a", "Maison DressRent A"),
            (owner_b, "studio-photo-only-b", "Studio Photo Only B"),
        ):
            assert (
                client.put(
                    "/api/v1/public-site/profile",
                    headers=hdr,
                    json={"slug": slug, "displayName": title, "socialLinks": {}},
                ).status_code
                == 200
            )
            assert client.post("/api/v1/public-site/publish", headers=hdr).status_code == 200

        # Photography-only studio hides DressRent navigation (`hasPublicCostumes == False`)
        site_b = client.get("/api/v1/public/studios/studio-photo-only-b")
        assert site_b.status_code == 200
        assert site_b.json()["hasPublicCostumes"] is False
        assert site_b.json()["publicCostumeCount"] == 0

        # RBAC: non-owner staff cannot manage public costume listings
        assert client.get("/api/v1/public-site/costumes", headers=staff_a).status_code == 403

        # Create categories, products, variants, and physical RentalAssets on Tenant A
        cat_ao_dai = client.post(
            "/api/v1/catalog/categories",
            headers=owner_a,
            json={"name": "Áo dài cưới", "slug": "ao-dai-cuoi"},
        ).json()
        cat_vay = client.post(
            "/api/v1/catalog/categories",
            headers=owner_a,
            json={"name": "Váy cưới", "slug": "vay-cuoi"},
        ).json()

        p_aodai = client.post(
            "/api/v1/catalog/products",
            headers=owner_a,
            json={
                "sku": "AD-LUA-01",
                "name": "Áo Dài Lụa Tơ Tằm Ngọc Trai",
                "categoryId": cat_ao_dai["id"],
                "description": "Áo dài lụa mềm rũ thêu tay thủ công.",
            },
        ).json()
        v_s = client.post(
            "/api/v1/catalog/variants",
            headers=owner_a,
            json={
                "productId": p_aodai["id"],
                "variantCode": "AD-LUA-01-S",
                "sizeLabel": "S",
                "color": "Trắng ngà",
            },
        ).json()
        v_m = client.post(
            "/api/v1/catalog/variants",
            headers=owner_a,
            json={
                "productId": p_aodai["id"],
                "variantCode": "AD-LUA-01-M",
                "sizeLabel": "M",
                "color": "Trắng ngà",
            },
        ).json()

        # Physical RentalAssets with sensitive serials & internal metadata (MUST NEVER LEAK!)
        asset_res = client.post(
            "/api/v1/rental/assets",
            headers=owner_a,
            json={
                "variantId": v_s["id"],
                "assetCode": "PHYSICAL-SERIAL-SECRET-9991",
                "conditionGrade": "excellent",
                "notes": "INTERNAL COST 12000000 VND - MINOR HEM REPAIR",
            },
        )
        assert asset_res.status_code == 201, asset_res.text
        assert v_m["id"]

        p_vay = client.post(
            "/api/v1/catalog/products",
            headers=owner_a,
            json={
                "sku": "VC-SATIN-02",
                "name": "Váy Cưới Satin Tối Giản",
                "categoryId": cat_vay["id"],
                "description": "Phom dáng cổ điển tối giản.",
            },
        ).json()
        p_draft = client.post(
            "/api/v1/catalog/products",
            headers=owner_a,
            json={
                "sku": "VC-DRAFT-03",
                "name": "Váy Nội Bộ Chưa Công Khai",
                "categoryId": cat_vay["id"],
            },
        ).json()

        # Upload published & unpublished portfolio images on Tenant A + image on Tenant B
        pub_img_a = client.post(
            "/api/v1/public-site/assets",
            headers=owner_a,
            files={"file": ("aodai.jpg", _make_jpeg_bytes((220, 210, 200)), "image/jpeg")},
            data={"title": "Áo dài mặt trước", "isPublished": "true"},
        ).json()
        pub_img_a2 = client.post(
            "/api/v1/public-site/assets",
            headers=owner_a,
            files={"file": ("aodai2.jpg", _make_jpeg_bytes((200, 190, 180)), "image/jpeg")},
            data={"title": "Áo dài chi tiết tay", "isPublished": "true"},
        ).json()
        unpub_img_a = client.post(
            "/api/v1/public-site/assets",
            headers=owner_a,
            files={"file": ("draft.jpg", _make_jpeg_bytes(), "image/jpeg")},
            data={"title": "Ảnh nháp chưa xuất bản", "isPublished": "false"},
        ).json()
        pub_img_b = client.post(
            "/api/v1/public-site/assets",
            headers=owner_b,
            files={"file": ("b.jpg", _make_jpeg_bytes(), "image/jpeg")},
            data={"title": "Ảnh Tenant B", "isPublished": "true"},
        ).json()

        # Reject unpublished image or cross-tenant image when publishing costume
        bad_unpub = client.put(
            f"/api/v1/public-site/costumes/{p_aodai['id']}",
            headers=owner_a,
            json={
                "publicSlug": "ao-dai-lua-ngoc-trai",
                "isPublished": True,
                "coverAssetId": unpub_img_a["id"],
            },
        )
        assert bad_unpub.status_code == 422

        bad_cross_tenant = client.put(
            f"/api/v1/public-site/costumes/{p_aodai['id']}",
            headers=owner_a,
            json={
                "publicSlug": "ao-dai-lua-ngoc-trai",
                "isPublished": True,
                "coverAssetId": pub_img_b["id"],
            },
        )
        assert bad_cross_tenant.status_code == 422

        # Reject showReferencePrice=True without referencePriceVnd
        bad_price = client.put(
            f"/api/v1/public-site/costumes/{p_aodai['id']}",
            headers=owner_a,
            json={
                "publicSlug": "ao-dai-lua-ngoc-trai",
                "isPublished": True,
                "showReferencePrice": True,
            },
        )
        assert bad_price.status_code == 422

        # Publish 2 costumes on Tenant A (one with price shown, one with price hidden) + 1 draft
        pub1 = client.put(
            f"/api/v1/public-site/costumes/{p_aodai['id']}",
            headers=owner_a,
            json={
                "publicSlug": "ao-dai-lua-ngoc-trai",
                "isPublished": True,
                "showReferencePrice": True,
                "referencePriceVnd": 3500000,
                "referencePriceUnit": "per_day",
                "coverAssetId": pub_img_a["id"],
                "galleryAssetIds": [pub_img_a["id"], pub_img_a2["id"]],
                "displayOrder": 1,
            },
        )
        assert pub1.status_code == 200, pub1.text

        pub2 = client.put(
            f"/api/v1/public-site/costumes/{p_vay['id']}",
            headers=owner_a,
            json={
                "publicSlug": "vay-cuoi-satin-toi-gian",
                "isPublished": True,
                "showReferencePrice": False,
                "referencePriceVnd": 6800000,
                "displayOrder": 2,
            },
        )
        assert pub2.status_code == 200

        draft_res = client.put(
            f"/api/v1/public-site/costumes/{p_draft['id']}",
            headers=owner_a,
            json={
                "publicSlug": "vay-noi-bo-chua-cong-khai",
                "isPublished": False,
            },
        )
        assert draft_res.status_code == 200

        # Studio A now reports hasPublicCostumes=True, count=2
        site_a = client.get("/api/v1/public/studios/maison-dressrent-a").json()
        assert site_a["hasPublicCostumes"] is True
        assert site_a["publicCostumeCount"] == 2

        # Public catalog endpoint: returns ONLY 2 published costumes, zero physical asset leakage!
        cat_res = client.get("/api/v1/public/studios/maison-dressrent-a/costumes")
        assert cat_res.status_code == 200
        raw_text = cat_res.text
        assert "PHYSICAL-SERIAL-SECRET-9991" not in raw_text
        assert "INTERNAL COST" not in raw_text
        assert "Váy Nội Bộ Chưa Công Khai" not in raw_text
        assert "6800000" not in raw_text  # Hidden when showReferencePrice=False!

        cat_data = cat_res.json()
        assert cat_data["total"] == 2
        assert len(cat_data["items"]) == 2
        assert cat_data["items"][0]["publicSlug"] == "ao-dai-lua-ngoc-trai"
        assert cat_data["items"][0]["referencePriceVnd"] == 3500000
        assert len(cat_data["items"][0]["availableSizes"]) == 2
        assert len(cat_data["items"][0]["galleryImageUrls"]) == 2
        assert cat_data["items"][1]["referencePriceVnd"] is None

        # Server-side Vietnamese accent-insensitive search & category filtering & pagination
        s_res = client.get(
            "/api/v1/public/studios/maison-dressrent-a/costumes?search=ao%20dai%20ngoc%20trai"
        ).json()
        assert s_res["total"] == 1
        assert s_res["items"][0]["publicSlug"] == "ao-dai-lua-ngoc-trai"

        f_res = client.get(
            "/api/v1/public/studios/maison-dressrent-a/costumes?category=vay-cuoi"
        ).json()
        assert f_res["total"] == 1
        assert f_res["items"][0]["publicSlug"] == "vay-cuoi-satin-toi-gian"

        p_res = client.get(
            "/api/v1/public/studios/maison-dressrent-a/costumes?limit=1&offset=1"
        ).json()
        assert p_res["total"] == 2
        assert len(p_res["items"]) == 1
        assert p_res["items"][0]["publicSlug"] == "vay-cuoi-satin-toi-gian"

        # Detail endpoint + unpublished 404 + cross-tenant 404
        det = client.get(
            "/api/v1/public/studios/maison-dressrent-a/costumes/ao-dai-lua-ngoc-trai"
        )
        assert det.status_code == 200
        assert "PHYSICAL-SERIAL-SECRET-9991" not in det.text
        assert (
            client.get(
                "/api/v1/public/studios/maison-dressrent-a/costumes/vay-noi-bo-chua-cong-khai"
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/api/v1/public/studios/studio-photo-only-b/costumes/ao-dai-lua-ngoc-trai"
            ).status_code
            == 404
        )

        # Unpublishing studio immediately blocks costume catalog (404)
        assert client.post("/api/v1/public-site/unpublish", headers=owner_a).status_code == 200
        assert (
            client.get("/api/v1/public/studios/maison-dressrent-a/costumes").status_code == 404
        )


def test_c4_migration_0030_downgrade_upgrade_roundtrip(migrated_database_url: str) -> None:
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(alembic_cfg, "20261228_0029")
    command.upgrade(alembic_cfg, "head")
