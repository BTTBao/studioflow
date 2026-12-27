import io
import zipfile
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.core.errors import ZipExportConcurrencyError
from app.modules.photo_delivery.models import PhotoDeliveryEvent, PhotoDeliveryEventType
from app.modules.photo_delivery.zip_exporter import ZipExportLimiter, sanitize_zip_member_name
from app.modules.rbac.constants import RoleCode
from tests.conftest import (
    TEST_JWT_SECRET,
    _run_uvicorn_server,
    run_alembic_downgrade,
    run_alembic_upgrade,
)
from tests.integration.test_p7b_photo_delivery import _login, _seed_photo_studio


def _make_png(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (320, 240), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def zip_test_server_url(
    migrated_database_url: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    storage_dir: Path = tmp_path_factory.mktemp("p8b_zip_storage")
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PHOTO_STORAGE_LOCAL_DIR=str(storage_dir),
        PHOTO_ZIP_MAX_FILES=2,
        PHOTO_ZIP_MAX_SOURCE_BYTES=5 * 1024 * 1024,
        PHOTO_ZIP_MAX_ARCHIVE_BYTES=5 * 1024 * 1024,
        PHOTO_ZIP_MAX_CONCURRENT_JOBS=2,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def test_zip_member_name_sanitization_and_concurrency_limiter() -> None:
    seen: set[str] = set()
    n1 = sanitize_zip_member_name("../../evil/shot 01.png", seen)
    n2 = sanitize_zip_member_name("shot 01.png", seen)
    assert n1 == "shot_01.png"
    assert n2 == "shot_01_2.png"
    assert "/" not in n1 and ".." not in n1

    limiter = ZipExportLimiter(max_concurrent_jobs=1)
    with (
        limiter.acquire_slot(),
        pytest.raises(ZipExportConcurrencyError),
        limiter.acquire_slot(),
    ):
        pass
    # Slot released cleanly after context exits
    with limiter.acquire_slot():
        pass


def test_favorites_per_grant_isolation_and_bounded_zip_export_and_security(
    zip_test_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, cust_a, emails_a = _seed_photo_studio(
            db, prefix="zip-a", brand_name="Zip Studio A", primary_color="#1e40af"
        )
        tenant_b, cust_b, emails_b = _seed_photo_studio(
            db, prefix="zip-b", brand_name="Zip Studio B", primary_color="#065f46"
        )

    img1 = _make_png((200, 50, 50))
    img2 = _make_png((50, 200, 50))
    img3 = _make_png((50, 50, 200))
    img_priv = _make_png((10, 10, 10))

    with httpx.Client(base_url=zip_test_server_url, timeout=15.0) as staff:
        owner_a = _login(staff, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        owner_b = _login(staff, email=emails_b[RoleCode.OWNER], tenant_id=tenant_b)

        # Create Album A with 3 visible photos (2 sharing a filename to test collision dedup)
        # + 1 hidden/private photo
        r_alb_a = staff.post(
            "/api/v1/photo-albums",
            headers=owner_a,
            json={"customerId": str(cust_a), "title": "Wedding Gallery 2027"},
        )
        album_a_id = r_alb_a.json()["id"]

        p1 = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=owner_a,
            files={"file": ("dup_shot.png", img1, "image/png")},
        ).json()["id"]
        p2 = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=owner_a,
            files={"file": ("dup_shot.png", img2, "image/png")},
        ).json()["id"]
        p3 = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=owner_a,
            files={"file": ("third_shot.png", img3, "image/png")},
        ).json()["id"]
        p_hidden = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/assets",
            headers=owner_a,
            files={"file": ("hidden.png", img_priv, "image/png")},
            data={"isCustomerVisible": "false", "allowDownload": "true"},
        ).json()["id"]

        assert (
            staff.post(f"/api/v1/photo-albums/{album_a_id}/publish", headers=owner_a).status_code
            == 200
        )

        # Issue TWO independent grants for Album A (Bride vs Groom -> isolated favorites!)
        grant1_res = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/access-links",
            headers=owner_a,
            json={"label": "Bride Grant", "expiresInHours": 24, "allowDownload": True},
        ).json()
        grant2_res = staff.post(
            f"/api/v1/photo-albums/{album_a_id}/access-links",
            headers=owner_a,
            json={"label": "Groom Grant", "expiresInHours": 24, "allowDownload": True},
        ).json()
        token1 = grant1_res["accessToken"]
        grant1_id = grant1_res["grant"]["id"]
        token2 = grant2_res["accessToken"]

        # Create Tenant B album & asset to test cross-tenant injection into ZIP/favorites
        album_b_id = staff.post(
            "/api/v1/photo-albums",
            headers=owner_b,
            json={"customerId": str(cust_b), "title": "Beta Gallery"},
        ).json()["id"]
        p_beta = staff.post(
            f"/api/v1/photo-albums/{album_b_id}/assets",
            headers=owner_b,
            files={"file": ("beta.png", img1, "image/png")},
        ).json()["id"]

    with (
        httpx.Client(base_url=zip_test_server_url, timeout=15.0) as bride,
        httpx.Client(base_url=zip_test_server_url, timeout=15.0) as groom,
    ):
        assert (
            bride.post(
                "/api/v1/portal/photo-sessions/exchange", json={"accessToken": token1}
            ).status_code
            == 200
        )
        assert (
            groom.post(
                "/api/v1/portal/photo-sessions/exchange", json={"accessToken": token2}
            ).status_code
            == 200
        )

        # 1. Bride favorites p1 twice (idempotent!) and p2 once
        r_fav1 = bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p1}/favorite")
        assert r_fav1.status_code == 200
        assert r_fav1.json()["favoriteCount"] == 1

        r_fav1_repeat = bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p1}/favorite")
        assert r_fav1_repeat.status_code == 200
        assert r_fav1_repeat.json()["favoriteCount"] == 1

        r_fav2 = bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p2}/favorite")
        assert r_fav2.status_code == 200
        assert r_fav2.json()["favoriteCount"] == 2

        # 2. Per-grant isolation: Groom still has 0 favorites, favorites p3 independently
        groom_view = groom.get(f"/api/v1/portal/albums/{album_a_id}").json()
        assert groom_view["favoriteCount"] == 0
        groom_fav = groom.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p3}/favorite").json()
        assert groom_fav["favoriteCount"] == 1
        assert groom_fav["assetIds"] == [p3]

        # Bride's favorites remain untouched (p1, p2)
        bride_favs = bride.get(f"/api/v1/portal/albums/{album_a_id}/favorites").json()
        assert bride_favs["favoriteCount"] == 2
        assert set(bride_favs["assetIds"]) == {p1, p2}

        # 3. Hidden asset & cross-tenant asset CANNOT be favorited (404)
        assert (
            bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p_hidden}/favorite").status_code
            == 404
        )
        assert (
            bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p_beta}/favorite").status_code
            == 404
        )

        # 4. Bounded ZIP export of Bride's 2 favorites -> succeeds with deduplicated safe filenames
        r_zip_fav = bride.post(
            f"/api/v1/portal/albums/{album_a_id}/download-zip",
            json={"mode": "favorites"},
        )
        assert r_zip_fav.status_code == 200, r_zip_fav.text
        assert r_zip_fav.headers.get("content-type") == "application/zip"
        assert r_zip_fav.headers.get("referrer-policy") == "no-referrer"

        with zipfile.ZipFile(io.BytesIO(r_zip_fav.content), "r") as zf:
            names = zf.namelist()
            assert len(names) == 2
            assert set(names) == {"dup_shot.png", "dup_shot_2.png"}
            assert zf.read("dup_shot.png") == img1
            assert zf.read("dup_shot_2.png") == img2
            # Ensure no internal storage keys or tokens leaked into archive
            assert all("/" not in n and ".." not in n for n in names)

        # 5. Oversized ZIP (mode="all" has 3 visible photos > PHOTO_ZIP_MAX_FILES=2) -> 422!
        r_zip_over = bride.post(
            f"/api/v1/portal/albums/{album_a_id}/download-zip",
            json={"mode": "all"},
        )
        assert r_zip_over.status_code == 422
        assert r_zip_over.json()["error"]["code"] == "ZIP_EXPORT_LIMIT_EXCEEDED"

        # 6. Injecting hidden or cross-tenant asset ID into selected ZIP -> rejected 404!
        assert (
            bride.post(
                f"/api/v1/portal/albums/{album_a_id}/download-zip",
                json={"mode": "selected", "assetIds": [p1, p_hidden]},
            ).status_code
            == 404
        )
        assert (
            bride.post(
                f"/api/v1/portal/albums/{album_a_id}/download-zip",
                json={"mode": "selected", "assetIds": [p1, p_beta]},
            ).status_code
            == 404
        )

        # 7. Remove favorite works cleanly
        r_unfav = bride.delete(f"/api/v1/portal/albums/{album_a_id}/assets/{p2}/favorite")
        assert r_unfav.status_code == 200
        assert r_unfav.json()["favoriteCount"] == 1

        # 8. Revoking Bride's grant blocks favorites & ZIP immediately, while Groom stays active!
        with httpx.Client(base_url=zip_test_server_url, timeout=15.0) as staff:
            owner_h = _login(staff, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
            assert (
                staff.post(
                    f"/api/v1/photo-albums/{album_a_id}/access-links/{grant1_id}/revoke",
                    headers=owner_h,
                ).status_code
                == 200
            )
        assert (
            bride.put(f"/api/v1/portal/albums/{album_a_id}/assets/{p3}/favorite").status_code == 403
        )
        assert (
            bride.post(
                f"/api/v1/portal/albums/{album_a_id}/download-zip",
                json={"mode": "favorites"},
            ).status_code
            == 403
        )
        # Groom's separate grant still exports his 1 favorite cleanly
        assert (
            groom.post(
                f"/api/v1/portal/albums/{album_a_id}/download-zip",
                json={"mode": "favorites"},
            ).status_code
            == 200
        )

    # Audit trail records both zip_downloaded and zip_denied
    with db_session_factory() as db:
        events = set(
            db.scalars(
                select(PhotoDeliveryEvent.event_type).where(
                    PhotoDeliveryEvent.tenant_id == tenant_a,
                    PhotoDeliveryEvent.album_id == UUID(album_a_id),
                )
            ).all()
        )
        assert PhotoDeliveryEventType.ZIP_DOWNLOADED.value in events
        assert PhotoDeliveryEventType.ZIP_DENIED.value in events


def test_p8b_fresh_migration_0001_to_0018_and_downgrade() -> None:
    with PostgresContainer("postgres:16-alpine") as container:
        db_url = normalize_postgres_url(container.get_connection_url())
        run_alembic_upgrade(db_url, "head")
        run_alembic_downgrade(db_url, "20261227_0017")
        run_alembic_upgrade(db_url, "head")
