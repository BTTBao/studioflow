from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import InvalidStateTransitionError
from app.modules.analytics.schemas import (
    AnalyticsWindowMeta,
    AttentionItemDTO,
    NotificationHealthAnalyticsResponse,
    OperationsOverviewResponse,
    PaginatedAttentionItemsResponse,
    ProductionAnalyticsResponse,
    RentalHealthAnalyticsResponse,
    ResourceUtilizationRow,
    SchedulingAnalyticsResponse,
    StaffWorkloadRow,
)
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.notifications.models import (
    NotificationChannel,
    NotificationDelivery,
    NotificationOutboxEvent,
    OutboxEventStatus,
)
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAssetSelection,
    PhotoDeliveryEvent,
    PhotoDeliveryEventType,
    PhotoSelectionType,
)
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetOperationalBlock,
    AssetReservation,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalIncident,
    RentalIncidentAffectedReservation,
    RentalOrder,
    ReservationStatus,
)
from app.modules.scheduling.models import (
    StudioAssignmentStatus,
    StudioBooking,
    StudioBookingResourceAssignment,
    StudioBookingStatus,
    StudioResource,
    StudioResourceUnavailability,
    StudioUnavailabilityStatus,
)
from app.modules.studio_services.models import (
    PhotoProductionJob,
    PhotoProductionStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
)
from app.modules.tenancy.context import TenantContext

MAX_ANALYTICS_WINDOW_DAYS = 90
DEFAULT_TENANT_TIMEZONE = "Asia/Ho_Chi_Minh"
FINANCIAL_DISCLAIMER = (
    "Operational metrics only. StudioFlow does not report verified revenue or profit from "
    "unverified manual financial recordings or package reference prices."
)
UTILIZATION_FORMULA = (
    "clipped_active_or_completed_booked_minutes / (window_days * working_hours_per_day * 60); "
    "draft and cancelled bookings are strictly excluded."
)


def resolve_analytics_window(
    *,
    start_date: date | None,
    end_date: date | None,
    timezone_name: str = DEFAULT_TENANT_TIMEZONE,
    working_hours_per_day: int = 8,
) -> AnalyticsWindowMeta:
    """Validate bounded reporting window (<= 90 days) and tenant IANA timezone."""
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise InvalidStateTransitionError(
            f"Unsupported IANA timezone '{timezone_name}'."
        ) from exc

    now_local = datetime.now(tz).date()
    resolved_start = start_date or (now_local - timedelta(days=13))
    resolved_end = end_date or (now_local + timedelta(days=14))

    if resolved_end < resolved_start:
        raise InvalidStateTransitionError("endDate must be on or after startDate.")

    span_days = (resolved_end - resolved_start).days + 1
    if span_days > MAX_ANALYTICS_WINDOW_DAYS:
        raise InvalidStateTransitionError(
            f"Reporting window cannot exceed {MAX_ANALYTICS_WINDOW_DAYS} days "
            f"(requested {span_days} days)."
        )

    start_local_dt = datetime.combine(resolved_start, time.min, tzinfo=tz)
    end_local_dt = datetime.combine(resolved_end + timedelta(days=1), time.min, tzinfo=tz)
    return AnalyticsWindowMeta(
        start_date=resolved_start,
        end_date=resolved_end,
        timezone=timezone_name,
        window_start_utc=start_local_dt.astimezone(UTC),
        window_end_utc=end_local_dt.astimezone(UTC),
        working_hours_per_day=working_hours_per_day,
        utilization_formula=UTILIZATION_FORMULA,
        financial_disclaimer=FINANCIAL_DISCLAIMER,
    )


def _merge_and_sum_minutes(intervals: list[tuple[datetime, datetime]]) -> int:
    """Merge any overlapping intervals defensively and return exact non-negative minutes."""
    valid = sorted((s, e) for s, e in intervals if e > s)
    if not valid:
        return 0
    merged: list[tuple[datetime, datetime]] = [valid[0]]
    for s, e in valid[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))
    total_seconds = sum((e - s).total_seconds() for s, e in merged)
    return round(total_seconds / 60.0)


