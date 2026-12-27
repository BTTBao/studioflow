from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import InvalidReservationRangeError
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.availability_schemas import (
    AssetCalendarRow,
    AvailabilityCalendarResponse,
    AvailabilityState,
    CalendarBlockItem,
    CalendarConflictItem,
    CalendarConflictType,
    CalendarIncidentSummary,
    CalendarReservationItem,
    CalendarTimelineEntry,
    CalendarTimelineSourceType,
    CustodyUnavailabilityInfo,
)
from app.modules.rental.models import (
    AssetConditionGrade,
    AssetCustodyEvent,
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    CustodyEventType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalIncident,
    RentalIncidentAffectedReservation,
    ReservationStatus,
)
from app.modules.tenancy.context import TenantContext

MAX_CALENDAR_WINDOW_DAYS = 93

_UNAVAILABLE_CUSTODY_STATUSES = frozenset(
    {
        AssetCustodyStatus.WITH_CUSTOMER.value,
        AssetCustodyStatus.IN_REPAIR.value,
        AssetCustodyStatus.LOST.value,
    }
)

_UNAVAILABLE_LIFECYCLE_STATUSES = frozenset(
    {
        AssetLifecycleStatus.CHECKED_OUT.value,
        AssetLifecycleStatus.DAMAGED.value,
        AssetLifecycleStatus.LOST.value,
        AssetLifecycleStatus.RETIRED.value,
    }
)

_CUSTODY_BLOCKING_INCIDENT_TYPES = frozenset(
    {
        IncidentType.DAMAGE.value,
        IncidentType.LOST_ASSET.value,
        IncidentType.LATE_RETURN.value,
    }
)


def intervals_overlap(
    start_a: datetime,
    end_a: datetime | None,
    start_b: datetime,
    end_b: datetime | None,
) -> bool:
    """Half-open interval [start, end) overlap check (None end means unbounded future)."""
    if end_a is not None and end_a <= start_b:
        return False
    return not (end_b is not None and end_b <= start_a)


def validate_calendar_window(starts_at: datetime, ends_at: datetime) -> None:
    if ends_at <= starts_at:
        raise InvalidReservationRangeError("endsAt must be strictly greater than startsAt.")
    if ends_at - starts_at > timedelta(days=MAX_CALENDAR_WINDOW_DAYS):
        raise InvalidReservationRangeError(
            f"Calendar query range cannot exceed {MAX_CALENDAR_WINDOW_DAYS} days."
        )


def _evaluate_custody_unavailability(
    *,
    asset: RentalAsset,
    open_incidents: list[RentalIncident],
    handover_reservation: AssetReservation | None,
    as_of: datetime,
) -> CustodyUnavailabilityInfo | None:
    reasons: list[str] = []
    open_incident_ids: list[UUID] = []
    is_overdue = False

    if asset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value:
        reasons.append("with_customer")
        if handover_reservation is not None and handover_reservation.ends_at <= as_of:
            is_overdue = True
            reasons.append("overdue_custody")
    elif asset.custody_status == AssetCustodyStatus.IN_REPAIR.value:
        reasons.append("in_repair")
    elif asset.custody_status == AssetCustodyStatus.LOST.value:
        reasons.append("lost")

    if asset.condition_grade == AssetConditionGrade.DAMAGED.value:
        reasons.append("damaged_condition")

    if asset.lifecycle_status == AssetLifecycleStatus.RETIRED.value:
        reasons.append("retired")
    elif asset.lifecycle_status == AssetLifecycleStatus.DAMAGED.value and (
        "damaged_condition" not in reasons
    ):
        reasons.append("damaged_lifecycle")
    elif asset.lifecycle_status == AssetLifecycleStatus.LOST.value and "lost" not in reasons:
        reasons.append("lost")

    for inc in open_incidents:
        if inc.incident_type in _CUSTODY_BLOCKING_INCIDENT_TYPES:
            open_incident_ids.append(inc.id)
            if inc.incident_type == IncidentType.LATE_RETURN.value:
                is_overdue = True
                if "overdue_custody" not in reasons:
                    reasons.append("overdue_custody")
            elif inc.incident_type == IncidentType.DAMAGE.value:
                if "open_damage_incident" not in reasons:
                    reasons.append("open_damage_incident")
            elif inc.incident_type == IncidentType.LOST_ASSET.value and (
                "open_lost_incident" not in reasons
            ):
                reasons.append("open_lost_incident")

    is_unavailable = (
        asset.custody_status in _UNAVAILABLE_CUSTODY_STATUSES
        or asset.lifecycle_status in _UNAVAILABLE_LIFECYCLE_STATUSES
        or asset.condition_grade == AssetConditionGrade.DAMAGED.value
        or bool(open_incident_ids)
    )
    if not is_unavailable:
        return None

    return CustodyUnavailabilityInfo(
        state=AvailabilityState.CUSTODY_UNAVAILABLE,
        custody_status=AssetCustodyStatus(asset.custody_status),
        lifecycle_status=AssetLifecycleStatus(asset.lifecycle_status),
        condition_grade=AssetConditionGrade(asset.condition_grade),
        is_overdue=is_overdue,
        known_end_at=None,
        reasons=reasons,
        open_incident_ids=open_incident_ids,
    )


