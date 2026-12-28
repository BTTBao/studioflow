from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import JourneyAccessDeniedError, PortalAccessDeniedError
from app.modules.catalog.models import Customer
from app.modules.customer_portal.access_service import record_journey_event
from app.modules.customer_portal.models import (
    CustomerJourneyAccessGrant,
    JourneyActorType,
    JourneyEventType,
)
from app.modules.customer_portal.schemas import (
    AlbumAvailabilityState,
    CustomerJourneyOverviewResponse,
    JourneyAlbumSummaryView,
    JourneyBookingView,
    JourneyCustomerGreetingView,
    JourneyMilestoneView,
    JourneyPackageSnapshotView,
    JourneyProductionView,
    JourneySessionView,
    JourneyStageCode,
    JourneyStudioContactView,
)
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAlbumStatus,
    PhotoAsset,
    PhotoAssetSelection,
    PhotoSelectionType,
)
from app.modules.photo_delivery.service import issue_portal_session_for_active_grant
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.public_site.models import (
    PublicBookingInquiry,
    PublicPortfolioAsset,
    PublicSiteStatus,
    PublicStudioProfile,
)
from app.modules.scheduling.models import StudioBooking, StudioLocation
from app.modules.studio_services.models import (
    PhotoProductionJob,
    PhotoProductionStatus,
    ServiceBookingStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
    StudioServicePackageItem,
    StudioServicePackageVersion,
)
from app.modules.tenancy.service import get_tenant_branding_by_id

_PUBLIC_ITEM_TYPES = frozenset({"deliverable", "makeup_service", "costume_component", "addon"})


def _build_studio_contact(
    db: Session,
    *,
    tenant_id: UUID,
    fallback_studio_name: str,
) -> JourneyStudioContactView:
    """Resolve ONLY explicitly published studio contact info (never draft profile fields)."""
    profile = db.scalar(
        select(PublicStudioProfile).where(PublicStudioProfile.tenant_id == tenant_id)
    )
    if (
        profile is None
        or profile.status != PublicSiteStatus.PUBLISHED.value
        or not profile.published_slug
        or not profile.published_snapshot
    ):
        return JourneyStudioContactView(
            displayName=fallback_studio_name,
            tagline=None,
            publicSlug=None,
            heroImageUrl=None,
            phone=None,
            email=None,
            businessAddress=None,
            openingHours=None,
            socialLinks={},
        )

    snap: dict[str, Any] = profile.published_snapshot
    hero_url: str | None = None
    raw_hero_id = snap.get("heroAssetId") or snap.get("hero_asset_id")
    if raw_hero_id:
        try:
            hero_uuid = UUID(str(raw_hero_id))
            asset = db.scalar(
                select(PublicPortfolioAsset).where(
                    PublicPortfolioAsset.tenant_id == tenant_id,
                    PublicPortfolioAsset.id == hero_uuid,
                    PublicPortfolioAsset.is_published.is_(True),
                )
            )
            if asset is not None:
                hero_url = f"/api/v1/public/studios/{profile.published_slug}/assets/{asset.id}"
        except ValueError:
            hero_url = None

    raw_socials = snap.get("socialLinks") or snap.get("social_links") or {}
    safe_socials: dict[str, str] = {
        str(k): str(v)
        for k, v in raw_socials.items()
        if isinstance(v, str)
        and v.strip()
        and (v.startswith("https://") or v.startswith("http://"))
        and k != "customerPortalUrl"
    }

    return JourneyStudioContactView(
        displayName=str(
            snap.get("displayName") or snap.get("display_name") or fallback_studio_name
        ),
        tagline=snap.get("tagline"),
        publicSlug=profile.published_slug,
        heroImageUrl=hero_url,
        phone=snap.get("contactPhone") or snap.get("contact_phone"),
        email=snap.get("contactEmail") or snap.get("contact_email"),
        businessAddress=snap.get("businessAddress") or snap.get("business_address"),
        openingHours=snap.get("openingHours") or snap.get("opening_hours"),
        socialLinks=safe_socials,
    )


