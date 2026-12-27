import io
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.modules.catalog.models import Customer
from app.modules.identity.service import create_user
from app.modules.photo_delivery.models import (
    PhotoAlbumAccessToken,
    PhotoDeliveryEvent,
    PhotoDeliveryEventType,
)
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantBranding
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import (
    TEST_JWT_SECRET,
    _run_uvicorn_server,
    run_alembic_downgrade,
    run_alembic_upgrade,
)


def _synthetic_jpeg(color: tuple[int, int, int] = (200, 120, 140)) -> bytes:
    img = Image.new("RGB", (640, 480), color=color)
    exif = Image.Exif()
    exif[271] = "ConfidentialCameraEXIF"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=90)
    return buf.getvalue()


def _synthetic_png(color: tuple[int, int, int] = (40, 140, 180)) -> bytes:
    img = Image.new("RGB", (400, 300), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def photo_server_url(
    migrated_database_url: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    storage_dir: Path = tmp_path_factory.mktemp("photo_delivery_storage")
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        DB_POOL_SIZE=20,
        DB_MAX_OVERFLOW=5,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PHOTO_STORAGE_LOCAL_DIR=str(storage_dir),
        PHOTO_PORTAL_RATE_LIMIT_PER_MINUTE=120,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


@pytest.fixture(scope="module")
def tight_rate_limit_server_url(
    migrated_database_url: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    storage_dir: Path = tmp_path_factory.mktemp("photo_rate_limit_storage")
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PHOTO_STORAGE_LOCAL_DIR=str(storage_dir),
        PHOTO_PORTAL_RATE_LIMIT_PER_MINUTE=3,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def _login(
    client: httpx.Client,
    *,
    email: str,
    tenant_id: UUID,
    password: str = "PhotoPass#2026!",
) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {
        "Authorization": f"Bearer {resp.json()['accessToken']}",
        "X-Tenant-Id": str(tenant_id),
    }


def _seed_photo_studio(
    db: Session,
    *,
    prefix: str,
    brand_name: str,
    primary_color: str,
) -> tuple[UUID, UUID, dict[RoleCode, str]]:
    tenant = Tenant(id=uuid4(), name=brand_name)
    db.add(tenant)
    db.commit()

    emails: dict[RoleCode, str] = {}
    owner_id: UUID | None = None
    for role in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        email = f"{prefix}-{role.value}@studioflow.vn"
        user = create_user(
            db,
            email=email,
            full_name=f"{prefix} {role.value}",
            plain_password="PhotoPass#2026!",
        )
        create_tenant_membership(db, tenant_id=tenant.id, user_id=user.id, role_code=role)
        emails[role] = email
        if role == RoleCode.OWNER:
            owner_id = user.id

    assert owner_id is not None
    db.add(
        TenantBranding(
            tenant_id=tenant.id,
            studio_name=brand_name,
            logo_url="/assets/demo-logo.png",
            primary_color=primary_color,
            accent_color="#d97706",
            surface_color="#f8fafc",
            updated_by_user_id=owner_id,
            updated_at=datetime.now(UTC),
        )
    )
    customer = Customer(
        id=uuid4(),
        tenant_id=tenant.id,
        full_name=f"Bride {prefix}",
        phone="0901112233",
    )
    db.add(customer)
    db.commit()
    return tenant.id, customer.id, emails


def test_photo_delivery_lifecycle_rbac_portal_security_and_tenant_isolation(
    photo_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, cust_a, emails_a = _seed_photo_studio(
            db, prefix="photo-a", brand_name="Maison Lumiere Studio", primary_color="#1e3a8a"
        )
        tenant_b, cust_b, emails_b = _seed_photo_studio(
            db, prefix="photo-b", brand_name="Atelier Soleil Studio", primary_color="#065f46"
        )

    with httpx.Client(base_url=photo_server_url, timeout=15.0) as client:
        owner_a = _login(client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        staff_a = _login(client, email=emails_a[RoleCode.STAFF], tenant_id=tenant_a)
        cashier_a = _login(client, email=emails_a[RoleCode.CASHIER], tenant_id=tenant_a)
        owner_b = _login(client, email=emails_b[RoleCode.OWNER], tenant_id=tenant_b)

        # Cashier cannot create albums (403)
        assert (
            client.post(
                "/api/v1/photo-albums",
                headers=cashier_a,
                json={"customerId": str(cust_a), "title": "Unauthorized"},
            ).status_code
            == 403
        )

        # Staff creates draft album
        r_alb = client.post(
            "/api/v1/photo-albums",
            headers=staff_a,
            json={
                "customerId": str(cust_a),
                "title": "Pre-Wedding Dalat 2027",
                "description": "Selected retouched bridal photos",
            },
        )
        assert r_alb.status_code == 201, r_alb.text
        album_a_id = r_alb.json()["id"]
        assert r_alb.json()["status"] == "draft"

        # Upload spoofed HTML pretending to be JPEG -> 422 INVALID_IMAGE_FILE
        r_bad = client.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=staff_a,
            files={"file": ("hack.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
        )
        assert r_bad.status_code == 422
        assert r_bad.json()["error"]["code"] == "INVALID_IMAGE_FILE"

        # Upload 1 visible photo, 1 private photo, and 1 draft photo to replace & delete
        orig_jpg = _synthetic_jpeg((220, 100, 130))
        r_p1 = client.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=staff_a,
            files={"file": ("../../bridal_01.jpg", orig_jpg, "application/octet-stream")},
            data={"isCustomerVisible": "true", "allowDownload": "true"},
        )
        assert r_p1.status_code == 201, r_p1.text
        p1 = r_p1.json()
        assert p1["displayFilename"] == "bridal_01.jpg"
        assert "originalStorageKey" not in p1

        r_priv = client.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=staff_a,
            files={"file": ("internal_unselected.png", _synthetic_png(), "image/png")},
            data={"isCustomerVisible": "false", "allowDownload": "false"},
        )
        assert r_priv.status_code == 201
        private_asset_id = r_priv.json()["id"]

        r_temp = client.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=staff_a,
            files={"file": ("temp.png", _synthetic_png((10, 20, 30)), "image/png")},
        )
        assert r_temp.status_code == 201
        temp_asset_id = r_temp.json()["id"]

        # Replace & remove unpublished draft asset
        r_rep = client.put(
            f"/api/v1/photo-albums/{album_a_id}/assets/{temp_asset_id}",
            headers=staff_a,
            files={"file": ("temp_v2.png", _synthetic_png((50, 60, 70)), "image/png")},
        )
        assert r_rep.status_code == 200
        assert (
            client.delete(
                f"/api/v1/photo-albums/{album_a_id}/assets/{temp_asset_id}",
                headers=staff_a,
            ).status_code
            == 204
        )

        # RBAC: Staff CANNOT publish or generate customer access link (403)
        assert (
            client.post(f"/api/v1/photo-albums/{album_a_id}/publish", headers=staff_a).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/photo-albums/{album_a_id}/access-links",
                headers=staff_a,
                json={"expiresInHours": 48},
            ).status_code
            == 403
        )

        # Cannot generate access link while album is still draft (409)
        assert (
            client.post(
                f"/api/v1/photo-albums/{album_a_id}/access-links",
                headers=owner_a,
                json={"expiresInHours": 48},
            ).status_code
            == 409
        )

        # Owner publishes album -> publishing does NOT automatically create customer access grants
        r_pub = client.post(f"/api/v1/photo-albums/{album_a_id}/publish", headers=owner_a)
        assert r_pub.status_code == 200
        assert r_pub.json()["status"] == "published"
        assert r_pub.json()["activeGrantCount"] == 0

        # Owner explicitly creates customer delivery link
        r_link = client.post(
            f"/api/v1/photo-albums/{album_a_id}/access-links",
            headers=owner_a,
            json={"label": "Primary Bride Link", "expiresInHours": 72, "allowDownload": True},
        )
        assert r_link.status_code == 201, r_link.text
        link_data = r_link.json()
        raw_token = link_data["accessToken"]
        grant_id = link_data["grant"]["id"]
        assert f"#grant={raw_token}" in link_data["portalPath"]

        # Verify DB stores ONLY SHA-256 hash, never raw token
        with db_session_factory() as db:
            stored = db.get(PhotoAlbumAccessToken, UUID(grant_id))
            assert stored is not None
            assert stored.token_hash != raw_token
            assert len(stored.token_hash) == 64

        # Tenant B creates its own published album to test cross-tenant portal isolation
        r_alb_b = client.post(
            "/api/v1/photo-albums",
            headers=owner_b,
            json={"customerId": str(cust_b), "title": "Beta Secret Album"},
        )
        album_b_id = r_alb_b.json()["id"]
        assert (
            client.post(
                f"/api/v1/photo-albums/{album_b_id}/assets",
                headers=owner_b,
                files={"file": ("beta.png", _synthetic_png(), "image/png")},
            ).status_code
            == 201
        )
        assert (
            client.post(f"/api/v1/photo-albums/{album_b_id}/publish", headers=owner_b).status_code
            == 200
        )

        # Cross-tenant staff isolation: Owner B cannot access Album A
        assert (
            client.get(f"/api/v1/photo-albums/{album_a_id}", headers=owner_b).status_code == 404
        )

    # Customer (no staff login!) exchanges token for HttpOnly album-scoped portal session
    with httpx.Client(base_url=photo_server_url, timeout=15.0) as customer_client:
        r_ex = customer_client.post(
            "/api/v1/portal/photo-sessions/exchange",
            json={"accessToken": raw_token},
        )
        assert r_ex.status_code == 200, r_ex.text
        assert r_ex.headers.get("referrer-policy") == "no-referrer"
        assert "no-store" in r_ex.headers.get("cache-control", "")
        assert r_ex.headers.get("x-content-type-options") == "nosniff"
        assert "sf_portal_session" in customer_client.cookies

        # View branded album -> sees Maison Lumiere Studio branding & ONLY visible photo
        r_view = customer_client.get(f"/api/v1/portal/albums/{album_a_id}")
        assert r_view.status_code == 200, r_view.text
        view = r_view.json()
        assert view["branding"]["studioName"] == "Maison Lumiere Studio"
        assert view["branding"]["primaryColor"] == "#1e3a8a"
        assert len(view["assets"]) == 1
        assert view["assets"][0]["id"] == p1["id"]

        # Customer CANNOT access private/unpublished photo even with valid album session!
        assert (
            customer_client.get(
                f"/api/v1/portal/albums/{album_a_id}/assets/{private_asset_id}/preview"
            ).status_code
            == 404
        )
        assert (
            customer_client.get(
                f"/api/v1/portal/albums/{album_a_id}/assets/{private_asset_id}/download"
            ).status_code
            == 404
        )

        # Cross-tenant album ID tampering with valid Tenant A session -> 403!
        assert (
            customer_client.get(f"/api/v1/portal/albums/{album_b_id}").status_code == 403
        )

        # Preview image has EXIF stripped
        r_prev = customer_client.get(
            f"/api/v1/portal/albums/{album_a_id}/assets/{p1['id']}/preview"
        )
        assert r_prev.status_code == 200
        with Image.open(io.BytesIO(r_prev.content)) as prev_img:
            assert len(prev_img.getexif()) == 0

        # Full-res download returns exact original bytes & attachment header
        r_dl = customer_client.get(
            f"/api/v1/portal/albums/{album_a_id}/assets/{p1['id']}/download"
        )
        assert r_dl.status_code == 200
        assert r_dl.content == orig_jpg
        assert 'attachment; filename="bridal_01.jpg"' in r_dl.headers.get("content-disposition", "")

        # Owner revokes link -> existing portal session AND new token exchange IMMEDIATELY fail 403!
        with httpx.Client(base_url=photo_server_url, timeout=15.0) as staff_client:
            owner_headers = _login(
                staff_client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a
            )
            r_rev = staff_client.post(
                f"/api/v1/photo-albums/{album_a_id}/access-links/{grant_id}/revoke",
                headers=owner_headers,
            )
            assert r_rev.status_code == 200
            assert r_rev.json()["isActive"] is False

        assert customer_client.get(f"/api/v1/portal/albums/{album_a_id}").status_code == 403
        assert (
            customer_client.post(
                "/api/v1/portal/photo-sessions/exchange",
                json={"accessToken": raw_token},
            ).status_code
            == 403
        )

    # Verify delivery & download audit events recorded in PostgreSQL
    with db_session_factory() as db:
        event_types = set(
            db.scalars(
                select(PhotoDeliveryEvent.event_type).where(
                    PhotoDeliveryEvent.tenant_id == tenant_a,
                    PhotoDeliveryEvent.album_id == UUID(album_a_id),
                )
            ).all()
        )
        assert PhotoDeliveryEventType.ALBUM_PUBLISHED.value in event_types
        assert PhotoDeliveryEventType.ACCESS_GRANTED.value in event_types
        assert PhotoDeliveryEventType.ALBUM_VIEWED.value in event_types
        assert PhotoDeliveryEventType.ASSET_DOWNLOADED.value in event_types
        assert PhotoDeliveryEventType.ACCESS_REVOKED.value in event_types
        assert PhotoDeliveryEventType.ACCESS_DENIED.value in event_types


def test_expired_portal_link_denied_and_rate_limit_enforced(
    tight_rate_limit_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, cust_a, emails_a = _seed_photo_studio(
            db, prefix="rate-a", brand_name="Rate Studio", primary_color="#1d4ed8"
        )

    with httpx.Client(base_url=tight_rate_limit_server_url, timeout=15.0) as client:
        owner = _login(client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        r_alb = client.post(
            "/api/v1/photo-albums",
            headers=owner,
            json={"customerId": str(cust_a), "title": "Expiry Test Album"},
        )
        album_id = r_alb.json()["id"]
        assert (
            client.post(
                f"/api/v1/photo-albums/{album_id}/assets",
                headers=owner,
                files={"file": ("p.png", _synthetic_png(), "image/png")},
            ).status_code
            == 201
        )
        assert (
            client.post(f"/api/v1/photo-albums/{album_id}/publish", headers=owner).status_code
            == 200
        )
        r_link = client.post(
            f"/api/v1/photo-albums/{album_id}/access-links",
            headers=owner,
            json={"expiresInHours": 24},
        )
        raw_token = r_link.json()["accessToken"]
        grant_id = UUID(r_link.json()["grant"]["id"])

    # Force expiry in DB and confirm exchange returns 403
    with db_session_factory() as db:
        grant = db.get(PhotoAlbumAccessToken, grant_id)
        assert grant is not None
        grant.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    with httpx.Client(base_url=tight_rate_limit_server_url, timeout=15.0) as pub:
        # 3 requests hit 403 (expired), 4th hits 429 RATE_LIMIT_EXCEEDED!
        statuses = [
            pub.post(
                "/api/v1/portal/photo-sessions/exchange",
                json={"accessToken": raw_token},
            ).status_code
            for _ in range(4)
        ]
        assert statuses == [403, 403, 403, 429]


def test_p7b_fresh_migration_0001_to_0017_and_downgrade() -> None:
    with PostgresContainer("postgres:16-alpine") as container:
        db_url = normalize_postgres_url(container.get_connection_url())
        run_alembic_upgrade(db_url, "head")
        run_alembic_downgrade(db_url, "20261227_0016")
        run_alembic_upgrade(db_url, "head")