def get_scheduling_analytics(
    db: Session,
    ctx: TenantContext,
    *,
    meta: AnalyticsWindowMeta,
    resource_type: str | None = None,
) -> SchedulingAnalyticsResponse:
    now = datetime.now(UTC)
    w_start = meta.window_start_utc
    w_end = meta.window_end_utc
    window_days = (meta.end_date - meta.start_date).days + 1
    denom_minutes = max(1, window_days * meta.working_hours_per_day * 60)

    # Studio sessions overlapping [w_start, w_end) grouped by status
    session_counts = {
        status_val: int(cnt)
        for status_val, cnt in db.execute(
            select(StudioBooking.status, func.count(StudioBooking.id))
            .where(
                StudioBooking.tenant_id == ctx.tenant_id,
                StudioBooking.starts_at < w_end,
                StudioBooking.ends_at > w_start,
            )
            .group_by(StudioBooking.status)
        ).all()
    }

    # Distinct service bookings overlapping window (multi-session bookings counted ONCE!)
    distinct_svc_rows = list(
        db.execute(
            select(StudioServiceBooking.id, StudioServiceBooking.status)
            .join(
                StudioServiceBookingSession,
                (StudioServiceBookingSession.tenant_id == StudioServiceBooking.tenant_id)
                & (StudioServiceBookingSession.service_booking_id == StudioServiceBooking.id),
            )
            .join(
                StudioBooking,
                (StudioBooking.tenant_id == StudioServiceBookingSession.tenant_id)
                & (StudioBooking.id == StudioServiceBookingSession.studio_booking_id),
            )
            .where(
                StudioServiceBooking.tenant_id == ctx.tenant_id,
                StudioServiceBookingSession.is_current.is_(True),
                StudioBooking.starts_at < w_end,
                StudioBooking.ends_at > w_start,
            )
            .distinct()
        ).all()
    )
    svc_by_status: dict[str, int] = {}
    for _, st in distinct_svc_rows:
        svc_by_status[st] = svc_by_status.get(st, 0) + 1

    upcoming_7d = int(
        db.scalar(
            select(func.count(StudioBooking.id)).where(
                StudioBooking.tenant_id == ctx.tenant_id,
                StudioBooking.status == StudioBookingStatus.CONFIRMED.value,
                StudioBooking.starts_at >= now,
                StudioBooking.starts_at < now + timedelta(days=7),
            )
        )
        or 0
    )

    res_stmt = select(StudioResource).where(StudioResource.tenant_id == ctx.tenant_id)
    if resource_type:
        res_stmt = res_stmt.where(StudioResource.resource_type == resource_type)
    resources = list(db.scalars(res_stmt.order_by(StudioResource.code.asc())).all())
    res_ids = [r.id for r in resources]

    # Active or completed assignments ONLY (strictly excludes draft & released/cancelled)
    assigns_by_res: dict[UUID, list[tuple[datetime, datetime, UUID]]] = {
        r.id: [] for r in resources
    }
    if res_ids:
        assign_rows = list(
            db.execute(
                select(
                    StudioBookingResourceAssignment.resource_id,
                    StudioBookingResourceAssignment.starts_at,
                    StudioBookingResourceAssignment.ends_at,
                    StudioBookingResourceAssignment.booking_id,
                )
                .join(
                    StudioBooking,
                    (StudioBooking.tenant_id == StudioBookingResourceAssignment.tenant_id)
                    & (StudioBooking.id == StudioBookingResourceAssignment.booking_id),
                )
                .where(
                    StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                    StudioBookingResourceAssignment.resource_id.in_(res_ids),
                    StudioBookingResourceAssignment.status.in_(
                        [
                            StudioAssignmentStatus.ACTIVE.value,
                            StudioAssignmentStatus.COMPLETED.value,
                        ]
                    ),
                    StudioBooking.status.in_(
                        [
                            StudioBookingStatus.CONFIRMED.value,
                            StudioBookingStatus.COMPLETED.value,
                        ]
                    ),
                    StudioBookingResourceAssignment.starts_at < w_end,
                    StudioBookingResourceAssignment.ends_at > w_start,
                )
            ).all()
        )
        for rid, s_at, e_at, bid in assign_rows:
            assigns_by_res[rid].append((s_at, e_at, bid))

    # Active unavailability blocks overlapping window & conflicts with active assignments
    unavail_by_res: dict[UUID, list[tuple[datetime, datetime]]] = {r.id: [] for r in resources}
    if res_ids:
        unavail_rows = list(
            db.execute(
                select(
                    StudioResourceUnavailability.resource_id,
                    StudioResourceUnavailability.starts_at,
                    StudioResourceUnavailability.ends_at,
                ).where(
                    StudioResourceUnavailability.tenant_id == ctx.tenant_id,
                    StudioResourceUnavailability.resource_id.in_(res_ids),
                    StudioResourceUnavailability.status == StudioUnavailabilityStatus.ACTIVE.value,
                    StudioResourceUnavailability.starts_at < w_end,
                    StudioResourceUnavailability.ends_at > w_start,
                )
            ).all()
        )
        for rid, s_at, e_at in unavail_rows:
            unavail_by_res[rid].append((s_at, e_at))

    total_conflicts = 0
    util_rows: list[ResourceUtilizationRow] = []
    for r in resources:
        r_assigns = assigns_by_res[r.id]
        clipped = [(max(s, w_start), min(e, w_end)) for s, e, _ in r_assigns]
        booked_mins = _merge_and_sum_minutes(clipped)
        distinct_bookings = {bid for _, _, bid in r_assigns}

        r_unavails = unavail_by_res[r.id]
        conflict_bookings: set[UUID] = set()
        for us, ue in r_unavails:
            for s, e, bid in r_assigns:
                if s < ue and e > us:
                    conflict_bookings.add(bid)
        total_conflicts += len(conflict_bookings)

        util_rate = round(min(1.0, booked_mins / denom_minutes), 4)
        util_rows.append(
            ResourceUtilizationRow(
                resource_id=r.id,
                resource_code=r.code,
                resource_name=r.name,
                resource_type=r.resource_type,
                is_active=r.is_active,
                confirmed_session_count=len(distinct_bookings),
                booked_minutes=booked_mins,
                available_denominator_minutes=denom_minutes,
                utilization_rate=util_rate,
                active_unavailability_count=len(r_unavails),
                affected_booking_conflict_count=len(conflict_bookings),
            )
        )

    return SchedulingAnalyticsResponse(
        meta=meta,
        studio_sessions_by_status=session_counts,
        distinct_service_bookings_count=len(distinct_svc_rows),
        distinct_service_bookings_by_status=svc_by_status,
        upcoming_confirmed_next_7d=upcoming_7d,
        unavailability_conflict_count=total_conflicts,
        resources=util_rows,
    )