def _build_package_summary(
    snapshot: dict[str, Any],
    *,
    package_version: StudioServicePackageVersion | None = None,
    package_items: list[StudioServicePackageItem] | None = None,
) -> JourneyPackageSnapshotView:
    """Strict customer-safe allowlist from immutable package snapshot and published version."""
    highlights: list[str] = []
    if package_items:
        for pkg_item in package_items:
            if pkg_item.item_type in _PUBLIC_ITEM_TYPES and pkg_item.label.strip():
                if pkg_item.quantity > 1:
                    highlights.append(f"{pkg_item.label.strip()} (x{pkg_item.quantity})")
                else:
                    highlights.append(pkg_item.label.strip())
    else:
        raw_items = snapshot.get("items") or []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("itemType") or item.get("item_type") or "")
            label = str(item.get("label") or "").strip()
            if item_type in _PUBLIC_ITEM_TYPES and label:
                qty = item.get("quantity")
                if isinstance(qty, int) and qty > 1:
                    highlights.append(f"{label} (x{qty})")
                else:
                    highlights.append(label)

    customer_desc = (
        snapshot.get("customerDescription")
        or snapshot.get("customer_description")
        or (package_version.customer_description if package_version else None)
    )

    return JourneyPackageSnapshotView(
        packageName=str(
            snapshot.get("packageName")
            or snapshot.get("nameSnapshot")
            or snapshot.get("name")
            or (package_version.name_snapshot if package_version else None)
            or "Gói dịch vụ chụp ảnh"
        ),
        category=snapshot.get("category")
        or snapshot.get("categorySnapshot")
        or (package_version.category_snapshot if package_version else None),
        customerDescription=customer_desc,
        plannedDurationMinutes=snapshot.get("plannedDurationMinutes")
        or snapshot.get("planned_duration_minutes"),
        requiredSessionsCount=int(
            snapshot.get("requiredSessionsCount")
            or snapshot.get("required_sessions_count")
            or 1
        ),
        includedEditedPhotosCount=int(
            snapshot.get("includedEditedPhotosCount")
            or snapshot.get("included_edited_photos_count")
            or 0
        ),
        includedDeliveredPhotosCount=int(
            snapshot.get("includedDeliveredPhotosCount")
            or snapshot.get("included_delivered_photos_count")
            or 0
        ),
        includesMakeup=bool(
            snapshot.get("includesMakeup") or snapshot.get("includes_makeup") or False
        ),
        includesCostumeRental=bool(
            snapshot.get("includesCostumeRental")
            or snapshot.get("includes_costume_rental")
            or False
        ),
        costumeAllowanceCount=int(
            snapshot.get("costumeAllowanceCount")
            or snapshot.get("costume_allowance_count")
            or 0
        ),
        highlights=highlights,
    )


def _resolve_linked_album_and_active_grant(
    db: Session,
    *,
    tenant_id: UUID,
    journey_grant: CustomerJourneyAccessGrant,
    job: PhotoProductionJob | None,
) -> tuple[AlbumAvailabilityState, PhotoAlbum | None, PhotoAlbumAccessToken | None]:
    """Strictly verify explicit booking-album linkage AND explicit per-journey album authorization.

    Never selects arbitrary standalone PhotoAlbumAccessToken rows on the album.
    """
    if job is None or job.photo_album_id is None:
        if job is not None and job.status in (
            PhotoProductionStatus.NOT_STARTED.value,
            PhotoProductionStatus.IN_PROGRESS.value,
            PhotoProductionStatus.READY_FOR_REVIEW.value,
            PhotoProductionStatus.READY_FOR_DELIVERY.value,
        ):
            return "preparing", None, None
        return "unavailable", None, None

    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == tenant_id,
            PhotoAlbum.id == job.photo_album_id,
        )
    )
    if album is None or album.status == PhotoAlbumStatus.ARCHIVED.value:
        return "unavailable", None, None

    if album.status != PhotoAlbumStatus.PUBLISHED.value:
        return "preparing", album, None

    now = datetime.now(UTC)
    if journey_grant.revoked_at is not None or journey_grant.expires_at <= now:
        return "access_revoked", album, None

    # Album MUST be explicitly authorized for THIS specific journey grant
    if journey_grant.authorized_album_grant_id is None:
        return "preparing", album, None

    dedicated_grant = db.scalar(
        select(PhotoAlbumAccessToken).where(
            PhotoAlbumAccessToken.tenant_id == tenant_id,
            PhotoAlbumAccessToken.album_id == album.id,
            PhotoAlbumAccessToken.id == journey_grant.authorized_album_grant_id,
        )
    )
    if (
        dedicated_grant is None
        or dedicated_grant.revoked_at is not None
        or dedicated_grant.expires_at <= now
    ):
        return "access_revoked", album, None

    if job.status == PhotoProductionStatus.DELIVERED.value:
        return "delivered", album, dedicated_grant
    return "ready", album, dedicated_grant


