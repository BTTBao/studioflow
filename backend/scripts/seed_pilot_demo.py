"""Deterministic, idempotent synthetic pilot seed script for StudioFlow.

SAFETY GUARD:
- Strictly restricted to APP_ENV in ('development', 'test').
- NEVER runs against staging or production databases.
- Contains 100% synthetic demo users, customers, inventory, bookings, albums, and PNG images.
- NEVER enables production rental confirmation or real financial settlement.
"""

from __future__ import annotations

import io
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402
from app.modules.catalog.models import (  # noqa: E402
    Customer,
    ProductCategory,
    ProductVariant,
    RentalProduct,
)
from app.modules.identity.models import User  # noqa: E402
from app.modules.identity.service import create_user  # noqa: E402
from app.modules.notifications.adapters import NotificationAdapterRegistry  # noqa: E402
from app.modules.notifications.models import NotificationEventType  # noqa: E402
from app.modules.notifications.service import enqueue_notification_event  # noqa: E402
from app.modules.notifications.worker import process_outbox_batch  # noqa: E402
from app.modules.photo_delivery.image_processor import validate_and_process_photo  # noqa: E402
from app.modules.photo_delivery.models import (  # noqa: E402
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAlbumStatus,
    PhotoAsset,
)
from app.modules.photo_delivery.service import hash_secret_token  # noqa: E402
from app.modules.photo_delivery.storage import (  # noqa: E402
    PhotoStorageAdapter,
    build_tenant_object_key,
    create_photo_storage,
)
from app.modules.rbac.constants import RoleCode  # noqa: E402
from app.modules.rental.models import (  # noqa: E402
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
from app.modules.scheduling.models import (  # noqa: E402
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
from app.modules.studio_services.models import (  # noqa: E402
    PhotoProductionJob,
    PhotoProductionStatus,
    ServiceBookingStatus,
    ServicePackageCategory,
    ServicePackageItemType,
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
    StudioServicePackage,
    StudioServicePackageItem,
    StudioServicePackageVersion,
)
from app.modules.tenancy.models import TenantBranding  # noqa: E402
from app.modules.tenancy.service import create_tenant_membership  # noqa: E402

PILOT_TENANT_ID = UUID("aaaaaaaa-1111-4111-8111-111111111111")
PILOT_DEMO_PASSWORD = os.getenv("PILOT_DEMO_PASSWORD", "PilotDemo#2026!")

# Deterministic UUIDs for full idempotency
_CUST_1_ID = UUID("aaaa1001-1111-4111-8111-111111111111")
_CUST_2_ID = UUID("aaaa1002-1111-4111-8111-111111111111")
_CAT_GOWNS_ID = UUID("aaaa2001-1111-4111-8111-111111111111")
_PROD_GOWN_ID = UUID("aaaa2002-1111-4111-8111-111111111111")
_VAR_GOWN_M_ID = UUID("aaaa2003-1111-4111-8111-111111111111")
_ASSET_OK_ID = UUID("aaaa2011-1111-4111-8111-111111111111")
_ASSET_OVERDUE_ID = UUID("aaaa2012-1111-4111-8111-111111111111")
_ASSET_DAMAGED_ID = UUID("aaaa2013-1111-4111-8111-111111111111")
_RES_ROOM_ID = UUID("aaaa3001-1111-4111-8111-111111111111")
_RES_PHOTO_ID = UUID("aaaa3002-1111-4111-8111-111111111111")
_RES_MAKEUP_ID = UUID("aaaa3003-1111-4111-8111-111111111111")
_PKG_ID = UUID("aaaa4001-1111-4111-8111-111111111111")
_PKG_VER_ID = UUID("aaaa4002-1111-4111-8111-111111111111")
_SVC_BOOKING_ID = UUID("aaaa4010-1111-4111-8111-111111111111")
_STUDIO_BK_ID = UUID("aaaa4011-1111-4111-8111-111111111111")
_ALBUM_ID = UUID("aaaa5001-1111-4111-8111-111111111111")
_ASSET_IMG_1_ID = UUID("aaaa5011-1111-4111-8111-111111111111")
_ASSET_IMG_2_ID = UUID("aaaa5012-1111-4111-8111-111111111111")
_GRANT_ID = UUID("aaaa5020-1111-4111-8111-111111111111")
_PROD_JOB_ID = UUID("aaaa6001-1111-4111-8111-111111111111")


@dataclass(frozen=True)
class PilotSeedSummary:
    tenant_id: UUID
    already_seeded: bool
    owner_email: str
    manager_email: str
    staff_email: str
    cashier_email: str
    album_id: UUID
    demo_portal_grant_token: str | None


def _synthetic_png(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color).save(buf, format="PNG")
    return buf.getvalue()


def seed_pilot_demo(
    db: Session,
    storage: PhotoStorageAdapter,
    *,
    app_env: str,
    demo_password: str = PILOT_DEMO_PASSWORD,
) -> PilotSeedSummary:
    """Idempotently populate one complete synthetic pilot studio workspace.

    Raises RuntimeError if invoked outside development/test environments.
    """
    normalized_env = app_env.strip().lower()
    if normalized_env not in ("development", "test"):
        raise RuntimeError(
            f"Refusing to run synthetic pilot demo seed in APP_ENV='{app_env}'. "
            "Pilot demo seeding is strictly restricted to 'development' and 'test'."
        )

    owner_email = "pilot-owner@demo.studioflow.vn"
    manager_email = "pilot-manager@demo.studioflow.vn"
    staff_email = "pilot-staff@demo.studioflow.vn"
    cashier_email = "pilot-cashier@demo.studioflow.vn"

    existing_tenant = db.scalar(select(Tenant).where(Tenant.id == PILOT_TENANT_ID))
    if existing_tenant is not None:
        return PilotSeedSummary(
            tenant_id=PILOT_TENANT_ID,
            already_seeded=True,
            owner_email=owner_email,
            manager_email=manager_email,
            staff_email=staff_email,
            cashier_email=cashier_email,
            album_id=_ALBUM_ID,
            demo_portal_grant_token=None,
        )

    now = datetime.now(UTC)

    # 1. Pilot Tenant & Staff Users (4 roles)
    tenant = Tenant(id=PILOT_TENANT_ID, name="StudioFlow Pilot Atelier")
    db.add(tenant)
    db.flush()

    def _get_or_create_user(email: str, full_name: str) -> User:
        u = db.scalar(select(User).where(User.email == email))
        if u is not None:
            return u
        return create_user(db, email=email, full_name=full_name, plain_password=demo_password)

    owner = _get_or_create_user(owner_email, "Pilot Studio Owner")
    manager = _get_or_create_user(manager_email, "Pilot Studio Manager")
    staff = _get_or_create_user(staff_email, "Pilot Retouch & Ops Staff")
    cashier = _get_or_create_user(cashier_email, "Pilot Studio Cashier")

    create_tenant_membership(db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER)
    create_tenant_membership(
        db, tenant_id=tenant.id, user_id=manager.id, role_code=RoleCode.MANAGER
    )
    create_tenant_membership(db, tenant_id=tenant.id, user_id=staff.id, role_code=RoleCode.STAFF)
    create_tenant_membership(
        db, tenant_id=tenant.id, user_id=cashier.id, role_code=RoleCode.CASHIER
    )

    # 2. Tenant Branding
    db.add(
        TenantBranding(
            tenant_id=tenant.id,
            studio_name="Pilot Atelier Saigon",
            logo_url="/assets/demo-logo.png",
            primary_color="#1e3a5f",
            accent_color="#b45309",
            surface_color="#f8fafc",
            updated_by_user_id=owner.id,
            updated_at=now,
        )
    )

    # 3. Synthetic Customers
    cust1 = Customer(
        id=_CUST_1_ID,
        tenant_id=tenant.id,
        full_name="Tran Minh Anh (Demo)",
        phone="0909000101",
        email="minh.anh.demo@example.invalid",
    )
    cust2 = Customer(
        id=_CUST_2_ID,
        tenant_id=tenant.id,
        full_name="Le Quoc Bao (Demo)",
        phone="0909000102",
        email="quoc.bao.demo@example.invalid",
    )
    db.add_all([cust1, cust2])
    db.flush()

    # 4. DressRent Catalog & Physical Assets (available + overdue + damaged incident)
    cat = ProductCategory(
        id=_CAT_GOWNS_ID,
        tenant_id=tenant.id,
        name="Bridal Couture",
        slug="bridal-couture-pilot",
    )
    db.add(cat)
    db.flush()
    prod = RentalProduct(
        id=_PROD_GOWN_ID,
        tenant_id=tenant.id,
        category_id=cat.id,
        sku="PILOT-GOWN-01",
        name="Silk Organza Bridal Gown",
    )
    db.add(prod)
    db.flush()
    var = ProductVariant(
        id=_VAR_GOWN_M_ID,
        tenant_id=tenant.id,
        product_id=prod.id,
        variant_code="PILOT-GOWN-01-M",
        size_label="M",
        color="Ivory",
    )
    db.add(var)
    db.flush()

    asset_ok = RentalAsset(
        id=_ASSET_OK_ID,
        tenant_id=tenant.id,
        variant_id=var.id,
        asset_code="PILOT-DRESS-001",
        lifecycle_status=AssetLifecycleStatus.AVAILABLE.value,
        custody_status=AssetCustodyStatus.IN_STUDIO.value,
    )
    asset_overdue = RentalAsset(
        id=_ASSET_OVERDUE_ID,
        tenant_id=tenant.id,
        variant_id=var.id,
        asset_code="PILOT-DRESS-002",
        lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
        custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
    )
    asset_damaged = RentalAsset(
        id=_ASSET_DAMAGED_ID,
        tenant_id=tenant.id,
        variant_id=var.id,
        asset_code="PILOT-DRESS-003",
        lifecycle_status=AssetLifecycleStatus.MAINTENANCE.value,
        custody_status=AssetCustodyStatus.IN_REPAIR.value,
    )
    db.add_all([asset_ok, asset_overdue, asset_damaged])
    db.flush()

    db.add_all(
        [
            AssetReservation(
                tenant_id=tenant.id,
                asset_id=asset_overdue.id,
                starts_at=now - timedelta(days=4),
                ends_at=now - timedelta(hours=12),
                status=ReservationStatus.ACTIVE.value,
            ),
            RentalIncident(
                tenant_id=tenant.id,
                asset_id=asset_damaged.id,
                incident_type=IncidentType.DAMAGE.value,
                severity=IncidentSeverity.HIGH.value,
                status=IncidentStatus.OPEN.value,
                description="Synthetic demo lace hem tear awaiting tailor repair.",
                reported_by_user_id=staff.id,
            ),
            AssetOperationalBlock(
                tenant_id=tenant.id,
                asset_id=asset_damaged.id,
                block_type=OperationalBlockType.MAINTENANCE.value,
                status=OperationalBlockStatus.ACTIVE.value,
                starts_at=now,
                ends_at=now + timedelta(days=2),
                notes="Tailor repair block",
                created_by_user_id=manager.id,
            ),
        ]
    )

    # 5. Studio Resources + Published Service Package + Confirmed Service Booking
    r_room = StudioResource(
        id=_RES_ROOM_ID,
        tenant_id=tenant.id,
        resource_type=StudioResourceType.STUDIO_ROOM.value,
        code="PILOT-ROOM-A",
        name="Daylight Hall A",
        is_active=True,
    )
    r_photo = StudioResource(
        id=_RES_PHOTO_ID,
        tenant_id=tenant.id,
        resource_type=StudioResourceType.PHOTOGRAPHER.value,
        code="PILOT-PH-01",
        name="Lead Photographer Minh",
        staff_user_id=staff.id,
        is_active=True,
    )
    r_makeup = StudioResource(
        id=_RES_MAKEUP_ID,
        tenant_id=tenant.id,
        resource_type=StudioResourceType.MAKEUP_ARTIST.value,
        code="PILOT-MUA-01",
        name="Makeup Artist Linh",
        is_active=True,
    )
    db.add_all([r_room, r_photo, r_makeup])
    db.flush()

    pkg = StudioServicePackage(
        id=_PKG_ID,
        tenant_id=tenant.id,
        code="PILOT-WEDDING-01",
        name="Signature Studio Bridal Package",
        category=ServicePackageCategory.WEDDING_STUDIO.value,
        description="Synthetic pilot package with daylight room & photographer.",
        customer_description="2-hour studio session with 2 curated retouched photos.",
        status=ServicePackageStatus.ACTIVE.value,
        active_version_id=_PKG_VER_ID,
        version=1,
        created_by_user_id=owner.id,
        updated_by_user_id=owner.id,
    )
    ver = StudioServicePackageVersion(
        id=_PKG_VER_ID,
        tenant_id=tenant.id,
        package_id=pkg.id,
        version_number=1,
        status=ServicePackageVersionStatus.PUBLISHED.value,
        name_snapshot=pkg.name,
        category_snapshot=pkg.category,
        planned_duration_minutes=120,
        required_sessions_count=1,
        included_edited_photos_count=2,
        included_delivered_photos_count=2,
        includes_makeup=True,
        includes_costume_rental=True,
        costume_allowance_count=1,
        reference_price_vnd=4500000,
        currency="VND",
        published_by_user_id=owner.id,
        published_at=now,
        created_by_user_id=owner.id,
    )
    db.add(pkg)
    db.flush()
    pkg.active_version_id = None
    db.flush()
    db.add(ver)
    db.flush()
    pkg.active_version_id = ver.id
    db.add_all(
        [
            StudioServicePackageItem(
                tenant_id=tenant.id,
                package_version_id=ver.id,
                item_type=ServicePackageItemType.RESOURCE_REQUIREMENT.value,
                resource_type=StudioResourceType.STUDIO_ROOM.value,
                label="Daylight Studio Room",
                quantity=1,
                is_required=True,
            ),
            StudioServicePackageItem(
                tenant_id=tenant.id,
                package_version_id=ver.id,
                item_type=ServicePackageItemType.RESOURCE_REQUIREMENT.value,
                resource_type=StudioResourceType.PHOTOGRAPHER.value,
                label="Lead Photographer",
                quantity=1,
                is_required=True,
            ),
        ]
    )

    sess_start = (now + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    sess_end = sess_start + timedelta(hours=2)
    sb = StudioBooking(
        id=_STUDIO_BK_ID,
        tenant_id=tenant.id,
        customer_id=cust1.id,
        booking_code="PILOT-SB-001",
        session_type="Signature Studio Bridal Package (Session 1)",
        status=StudioBookingStatus.CONFIRMED.value,
        starts_at=sess_start,
        ends_at=sess_end,
        studio_timezone="Asia/Ho_Chi_Minh",
        version=1,
        created_by_user_id=manager.id,
        updated_by_user_id=manager.id,
        confirmed_by_user_id=manager.id,
        confirmed_at=now,
    )
    svc_bk = StudioServiceBooking(
        id=_SVC_BOOKING_ID,
        tenant_id=tenant.id,
        booking_code="PILOT-SVCB-001",
        customer_id=cust1.id,
        package_id=pkg.id,
        package_version_id=ver.id,
        package_snapshot_json={
            "packageCode": pkg.code,
            "packageName": pkg.name,
            "versionNumber": 1,
            "category": pkg.category,
            "plannedDurationMinutes": ver.planned_duration_minutes,
            "requiredSessionsCount": ver.required_sessions_count,
            "includedEditedPhotosCount": ver.included_edited_photos_count,
            "includedDeliveredPhotosCount": ver.included_delivered_photos_count,
            "includesMakeup": ver.includes_makeup,
            "includesCostumeRental": ver.includes_costume_rental,
            "costumeAllowanceCount": ver.costume_allowance_count,
            "referencePriceVnd": ver.reference_price_vnd,
            "currency": ver.currency,
            "requiredResourceRequirements": [
                {"resourceType": "studio_room", "quantity": 1, "label": "Daylight Studio Room"},
                {"resourceType": "photographer", "quantity": 1, "label": "Lead Photographer"},
            ],
        },
        status=ServiceBookingStatus.IN_PRODUCTION.value,
        version=1,
        created_by_user_id=manager.id,
        updated_by_user_id=manager.id,
        confirmed_by_user_id=manager.id,
        confirmed_at=now,
    )
    db.add_all([sb, svc_bk])
    db.flush()

    db.add_all(
        [
            StudioServiceBookingSession(
                tenant_id=tenant.id,
                service_booking_id=svc_bk.id,
                studio_booking_id=sb.id,
                session_sequence=1,
                is_current=True,
            ),
            StudioBookingResourceAssignment(
                tenant_id=tenant.id,
                booking_id=sb.id,
                resource_id=r_room.id,
                starts_at=sess_start,
                ends_at=sess_end,
                status=StudioAssignmentStatus.ACTIVE.value,
            ),
            StudioBookingResourceAssignment(
                tenant_id=tenant.id,
                booking_id=sb.id,
                resource_id=r_photo.id,
                starts_at=sess_start,
                ends_at=sess_end,
                status=StudioAssignmentStatus.ACTIVE.value,
            ),
            StudioResourceUnavailability(
                tenant_id=tenant.id,
                resource_id=r_makeup.id,
                reason_type=StudioUnavailabilityReason.LEAVE.value,
                status=StudioUnavailabilityStatus.ACTIVE.value,
                starts_at=sess_start + timedelta(days=1),
                ends_at=sess_start + timedelta(days=1, hours=4),
                notes="Synthetic staff leave block",
                created_by_user_id=manager.id,
            ),
        ]
    )

    # 6. Published Demo Photo Album + 2 Synthetic Photos + Active Expiring Access Grant
    album = PhotoAlbum(
        id=_ALBUM_ID,
        tenant_id=tenant.id,
        customer_id=cust1.id,
        title="Pilot Bridal Showcase Album",
        description="Synthetic demo album for pilot walkthrough.",
        status=PhotoAlbumStatus.PUBLISHED.value,
        allow_full_res_download=True,
        created_by_user_id=staff.id,
        published_by_user_id=manager.id,
        published_at=now,
    )
    db.add(album)
    db.flush()

    for idx, (asset_uuid, fname, rgb) in enumerate(
        [
            (_ASSET_IMG_1_ID, "pilot_bridal_01.png", (180, 200, 220)),
            (_ASSET_IMG_2_ID, "pilot_bridal_02.png", (220, 195, 175)),
        ]
    ):
        processed = validate_and_process_photo(
            _synthetic_png(rgb),
            original_filename=fname,
            max_upload_bytes=5_000_000,
            max_image_pixels=25_000_000,
        )
        k_orig = build_tenant_object_key(
            tenant_id=tenant.id,
            album_id=album.id,
            variant="original",
            asset_id=asset_uuid,
            extension=processed.extension,
        )
        k_prev = build_tenant_object_key(
            tenant_id=tenant.id,
            album_id=album.id,
            variant="preview",
            asset_id=asset_uuid,
            extension="jpg",
        )
        k_thumb = build_tenant_object_key(
            tenant_id=tenant.id,
            album_id=album.id,
            variant="thumb",
            asset_id=asset_uuid,
            extension="jpg",
        )
        storage.put_bytes(
            k_orig, processed.original_bytes, content_type=processed.detected_mime_type
        )
        storage.put_bytes(k_prev, processed.preview_bytes, content_type="image/jpeg")
        storage.put_bytes(k_thumb, processed.thumbnail_bytes, content_type="image/jpeg")
        db.add(
            PhotoAsset(
                id=asset_uuid,
                tenant_id=tenant.id,
                album_id=album.id,
                display_filename=processed.display_filename,
                detected_mime_type=processed.detected_mime_type,
                width=processed.width,
                height=processed.height,
                byte_size=processed.byte_size,
                sha256_checksum=processed.sha256_checksum,
                original_storage_key=k_orig,
                preview_storage_key=k_prev,
                thumbnail_storage_key=k_thumb,
                is_customer_visible=True,
                allow_download=True,
                sort_order=idx,
                uploaded_by_user_id=staff.id,
            )
        )
    album.cover_asset_id = _ASSET_IMG_1_ID

    demo_raw_token = "pilot-demo-ephemeral-album-token-2026"
    db.add(
        PhotoAlbumAccessToken(
            id=_GRANT_ID,
            tenant_id=tenant.id,
            album_id=album.id,
            token_hash=hash_secret_token(demo_raw_token),
            label="Pilot Customer Demo Link",
            allow_download=True,
            expires_at=now + timedelta(hours=36),
            created_by_user_id=manager.id,
        )
    )

    # 7. Photo Production Job ready for delivery + Initial Notification
    db.add(
        PhotoProductionJob(
            id=_PROD_JOB_ID,
            tenant_id=tenant.id,
            service_booking_id=svc_bk.id,
            customer_id=cust1.id,
            assigned_staff_user_id=staff.id,
            photo_album_id=album.id,
            status=PhotoProductionStatus.READY_FOR_DELIVERY.value,
            required_edited_photos_count=2,
            required_delivered_photos_count=2,
            edited_photos_completed_count=2,
            version=1,
            notes="Synthetic pilot job ready for delivery approval.",
            created_by_user_id=manager.id,
        )
    )

    enqueue_notification_event(
        db,
        tenant_id=tenant.id,
        event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
        dedupe_key=f"pilot_seed:{svc_bk.id}:confirmed",
        source_entity_type="studio_service_booking",
        source_entity_id=svc_bk.id,
        payload={
            "bookingCode": svc_bk.booking_code,
            "sessionType": pkg.name,
            "customerName": cust1.full_name,
        },
        recipient_label=cust1.full_name,
    )
    db.commit()

    process_outbox_batch(
        db,
        adapters=NotificationAdapterRegistry(),
        worker_id="pilot-seed-worker",
        tenant_id_filter=tenant.id,
    )

    return PilotSeedSummary(
        tenant_id=tenant.id,
        already_seeded=False,
        owner_email=owner_email,
        manager_email=manager_email,
        staff_email=staff_email,
        cashier_email=cashier_email,
        album_id=album.id,
        demo_portal_grant_token=demo_raw_token,
    )


def main() -> None:
    settings = Settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    storage = create_photo_storage(settings)
    try:
        with session_factory() as db:
            summary = seed_pilot_demo(db, storage, app_env=settings.app_env)
        print(
            f"[StudioFlow Pilot Seed] tenant_id={summary.tenant_id} "
            f"already_seeded={summary.already_seeded} owner={summary.owner_email}"
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