def get_production_analytics(
    db: Session,
    ctx: TenantContext,
    *,
    meta: AnalyticsWindowMeta,
) -> ProductionAnalyticsResponse:
    now = datetime.now(UTC)
    w_start = meta.window_start_utc
    w_end = meta.window_end_utc

    jobs_by_status = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(PhotoProductionJob.status, func.count(PhotoProductionJob.id))
            .where(PhotoProductionJob.tenant_id == ctx.tenant_id)
            .group_by(PhotoProductionJob.status)
        ).all()
    }
    active_jobs = sum(
        cnt
        for st, cnt in jobs_by_status.items()
        if st != PhotoProductionStatus.DELIVERED.value
    )
    waiting_delivery = jobs_by_status.get(PhotoProductionStatus.READY_FOR_DELIVERY.value, 0)

    # Turnaround time ONLY for jobs actually delivered within [w_start, w_end); null if none!
    delivered_rows = list(
        db.execute(
            select(PhotoProductionJob.created_at, PhotoProductionJob.delivered_at).where(
                PhotoProductionJob.tenant_id == ctx.tenant_id,
                PhotoProductionJob.status == PhotoProductionStatus.DELIVERED.value,
                PhotoProductionJob.delivered_at.is_not(None),
                PhotoProductionJob.delivered_at >= w_start,
                PhotoProductionJob.delivered_at < w_end,
            )
        ).all()
    )
    turnaround_hours_list = [
        max(0.0, (d_at - c_at).total_seconds() / 3600.0)
        for c_at, d_at in delivered_rows
        if c_at is not None and d_at is not None
    ]
    avg_turnaround: float | None = (
        round(sum(turnaround_hours_list) / len(turnaround_hours_list), 2)
        if turnaround_hours_list
        else None
    )

    albums_by_status = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(PhotoAlbum.status, func.count(PhotoAlbum.id))
            .where(PhotoAlbum.tenant_id == ctx.tenant_id)
            .group_by(PhotoAlbum.status)
        ).all()
    }
    active_grants = int(
        db.scalar(
            select(func.count(PhotoAlbumAccessToken.id)).where(
                PhotoAlbumAccessToken.tenant_id == ctx.tenant_id,
                PhotoAlbumAccessToken.revoked_at.is_(None),
                PhotoAlbumAccessToken.expires_at > now,
            )
        )
        or 0
    )
    downloads_in_window = int(
        db.scalar(
            select(func.count(PhotoDeliveryEvent.id)).where(
                PhotoDeliveryEvent.tenant_id == ctx.tenant_id,
                PhotoDeliveryEvent.event_type.in_(
                    [
                        PhotoDeliveryEventType.ASSET_DOWNLOADED.value,
                        PhotoDeliveryEventType.ZIP_DOWNLOADED.value,
                    ]
                ),
                PhotoDeliveryEvent.occurred_at >= w_start,
                PhotoDeliveryEvent.occurred_at < w_end,
            )
        )
        or 0
    )
    favorites_total = int(
        db.scalar(
            select(func.count(PhotoAssetSelection.id)).where(
                PhotoAssetSelection.tenant_id == ctx.tenant_id,
                PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
            )
        )
        or 0
    )

    # Per-staff workload (including Unassigned)
    workload_raw = list(
        db.execute(
            select(
                PhotoProductionJob.assigned_staff_user_id,
                PhotoProductionJob.status,
                func.count(PhotoProductionJob.id),
            )
            .where(PhotoProductionJob.tenant_id == ctx.tenant_id)
            .group_by(PhotoProductionJob.assigned_staff_user_id, PhotoProductionJob.status)
        ).all()
    )
    staff_ids = {uid for uid, _, _ in workload_raw if uid is not None}
    staff_names: dict[UUID, str] = {}
    if staff_ids:
        for uid, fname in db.execute(
            select(User.id, User.full_name).where(User.id.in_(staff_ids))
        ).all():
            staff_names[uid] = fname

    agg: dict[UUID | None, list[int]] = {}
    for uid, st, cnt in workload_raw:
        entry = agg.setdefault(uid, [0, 0])
        if st == PhotoProductionStatus.DELIVERED.value:
            entry[1] += int(cnt)
        else:
            entry[0] += int(cnt)

    staff_rows = [
        StaffWorkloadRow(
            staff_user_id=uid,
            staff_name=staff_names.get(uid, "Unassigned") if uid is not None else "Unassigned",
            active_jobs_count=counts[0],
            delivered_jobs_count=counts[1],
        )
        for uid, counts in sorted(
            agg.items(),
            key=lambda kv: (-kv[1][0], str(kv[0] or "")),
        )
    ]

    return ProductionAnalyticsResponse(
        meta=meta,
        jobs_by_status=jobs_by_status,
        active_jobs_count=active_jobs,
        waiting_for_delivery_count=waiting_delivery,
        delivered_in_window_count=len(delivered_rows),
        average_turnaround_hours=avg_turnaround,
        turnaround_sample_size=len(turnaround_hours_list),
        albums_by_status=albums_by_status,
        active_access_grants_count=active_grants,
        portal_downloads_in_window=downloads_in_window,
        customer_favorites_total=favorites_total,
        staff_workload=staff_rows,
    )


