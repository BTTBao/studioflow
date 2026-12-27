"""Batch P11-B integration tests: Operations Analytics accuracy, timezone, RBAC & performance."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.models import Customer, ProductCategory, ProductVariant, RentalProduct
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalIncident,
    ReservationStatus,
    Tenant,
)
from app.modules.scheduling.models import (
    StudioAssignmentStatus,
    StudioBooking,
    StudioBookingResourceAssignment,
    StudioBookingStatus,
    StudioResource,
    StudioResourceType,
    StudioResourceUnavailability,
    StudioUnavailabilityReason,
    StudioUnavailabilityStatus,
)
from app.modules.studio_services.models import (
    PhotoProductionJob,
    PhotoProductionStatus,
    ServiceBookingStatus,
    ServicePackageCategory,
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
    StudioServicePackage,
    StudioServicePackageVersion,
)
from app.modules.tenancy.service import create_tenant_membership

_PW = "P11AnalyticsPass#2026!"


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _PW},
        headers={"X-Auth-Transport": "token"},
    )
    assert resp.status_code == 200, resp.text
    return {
        "Authorization": f"Bearer {resp.json()['accessToken']}",
        "X-Tenant-Id": str(tenant_id),
    }


def _seed_analytics_tenants(db_session_factory: sessionmaker[Session]) -> dict[str, UUID]:
    with db_session_factory() as db:
        t1 = Tenant(id=uuid4(), name="Analytics Studio Alpha")
        t2 = Tenant(id=uuid4(), name="Analytics Studio Empty Beta")
        db.add_all([t1, t2])
        db.commit()

        owner_a = create_user(
            db, email="owner-a@p11b.studioflow.vn", full_name="Owner A", plain_password=_PW
        )
        manager_a = create_user(
            db, email="mgr-a@p11b.studioflow.vn", full_name="Manager A", plain_password=_PW
        )
        staff_a = create_user(
            db, email="staff-a@p11b.studioflow.vn", full_name="Staff A", plain_password=_PW
        )
        cashier_a = create_user(
            db, email="cashier-a@p11b.studioflow.vn", full_name="Cashier A", plain_password=_PW
        )
        owner_b = create_user(
            db, email="owner-b@p11b.studioflow.vn", full_name="Owner B", plain_password=_PW
        )

        create_tenant_membership(db, tenant_id=t1.id, user_id=owner_a.id, role_code=RoleCode.OWNER)
        create_tenant_membership(
            db, tenant_id=t1.id, user_id=manager_a.id, role_code=RoleCode.MANAGER
        )
        create_tenant_membership(db, tenant_id=t1.id, user_id=staff_a.id, role_code=RoleCode.STAFF)
        create_tenant_membership(
            db, tenant_id=t1.id, user_id=cashier_a.id, role_code=RoleCode.CASHIER
        )
        create_tenant_membership(db, tenant_id=t2.id, user_id=owner_b.id, role_code=RoleCode.OWNER)

        cust_a = Customer(
            id=uuid4(), tenant_id=t1.id, full_name="Khach Analytics", phone="0901234567"
        )
        db.add(cust_a)
        db.commit()
        return {
            "t1": t1.id,
            "t2": t2.id,
            "owner_a": owner_a.id,
            "manager_a": manager_a.id,
            "staff_a": staff_a.id,
            "cashier_a": cashier_a.id,
            "owner_b": owner_b.id,
            "cust_a": cust_a.id,
        }


def test_p11b_utilization_timezone_multisession_overdue_empty_tenant_and_rbac(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify exact utilization math, draft/cancelled exclusion, multi-session non-double-count,
    timezone boundary handling, overdue custody, empty tenant null turnaround, RBAC & isolation.
    """
    ids = _seed_analytics_tenants(db_session_factory)
    hdr_owner_a = _login(http_client, "owner-a@p11b.studioflow.vn", ids["t1"])
    hdr_mgr_a = _login(http_client, "mgr-a@p11b.studioflow.vn", ids["t1"])
    hdr_staff_a = _login(http_client, "staff-a@p11b.studioflow.vn", ids["t1"])
    hdr_cashier_a = _login(http_client, "cashier-a@p11b.studioflow.vn", ids["t1"])
    hdr_owner_b = _login(http_client, "owner-b@p11b.studioflow.vn", ids["t2"])

    tz_vn = ZoneInfo("Asia/Ho_Chi_Minh")
    # 01:00-03:00 Asia/Ho_Chi_Minh on 2027-01-15 is 18:00-20:00 UTC on 2027-01-14!
    # This specifically tests tenant timezone boundary inclusion on 2027-01-15.
    s1_start = datetime(2027, 1, 15, 1, 0, tzinfo=tz_vn).astimezone(UTC)
    s1_end = datetime(2027, 1, 15, 3, 0, tzinfo=tz_vn).astimezone(UTC)  # 120 min
    s2_start = datetime(2027, 1, 15, 10, 0, tzinfo=tz_vn).astimezone(UTC)
    s2_end = datetime(2027, 1, 15, 12, 0, tzinfo=tz_vn).astimezone(UTC)  # 120 min
    # Draft & cancelled bookings on same day MUST NOT count in utilization!
    draft_start = datetime(2027, 1, 15, 14, 0, tzinfo=tz_vn).astimezone(UTC)
    draft_end = datetime(2027, 1, 15, 16, 0, tzinfo=tz_vn).astimezone(UTC)
    cancel_start = datetime(2027, 1, 15, 16, 0, tzinfo=tz_vn).astimezone(UTC)
    cancel_end = datetime(2027, 1, 15, 18, 0, tzinfo=tz_vn).astimezone(UTC)

    with db_session_factory() as db:
        res_room = StudioResource(
            id=uuid4(),
            tenant_id=ids["t1"],
            resource_type=StudioResourceType.STUDIO_ROOM.value,
            code="RM-A1",
            name="Main Hall A1",
            is_active=True,
        )
        db.add(res_room)
        db.flush()

        # Package + 1 multi-session ServiceBooking spanning 2 confirmed sessions on target_day
        pkg = StudioServicePackage(
            id=uuid4(),
            tenant_id=ids["t1"],
            code="PKG-MULTI",
            name="2-Session Bridal",
            category=ServicePackageCategory.WEDDING_STUDIO.value,
            status=ServicePackageStatus.ACTIVE.value,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        db.add(pkg)
        db.flush()
        ver = StudioServicePackageVersion(
            id=uuid4(),
            tenant_id=ids["t1"],
            package_id=pkg.id,
            version_number=1,
            status=ServicePackageVersionStatus.PUBLISHED.value,
            name_snapshot="2-Session Bridal",
            category_snapshot=ServicePackageCategory.WEDDING_STUDIO.value,
            planned_duration_minutes=120,
            required_sessions_count=2,
            included_edited_photos_count=10,
            included_delivered_photos_count=10,
            includes_makeup=False,
            includes_costume_rental=False,
            costume_allowance_count=0,
            reference_price_vnd=5000000,
            currency="VND",
            created_by_user_id=ids["owner_a"],
        )
        db.add(ver)
        db.flush()

        svc = StudioServiceBooking(
            id=uuid4(),
            tenant_id=ids["t1"],
            booking_code="SVCB-MULTI-1",
            customer_id=ids["cust_a"],
            package_id=pkg.id,
            package_version_id=ver.id,
            package_snapshot_json={"packageName": "2-Session Bridal"},
            status=ServiceBookingStatus.CONFIRMED.value,
            version=1,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        db.add(svc)
        db.flush()

        b1 = StudioBooking(
            id=uuid4(),
            tenant_id=ids["t1"],
            customer_id=ids["cust_a"],
            booking_code="SB-S1",
            session_type="Session 1",
            status=StudioBookingStatus.CONFIRMED.value,
            starts_at=s1_start,
            ends_at=s1_end,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        b2 = StudioBooking(
            id=uuid4(),
            tenant_id=ids["t1"],
            customer_id=ids["cust_a"],
            booking_code="SB-S2",
            session_type="Session 2",
            status=StudioBookingStatus.COMPLETED.value,
            starts_at=s2_start,
            ends_at=s2_end,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        b_draft = StudioBooking(
            id=uuid4(),
            tenant_id=ids["t1"],
            customer_id=ids["cust_a"],
            booking_code="SB-DRAFT",
            session_type="Draft",
            status=StudioBookingStatus.DRAFT.value,
            starts_at=draft_start,
            ends_at=draft_end,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        b_cancel = StudioBooking(
            id=uuid4(),
            tenant_id=ids["t1"],
            customer_id=ids["cust_a"],
            booking_code="SB-CANCEL",
            session_type="Cancelled",
            status=StudioBookingStatus.CANCELLED.value,
            starts_at=cancel_start,
            ends_at=cancel_end,
            created_by_user_id=ids["owner_a"],
            updated_by_user_id=ids["owner_a"],
        )
        db.add_all([b1, b2, b_draft, b_cancel])
        db.flush()

        db.add_all(
            [
                StudioServiceBookingSession(
                    tenant_id=ids["t1"],
                    service_booking_id=svc.id,
                    studio_booking_id=b1.id,
                    session_sequence=1,
                    is_current=True,
                ),
                StudioServiceBookingSession(
                    tenant_id=ids["t1"],
                    service_booking_id=svc.id,
                    studio_booking_id=b2.id,
                    session_sequence=2,
                    is_current=True,
                ),
                StudioBookingResourceAssignment(
                    tenant_id=ids["t1"],
                    booking_id=b1.id,
                    resource_id=res_room.id,
                    starts_at=s1_start,
                    ends_at=s1_end,
                    status=StudioAssignmentStatus.ACTIVE.value,
                ),
                StudioBookingResourceAssignment(
                    tenant_id=ids["t1"],
                    booking_id=b2.id,
                    resource_id=res_room.id,
                    starts_at=s2_start,
                    ends_at=s2_end,
                    status=StudioAssignmentStatus.COMPLETED.value,
                ),
                StudioBookingResourceAssignment(
                    tenant_id=ids["t1"],
                    booking_id=b_draft.id,
                    resource_id=res_room.id,
                    starts_at=draft_start,
                    ends_at=draft_end,
                    status=StudioAssignmentStatus.DRAFT.value,
                ),
                StudioBookingResourceAssignment(
                    tenant_id=ids["t1"],
                    booking_id=b_cancel.id,
                    resource_id=res_room.id,
                    starts_at=cancel_start,
                    ends_at=cancel_end,
                    status=StudioAssignmentStatus.RELEASED.value,
                ),
                # Unavailability overlapping b1 -> surfaces 1 conflict without erasing booking
                StudioResourceUnavailability(
                    tenant_id=ids["t1"],
                    resource_id=res_room.id,
                    reason_type=StudioUnavailabilityReason.MAINTENANCE.value,
                    status=StudioUnavailabilityStatus.ACTIVE.value,
                    starts_at=s1_start,
                    ends_at=s1_end,
                    created_by_user_id=ids["owner_a"],
                ),
            ]
        )

        # DressRent overdue return + blocking incident + cleaning block
        cat = ProductCategory(id=uuid4(), tenant_id=ids["t1"], name="Gowns", slug="gowns-ana")
        db.add(cat)
        db.flush()
        prod = RentalProduct(
            id=uuid4(), tenant_id=ids["t1"], category_id=cat.id, sku="GA-1", name="Gown A1"
        )
        db.add(prod)
        db.flush()
        var = ProductVariant(
            id=uuid4(),
            tenant_id=ids["t1"],
            product_id=prod.id,
            variant_code="GA-1-M",
            size_label="M",
            color="White",
        )
        db.add(var)
        db.flush()
        asset = RentalAsset(
            id=uuid4(),
            tenant_id=ids["t1"],
            variant_id=var.id,
            asset_code="ASSET-ANA-OVERDUE",
            lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
            custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
        )
        db.add(asset)
        db.flush()
        now = datetime.now(UTC)
        db.add_all(
            [
                AssetReservation(
                    tenant_id=ids["t1"],
                    asset_id=asset.id,
                    starts_at=now - timedelta(days=4),
                    ends_at=now - timedelta(days=1),
                    status=ReservationStatus.ACTIVE.value,
                ),
                RentalIncident(
                    tenant_id=ids["t1"],
                    asset_id=asset.id,
                    incident_type=IncidentType.DAMAGE.value,
                    severity=IncidentSeverity.HIGH.value,
                    status=IncidentStatus.OPEN.value,
                    description="Hem tear reported",
                    reported_by_user_id=ids["owner_a"],
                ),
                AssetOperationalBlock(
                    tenant_id=ids["t1"],
                    asset_id=asset.id,
                    block_type=OperationalBlockType.CLEANING.value,
                    status=OperationalBlockStatus.ACTIVE.value,
                    starts_at=now,
                    ends_at=now + timedelta(hours=12),
                    created_by_user_id=ids["owner_a"],
                ),
            ]
        )

        # Production job with no delivered jobs yet -> averageTurnaroundHours MUST be null!
        db.add(
            PhotoProductionJob(
                tenant_id=ids["t1"],
                service_booking_id=svc.id,
                customer_id=ids["cust_a"],
                assigned_staff_user_id=ids["staff_a"],
                status=PhotoProductionStatus.READY_FOR_DELIVERY.value,
                required_edited_photos_count=10,
                required_delivered_photos_count=10,
                edited_photos_completed_count=10,
                version=1,
                created_by_user_id=ids["owner_a"],
            )
        )
        db.commit()

    # Query single day 2027-01-15 in Asia/Ho_Chi_Minh with 8h working day (480 min denominator)
    # 2 confirmed/completed sessions = 240 min -> utilizationRate = 240 / 480 = 0.5 EXACT!
    # Draft & cancelled MUST be excluded from utilization!
    # Multi-session service booking MUST be counted ONCE (distinctServiceBookingsCount == 1)!
    ov_r = http_client.get(
        "/api/v1/analytics/overview",
        headers=hdr_owner_a,
        params={
            "startDate": "2027-01-15",
            "endDate": "2027-01-15",
            "timezone": "Asia/Ho_Chi_Minh",
            "workingHoursPerDay": 8,
        },
    )
    assert ov_r.status_code == 200, ov_r.text
    ov = ov_r.json()
    assert ov["scheduling"]["distinctServiceBookingsCount"] == 1
    assert ov["scheduling"]["studioSessionsByStatus"]["confirmed"] == 1
    assert ov["scheduling"]["studioSessionsByStatus"]["completed"] == 1
    assert ov["scheduling"]["studioSessionsByStatus"]["draft"] == 1
    assert ov["scheduling"]["studioSessionsByStatus"]["cancelled"] == 1
    assert ov["scheduling"]["unavailabilityConflictCount"] == 1

    rm = ov["scheduling"]["resources"][0]
    assert rm["bookedMinutes"] == 240
    assert rm["availableDenominatorMinutes"] == 480
    assert rm["utilizationRate"] == 0.5
    assert rm["confirmedSessionCount"] == 2
    assert rm["affectedBookingConflictCount"] == 1

    # Production: zero delivered jobs -> averageTurnaroundHours is None (never fabricated 0.0!)
    assert ov["production"]["activeJobsCount"] == 1
    assert ov["production"]["waitingForDeliveryCount"] == 1
    assert ov["production"]["averageTurnaroundHours"] is None
    assert ov["production"]["turnaroundSampleSize"] == 0

    # Rental health & attention items
    assert ov["rentalHealth"]["overdueReturnsCount"] == 1
    assert ov["rentalHealth"]["openBlockingIncidentsCount"] == 1
    assert ov["rentalHealth"]["activeCleaningBlocksCount"] == 1
    assert "does not report verified revenue or profit" in ov["meta"]["financialDisclaimer"]
    assert len(ov["attentionItemsPreview"]) >= 3

    # Manager allowed; Staff and Cashier strictly forbidden (403)
    assert http_client.get("/api/v1/analytics/overview", headers=hdr_mgr_a).status_code == 200
    assert http_client.get("/api/v1/analytics/overview", headers=hdr_staff_a).status_code == 403
    assert http_client.get("/api/v1/analytics/overview", headers=hdr_cashier_a).status_code == 403
    assert (
        http_client.get("/api/v1/analytics/scheduling-utilization", headers=hdr_staff_a).status_code
        == 403
    )

    # Empty Tenant B isolation: sees ZERO records from Tenant A and null turnaround!
    ov_b = http_client.get(
        "/api/v1/analytics/overview",
        headers=hdr_owner_b,
        params={"startDate": "2027-01-15", "endDate": "2027-01-15"},
    )
    assert ov_b.status_code == 200
    b_data = ov_b.json()
    assert b_data["scheduling"]["distinctServiceBookingsCount"] == 0
    assert b_data["scheduling"]["resources"] == []
    assert b_data["production"]["averageTurnaroundHours"] is None
    assert b_data["rentalHealth"]["overdueReturnsCount"] == 0

    # Bounded range limit (> 90 days rejected cleanly) & invalid timezone rejected
    too_wide = http_client.get(
        "/api/v1/analytics/overview",
        headers=hdr_owner_a,
        params={"startDate": "2027-01-01", "endDate": "2027-06-01"},
    )
    assert too_wide.status_code == 409

    bad_tz = http_client.get(
        "/api/v1/analytics/overview",
        headers=hdr_owner_a,
        params={"timezone": "Mars/Olympus_Mons"},
    )
    assert bad_tz.status_code == 409

    # Attention items pagination
    att_r = http_client.get(
        "/api/v1/analytics/attention-items",
        headers=hdr_owner_a,
        params={"limit": 2, "offset": 0},
    )
    assert att_r.status_code == 200
    assert len(att_r.json()["items"]) == 2
    assert att_r.json()["total"] >= 3


def test_p11b_analytics_query_performance_on_realistic_volume(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Seed 60 confirmed sessions across 6 resources and verify overview query responds < 1.5s."""
    ids = _seed_analytics_tenants(db_session_factory)
    hdr_owner_a = _login(http_client, "owner-a@p11b.studioflow.vn", ids["t1"])

    base = datetime(2027, 2, 1, 2, 0, tzinfo=UTC)
    with db_session_factory() as db:
        resources: list[StudioResource] = []
        for idx in range(6):
            r = StudioResource(
                id=uuid4(),
                tenant_id=ids["t1"],
                resource_type=StudioResourceType.PHOTOGRAPHER.value,
                code=f"PERF-PH-{idx}",
                name=f"Photographer {idx}",
                is_active=True,
            )
            resources.append(r)
            db.add(r)
        db.flush()

        for day_idx in range(10):
            for r_idx, res in enumerate(resources):
                s_at = base + timedelta(days=day_idx, hours=r_idx)
                e_at = s_at + timedelta(hours=1)
                bk = StudioBooking(
                    id=uuid4(),
                    tenant_id=ids["t1"],
                    customer_id=ids["cust_a"],
                    booking_code=f"PERF-BK-{day_idx}-{r_idx}",
                    session_type="Portrait",
                    status=StudioBookingStatus.CONFIRMED.value,
                    starts_at=s_at,
                    ends_at=e_at,
                    created_by_user_id=ids["owner_a"],
                    updated_by_user_id=ids["owner_a"],
                )
                db.add(bk)
                db.flush()
                db.add(
                    StudioBookingResourceAssignment(
                        tenant_id=ids["t1"],
                        booking_id=bk.id,
                        resource_id=res.id,
                        starts_at=s_at,
                        ends_at=e_at,
                        status=StudioAssignmentStatus.ACTIVE.value,
                    )
                )
        db.commit()

    t0 = time.monotonic()
    resp = http_client.get(
        "/api/v1/analytics/overview",
        headers=hdr_owner_a,
        params={"startDate": "2027-02-01", "endDate": "2027-02-15"},
    )
    elapsed = time.monotonic() - t0
    assert resp.status_code == 200, resp.text
    assert resp.json()["scheduling"]["studioSessionsByStatus"]["confirmed"] == 60
    assert len(resp.json()["scheduling"]["resources"]) == 6
    assert elapsed < 1.5, f"Overview analytics took too long: {elapsed:.2f}s"