def _project_journey_stage_and_timeline(
    *,
    booking: StudioServiceBooking,
    inquiry: PublicBookingInquiry | None,
    sessions: list[JourneySessionView],
    job: PhotoProductionJob | None,
    album_availability: AlbumAvailabilityState,
    album_published_at: datetime | None,
) -> tuple[JourneyStageCode, list[JourneyMilestoneView]]:
    """Derive honest customer-facing stage and timeline strictly from real persisted states."""
    if booking.status == ServiceBookingStatus.CANCELLED.value:
        steps: list[JourneyMilestoneView] = []
        if inquiry is not None:
            steps.append(
                JourneyMilestoneView(
                    key="inquiry_received",
                    state="completed",
                    occurredAt=inquiry.created_at,
                )
            )
        steps.append(
            JourneyMilestoneView(
                key="draft_booking",
                state="completed",
                occurredAt=booking.created_at,
            )
        )
        if booking.confirmed_at is not None:
            steps.append(
                JourneyMilestoneView(
                    key="confirmed_booking",
                    state="completed",
                    occurredAt=booking.confirmed_at,
                )
            )
        steps.append(
            JourneyMilestoneView(
                key="cancelled",
                state="cancelled",
                occurredAt=booking.cancelled_at or booking.updated_at,
            )
        )
        return "cancelled", steps

    all_sessions_completed = bool(sessions) and all(s.status == "completed" for s in sessions)
    any_session_completed = any(s.status == "completed" for s in sessions)
    any_session_confirmed = any(s.status in ("confirmed", "completed") for s in sessions)
    session_completed = all_sessions_completed or (
        any_session_completed and job is not None
    )

    is_confirmed_or_beyond = booking.status in (
        ServiceBookingStatus.CONFIRMED.value,
        ServiceBookingStatus.IN_PRODUCTION.value,
        ServiceBookingStatus.COMPLETED.value,
    )
    job_status = job.status if job is not None else None
    has_authorized_album = album_availability in ("ready", "delivered")
    is_delivered = (
        job_status == PhotoProductionStatus.DELIVERED.value
        or (
            booking.status == ServiceBookingStatus.COMPLETED.value
            and album_availability == "delivered"
        )
    )
    # Never advertise review/favorite selection or album readiness before explicit album auth exists
    is_review_available = (
        job_status == PhotoProductionStatus.READY_FOR_REVIEW.value
        and has_authorized_album
    )
    is_album_ready = has_authorized_album and not is_review_available
    is_in_production = job is not None and job_status in (
        PhotoProductionStatus.NOT_STARTED.value,
        PhotoProductionStatus.IN_PROGRESS.value,
        PhotoProductionStatus.READY_FOR_REVIEW.value,
        PhotoProductionStatus.READY_FOR_DELIVERY.value,
    )

    if is_delivered:
        current_stage: JourneyStageCode = "delivered"
    elif is_album_ready:
        current_stage = "album_ready"
    elif is_review_available:
        current_stage = "customer_review_available"
    elif is_in_production:
        current_stage = "production_in_progress"
    elif session_completed:
        current_stage = "completed_session"
    elif is_confirmed_or_beyond and any_session_confirmed:
        current_stage = "scheduled_session"
    elif is_confirmed_or_beyond:
        current_stage = "confirmed_booking"
    else:
        current_stage = "draft_booking"

    # Build ordered real milestones (only include inquiry_received when an inquiry exists,
    # and customer_review_available when currently in review or reached).
    ordered_keys: list[tuple[JourneyStageCode, datetime | None]] = []
    if inquiry is not None:
        ordered_keys.append(("inquiry_received", inquiry.created_at))
    ordered_keys.append(("draft_booking", booking.created_at))
    ordered_keys.append(("confirmed_booking", booking.confirmed_at))
    first_sched_time = (
        sessions[0].starts_at if (is_confirmed_or_beyond and sessions) else None
    )
    ordered_keys.append(("scheduled_session", first_sched_time))
    ordered_keys.append(
        ("completed_session", booking.updated_at if session_completed else None)
    )
    ordered_keys.append(
        ("production_in_progress", job.created_at if job is not None else None)
    )
    if is_review_available:
        ordered_keys.append(
            ("customer_review_available", job.updated_at if job is not None else None)
        )
    ordered_keys.append(
        ("album_ready", album_published_at if is_album_ready else None)
    )
    ordered_keys.append(
        ("delivered", (job.delivered_at if job else None) or booking.completed_at)
    )

    stage_order = [k for k, _ in ordered_keys]
    current_idx = stage_order.index(current_stage)

    timeline: list[JourneyMilestoneView] = []
    for idx, (k, ts) in enumerate(ordered_keys):
        if idx < current_idx:
            st: Literal["completed", "current", "upcoming", "cancelled"] = "completed"
        elif idx == current_idx:
            st = "completed" if current_stage == "delivered" else "current"
        else:
            st = "upcoming"
        timeline.append(
            JourneyMilestoneView(
                key=k,
                state=st,
                occurredAt=ts if st != "upcoming" else None,
            )
        )

    return current_stage, timeline