def get_rental_health_analytics(
    db: Session,
    ctx: TenantContext,
    *,
    meta: AnalyticsWindowMeta,
) -> RentalHealthAnalyticsResponse:
    now = datetime.now(UTC)

    by_custody = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(RentalAsset.custody_status, func.count(RentalAsset.id))
            .where(RentalAsset.tenant_id == ctx.tenant_id)
            .group_by(RentalAsset.custody_status)
        ).all()
    }
    by_lifecycle = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(RentalAsset.lifecycle_status, func.count(RentalAsset.id))
            .where(RentalAsset.tenant_id == ctx.tenant_id)
            .group_by(RentalAsset.lifecycle_status)
        ).all()
    }
    orders_by_status = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(RentalOrder.status, func.count(RentalOrder.id))
            .where(RentalOrder.tenant_id == ctx.tenant_id)
            .group_by(RentalOrder.status)
        ).all()
    }

    # Overdue customer returns: asset physically with_customer whose active reservation ended < now
    overdue_count = int(
        db.scalar(
            select(func.count(func.distinct(RentalAsset.id)))
            .join(
                AssetReservation,
                (AssetReservation.tenant_id == RentalAsset.tenant_id)
                & (AssetReservation.asset_id == RentalAsset.id),
            )
            .where(
                RentalAsset.tenant_id == ctx.tenant_id,
                RentalAsset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.ends_at < now,
            )
        )
        or 0
    )

    open_blocking_incidents = int(
        db.scalar(
            select(func.count(RentalIncident.id)).where(
                RentalIncident.tenant_id == ctx.tenant_id,
                RentalIncident.status == IncidentStatus.OPEN.value,
                RentalIncident.incident_type.in_(
                    [
                        IncidentType.DAMAGE.value,
                        IncidentType.LOST_ASSET.value,
                        IncidentType.MAINTENANCE_CONFLICT.value,
                    ]
                ),
            )
        )
        or 0
    )
    affected_future_res = int(
        db.scalar(
            select(func.count(func.distinct(RentalIncidentAffectedReservation.reservation_id)))
            .join(
                RentalIncident,
                (RentalIncident.tenant_id == RentalIncidentAffectedReservation.tenant_id)
                & (RentalIncident.id == RentalIncidentAffectedReservation.incident_id),
            )
            .where(
                RentalIncident.tenant_id == ctx.tenant_id,
                RentalIncident.status == IncidentStatus.OPEN.value,
            )
        )
        or 0
    )

    cleaning_blocks = int(
        db.scalar(
            select(func.count(AssetOperationalBlock.id)).where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
            )
        )
        or 0
    )
    maintenance_blocks = int(
        db.scalar(
            select(func.count(AssetOperationalBlock.id)).where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.block_type == OperationalBlockType.MAINTENANCE.value,
            )
        )
        or 0
    )

    return RentalHealthAnalyticsResponse(
        meta=meta,
        assets_by_custody_status=by_custody,
        assets_by_lifecycle_status=by_lifecycle,
        orders_by_status=orders_by_status,
        overdue_returns_count=overdue_count,
        open_blocking_incidents_count=open_blocking_incidents,
        affected_future_reservations_count=affected_future_res,
        active_cleaning_blocks_count=cleaning_blocks,
        active_maintenance_blocks_count=maintenance_blocks,
    )


