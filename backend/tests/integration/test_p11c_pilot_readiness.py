"""Batch P11-C integration tests: Pilot demo seed, 14-step operational workflow & staging gates."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.catalog.models import Customer, ProductCategory, ProductVariant, RentalProduct
from app.modules.identity.service import create_user
from app.modules.photo_delivery.storage import create_photo_storage
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetReservation,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    RentalAsset,
    RentalIncident,
    ReservationStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership
from scripts.seed_pilot_demo import PILOT_TENANT_ID, seed_pilot_demo
from tests.conftest import TEST_JWT_SECRET

_PW = "P11PilotPass#2026!"


def _make_png(color: tuple[int, int, int] = (90, 140, 190)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), color).save(buf, format="PNG")
    return buf.getvalue()


def _login(
    client: httpx.Client, email: str, tenant_id: UUID, password: str = _PW
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-Auth-Transport": "token"},
    )
    assert resp.status_code == 200, resp.text
    return {
        "Authorization": f"Bearer {resp.json()['accessToken']}",
        "X-Tenant-Id": str(tenant_id),
    }


def test_p11c_pilot_seed_idempotency_and_production_guard(
    db_session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    """Pilot demo seed refuses staging/production and is strictly idempotent in dev/test."""
    storage = create_photo_storage(
        Settings(
            JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
            PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "pilot_photos"),
        )
    )

    with db_session_factory() as db:
        for forbidden_env in ("staging", "production", "PRODUCTION"):
            with pytest.raises(RuntimeError, match="Refusing to run synthetic pilot demo seed"):
                seed_pilot_demo(db, storage, app_env=forbidden_env)

        first = seed_pilot_demo(db, storage, app_env="test")
        assert first.already_seeded is False
        assert first.tenant_id == PILOT_TENANT_ID

        cust_count_1 = int(
            db.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == PILOT_TENANT_ID))
            or 0
        )
        asset_count_1 = int(
            db.scalar(
                select(func.count(RentalAsset.id)).where(RentalAsset.tenant_id == PILOT_TENANT_ID)
            )
            or 0
        )
        assert cust_count_1 == 2
        assert asset_count_1 == 3

        second = seed_pilot_demo(db, storage, app_env="test")
        assert second.already_seeded is True
        cust_count_2 = int(
            db.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == PILOT_TENANT_ID))
            or 0
        )
        asset_count_2 = int(
            db.scalar(
                select(func.count(RentalAsset.id)).where(RentalAsset.tenant_id == PILOT_TENANT_ID)
            )
            or 0
        )
        assert cust_count_2 == cust_count_1
        assert asset_count_2 == asset_count_1


def test_p11c_full_14_step_pilot_operational_workflow(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Execute the full 14-step pilot workflow while verifying financial gate stays CLOSED."""
    with db_session_factory() as db:
        t1 = Tenant(id=uuid4(), name="Pilot Studio Hanoi")
        t2 = Tenant(id=uuid4(), name="Isolated Competitor Studio")
        db.add_all([t1, t2])
        db.commit()

        owner = create_user(
            db, email="owner@pilot14.studioflow.vn", full_name="Pilot Owner", plain_password=_PW
        )
        other_owner = create_user(
            db, email="owner@other14.studioflow.vn", full_name="Other Owner", plain_password=_PW
        )
        create_tenant_membership(db, tenant_id=t1.id, user_id=owner.id, role_code=RoleCode.OWNER)
        create_tenant_membership(
            db, tenant_id=t2.id, user_id=other_owner.id, role_code=RoleCode.OWNER
        )
        db.commit()
        t1_id, t2_id = t1.id, t2.id

    hdr_owner = _login(http_client, "owner@pilot14.studioflow.vn", t1_id)
    hdr_other = _login(http_client, "owner@other14.studioflow.vn", t2_id)

    # Step 1: Configure studio branding
    brand_r = http_client.patch(
        "/api/v1/tenants/current/branding",
        headers=hdr_owner,
        json={
            "studioName": "Atelier Hanoi Pilot",
            "logoUrl": "/assets/demo-logo.png",
            "primaryColor": "#1e3a5f",
            "accentColor": "#b45309",
            "surfaceColor": "#f8fafc",
        },
    )
    assert brand_r.status_code == 200, brand_r.text

    # Step 2: Provision & activate studio staff member via controlled Owner API
    prov_r = http_client.post(
        "/api/v1/tenants/current/members",
        headers=hdr_owner,
        json={
            "email": "staff@pilot14.studioflow.vn",
            "fullName": "Pilot Staff",
            "role": "staff",
            "initialPassword": _PW,
        },
    )
    assert prov_r.status_code == 201, prov_r.text
    hdr_staff = _login(http_client, "staff@pilot14.studioflow.vn", t1_id)

    # Step 3: Create customer, resource, and publish service package
    cust = http_client.post(
        "/api/v1/customers",
        headers=hdr_owner,
        json={"fullName": "Pilot Bride", "phone": "0909888777"},
    ).json()
    res_ph = http_client.post(
        "/api/v1/studio/resources",
        headers=hdr_owner,
        json={"resourceType": "photographer", "code": "P14-PH1", "name": "Lead Photo"},
    ).json()
    pkg = http_client.post(
        "/api/v1/studio/packages",
        headers=hdr_owner,
        json={
            "code": "P14-WED",
            "name": "Pilot Wedding Full",
            "category": "wedding_studio",
            "plannedDurationMinutes": 120,
            "requiredSessionsCount": 1,
            "includedEditedPhotosCount": 2,
            "includedDeliveredPhotosCount": 2,
            "includesMakeup": False,
            "includesCostumeRental": True,
            "costumeAllowanceCount": 1,
            "referencePriceVnd": 5000000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "photographer",
                    "label": "Photographer",
                    "quantity": 1,
                    "isRequired": True,
                }
            ],
        },
    ).json()
    ver_id = pkg["versions"][0]["id"]
    assert (
        http_client.post(
            f"/api/v1/studio/packages/{pkg['id']}/versions/{ver_id}/publish",
            headers=hdr_owner,
        ).status_code
        == 200
    )

    # Step 4 & 5: Create service booking draft and confirm atomically
    sess_start = datetime.now(UTC) + timedelta(days=1)
    svc = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=hdr_owner,
        json={
            "bookingCode": "P14-SVCB-01",
            "customerId": cust["id"],
            "packageVersionId": ver_id,
            "sessions": [
                {
                    "startsAt": sess_start.isoformat(),
                    "endsAt": (sess_start + timedelta(hours=2)).isoformat(),
                    "assignments": [{"resourceId": res_ph["id"]}],
                }
            ],
        },
    ).json()
    svc = http_client.post(
        f"/api/v1/studio/service-bookings/{svc['id']}/confirm",
        headers=hdr_owner,
        json={"expectedVersion": svc["version"]},
    ).json()
    assert svc["status"] == "confirmed"
    studio_booking_id = svc["sessions"][0]["studioBooking"]["id"]

    # Step 6: Complete studio session & create photo production job
    svc = http_client.post(
        f"/api/v1/studio/service-bookings/{svc['id']}/sessions/{studio_booking_id}/complete",
        headers=hdr_owner,
        json={"expectedVersion": svc["version"]},
    ).json()
    job = http_client.post(
        "/api/v1/studio/production-jobs",
        headers=hdr_owner,
        json={"serviceBookingId": svc["id"]},
    ).json()

    # Step 7 & 8: Upload 2 photos, publish album, link album, advance to ready_for_delivery, grant
    album = http_client.post(
        "/api/v1/photo-albums",
        headers=hdr_owner,
        json={"customerId": cust["id"], "title": "Pilot 14-Step Album"},
    ).json()
    for name in ("p14_01.png", "p14_02.png"):
        assert (
            http_client.post(
                f"/api/v1/photo-albums/{album['id']}/assets",
                headers=hdr_owner,
                files={"file": (name, _make_png(), "image/png")},
            ).status_code
            == 201
        )
    assert (
        http_client.post(
            f"/api/v1/photo-albums/{album['id']}/publish", headers=hdr_owner
        ).status_code
        == 200
    )
    grant = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/access-links",
        headers=hdr_owner,
        json={"label": "Pilot Bride", "expiresInHours": 24, "allowDownload": True},
    ).json()
    raw_token = grant["accessToken"]

    job = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/link-album",
        headers=hdr_owner,
        json={"expectedVersion": job["version"], "photoAlbumId": album["id"]},
    ).json()
    job = http_client.patch(
        f"/api/v1/studio/production-jobs/{job['id']}",
        headers=hdr_owner,
        json={"expectedVersion": job["version"], "editedPhotosCompletedCount": 2},
    ).json()
    for target in ("in_progress", "ready_for_review", "ready_for_delivery"):
        job = http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/transition",
            headers=hdr_owner,
            json={"expectedVersion": job["version"], "targetStatus": target},
        ).json()

    # Step 9: Customer opens branded portal, favorites photo, downloads bounded ZIP
    with httpx.Client(base_url=str(http_client.base_url), timeout=15.0) as portal_client:
        portal_exchange = portal_client.post(
            "/api/v1/portal/photo-sessions/exchange",
            json={"accessToken": raw_token},
        )
        assert portal_exchange.status_code == 200, portal_exchange.text
        portal_view = portal_client.get(f"/api/v1/portal/albums/{album['id']}")
        assert portal_view.status_code == 200
        assert portal_view.json()["branding"]["studioName"] == "Atelier Hanoi Pilot"
        first_asset_id = portal_view.json()["assets"][0]["id"]

        fav_r = portal_client.put(
            f"/api/v1/portal/albums/{album['id']}/assets/{first_asset_id}/favorite"
        )
        assert fav_r.status_code == 200
        zip_r = portal_client.post(
            f"/api/v1/portal/albums/{album['id']}/download-zip",
            json={"mode": "favorites"},
        )
        assert zip_r.status_code == 200, zip_r.text

    # Step 10: Finalize delivery -> operational completion, financial settlement remains separate!
    delivered = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/deliver",
        headers=hdr_owner,
        json={"expectedVersion": job["version"], "deliveryNotes": "Pilot delivery complete"},
    )
    assert delivered.status_code == 200, delivered.text
    d_job = delivered.json()
    assert d_job["status"] == "delivered"
    assert d_job["operationalCompletionStatus"] == "completed"
    assert d_job["financialSettlementStatus"] == "unbilled_reference_only"

    # Step 11 & 12: Seed overdue rental + blocking incident, scan reminders & process outbox
    with db_session_factory() as db:
        cat = ProductCategory(id=uuid4(), tenant_id=t1_id, name="Gowns", slug="p14-gowns")
        db.add(cat)
        db.flush()
        prod = RentalProduct(
            id=uuid4(), tenant_id=t1_id, category_id=cat.id, sku="P14-G1", name="Gown P14"
        )
        db.add(prod)
        db.flush()
        var = ProductVariant(
            id=uuid4(),
            tenant_id=t1_id,
            product_id=prod.id,
            variant_code="P14-G1-M",
            size_label="M",
            color="Ivory",
        )
        db.add(var)
        db.flush()
        asset = RentalAsset(
            id=uuid4(),
            tenant_id=t1_id,
            variant_id=var.id,
            asset_code="P14-OVERDUE-1",
            lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
            custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
        )
        db.add(asset)
        db.flush()
        now = datetime.now(UTC)
        db.add_all(
            [
                AssetReservation(
                    tenant_id=t1_id,
                    asset_id=asset.id,
                    starts_at=now - timedelta(days=3),
                    ends_at=now - timedelta(hours=5),
                    status=ReservationStatus.ACTIVE.value,
                ),
                RentalIncident(
                    tenant_id=t1_id,
                    asset_id=asset.id,
                    incident_type=IncidentType.DAMAGE.value,
                    severity=IncidentSeverity.HIGH.value,
                    status=IncidentStatus.OPEN.value,
                    description="Pilot damage alert",
                    reported_by_user_id=UUID(
                        http_client.get("/api/v1/tenants/current", headers=hdr_owner).json()[
                            "userId"
                        ]
                    ),
                ),
            ]
        )
        db.commit()

    assert (
        http_client.post(
            "/api/v1/studio/notifications/scan-reminders", headers=hdr_owner
        ).status_code
        == 200
    )
    proc_r = http_client.post("/api/v1/notifications/worker/process", headers=hdr_owner)
    assert proc_r.status_code == 200
    assert proc_r.json()["processed"] >= 5

    # Verify zero raw access token in any notification
    feed_r = http_client.get("/api/v1/notifications/in-app", headers=hdr_owner)
    assert feed_r.status_code == 200
    for item in feed_r.json()["items"]:
        assert raw_token not in item["body"]
        assert raw_token not in item["subject"]

    # Step 13: Owner views Operations Analytics Dashboard; Staff forbidden; Tenant 2 isolated
    ov_r = http_client.get("/api/v1/analytics/overview", headers=hdr_owner)
    assert ov_r.status_code == 200, ov_r.text
    ov = ov_r.json()
    assert ov["production"]["deliveredInWindowCount"] == 1
    assert ov["production"]["averageTurnaroundHours"] is not None
    assert ov["production"]["portalDownloadsInWindow"] >= 1
    assert ov["production"]["customerFavoritesTotal"] == 1
    assert ov["rentalHealth"]["overdueReturnsCount"] == 1
    assert ov["rentalHealth"]["openBlockingIncidentsCount"] == 1

    assert http_client.get("/api/v1/analytics/overview", headers=hdr_staff).status_code == 403
    ov_other = http_client.get("/api/v1/analytics/overview", headers=hdr_other).json()
    assert ov_other["production"]["deliveredInWindowCount"] == 0
    assert ov_other["rentalHealth"]["overdueReturnsCount"] == 0

    # Step 14: DressRent production financial confirmation gate MUST remain CLOSED!
    order_r = http_client.post(
        "/api/v1/rental-orders",
        headers=hdr_owner,
        json={
            "orderCode": "P14-RENT-GATE",
            "customerId": cust["id"],
            "startsAt": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
            "endsAt": (datetime.now(UTC) + timedelta(days=12)).isoformat(),
        },
    )
    assert order_r.status_code == 201, order_r.text
    ord_id = order_r.json()["id"]
    confirm_blocked = http_client.post(
        f"/api/v1/rental-orders/{ord_id}/confirm",
        headers=hdr_owner,
        json={"expectedVersion": 1},
    )
    assert confirm_blocked.status_code == 409
    assert confirm_blocked.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"