def get_customer_journey_overview(
    db: Session,
    *,
    grant: CustomerJourneyAccessGrant,
    client_ip: str | None,
) -> CustomerJourneyOverviewResponse:
    """Project the strict allowlisted customer journey view for an authorized grant."""
    booking = db.scalar(
        select(StudioServiceBooking).where(
            StudioServiceBooking.tenant_id == grant.tenant_id,
            StudioServiceBooking.id == grant.service_booking_id,
        )
    )
    if booking is None:
        raise JourneyAccessDeniedError()

    customer = db.scalar(
        select(Customer).where(
            Customer.tenant_id == grant.tenant_id,
            Customer.id == booking.customer_id,
        )
    )
    greeting_name = customer.full_name.strip() if customer and customer.full_name else "Quý khách"

    branding = get_tenant_branding_by_id(db, grant.tenant_id)
    studio = _build_studio_contact(
        db,
        tenant_id=grant.tenant_id,
        fallback_studio_name=branding.studio_name,
    )

    # Check if an online booking inquiry originated this service booking
    inquiry = db.scalar(
        select(PublicBookingInquiry).where(
            PublicBookingInquiry.tenant_id == grant.tenant_id,
            PublicBookingInquiry.linked_service_booking_id == booking.id,
        )
    )

    # Load ONLY current authorized sessions (excludes superseded historical sessions)
    session_links = list(
        db.scalars(
            select(StudioServiceBookingSession)
            .where(
                StudioServiceBookingSession.tenant_id == grant.tenant_id,
                StudioServiceBookingSession.service_booking_id == booking.id,
                StudioServiceBookingSession.is_current.is_(True),
            )
            .order_by(StudioServiceBookingSession.session_sequence.asc())
        )
    )

    sb_ids = [sl.studio_booking_id for sl in session_links]
    studio_bookings_by_id: dict[UUID, StudioBooking] = {}
    locations_by_id: dict[UUID, StudioLocation] = {}
    if sb_ids:
        sbs = list(
            db.scalars(
                select(StudioBooking).where(
                    StudioBooking.tenant_id == grant.tenant_id,
                    StudioBooking.id.in_(sb_ids),
                )
            )
        )
        studio_bookings_by_id = {sb.id: sb for sb in sbs}
        loc_ids = {sb.location_id for sb in sbs if sb.location_id is not None}
        if loc_ids:
            locs = list(
                db.scalars(
                    select(StudioLocation).where(
                        StudioLocation.tenant_id == grant.tenant_id,
                        StudioLocation.id.in_(loc_ids),
                    )
                )
            )
            locations_by_id = {loc.id: loc for loc in locs}

    session_views: list[JourneySessionView] = []
    for sl in session_links:
        sb = studio_bookings_by_id.get(sl.studio_booking_id)
        if sb is None:
            continue
        loc = locations_by_id.get(sb.location_id) if sb.location_id else None
        was_resched = sl.rescheduled_from_session_id is not None
        session_views.append(
            JourneySessionView(
                sessionSequence=sl.session_sequence,
                startsAt=sb.starts_at,
                endsAt=sb.ends_at,
                timezone=sb.studio_timezone,
                status=sb.status,  # type: ignore[arg-type]
                locationName=loc.name if loc else studio.display_name,
                locationAddress=(loc.address if loc and loc.address else studio.business_address),
                wasRescheduled=was_resched,
                rescheduledAt=sl.created_at if was_resched else None,
            )
        )

    # Load linked PhotoProductionJob (real status only; never expose internal notes/tasks)
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == grant.tenant_id,
            PhotoProductionJob.service_booking_id == booking.id,
        )
    )
    production_view = JourneyProductionView(
        hasJob=job is not None,
        status=job.status if job is not None else None,  # type: ignore[arg-type]
        updatedAt=job.updated_at if job is not None else None,
        deliveredAt=job.delivered_at if job is not None else None,
    )

    # Strictly check explicitly linked album + published status + explicit per-journey album auth
    album_availability, album, active_album_grant = _resolve_linked_album_and_active_grant(
        db, tenant_id=grant.tenant_id, journey_grant=grant, job=job
    )
    album_views: list[JourneyAlbumSummaryView] = []
    if album is not None and active_album_grant is not None and album_availability in (
        "ready",
        "delivered",
    ):
        photo_count = int(
            db.scalar(
                select(func.count(PhotoAsset.id)).where(
                    PhotoAsset.tenant_id == grant.tenant_id,
                    PhotoAsset.album_id == album.id,
                    PhotoAsset.is_customer_visible.is_(True),
                )
            )
            or 0
        )
        fav_count = int(
            db.scalar(
                select(func.count(PhotoAssetSelection.id)).where(
                    PhotoAssetSelection.tenant_id == grant.tenant_id,
                    PhotoAssetSelection.album_id == album.id,
                    PhotoAssetSelection.access_token_id == active_album_grant.id,
                    PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
                )
            )
            or 0
        )
        cover_url = (
            f"/api/v1/portal/journey/{grant.id}/albums/{album.id}/cover"
            if photo_count > 0
            else None
        )
        album_views.append(
            JourneyAlbumSummaryView(
                albumId=album.id,
                title=album.title,
                description=album.description,
                publishedAt=album.published_at,
                photoCount=photo_count,
                favoriteCount=fav_count,
                allowDownload=bool(
                    album.allow_full_res_download and active_album_grant.allow_download
                ),
                accessState="delivered" if album_availability == "delivered" else "ready",
                coverThumbnailUrl=cover_url,
            )
        )

    journey_stage, timeline = _project_journey_stage_and_timeline(
        booking=booking,
        inquiry=inquiry,
        sessions=session_views,
        job=job,
        album_availability=album_availability,
        album_published_at=album.published_at if album else None,
    )

    grant.last_accessed_at = datetime.now(UTC)
    record_journey_event(
        db,
        tenant_id=grant.tenant_id,
        service_booking_id=booking.id,
        grant_id=grant.id,
        event_type=JourneyEventType.JOURNEY_VIEWED,
        actor_type=JourneyActorType.CUSTOMER,
        client_ip=client_ip,
    )
    db.commit()

    pkg_version = db.scalar(
        select(StudioServicePackageVersion).where(
            StudioServicePackageVersion.tenant_id == grant.tenant_id,
            StudioServicePackageVersion.id == booking.package_version_id,
        )
    )
    pkg_items = list(
        db.scalars(
            select(StudioServicePackageItem)
            .where(
                StudioServicePackageItem.tenant_id == grant.tenant_id,
                StudioServicePackageItem.package_version_id == booking.package_version_id,
            )
            .order_by(StudioServicePackageItem.created_at.asc())
        )
    )

    return CustomerJourneyOverviewResponse(
        journeyId=grant.id,
        expiresAt=grant.expires_at,
        branding=branding,
        studio=studio,
        customer=JourneyCustomerGreetingView(greetingName=greeting_name),
        booking=JourneyBookingView(
            bookingCode=booking.booking_code,
            status=booking.status,  # type: ignore[arg-type]
            createdAt=booking.created_at,
            confirmedAt=booking.confirmed_at,
            cancelledAt=booking.cancelled_at,
            completedAt=booking.completed_at,
            hasInquiryOrigin=inquiry is not None,
            inquiryCode=inquiry.inquiry_code if inquiry else None,
            inquiryCreatedAt=inquiry.created_at if inquiry else None,
            preparationInstructions=booking.customer_preparation_notes,
        ),
        packageSummary=_build_package_summary(
            booking.package_snapshot_json or {},
            package_version=pkg_version,
            package_items=pkg_items,
        ),
        sessions=session_views,
        production=production_view,
        journeyStage=journey_stage,
        timeline=timeline,
        albumAvailability=album_availability,
        albums=album_views,
    )