def get_notification_health_analytics(
    db: Session,
    ctx: TenantContext,
    *,
    meta: AnalyticsWindowMeta,
) -> NotificationHealthAnalyticsResponse:
    outbox_by_status = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(NotificationOutboxEvent.status, func.count(NotificationOutboxEvent.id))
            .where(NotificationOutboxEvent.tenant_id == ctx.tenant_id)
            .group_by(NotificationOutboxEvent.status)
        ).all()
    }
    deliv_by_status = {
        st: int(cnt)
        for st, cnt in db.execute(
            select(NotificationDelivery.status, func.count(NotificationDelivery.id))
            .where(NotificationDelivery.tenant_id == ctx.tenant_id)
            .group_by(NotificationDelivery.status)
        ).all()
    }
    deliv_by_channel = {
        ch: int(cnt)
        for ch, cnt in db.execute(
            select(NotificationDelivery.channel, func.count(NotificationDelivery.id))
            .where(NotificationDelivery.tenant_id == ctx.tenant_id)
            .group_by(NotificationDelivery.channel)
        ).all()
    }
    unread_in_app = int(
        db.scalar(
            select(func.count(NotificationDelivery.id)).where(
                NotificationDelivery.tenant_id == ctx.tenant_id,
                NotificationDelivery.channel == NotificationChannel.IN_APP.value,
                NotificationDelivery.is_read.is_(False),
            )
        )
        or 0
    )

    return NotificationHealthAnalyticsResponse(
        meta=meta,
        outbox_by_status=outbox_by_status,
        deliveries_by_status=deliv_by_status,
        deliveries_by_channel=deliv_by_channel,
        unread_in_app_count=unread_in_app,
        dead_letter_count=outbox_by_status.get(OutboxEventStatus.DEAD_LETTER.value, 0),
    )


def _format_local_dt(dt: datetime, tz_name: str = DEFAULT_TENANT_TIMEZONE) -> str:
    local = dt.astimezone(ZoneInfo(tz_name))
    return local.strftime("%d/%m/%Y %H:%M (+07:00)")


