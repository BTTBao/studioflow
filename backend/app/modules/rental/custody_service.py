from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AssetInCustodyError,
    AssetNotFoundError,
    AssetUnavailableError,
    CleaningBlockConflictError,
    IncidentAlreadyResolvedError,
    InvalidReservationRangeError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.custody_schemas import (
    CompleteCleaningRequest,
    CompleteMaintenanceRequest,
    CreateIncidentRequest,
    HandoverAssetRequest,
    MarkAvailableRequest,
    ResolveIncidentRequest,
    ReturnAssetRequest,
    ScheduleCleaningBufferRequest,
    StartMaintenanceRequest,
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
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderStatus,
    ReservationStatus,
)
from app.modules.tenancy.context import TenantContext

PG_EXCLUSION_VIOLATION = "23P01"
PG_UNIQUE_VIOLATION = "23505"

_BLOCKING_INCIDENT_TYPES = (
    IncidentType.DAMAGE.value,
    IncidentType.LOST_ASSET.value,
    IncidentType.MAINTENANCE_CONFLICT.value,
)


def _lock_asset(db: Session, *, tenant_id: UUID, asset_id: UUID) -> RentalAsset:
    asset = db.execute(
        select(RentalAsset)
        .where(RentalAsset.id == asset_id, RentalAsset.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if asset is None:
        raise AssetNotFoundError()
    return asset


def _record_custody_event(
    db: Session,
    *,
    ctx: TenantContext,
    asset: RentalAsset,
    event_type: CustodyEventType,
    from_custody: str,
    to_custody: str,
    from_lifecycle: str,
    to_lifecycle: str,
    occurred_at: datetime,
    order_id: UUID | None = None,
    reservation_id: UUID | None = None,
    notes: str | None = None,
) -> AssetCustodyEvent:
    event = AssetCustodyEvent(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        order_id=order_id,
        reservation_id=reservation_id,
        event_type=event_type.value,
        from_custody_status=from_custody,
        to_custody_status=to_custody,
        from_lifecycle_status=from_lifecycle,
        to_lifecycle_status=to_lifecycle,
        actor_user_id=ctx.user_id,
        occurred_at=occurred_at,
        notes=notes,
    )
    db.add(event)
    return event


def _find_overlapping_active_reservations(
    db: Session,
    *,
    tenant_id: UUID,
    asset_id: UUID,
    window_start: datetime,
    window_end: datetime | None = None,
    exclude_reservation_id: UUID | None = None,
) -> list[AssetReservation]:
    stmt = select(AssetReservation).where(
        AssetReservation.tenant_id == tenant_id,
        AssetReservation.asset_id == asset_id,
        AssetReservation.status == ReservationStatus.ACTIVE.value,
        AssetReservation.ends_at > window_start,
    )
    if window_end is not None:
        stmt = stmt.where(AssetReservation.starts_at < window_end)
    if exclude_reservation_id is not None:
        stmt = stmt.where(AssetReservation.id != exclude_reservation_id)
    return list(db.execute(stmt.order_by(AssetReservation.starts_at)).scalars().all())


def _get_affected_reservation_ids(
    db: Session,
    *,
    tenant_id: UUID,
    incident_id: UUID,
) -> list[UUID]:
    return list(
        db.execute(
            select(RentalIncidentAffectedReservation.reservation_id).where(
                RentalIncidentAffectedReservation.tenant_id == tenant_id,
                RentalIncidentAffectedReservation.incident_id == incident_id,
            )
        )
        .scalars()
        .all()
    )


def _has_open_blocking_incidents(db: Session, *, tenant_id: UUID, asset_id: UUID) -> bool:
    return (
        db.execute(
            select(RentalIncident.id)
            .where(
                RentalIncident.tenant_id == tenant_id,
                RentalIncident.asset_id == asset_id,
                RentalIncident.status == IncidentStatus.OPEN.value,
                RentalIncident.incident_type.in_(_BLOCKING_INCIDENT_TYPES),
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _has_active_maintenance_block(db: Session, *, tenant_id: UUID, asset_id: UUID) -> bool:
    return (
        db.execute(
            select(AssetOperationalBlock.id)
            .where(
                AssetOperationalBlock.tenant_id == tenant_id,
                AssetOperationalBlock.asset_id == asset_id,
                AssetOperationalBlock.block_type == OperationalBlockType.MAINTENANCE.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _verify_order_owned_by_tenant(
    db: Session,
    *,
    tenant_id: UUID,
    order_id: UUID,
) -> RentalOrder:
    order = db.execute(
        select(RentalOrder).where(
            RentalOrder.id == order_id,
            RentalOrder.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for the specified tenant.")
    return order


def _verify_reservation_owned_by_tenant(
    db: Session,
    *,
    tenant_id: UUID,
    asset_id: UUID,
    reservation_id: UUID,
) -> AssetReservation:
    res = db.execute(
        select(AssetReservation).where(
            AssetReservation.id == reservation_id,
            AssetReservation.tenant_id == tenant_id,
            AssetReservation.asset_id == asset_id,
        )
    ).scalar_one_or_none()
    if res is None:
        raise ResourceNotFoundError("Reservation was not found for this asset and tenant.")
    return res


def _has_active_cleaning_block(db: Session, *, tenant_id: UUID, asset_id: UUID) -> bool:
    return (
        db.execute(
            select(AssetOperationalBlock.id)
            .where(
                AssetOperationalBlock.tenant_id == tenant_id,
                AssetOperationalBlock.asset_id == asset_id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def handover_asset(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: HandoverAssetRequest,
) -> tuple[RentalAsset, AssetCustodyEvent]:
    """Hand over a physical asset to a customer for a confirmed rental order.

    Enforces:
    1. A valid, tenant-owned RentalOrder in CONFIRMED status with a reserved line item
       and active AssetReservation for this asset (prevents bypassing the confirmation
       policy gate).
    2. Physical custody separation: handover is REJECTED if the asset is not physically
       in_studio, is damaged, or has active maintenance/blocking incidents.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    now = payload.occurred_at or datetime.now(UTC)

    order = _verify_order_owned_by_tenant(
        db, tenant_id=ctx.tenant_id, order_id=payload.order_id
    )
    if order.status != RentalOrderStatus.CONFIRMED.value:
        raise InvalidStateTransitionError(
            f"Asset handover requires a confirmed rental order (current status: '{order.status}')."
        )

    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)

    order_item = db.execute(
        select(RentalOrderItem).where(
            RentalOrderItem.tenant_id == ctx.tenant_id,
            RentalOrderItem.order_id == order.id,
            RentalOrderItem.asset_id == asset.id,
            RentalOrderItem.status == RentalOrderItemStatus.RESERVED.value,
        )
    ).scalar_one_or_none()
    if order_item is None:
        raise InvalidStateTransitionError(
            "Asset is not an active reserved item on the specified confirmed rental order."
        )

    active_res = db.execute(
        select(AssetReservation).where(
            AssetReservation.tenant_id == ctx.tenant_id,
            AssetReservation.asset_id == asset.id,
            AssetReservation.order_item_id == order_item.id,
            AssetReservation.status == ReservationStatus.ACTIVE.value,
        )
    ).scalar_one_or_none()
    if active_res is None:
        raise InvalidStateTransitionError(
            "No active reservation exists for this order item; handover is blocked."
        )
    if payload.reservation_id is not None and payload.reservation_id != active_res.id:
        raise ResourceNotFoundError(
            "Specified reservation does not match the active reservation for this order item."
        )

    if asset.custody_status != AssetCustodyStatus.IN_STUDIO.value:
        raise AssetInCustodyError(
            f"Asset cannot be handed over while custody_status is '{asset.custody_status}'."
        )
    if asset.lifecycle_status not in (
        AssetLifecycleStatus.AVAILABLE.value,
        AssetLifecycleStatus.RESERVED.value,
    ):
        raise AssetUnavailableError(
            f"Asset cannot be handed over while lifecycle_status is '{asset.lifecycle_status}'."
        )
    if asset.condition_grade == AssetConditionGrade.DAMAGED.value:
        raise AssetUnavailableError("Damaged asset cannot be handed over.")
    if _has_open_blocking_incidents(db, tenant_id=ctx.tenant_id, asset_id=asset.id):
        raise AssetUnavailableError(
            "Asset cannot be handed over while open damage/loss/maintenance incidents exist."
        )
    if _has_active_maintenance_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id):
        raise AssetUnavailableError("Asset cannot be handed over during active maintenance.")

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.WITH_CUSTOMER.value
    asset.lifecycle_status = AssetLifecycleStatus.CHECKED_OUT.value
    asset.updated_at = now

    event = _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=CustodyEventType.HANDOVER,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=now,
        order_id=order.id,
        reservation_id=active_res.id,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(asset)
    db.refresh(event)
    return asset, event


def schedule_cleaning_buffer(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: ScheduleCleaningBufferRequest,
) -> AssetOperationalBlock:
    """Create a canonical cleaning buffer owned by asset_operational_blocks."""
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    if payload.ends_at <= payload.starts_at:
        raise InvalidReservationRangeError()

    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)
    if payload.source_reservation_id is not None:
        res_exists = db.execute(
            select(AssetReservation.id).where(
                AssetReservation.id == payload.source_reservation_id,
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.asset_id == asset.id,
            )
        ).scalar_one_or_none()
        if res_exists is None:
            raise ResourceNotFoundError(
                "Source reservation was not found for this asset and tenant."
            )

    block = AssetOperationalBlock(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        source_reservation_id=payload.source_reservation_id,
        block_type=OperationalBlockType.CLEANING.value,
        status=OperationalBlockStatus.ACTIVE.value,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(block)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) in (PG_EXCLUSION_VIOLATION, PG_UNIQUE_VIOLATION):
            raise CleaningBlockConflictError() from None
        raise
    db.refresh(block)
    return block


def return_asset(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: ReturnAssetRequest,
) -> tuple[
    RentalAsset,
    AssetCustodyEvent,
    AssetOperationalBlock,
    tuple[RentalIncident, list[UUID]] | None,
]:
    """Process normal on-time, early, or late physical return with canonical cleaning ownership.

    If a cleaning preparation buffer already exists for source_reservation_id, it is
    reconciled/updated in-place rather than inserting a second overlapping cleaning block.
    Late returns record a late_return incident and surface any overlapping future reservations
    without deleting or hiding them.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)

    if asset.custody_status != AssetCustodyStatus.WITH_CUSTOMER.value:
        raise AssetInCustodyError("Only an asset currently with a customer can be returned.")

    if payload.order_id is not None:
        _verify_order_owned_by_tenant(db, tenant_id=ctx.tenant_id, order_id=payload.order_id)

    source_res: AssetReservation | None = None
    if payload.reservation_id is not None:
        source_res = _verify_reservation_owned_by_tenant(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            reservation_id=payload.reservation_id,
        )

    returned_at = payload.returned_at
    cleaning_ends_at = returned_at + timedelta(hours=payload.cleaning_duration_hours)

    if source_res is None:
        return_event_type = CustodyEventType.RETURN_ON_TIME
    elif returned_at < source_res.ends_at:
        return_event_type = CustodyEventType.RETURN_EARLY
    elif returned_at > source_res.ends_at:
        return_event_type = CustodyEventType.RETURN_LATE
    else:
        return_event_type = CustodyEventType.RETURN_ON_TIME

    # Canonical cleaning reconciliation: reuse existing active cleaning block for this
    # reservation OR merge any overlapping active cleaning blocks to guarantee zero conflicts.
    source_block: AssetOperationalBlock | None = None
    if source_res is not None:
        source_block = db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.source_reservation_id == source_res.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .with_for_update()
        ).scalar_one_or_none()

    overlapping_blocks = list(
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.starts_at < cleaning_ends_at,
                AssetOperationalBlock.ends_at > returned_at,
            )
            .order_by(AssetOperationalBlock.starts_at)
            .with_for_update()
        )
        .scalars()
        .all()
    )

    primary_block = source_block or (overlapping_blocks[0] if overlapping_blocks else None)
    if primary_block is not None:
        merged_start = returned_at
        merged_end = cleaning_ends_at
        for other in overlapping_blocks:
            if other.id == primary_block.id:
                continue
            merged_start = min(merged_start, other.starts_at)
            merged_end = max(merged_end, other.ends_at)
            other.status = OperationalBlockStatus.CANCELLED.value
            other.updated_at = returned_at
        if source_block is None:
            merged_start = min(merged_start, primary_block.starts_at)
            merged_end = max(merged_end, primary_block.ends_at)
        # Flush cancellations before resizing primary_block so GiST exclusion never conflicts
        db.flush()
        primary_block.starts_at = merged_start
        primary_block.ends_at = merged_end
        if source_res is not None and primary_block.source_reservation_id is None:
            primary_block.source_reservation_id = source_res.id
        primary_block.notes = payload.notes or primary_block.notes
        primary_block.updated_at = returned_at
        cleaning_block = primary_block
    else:
        cleaning_block = AssetOperationalBlock(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            source_reservation_id=source_res.id if source_res else None,
            block_type=OperationalBlockType.CLEANING.value,
            status=OperationalBlockStatus.ACTIVE.value,
            starts_at=returned_at,
            ends_at=cleaning_ends_at,
            notes=payload.notes or "Post-return cleaning",
            created_by_user_id=ctx.user_id,
        )
        db.add(cleaning_block)

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.IN_LAUNDRY.value
    asset.lifecycle_status = AssetLifecycleStatus.CLEANING.value
    asset.updated_at = returned_at

    event = _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=return_event_type,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=returned_at,
        order_id=payload.order_id,
        reservation_id=source_res.id if source_res else None,
        notes=payload.notes,
    )

    incident_bundle: tuple[RentalIncident, list[UUID]] | None = None
    if return_event_type == CustodyEventType.RETURN_LATE and source_res is not None:
        impacted = _find_overlapping_active_reservations(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            window_start=source_res.ends_at,
            window_end=cleaning_ends_at,
            exclude_reservation_id=source_res.id,
        )
        incident = RentalIncident(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            order_id=payload.order_id,
            reservation_id=source_res.id,
            incident_type=IncidentType.LATE_RETURN.value,
            status=IncidentStatus.OPEN.value,
            severity=(
                IncidentSeverity.HIGH.value if impacted else IncidentSeverity.MEDIUM.value
            ),
            description=(
                payload.notes
                or f"Asset returned late at {returned_at.isoformat()} "
                f"(scheduled end {source_res.ends_at.isoformat()})."
            ),
            reported_by_user_id=ctx.user_id,
            reported_at=returned_at,
        )
        db.add(incident)
        db.flush()
        impacted_ids: list[UUID] = []
        for future_res in impacted:
            db.add(
                RentalIncidentAffectedReservation(
                    tenant_id=ctx.tenant_id,
                    incident_id=incident.id,
                    reservation_id=future_res.id,
                )
            )
            impacted_ids.append(future_res.id)
        incident_bundle = (incident, impacted_ids)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) in (PG_EXCLUSION_VIOLATION, PG_UNIQUE_VIOLATION):
            raise CleaningBlockConflictError() from None
        raise

    db.refresh(asset)
    db.refresh(event)
    db.refresh(cleaning_block)
    if incident_bundle is not None:
        db.refresh(incident_bundle[0])
    return asset, event, cleaning_block, incident_bundle


def start_maintenance(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: StartMaintenanceRequest,
) -> tuple[RentalAsset, AssetOperationalBlock, tuple[RentalIncident, list[UUID]] | None]:
    """Place an asset into maintenance without ever hiding/rejecting due to future bookings.

    Any overlapping future active reservations are preserved untouched and surfaced via an
    explicit maintenance_conflict incident.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    if payload.ends_at <= payload.starts_at:
        raise InvalidReservationRangeError()

    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)
    now = payload.starts_at

    # Complete any active cleaning blocks superseded by maintenance
    active_cleanings = (
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for c_block in active_cleanings:
        c_block.status = OperationalBlockStatus.COMPLETED.value
        c_block.updated_at = now

    maint_block = AssetOperationalBlock(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        source_reservation_id=None,
        block_type=OperationalBlockType.MAINTENANCE.value,
        status=OperationalBlockStatus.ACTIVE.value,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(maint_block)

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.IN_REPAIR.value
    asset.lifecycle_status = AssetLifecycleStatus.MAINTENANCE.value
    asset.updated_at = now

    _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=CustodyEventType.SEND_TO_MAINTENANCE,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=now,
        notes=payload.notes,
    )

    impacted = _find_overlapping_active_reservations(
        db,
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        window_start=payload.starts_at,
        window_end=payload.ends_at,
    )
    conflict_bundle: tuple[RentalIncident, list[UUID]] | None = None
    if impacted:
        incident = RentalIncident(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            incident_type=IncidentType.MAINTENANCE_CONFLICT.value,
            status=IncidentStatus.OPEN.value,
            severity=payload.severity.value,
            description=(
                f"Maintenance window ({payload.starts_at.isoformat()} to "
                f"{payload.ends_at.isoformat()}) overlaps {len(impacted)} active reservation(s): "
                f"{payload.notes}"
            ),
            reported_by_user_id=ctx.user_id,
            reported_at=now,
        )
        db.add(incident)
        db.flush()
        impacted_ids: list[UUID] = []
        for future_res in impacted:
            db.add(
                RentalIncidentAffectedReservation(
                    tenant_id=ctx.tenant_id,
                    incident_id=incident.id,
                    reservation_id=future_res.id,
                )
            )
            impacted_ids.append(future_res.id)
        conflict_bundle = (incident, impacted_ids)

    db.commit()
    db.refresh(asset)
    db.refresh(maint_block)
    if conflict_bundle is not None:
        db.refresh(conflict_bundle[0])
    return asset, maint_block, conflict_bundle


def complete_cleaning(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: CompleteCleaningRequest,
) -> tuple[RentalAsset, AssetCustodyEvent]:
    """Complete active cleaning block(s) for an asset currently in laundry/cleaning."""
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    now = payload.completed_at or datetime.now(UTC)
    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)

    if asset.custody_status != AssetCustodyStatus.IN_LAUNDRY.value:
        raise InvalidStateTransitionError(
            "Cannot complete cleaning while asset custody_status is "
            f"'{asset.custody_status}'."
        )

    active_cleanings = (
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for block in active_cleanings:
        block.status = OperationalBlockStatus.COMPLETED.value
        block.updated_at = now

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.IN_STUDIO.value
    if (
        asset.condition_grade != AssetConditionGrade.DAMAGED.value
        and not _has_open_blocking_incidents(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
        and not _has_active_maintenance_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
    ):
        asset.lifecycle_status = AssetLifecycleStatus.AVAILABLE.value
    asset.updated_at = now

    event = _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=CustodyEventType.CLEANING_COMPLETED,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=now,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(asset)
    db.refresh(event)
    return asset, event


def complete_maintenance(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: CompleteMaintenanceRequest,
) -> tuple[RentalAsset, AssetCustodyEvent]:
    """Complete active maintenance/repair work and return physical custody to studio.

    Does NOT automatically mark the asset available if open blocking incidents remain or
    condition_grade is still 'damaged'.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    now = payload.completed_at or datetime.now(UTC)
    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)

    if asset.custody_status != AssetCustodyStatus.IN_REPAIR.value:
        raise InvalidStateTransitionError(
            "Cannot complete maintenance while asset custody_status is "
            f"'{asset.custody_status}'."
        )

    active_maint = (
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.MAINTENANCE.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for block in active_maint:
        block.status = OperationalBlockStatus.COMPLETED.value
        block.updated_at = now

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.IN_STUDIO.value
    if payload.restored_condition_grade is not None:
        asset.condition_grade = payload.restored_condition_grade

    if (
        asset.condition_grade != AssetConditionGrade.DAMAGED.value
        and not _has_open_blocking_incidents(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
        and not _has_active_cleaning_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
    ):
        asset.lifecycle_status = AssetLifecycleStatus.AVAILABLE.value
    asset.updated_at = now

    event = _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=CustodyEventType.MARK_AVAILABLE,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=now,
        notes=payload.notes or "Maintenance completed",
    )
    db.commit()
    db.refresh(asset)
    db.refresh(event)
    return asset, event


def mark_asset_available(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
    payload: MarkAvailableRequest,
) -> tuple[RentalAsset, AssetCustodyEvent]:
    """Mark an asset available ONLY when in_studio, undamaged, and free of active blocks/issues."""
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    now = datetime.now(UTC)
    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=asset_id)

    if asset.custody_status != AssetCustodyStatus.IN_STUDIO.value:
        raise AssetInCustodyError(
            f"Cannot mark asset available while custody_status is '{asset.custody_status}'. "
            "Complete return, cleaning, or maintenance first."
        )
    if asset.condition_grade == AssetConditionGrade.DAMAGED.value:
        raise AssetUnavailableError(
            "Cannot mark a damaged asset available; complete repair and update condition grade."
        )
    if _has_open_blocking_incidents(db, tenant_id=ctx.tenant_id, asset_id=asset.id):
        raise AssetUnavailableError(
            "Resolve open damage, loss, or maintenance conflict incidents before marking available."
        )
    if _has_active_maintenance_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id):
        raise AssetUnavailableError(
            "Complete active maintenance blocks before marking the asset available."
        )
    if _has_active_cleaning_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id):
        raise AssetUnavailableError(
            "Complete active cleaning blocks before marking the asset available."
        )

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status
    asset.custody_status = AssetCustodyStatus.IN_STUDIO.value
    asset.lifecycle_status = AssetLifecycleStatus.AVAILABLE.value
    asset.updated_at = now

    event = _record_custody_event(
        db,
        ctx=ctx,
        asset=asset,
        event_type=CustodyEventType.MARK_AVAILABLE,
        from_custody=prev_custody,
        to_custody=asset.custody_status,
        from_lifecycle=prev_lifecycle,
        to_lifecycle=asset.lifecycle_status,
        occurred_at=now,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(asset)
    db.refresh(event)
    return asset, event


def create_incident(
    db: Session,
    ctx: TenantContext,
    payload: CreateIncidentRequest,
) -> tuple[RentalIncident, list[UUID]]:
    """Record an operational incident regardless of future reservations, surfacing impacts."""
    ctx.require(PermissionCode.RENTAL_INCIDENT_WRITE)
    now = payload.reported_at or datetime.now(UTC)
    asset = _lock_asset(db, tenant_id=ctx.tenant_id, asset_id=payload.asset_id)

    if payload.order_id is not None:
        _verify_order_owned_by_tenant(db, tenant_id=ctx.tenant_id, order_id=payload.order_id)
    if payload.reservation_id is not None:
        _verify_reservation_owned_by_tenant(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            reservation_id=payload.reservation_id,
        )

    prev_custody = asset.custody_status
    prev_lifecycle = asset.lifecycle_status

    if payload.incident_type == IncidentType.DAMAGE:
        asset.condition_grade = AssetConditionGrade.DAMAGED.value
        asset.lifecycle_status = AssetLifecycleStatus.DAMAGED.value
        asset.custody_status = AssetCustodyStatus.IN_REPAIR.value
        asset.updated_at = now
        _record_custody_event(
            db,
            ctx=ctx,
            asset=asset,
            event_type=CustodyEventType.MARK_DAMAGED,
            from_custody=prev_custody,
            to_custody=asset.custody_status,
            from_lifecycle=prev_lifecycle,
            to_lifecycle=asset.lifecycle_status,
            occurred_at=now,
            order_id=payload.order_id,
            reservation_id=payload.reservation_id,
            notes=payload.description,
        )
    elif payload.incident_type == IncidentType.LOST_ASSET:
        asset.lifecycle_status = AssetLifecycleStatus.LOST.value
        asset.custody_status = AssetCustodyStatus.LOST.value
        asset.updated_at = now
        _record_custody_event(
            db,
            ctx=ctx,
            asset=asset,
            event_type=CustodyEventType.MARK_LOST,
            from_custody=prev_custody,
            to_custody=asset.custody_status,
            from_lifecycle=prev_lifecycle,
            to_lifecycle=asset.lifecycle_status,
            occurred_at=now,
            order_id=payload.order_id,
            reservation_id=payload.reservation_id,
            notes=payload.description,
        )

    incident = RentalIncident(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        order_id=payload.order_id,
        reservation_id=payload.reservation_id,
        incident_type=payload.incident_type.value,
        status=IncidentStatus.OPEN.value,
        severity=payload.severity.value,
        description=payload.description.strip(),
        reported_by_user_id=ctx.user_id,
        reported_at=now,
    )
    db.add(incident)
    db.flush()

    impacted = _find_overlapping_active_reservations(
        db,
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        window_start=now,
        exclude_reservation_id=payload.reservation_id,
    )
    impacted_ids: list[UUID] = []
    for res in impacted:
        db.add(
            RentalIncidentAffectedReservation(
                tenant_id=ctx.tenant_id,
                incident_id=incident.id,
                reservation_id=res.id,
            )
        )
        impacted_ids.append(res.id)

    db.commit()
    db.refresh(incident)
    return incident, impacted_ids


def resolve_incident(
    db: Session,
    ctx: TenantContext,
    incident_id: UUID,
    payload: ResolveIncidentRequest,
) -> tuple[RentalIncident, list[UUID]]:
    """Resolve an open incident with authorized actor, reason, and timestamp.

    Prevents duplicate resolution via row-level lock and status check (HTTP 409).
    """
    ctx.require(PermissionCode.RENTAL_INCIDENT_RESOLVE)
    now = payload.resolved_at or datetime.now(UTC)

    incident = db.execute(
        select(RentalIncident)
        .where(
            RentalIncident.id == incident_id,
            RentalIncident.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if incident is None:
        raise ResourceNotFoundError("Rental incident was not found for the specified tenant.")
    if incident.status == IncidentStatus.RESOLVED.value:
        raise IncidentAlreadyResolvedError()

    incident.status = IncidentStatus.RESOLVED.value
    incident.resolved_by_user_id = ctx.user_id
    incident.resolution_reason = payload.resolution_reason.strip()
    incident.resolved_at = now
    incident.updated_at = now

    db.commit()
    db.refresh(incident)
    affected_ids = _get_affected_reservation_ids(
        db, tenant_id=ctx.tenant_id, incident_id=incident.id
    )
    return incident, affected_ids


def list_incidents(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    status_filter: IncidentStatus | None = None,
    asset_id: UUID | None = None,
) -> tuple[list[tuple[RentalIncident, list[UUID]]], int]:
    ctx.require(PermissionCode.RENTAL_INCIDENT_READ)
    base_stmt = select(RentalIncident).where(RentalIncident.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(RentalIncident.id)).where(
        RentalIncident.tenant_id == ctx.tenant_id
    )
    if status_filter is not None:
        base_stmt = base_stmt.where(RentalIncident.status == status_filter.value)
        count_stmt = count_stmt.where(RentalIncident.status == status_filter.value)
    if asset_id is not None:
        base_stmt = base_stmt.where(RentalIncident.asset_id == asset_id)
        count_stmt = count_stmt.where(RentalIncident.asset_id == asset_id)

    total = int(db.execute(count_stmt).scalar_one())
    incidents = list(
        db.execute(base_stmt.order_by(RentalIncident.reported_at.desc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    if not incidents:
        return [], total

    inc_ids = [inc.id for inc in incidents]
    links = db.execute(
        select(
            RentalIncidentAffectedReservation.incident_id,
            RentalIncidentAffectedReservation.reservation_id,
        ).where(
            RentalIncidentAffectedReservation.tenant_id == ctx.tenant_id,
            RentalIncidentAffectedReservation.incident_id.in_(inc_ids),
        )
    ).all()
    by_inc: dict[UUID, list[UUID]] = {iid: [] for iid in inc_ids}
    for inc_id, res_id in links:
        by_inc[inc_id].append(res_id)

    return [(inc, by_inc[inc.id]) for inc in incidents], total


def list_operational_blocks(
    db: Session,
    ctx: TenantContext,
    *,
    asset_id: UUID | None = None,
    active_only: bool = False,
) -> list[AssetOperationalBlock]:
    ctx.require(PermissionCode.RENTAL_ASSET_READ)
    stmt = select(AssetOperationalBlock).where(AssetOperationalBlock.tenant_id == ctx.tenant_id)
    if asset_id is not None:
        stmt = stmt.where(AssetOperationalBlock.asset_id == asset_id)
    if active_only:
        stmt = stmt.where(AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value)
    return list(db.execute(stmt.order_by(AssetOperationalBlock.starts_at)).scalars().all())


def get_asset_conflicts(
    db: Session,
    ctx: TenantContext,
    asset_id: UUID,
) -> tuple[
    RentalAsset,
    list[AssetOperationalBlock],
    list[tuple[RentalIncident, list[UUID]]],
    list[UUID],
]:
    """Surface active blocks, open incidents, and all impacted upcoming reservations."""
    ctx.require(PermissionCode.RENTAL_ASSET_READ)
    asset = db.execute(
        select(RentalAsset).where(
            RentalAsset.id == asset_id,
            RentalAsset.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise AssetNotFoundError()

    active_blocks = list_operational_blocks(db, ctx, asset_id=asset.id, active_only=True)
    open_incidents, _ = list_incidents(
        db, ctx, status_filter=IncidentStatus.OPEN, asset_id=asset.id
    )

    impacted_set: set[UUID] = set()
    has_unbounded_unavailability = False
    for inc, res_ids in open_incidents:
        impacted_set.update(res_ids)
        if inc.incident_type in (IncidentType.DAMAGE.value, IncidentType.LOST_ASSET.value):
            has_unbounded_unavailability = True
    for block in active_blocks:
        overlaps = _find_overlapping_active_reservations(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            window_start=block.starts_at,
            window_end=block.ends_at,
            exclude_reservation_id=block.source_reservation_id,
        )
        for res in overlaps:
            impacted_set.add(res.id)
    if has_unbounded_unavailability or asset.lifecycle_status in (
        AssetLifecycleStatus.DAMAGED.value,
        AssetLifecycleStatus.LOST.value,
    ):
        for res in _find_overlapping_active_reservations(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=asset.id,
            window_start=datetime.now(UTC),
        ):
            impacted_set.add(res.id)

    return asset, active_blocks, open_incidents, sorted(impacted_set)