def test_p11c_staging_safety_gates_and_readyz_metrics_verification(
    migrated_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify staging/production safety validators, /livez, /readyz & restricted /metrics."""
    # Staging & production fail-closed guards MUST keep sandbox confirmation & finance disabled!
    for env_name in ("staging", "production"):
        env_cfg = Settings(
            APP_ENV=env_name,
            DATABASE_URL=migrated_database_url,
            JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
            AUTH_COOKIE_SECURE=True,
            RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        )
        assert env_cfg.is_sandbox_confirmation_allowed is False
        assert env_cfg.is_finance_sandbox_allowed is False

    # Valid staging-like config: HTTPS cookies, protected /metrics, notifications & head 0023
    staging_settings = Settings(
        APP_ENV="staging",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        AUTH_COOKIE_SECURE=True,
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "staging_photos"),
        METRICS_BEARER_TOKEN=SecretStr("staging-metrics-secret-token-32b"),
    )
    app = create_app(settings=staging_settings)
    with TestClient(app) as tc:
        assert tc.get("/livez").status_code == 200
        ready = tc.get("/readyz")
        assert ready.status_code == 200, ready.text
        body = ready.json()
        assert body["dependencies"]["postgres"]["expectedHead"] == EXPECTED_ALEMBIC_HEAD
        assert body["dependencies"]["notifications"]["ok"] is True
        # Restricted /metrics rejects unauthenticated requests, accepts bearer token
        assert tc.get("/metrics").status_code == 401
        assert (
            tc.get(
                "/metrics",
                headers={"Authorization": "Bearer staging-metrics-secret-token-32b"},
            ).status_code
            == 200
        )