def list_attention_items(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedAttentionItemsResponse:
    now = datetime.now(UTC)
    items: list[AttentionItemDTO] = []

    # 1. Overdue rental returns
    overdue_assets = list(
        db.execute(
            select(RentalAsset.id, RentalAsset.asset_code, func.max(AssetReservation.ends_at))
            .join(
                AssetReservation,
                (AssetReservation.tenant_id == RentalAsset.tenant_id)
                & (AssetReservation.asset_id == RentalAsset.id),
            )
            .where(
                RentalAsset.tenant_id == ctx.tenant_id,
                RentalAsset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.ends_at < now,
            )
            .group_by(RentalAsset.id, RentalAsset.asset_code)
            .order_by(RentalAsset.asset_code.asc())
        ).all()
    )
    for aid, code, ended in overdue_assets:
        items.append(
            AttentionItemDTO(
                category="overdue_rental_return",
                severity="high",
                title=f"Overdue Return: {code}",
                detail=(
                    f"Asset {code} remains with customer past scheduled return "
                    f"({_format_local_dt(ended)})."
                ),
                target_tab="custody",
                entity_id=aid,
            )
        )

    # 2. Open blocking rental incidents (include human asset code)
    open_incidents = list(
        db.execute(
            select(RentalIncident, RentalAsset.asset_code)
            .join(
                RentalAsset,
                (RentalAsset.tenant_id == RentalIncident.tenant_id)
                & (RentalAsset.id == RentalIncident.asset_id),
            )
            .where(
                RentalIncident.tenant_id == ctx.tenant_id,
                RentalIncident.status == IncidentStatus.OPEN.value,
                RentalIncident.incident_type.in_(
                    [
                        IncidentType.DAMAGE.value,
                        IncidentType.LOST_ASSET.value,
                        IncidentType.MAINTENANCE_CONFLICT.value,
                    ]
                ),
            )
            .order_by(RentalIncident.created_at.desc())
            .limit(25)
        ).all()
    )
    for inc, asset_code in open_incidents:
        items.append(
            AttentionItemDTO(
                category="blocking_incident",
                severity="high",
                title=f"Open {inc.incident_type.replace('_', ' ').title()} Incident: {asset_code}",
                detail=inc.description[:140],
                target_tab="custody",
                entity_id=inc.id,
            )
        )

    # 3. Photo production jobs waiting for delivery (human booking code & customer name)
    ready_jobs = list(
        db.execute(
            select(PhotoProductionJob, StudioServiceBooking.booking_code, Customer.full_name)
            .join(
                StudioServiceBooking,
                (StudioServiceBooking.tenant_id == PhotoProductionJob.tenant_id)
                & (StudioServiceBooking.id == PhotoProductionJob.service_booking_id),
            )
            .join(
                Customer,
                (Customer.tenant_id == PhotoProductionJob.tenant_id)
                & (Customer.id == PhotoProductionJob.customer_id),
            )
            .where(
                PhotoProductionJob.tenant_id == ctx.tenant_id,
                PhotoProductionJob.status == PhotoProductionStatus.READY_FOR_DELIVERY.value,
            )
            .order_by(PhotoProductionJob.updated_at.asc())
            .limit(25)
        ).all()
    )
    for job, booking_code, customer_name in ready_jobs:
        items.append(
            AttentionItemDTO(
                category="production_waiting_delivery",
                severity="medium",
                title=f"Ready for Delivery: {booking_code}",
                detail=(
                    f"{customer_name} — {job.edited_photos_completed_count}/"
                    f"{job.required_edited_photos_count} edited photos ready."
                ),
                target_tab="production",
                entity_id=job.id,
            )
        )

    # 4. Dead-letter notifications
    dead_notifs = list(
        db.scalars(
            select(NotificationOutboxEvent)
            .where(
                NotificationOutboxEvent.tenant_id == ctx.tenant_id,
                NotificationOutboxEvent.status == OutboxEventStatus.DEAD_LETTER.value,
            )
            .order_by(NotificationOutboxEvent.updated_at.desc())
            .limit(25)
        ).all()
    )
    for ev in dead_notifs:
        items.append(
            AttentionItemDTO(
                category="notification_dead_letter",
                severity="medium",
                title=f"Failed Notification: {ev.event_type}",
                detail=ev.last_error or "Notification exhausted retry attempts.",
                target_tab="notifications",
                entity_id=ev.id,
            )
        )

    total = len(items)
    sliced = items[offset : offset + limit]
    return PaginatedAttentionItemsResponse(
        items=sliced,
        total=total,
        limit=limit,
        offset=offset,
    )


def get_operations_overview(
    db: Session,
    ctx: TenantContext,
    *,
    meta: AnalyticsWindowMeta,
    resource_type: str | None = None,
) -> OperationsOverviewResponse:
    sched = get_scheduling_analytics(db, ctx, meta=meta, resource_type=resource_type)
    prod = get_production_analytics(db, ctx, meta=meta)
    rental = get_rental_health_analytics(db, ctx, meta=meta)
    notif = get_notification_health_analytics(db, ctx, meta=meta)
    attention = list_attention_items(db, ctx, limit=10, offset=0)
    return OperationsOverviewResponse(
        meta=meta,
        scheduling=sched,
        production=prod,
        rental_health=rental,
        notification_health=notif,
        attention_items_preview=attention.items,
    )
