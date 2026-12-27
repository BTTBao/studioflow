from __future__ import annotations

import io
from uuid import UUID

import httpx
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(180, 110, 140)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _seed_studio(db: Session, *, name: str, prefix: str) -> tuple[UUID, UUID, UUID, UUID]:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    staff_uid: UUID | None = None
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
        if rc == RoleCode.STAFF:
            staff_uid = u.id
    cust1 = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Bride",
        phone="0909777888",
        email=f"{prefix}-bride@studioflow.vn",
    )
    cust2 = Customer(
        tenant_id=tenant.id,
        full_name=f"{prefix} Other Client",
        phone="0909777999",
        email=f"{prefix}-other@studioflow.vn",
    )
    db.add_all([cust1, cust2])
    db.commit()
    assert staff_uid is not None
    return tenant.id, cust1.id, cust2.id, staff_uid


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def test_p10c_full_production_workflow_invariants_revocation_reopen_and_portal_status(
    http_client: httpx.Client,
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    """Verify full P10-C workflow, delivery gates, revoked links, reopen, RBAC, and portal."""
    with db_session_factory() as db:
        tid, cid, other_cid, staff_uid = _seed_studio(
            db, name="Studio Prod A", prefix="p10c-a"
        )
        tid_b, _, _, _ = _seed_studio(db, name="Studio Prod B", prefix="p10c-b")

    owner_h = _login(http_client, "p10c-a-owner@studioflow.vn", tid)
    staff_h = _login(http_client, "p10c-a-staff@studioflow.vn", tid)
    cashier_h = _login(http_client, "p10c-a-cashier@studioflow.vn", tid)
    owner_b_h = _login(http_client, "p10c-b-owner@studioflow.vn", tid_b)

    # Setup published package (2 edited, 2 delivered), room, confirmed & completed service booking
    pkg = http_client.post(
        "/api/v1/studio/packages",
        headers=owner_h,
        json={
            "code": "PKG-PROD-01",
            "name": "Production Portrait",
            "category": "bridal_portrait",
            "plannedDurationMinutes": 120,
            "includedEditedPhotosCount": 2,
            "includedDeliveredPhotosCount": 2,
            "referencePriceVnd": 4000000,
            "items": [
                {
                    "itemType": "resource_requirement",
                    "resourceType": "studio_room",
                    "label": "Studio Room",
                    "quantity": 1,
                }
            ],
        },
    ).json()
    vid = pkg["versions"][0]["id"]
    http_client.post(
        f"/api/v1/studio/packages/{pkg['id']}/versions/{vid}/publish", headers=owner_h
    )
    room = http_client.post(
        "/api/v1/studio/resources",
        headers=owner_h,
        json={"resourceType": "studio_room", "code": "RM-PROD", "name": "Prod Loft"},
    ).json()

    # Draft service booking CANNOT start a production job (409)
    draft_bk = http_client.post(
        "/api/v1/studio/service-bookings",
        headers=staff_h,
        json={
            "bookingCode": "SVCBK-PROD-01",
            "customerId": str(cid),
            "packageVersionId": vid,
            "sessions": [
                {
                    "startsAt": "2027-07-01T09:00:00+07:00",
                    "endsAt": "2027-07-01T11:00:00+07:00",
                    "assignments": [{"resourceId": room["id"]}],
                }
            ],
        },
    ).json()
    assert (
        http_client.post(
            "/api/v1/studio/production-jobs",
            headers=owner_h,
            json={"serviceBookingId": draft_bk["id"]},
        ).status_code
        == 409
    )

    # Confirm booking & complete session
    conf_bk = http_client.post(
        f"/api/v1/studio/service-bookings/{draft_bk['id']}/confirm",
        headers=owner_h,
        json={"expectedVersion": 1},
    ).json()
    sb_id = conf_bk["sessions"][0]["studioBooking"]["id"]
    comp_bk = http_client.post(
        f"/api/v1/studio/service-bookings/{draft_bk['id']}/sessions/{sb_id}/complete",
        headers=staff_h,
        json={"expectedVersion": conf_bk["version"]},
    )
    assert comp_bk.status_code == 200

    # Cashier CANNOT create production job (403)
    assert (
        http_client.post(
            "/api/v1/studio/production-jobs",
            headers=cashier_h,
            json={"serviceBookingId": draft_bk["id"]},
        ).status_code
        == 403
    )

    # Staff creates production job & duplicate job is prevented (409)
    job_resp = http_client.post(
        "/api/v1/studio/production-jobs",
        headers=staff_h,
        json={"serviceBookingId": draft_bk["id"], "assignedStaffUserId": str(staff_uid)},
    )
    assert job_resp.status_code == 201, job_resp.text
    job = job_resp.json()
    assert job["status"] == "not_started"
    assert job["deliveryReady"] is False
    assert (
        http_client.post(
            "/api/v1/studio/production-jobs",
            headers=owner_h,
            json={"serviceBookingId": draft_bk["id"]},
        ).status_code
        == 409
    )

    # Cross-tenant cannot read or mutate job (404)
    assert (
        http_client.get(
            f"/api/v1/studio/production-jobs/{job['id']}", headers=owner_b_h
        ).status_code
        == 404
    )

    # Invalid state transition rejected (cannot skip from not_started -> ready_for_delivery)
    assert (
        http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/transition",
            headers=staff_h,
            json={"expectedVersion": job["version"], "targetStatus": "ready_for_delivery"},
        ).status_code
        == 409
    )

    # Create photo album for DIFFERENT customer -> linking MUST be rejected (409)!
    wrong_album = http_client.post(
        "/api/v1/photo-albums",
        headers=staff_h,
        json={"customerId": str(other_cid), "title": "Wrong Customer Album"},
    ).json()
    assert (
        http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/link-album",
            headers=staff_h,
            json={"expectedVersion": job["version"], "photoAlbumId": wrong_album["id"]},
        ).status_code
        == 409
    )

    # Create album for correct customer (starts as draft; linking does NOT auto-publish!)
    album = http_client.post(
        "/api/v1/photo-albums",
        headers=staff_h,
        json={"customerId": str(cid), "title": "Bride Final Delivery"},
    ).json()
    job = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/link-album",
        headers=staff_h,
        json={"expectedVersion": job["version"], "photoAlbumId": album["id"]},
    ).json()
    assert job["albumStatus"] == "draft"

    # Advance valid states: not_started -> in_progress -> ready_for_review -> ready_for_delivery
    for target in ("in_progress", "ready_for_review", "ready_for_delivery"):
        r_tr = http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/transition",
            headers=staff_h,
            json={"expectedVersion": job["version"], "targetStatus": target},
        )
        assert r_tr.status_code == 200, r_tr.text
        job = r_tr.json()

    # Upload only 1 photo (target is 2!) + publish album -> delivery MUST be rejected (409)!
    asset1 = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/assets",
        headers=staff_h,
        files={"file": ("shot1.jpg", _jpeg_bytes(), "image/jpeg")},
    ).json()
    http_client.post(f"/api/v1/photo-albums/{album['id']}/publish", headers=owner_h)

    # Still blocked: missing active customer access link, edited count 0 < 2, visible 1 < 2
    assert (
        http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/deliver",
            headers=owner_h,
            json={"expectedVersion": job["version"]},
        ).status_code
        == 409
    )

    # Upload 2nd photo & update edited count = 2
    http_client.post(
        f"/api/v1/photo-albums/{album['id']}/assets",
        headers=staff_h,
        files={"file": ("shot2.jpg", _jpeg_bytes(), "image/jpeg")},
    )
    job = http_client.patch(
        f"/api/v1/studio/production-jobs/{job['id']}",
        headers=staff_h,
        json={"expectedVersion": job["version"], "editedPhotosCompletedCount": 2},
    ).json()

    # Create access link, then REVOKE it -> revoked grant MUST NOT satisfy delivery gate!
    link1 = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/access-links",
        headers=owner_h,
        json={"label": "Revoked Link", "expiresInHours": 24, "allowDownload": True},
    ).json()
    http_client.post(
        f"/api/v1/photo-albums/{album['id']}/access-links/{link1['grant']['id']}/revoke",
        headers=owner_h,
    )
    assert (
        http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/deliver",
            headers=owner_h,
            json={"expectedVersion": job["version"]},
        ).status_code
        == 409
    )

    # Create active customer access link -> customer opens portal, favorites shot1, checks status
    link2 = http_client.post(
        f"/api/v1/photo-albums/{album['id']}/access-links",
        headers=owner_h,
        json={"label": "Active Bride Link", "expiresInHours": 48, "allowDownload": True},
    ).json()
    with httpx.Client(base_url=live_server_url, timeout=15.0) as portal_client:
        exch = portal_client.post(
            "/api/v1/portal/photo-sessions/exchange",
            json={"accessToken": link2["accessToken"]},
        )
        assert exch.status_code == 200
        portal_client.put(
            f"/api/v1/portal/albums/{album['id']}/assets/{asset1['id']}/favorite"
        )
        st_before = portal_client.get(f"/api/v1/portal/albums/{album['id']}/delivery-status")
        assert st_before.status_code == 200
        assert st_before.json()["isDelivered"] is False
        assert st_before.json()["productionStatus"] == "ready_for_delivery"

        # Staff CANNOT finalize delivery (403 — requires photo.production:deliver!)
        assert (
            http_client.post(
                f"/api/v1/studio/production-jobs/{job['id']}/deliver",
                headers=staff_h,
                json={"expectedVersion": job["version"]},
            ).status_code
            == 403
        )

        # Owner finalizes delivery -> job delivered + service booking operationally completed!
        deliv = http_client.post(
            f"/api/v1/studio/production-jobs/{job['id']}/deliver",
            headers=owner_h,
            json={"expectedVersion": job["version"], "deliveryNotes": "Delivered on schedule"},
        )
        assert deliv.status_code == 200, deliv.text
        job = deliv.json()
        assert job["status"] == "delivered"
        assert job["customerFavoritesCount"] == 1
        assert job["serviceBookingStatus"] == "completed"
        assert job["operationalCompletionStatus"] == "completed"
        assert job["financialSettlementStatus"] == "unbilled_reference_only"

        # Customer portal reflects delivered state!
        st_after = portal_client.get(f"/api/v1/portal/albums/{album['id']}/delivery-status")
        assert st_after.status_code == 200
        assert st_after.json()["isDelivered"] is True
        assert st_after.json()["deliveredAt"] is not None

    # Reopen delivered job with reason -> preserves full history & sets booking back to pending
    reopened = http_client.post(
        f"/api/v1/studio/production-jobs/{job['id']}/reopen",
        headers=owner_h,
        json={"expectedVersion": job["version"], "reason": "Customer requested extra color grade"},
    )
    assert reopened.status_code == 200, reopened.text
    rj = reopened.json()
    assert rj["status"] == "in_progress"
    assert rj["operationalCompletionStatus"] == "pending"
    event_types = {e["eventType"] for e in rj["events"]}
    assert {"job_created", "album_linked", "delivery_recorded", "job_reopened"}.issubset(
        event_types
    )


def test_p10c_migration_0022_downgrade_and_upgrade(
    migrated_database_url: str,
    clean_db: None,
) -> None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(cfg, "20261227_0021")
    command.upgrade(cfg, "head")

    engine = create_engine(migrated_database_url, future=True)
    with sessionmaker(bind=engine)() as sess:
        rev = sess.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
    engine.dispose()