def open_journey_linked_album_session(
    db: Session,
    *,
    grant: CustomerJourneyAccessGrant,
    album_id: UUID,
    settings: Settings,
    client_ip: str | None,
) -> tuple[str, UUID, int, bool]:
    """Bridge an authorized journey session to an explicitly linked & authorized photo album.

    Never exposes albums solely by customer_id, never bypasses album publication or revocation.
    """
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == grant.tenant_id,
            PhotoProductionJob.service_booking_id == grant.service_booking_id,
        )
    )
    if job is None or job.photo_album_id != album_id:
        raise PortalAccessDeniedError()

    availability, album, active_album_grant = _resolve_linked_album_and_active_grant(
        db, tenant_id=grant.tenant_id, journey_grant=grant, job=job
    )
    if (
        album is None
        or active_album_grant is None
        or availability not in ("ready", "delivered")
    ):
        raise PortalAccessDeniedError()

    portal_jwt, resolved_album_id, ttl, allow_download = issue_portal_session_for_active_grant(
        db,
        tenant_id=grant.tenant_id,
        album_id=album.id,
        grant_id=active_album_grant.id,
        settings=settings,
        client_ip=client_ip,
        max_session_expires_at=grant.expires_at,
    )
    record_journey_event(
        db,
        tenant_id=grant.tenant_id,
        service_booking_id=grant.service_booking_id,
        grant_id=grant.id,
        event_type=JourneyEventType.ALBUM_BRIDGE_ISSUED,
        actor_type=JourneyActorType.CUSTOMER,
        client_ip=client_ip,
        details=f"Bridged to authorized album {album.id}",
    )
    db.commit()
    return portal_jwt, resolved_album_id, ttl, allow_download