def _append_conflict(
    conflicts: list[CalendarConflictItem],
    seen_conflicts: set[tuple[CalendarConflictType, UUID, UUID]],
    *,
    conflict_type: CalendarConflictType,
    affected_res_id: UUID,
    source_type: CalendarTimelineSourceType,
    source_id: UUID,
    severity: IncidentSeverity,
    summary: str,
) -> None:
    key = (conflict_type, affected_res_id, source_id)
    if key in seen_conflicts:
        return
    seen_conflicts.add(key)
    conflicts.append(
        CalendarConflictItem(
            conflict_type=conflict_type,
            affected_reservation_id=affected_res_id,
            source_type=source_type,
            source_id=source_id,
            severity=severity,
            summary=summary,
        )
    )


def get_availability_calendar(
    db: Session,
    ctx: TenantContext,
    *,
    starts_at: datetime,
    ends_at: datetime,
    asset_id: UUID | None = None,
    variant_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
    as_of: datetime | None = None,
) -> AvailabilityCalendarResponse:
    """Build a read-only tenant-scoped availability calendar distinguishing
    booked, custody_unavailable, cleaning, and maintenance states.

    Calendar results are informational; booking and handover mutations must
    still revalidate inside a database transaction.
    """
    ctx.require(PermissionCode.RENTAL_RESERVATION_READ)
    validate_calendar_window(starts_at, ends_at)
    now = as_of or datetime.now(UTC)

    base_stmt = select(RentalAsset).where(RentalAsset.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(RentalAsset.id)).where(RentalAsset.tenant_id == ctx.tenant_id)

    if asset_id is not None:
        base_stmt = base_stmt.where(RentalAsset.id == asset_id)
        count_stmt = count_stmt.where(RentalAsset.id == asset_id)
    if variant_id is not None:
        base_stmt = base_stmt.where(RentalAsset.variant_id == variant_id)
        count_stmt = count_stmt.where(RentalAsset.variant_id == variant_id)

    total = int(db.execute(count_stmt).scalar_one())
    assets = list(
        db.execute(
            base_stmt.order_by(RentalAsset.asset_code, RentalAsset.id).limit(limit).offset(offset)
        )
        .scalars()
        .all()
    )

    if not assets:
        return AvailabilityCalendarResponse(
            tenant_id=ctx.tenant_id,
            starts_at=starts_at,
            ends_at=ends_at,
            as_of=now,
            informational_only=True,
            total=total,
            limit=limit,
            offset=offset,
            items=[],
        )

    asset_ids = [a.id for a in assets]

    # 1. Active reservations overlapping [starts_at, ends_at)
    reservations = list(
        db.execute(
            select(AssetReservation)
            .where(
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.asset_id.in_(asset_ids),
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.starts_at < ends_at,
                AssetReservation.ends_at > starts_at,
            )
            .order_by(AssetReservation.starts_at, AssetReservation.id)
        )
        .scalars()
        .all()
    )
    res_by_asset: dict[UUID, list[AssetReservation]] = {aid: [] for aid in asset_ids}
    for res in reservations:
        res_by_asset[res.asset_id].append(res)

    # 2. Active operational blocks overlapping [starts_at, ends_at)
    blocks = list(
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id.in_(asset_ids),
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.starts_at < ends_at,
                AssetOperationalBlock.ends_at > starts_at,
            )
            .order_by(AssetOperationalBlock.starts_at, AssetOperationalBlock.id)
        )
        .scalars()
        .all()
    )
    blocks_by_asset: dict[UUID, list[AssetOperationalBlock]] = {aid: [] for aid in asset_ids}
    for blk in blocks:
        blocks_by_asset[blk.asset_id].append(blk)

    # 3. Open incidents for these assets (unbounded operational impact)
    open_incidents = list(
        db.execute(
            select(RentalIncident)
            .where(
                RentalIncident.tenant_id == ctx.tenant_id,
                RentalIncident.asset_id.in_(asset_ids),
                RentalIncident.status == IncidentStatus.OPEN.value,
            )
            .order_by(RentalIncident.reported_at, RentalIncident.id)
        )
        .scalars()
        .all()
    )
    inc_by_asset: dict[UUID, list[RentalIncident]] = {aid: [] for aid in asset_ids}
    inc_ids: list[UUID] = []
    for inc in open_incidents:
        inc_by_asset[inc.asset_id].append(inc)
        inc_ids.append(inc.id)

    affected_by_inc: dict[UUID, list[UUID]] = {iid: [] for iid in inc_ids}
    if inc_ids:
        links = db.execute(
            select(
                RentalIncidentAffectedReservation.incident_id,
                RentalIncidentAffectedReservation.reservation_id,
            ).where(
                RentalIncidentAffectedReservation.tenant_id == ctx.tenant_id,
                RentalIncidentAffectedReservation.incident_id.in_(inc_ids),
            )
        ).all()
        for inc_id, res_id in links:
            affected_by_inc[inc_id].append(res_id)

    # 4. Latest handover reservation for assets currently with_customer (for overdue check)
    with_customer_ids = [
        a.id for a in assets if a.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value
    ]
    handover_res_by_asset: dict[UUID, AssetReservation | None] = {aid: None for aid in asset_ids}
    if with_customer_ids:
        handover_events = list(
            db.execute(
                select(AssetCustodyEvent)
                .where(
                    AssetCustodyEvent.tenant_id == ctx.tenant_id,
                    AssetCustodyEvent.asset_id.in_(with_customer_ids),
                    AssetCustodyEvent.event_type == CustodyEventType.HANDOVER.value,
                )
                .order_by(AssetCustodyEvent.occurred_at.desc(), AssetCustodyEvent.id.desc())
            )
            .scalars()
            .all()
        )
        latest_res_id_by_asset: dict[UUID, UUID] = {}
        for ev in handover_events:
            if ev.asset_id not in latest_res_id_by_asset and ev.reservation_id is not None:
                latest_res_id_by_asset[ev.asset_id] = ev.reservation_id
        if latest_res_id_by_asset:
            fetched_res = list(
                db.execute(
                    select(AssetReservation).where(
                        AssetReservation.tenant_id == ctx.tenant_id,
                        AssetReservation.id.in_(list(latest_res_id_by_asset.values())),
                    )
                )
                .scalars()
                .all()
            )
            res_map = {r.id: r for r in fetched_res}
            for aid, rid in latest_res_id_by_asset.items():
                handover_res_by_asset[aid] = res_map.get(rid)

        # Fallback: if an asset is with_customer without a linked handover reservation,
        # inspect the most recent active reservation that started on or before as_of.
        missing_handover_assets = [
            aid for aid in with_customer_ids if handover_res_by_asset[aid] is None
        ]
        if missing_handover_assets:
            prior_res = list(
                db.execute(
                    select(AssetReservation)
                    .where(
                        AssetReservation.tenant_id == ctx.tenant_id,
                        AssetReservation.asset_id.in_(missing_handover_assets),
                        AssetReservation.status == ReservationStatus.ACTIVE.value,
                        AssetReservation.starts_at <= now,
                    )
                    .order_by(AssetReservation.ends_at.desc())
                )
                .scalars()
                .all()
            )
            for res in prior_res:
                if handover_res_by_asset[res.asset_id] is None:
                    handover_res_by_asset[res.asset_id] = res

    # 5. Assemble rows per asset
    rows: list[AssetCalendarRow] = []
    for asset in assets:
        asset_reservations = res_by_asset[asset.id]
        asset_blocks = blocks_by_asset[asset.id]
        asset_incidents = inc_by_asset[asset.id]
        handover_res = handover_res_by_asset[asset.id]

        custody_info = _evaluate_custody_unavailability(
            asset=asset,
            open_incidents=asset_incidents,
            handover_reservation=handover_res,
            as_of=now,
        )

        active_states: list[AvailabilityState] = []
        timeline: list[CalendarTimelineEntry] = []
        reservation_dtos: list[CalendarReservationItem] = []
        block_dtos: list[CalendarBlockItem] = []
        incident_dtos: list[CalendarIncidentSummary] = []
        conflicts: list[CalendarConflictItem] = []
        seen_conflicts: set[tuple[CalendarConflictType, UUID, UUID]] = set()

        if asset_reservations:
            active_states.append(AvailabilityState.BOOKED)
            for res in asset_reservations:
                reservation_dtos.append(
                    CalendarReservationItem(
                        id=res.id,
                        order_item_id=res.order_item_id,
                        starts_at=res.starts_at,
                        ends_at=res.ends_at,
                        status=ReservationStatus(res.status),
                        state=AvailabilityState.BOOKED,
                    )
                )
                timeline.append(
                    CalendarTimelineEntry(
                        state=AvailabilityState.BOOKED,
                        source_type=CalendarTimelineSourceType.RESERVATION,
                        source_id=res.id,
                        starts_at=res.starts_at,
                        ends_at=res.ends_at,
                        is_open_ended=False,
                        label="Active reservation",
                    )
                )

        if custody_info is not None:
            active_states.append(AvailabilityState.CUSTODY_UNAVAILABLE)
            custody_start = now
            if handover_res is not None and handover_res.starts_at < custody_start:
                custody_start = handover_res.starts_at
            for inc in asset_incidents:
                if (
                    inc.incident_type in _CUSTODY_BLOCKING_INCIDENT_TYPES
                    and inc.reported_at < custody_start
                ):
                    custody_start = inc.reported_at
            timeline.append(
                CalendarTimelineEntry(
                    state=AvailabilityState.CUSTODY_UNAVAILABLE,
                    source_type=CalendarTimelineSourceType.CUSTODY,
                    source_id=asset.id,
                    starts_at=custody_start,
                    ends_at=None,
                    is_open_ended=True,
                    label=(
                        "Overdue customer custody (no known return date)"
                        if custody_info.is_overdue
                        else f"Custody unavailable ({', '.join(custody_info.reasons)})"
                    ),
                )
            )

        has_cleaning_state = False
        has_maintenance_state = False
        for blk in asset_blocks:
            blk_state = (
                AvailabilityState.CLEANING
                if blk.block_type == OperationalBlockType.CLEANING.value
                else AvailabilityState.MAINTENANCE
            )
            if blk_state == AvailabilityState.CLEANING:
                has_cleaning_state = True
            else:
                has_maintenance_state = True

            block_dtos.append(
                CalendarBlockItem(
                    id=blk.id,
                    source_reservation_id=blk.source_reservation_id,
                    block_type=OperationalBlockType(blk.block_type),
                    state=blk_state,
                    status=OperationalBlockStatus(blk.status),
                    starts_at=blk.starts_at,
                    ends_at=blk.ends_at,
                    notes=blk.notes,
                )
            )
            timeline.append(
                CalendarTimelineEntry(
                    state=blk_state,
                    source_type=CalendarTimelineSourceType.OPERATIONAL_BLOCK,
                    source_id=blk.id,
                    starts_at=blk.starts_at,
                    ends_at=blk.ends_at,
                    is_open_ended=False,
                    label=(
                        "Cleaning buffer"
                        if blk_state == AvailabilityState.CLEANING
                        else "Maintenance block"
                    ),
                )
            )

            # Surface overlaps between operational blocks and active reservations
            for res in asset_reservations:
                if (
                    blk.block_type == OperationalBlockType.CLEANING.value
                    and blk.source_reservation_id == res.id
                ):
                    continue
                if intervals_overlap(blk.starts_at, blk.ends_at, res.starts_at, res.ends_at):
                    if blk.block_type == OperationalBlockType.MAINTENANCE.value:
                        _append_conflict(
                            conflicts,
                            seen_conflicts,
                            conflict_type=CalendarConflictType.MAINTENANCE_OVERLAP,
                            affected_res_id=res.id,
                            source_type=CalendarTimelineSourceType.OPERATIONAL_BLOCK,
                            source_id=blk.id,
                            severity=IncidentSeverity.HIGH,
                            summary="Active maintenance block overlaps reserved booking interval.",
                        )
                    else:
                        _append_conflict(
                            conflicts,
                            seen_conflicts,
                            conflict_type=CalendarConflictType.CLEANING_OVERLAP,
                            affected_res_id=res.id,
                            source_type=CalendarTimelineSourceType.OPERATIONAL_BLOCK,
                            source_id=blk.id,
                            severity=IncidentSeverity.MEDIUM,
                            summary="Active cleaning block overlaps another active reservation.",
                        )

        if has_cleaning_state:
            active_states.append(AvailabilityState.CLEANING)
        if has_maintenance_state:
            active_states.append(AvailabilityState.MAINTENANCE)

        # Open incidents & their affected reservations
        window_res_ids = {res.id for res in asset_reservations}
        for inc in asset_incidents:
            linked_ids = list(affected_by_inc.get(inc.id, []))
            # Also capture reservations in the queried window starting after incident report
            # for unbounded damage/lost incidents even if created after the incident was logged.
            dynamic_ids = set(linked_ids)
            if inc.incident_type in (
                IncidentType.DAMAGE.value,
                IncidentType.LOST_ASSET.value,
                IncidentType.LATE_RETURN.value,
            ):
                for res in asset_reservations:
                    if handover_res is not None and res.id == handover_res.id:
                        continue
                    if intervals_overlap(inc.reported_at, None, res.starts_at, res.ends_at):
                        dynamic_ids.add(res.id)

            sorted_affected = sorted(dynamic_ids)
            incident_dtos.append(
                CalendarIncidentSummary(
                    id=inc.id,
                    incident_type=IncidentType(inc.incident_type),
                    severity=IncidentSeverity(inc.severity),
                    status=IncidentStatus(inc.status),
                    description=inc.description,
                    reported_at=inc.reported_at,
                    affected_reservation_ids=sorted_affected,
                )
            )
            for rid in sorted_affected:
                if rid in window_res_ids or rid in linked_ids:
                    _append_conflict(
                        conflicts,
                        seen_conflicts,
                        conflict_type=CalendarConflictType.OPEN_INCIDENT_IMPACT,
                        affected_res_id=rid,
                        source_type=CalendarTimelineSourceType.INCIDENT,
                        source_id=inc.id,
                        severity=IncidentSeverity(inc.severity),
                        summary=f"Open {inc.incident_type} incident impacts reservation.",
                    )

        # Unbounded custody unavailability colliding with future reservations in window
        if custody_info is not None:
            for res in asset_reservations:
                if handover_res is not None and res.id == handover_res.id:
                    continue
                if res.ends_at > now:
                    _append_conflict(
                        conflicts,
                        seen_conflicts,
                        conflict_type=CalendarConflictType.CUSTODY_UNAVAILABLE_OVERLAP,
                        affected_res_id=res.id,
                        source_type=CalendarTimelineSourceType.CUSTODY,
                        source_id=asset.id,
                        severity=IncidentSeverity.HIGH,
                        summary=(
                            "Asset is still in overdue customer custody with no confirmed return."
                            if custody_info.is_overdue
                            else (
                                "Asset custody is currently unavailable "
                                f"({', '.join(custody_info.reasons)})."
                            )
                        ),
                    )

        timeline.sort(key=lambda entry: (entry.starts_at, entry.state.value, str(entry.source_id)))

        is_physically_available = (
            custody_info is None
            and asset.custody_status == AssetCustodyStatus.IN_STUDIO.value
            and asset.lifecycle_status
            in (AssetLifecycleStatus.AVAILABLE.value, AssetLifecycleStatus.RESERVED.value)
            and not has_cleaning_state
            and not has_maintenance_state
        )

        rows.append(
            AssetCalendarRow(
                asset_id=asset.id,
                asset_code=asset.asset_code,
                variant_id=asset.variant_id,
                size_label=asset.size_label,
                condition_grade=AssetConditionGrade(asset.condition_grade),
                lifecycle_status=AssetLifecycleStatus(asset.lifecycle_status),
                custody_status=AssetCustodyStatus(asset.custody_status),
                is_physically_available=is_physically_available,
                active_states=active_states,
                reservations=reservation_dtos,
                blocks=block_dtos,
                custody_unavailability=custody_info,
                open_incidents=incident_dtos,
                timeline_entries=timeline,
                conflicts=conflicts,
            )
        )

    return AvailabilityCalendarResponse(
        tenant_id=ctx.tenant_id,
        starts_at=starts_at,
        ends_at=ends_at,
        as_of=now,
        informational_only=True,
        total=total,
        limit=limit,
        offset=offset,
        items=rows,
    )