def stream_journey_album_cover_thumbnail(
    db: Session,
    *,
    grant: CustomerJourneyAccessGrant,
    album_id: UUID,
    storage: PhotoStorageAdapter,
) -> tuple[bytes, str]:
    """Stream EXIF-stripped thumbnail bytes for an authorized linked album cover."""
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == grant.tenant_id,
            PhotoProductionJob.service_booking_id == grant.service_booking_id,
        )
    )
    if job is None or job.photo_album_id != album_id:
        raise PortalAccessDeniedError()

    availability, album, active_album_grant = _resolve_linked_album_and_active_grant(
        db, tenant_id=grant.tenant_id, journey_grant=grant, job=job
    )
    if (
        album is None
        or active_album_grant is None
        or availability not in ("ready", "delivered")
    ):
        raise PortalAccessDeniedError()

    asset: PhotoAsset | None = None
    if album.cover_asset_id is not None:
        asset = db.scalar(
            select(PhotoAsset).where(
                PhotoAsset.tenant_id == grant.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.id == album.cover_asset_id,
                PhotoAsset.is_customer_visible.is_(True),
            )
        )
    if asset is None:
        asset = db.scalar(
            select(PhotoAsset)
            .where(
                PhotoAsset.tenant_id == grant.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.is_customer_visible.is_(True),
            )
            .order_by(PhotoAsset.sort_order.asc(), PhotoAsset.created_at.asc())
        )
    if asset is None:
        raise PortalAccessDeniedError()

    return storage.get_bytes(asset.thumbnail_storage_key), "image/jpeg"
