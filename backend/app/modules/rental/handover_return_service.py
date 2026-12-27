from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AssetInCustodyError,
    AssetNotFoundError,
    AssetUnavailableError,
    CleaningBlockConflictError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.confirmation_service import (
    compute_command_request_hash,
    lookup_idempotent_result,
)
from app.modules.rental.custody_schemas import (
    CustodyEventResponse,
    IncidentResponse,
    OperationalBlockResponse,
)
from app.modules.rental.custody_service import (
    PG_EXCLUSION_VIOLATION,
    PG_UNIQUE_VIOLATION,
    _find_overlapping_active_reservations,
    _has_active_cleaning_block,
    _has_active_maintenance_block,
    _has_open_blocking_incidents,
    _record_custody_event,
)
from app.modules.rental.handover_return_schemas import (
    OrderReturnItemOutcome,
    OrderReturnRequest,
    OrderReturnResponse,
    WholeOrderHandoverRequest,
    WholeOrderHandoverResponse,
)
from app.modules.rental.models import (
    AssetConditionGrade,
    AssetCustodyEvent,
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    CustodyEventType,
    FinancialSettlementStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalCommandIdempotency,
    RentalIncident,
    RentalIncidentAffectedReservation,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderStatus,
    ReservationStatus,
)
from app.modules.rental.order_schemas import RentalOrderItemResponse, RentalOrderResponse
from app.modules.tenancy.context import TenantContext


def _build_order_dto(
    order: RentalOrder,
    items: list[RentalOrderItem],
) -> RentalOrderResponse:
    dto = RentalOrderResponse.model_validate(order)
    dto.items = [RentalOrderItemResponse.model_validate(i) for i in items]
    return dto


def _reconcile_cleaning_block_for_return(
    db: Session,
    *,
    ctx: TenantContext,
    asset: RentalAsset,
    source_reservation_id: UUID | None,
    starts_at: datetime,
    ends_at: datetime,
    notes: str,
    now: datetime,
) -> AssetOperationalBlock:
    """Canonical cleaning-buffer reconciliation (zero contradictory overlapping blocks)."""
    existing_linked: AssetOperationalBlock | None = None
    if source_reservation_id is not None:
        existing_linked = db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.source_reservation_id == source_reservation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()

    if existing_linked is not None:
        existing_linked.starts_at = starts_at
        existing_linked.ends_at = ends_at
        existing_linked.notes = notes
        existing_linked.updated_at = now
        return existing_linked

    overlapping = list(
        db.execute(
            select(AssetOperationalBlock)
            .where(
                AssetOperationalBlock.tenant_id == ctx.tenant_id,
                AssetOperationalBlock.asset_id == asset.id,
                AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.starts_at < ends_at,
                AssetOperationalBlock.ends_at > starts_at,
            )
            .order_by(AssetOperationalBlock.starts_at)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    if overlapping:
        primary = overlapping[0]
        primary.starts_at = min(primary.starts_at, starts_at)
        primary.ends_at = max(max(b.ends_at for b in overlapping), ends_at)
        primary.notes = notes
        primary.updated_at = now
        for extra in overlapping[1:]:
            extra.status = OperationalBlockStatus.CANCELLED.value
            extra.updated_at = now
        return primary

    block = AssetOperationalBlock(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        asset_id=asset.id,
        source_reservation_id=source_reservation_id,
        block_type=OperationalBlockType.CLEANING.value,
        status=OperationalBlockStatus.ACTIVE.value,
        starts_at=starts_at,
        ends_at=ends_at,
        notes=notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(block)
    db.flush()
    return block


def handover_whole_order(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    payload: WholeOrderHandoverRequest,
    *,
    idempotency_key: str | None = None,
) -> WholeOrderHandoverResponse:
    """Whole-order atomic handover (NO partial handover permitted in MVP).

    - Rejects unconfirmed orders (draft/cancelled/already checked_out/returned).
    - Locks all physical assets in deterministic UUID order; if ANY asset is
      with another customer, unavailable, in cleaning/maintenance, or has an open
      blocking incident, the ENTIRE transaction rolls back with zero partial handover.
    - Supports idempotency keys for safe retries.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    cleaned_key = (
        idempotency_key.strip()
        if idempotency_key and idempotency_key.strip()
        else (payload.idempotency_key.strip() if payload.idempotency_key else None)
    )
    req_hash = compute_command_request_hash(
        {
            "command": "order_handover",
            "orderId": str(order_id),
            "notes": payload.notes or "",
        }
    )
    if cleaned_key is not None:
        cached = lookup_idempotent_result(
            db,
            tenant_id=ctx.tenant_id,
            command_name="order_handover",
            idempotency_key=cleaned_key,
            request_hash=req_hash,
        )
        if cached is not None:
            return WholeOrderHandoverResponse.model_validate(cached)

    now = payload.occurred_at or datetime.now(UTC)

    order = db.execute(
        select(RentalOrder)
        .where(RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")
    if order.status != RentalOrderStatus.CONFIRMED.value:
        raise InvalidStateTransitionError(
            f"Whole-order handover requires a confirmed rental order (current: '{order.status}')."
        )

    all_items = list(
        db.execute(
            select(RentalOrderItem)
            .where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.order_id == order.id,
            )
            .order_by(RentalOrderItem.created_at, RentalOrderItem.id)
        )
        .scalars()
        .all()
    )
    active_items = [i for i in all_items if i.status != RentalOrderItemStatus.CANCELLED.value]
    if not active_items:
        raise InvalidStateTransitionError("Cannot hand over an order with no active items.")
    if any(i.status != RentalOrderItemStatus.RESERVED.value for i in active_items):
        raise InvalidStateTransitionError(
            "Whole-order handover requires every active item to be in 'reserved' status."
        )

    asset_ids = sorted({i.asset_id for i in active_items})
    locked_assets = list(
        db.execute(
            select(RentalAsset)
            .where(RentalAsset.tenant_id == ctx.tenant_id, RentalAsset.id.in_(asset_ids))
            .order_by(RentalAsset.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    assets_by_id = {a.id: a for a in locked_assets}
    if len(assets_by_id) != len(asset_ids):
        raise AssetNotFoundError()

    reservations = list(
        db.execute(
            select(AssetReservation).where(
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.order_item_id.in_([i.id for i in active_items]),
                AssetReservation.status == ReservationStatus.ACTIVE.value,
            )
        )
        .scalars()
        .all()
    )
    res_by_item_id = {r.order_item_id: r for r in reservations if r.order_item_id is not None}

    events: list[AssetCustodyEvent] = []
    for item in active_items:
        asset = assets_by_id[item.asset_id]
        active_res = res_by_item_id.get(item.id)
        if active_res is None:
            raise InvalidStateTransitionError(
                f"Asset '{asset.asset_code}' has no active reservation for this order item."
            )
        if asset.custody_status != AssetCustodyStatus.IN_STUDIO.value:
            raise AssetInCustodyError(
                f"Asset '{asset.asset_code}' cannot be handed over while custody_status is "
                f"'{asset.custody_status}'."
            )
        if asset.lifecycle_status not in (
            AssetLifecycleStatus.AVAILABLE.value,
            AssetLifecycleStatus.RESERVED.value,
        ) or asset.condition_grade == AssetConditionGrade.DAMAGED.value:
            raise AssetUnavailableError(
                f"Asset '{asset.asset_code}' is unavailable for handover "
                f"(lifecycle='{asset.lifecycle_status}', condition='{asset.condition_grade}')."
            )
        if (
            _has_active_maintenance_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
            or _has_active_cleaning_block(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
            or _has_open_blocking_incidents(db, tenant_id=ctx.tenant_id, asset_id=asset.id)
        ):
            raise AssetUnavailableError(
                f"Asset '{asset.asset_code}' has an active cleaning/maintenance block "
                "or unresolved blocking incident."
            )

        from_custody = asset.custody_status
        from_lifecycle = asset.lifecycle_status
        asset.custody_status = AssetCustodyStatus.WITH_CUSTOMER.value
        asset.lifecycle_status = AssetLifecycleStatus.CHECKED_OUT.value
        asset.updated_at = now
        item.status = RentalOrderItemStatus.CHECKED_OUT.value
        item.updated_at = now

        events.append(
            _record_custody_event(
                db,
                ctx=ctx,
                asset=asset,
                event_type=CustodyEventType.HANDOVER,
                from_custody=from_custody,
                to_custody=asset.custody_status,
                from_lifecycle=from_lifecycle,
                to_lifecycle=asset.lifecycle_status,
                occurred_at=now,
                order_id=order.id,
                reservation_id=active_res.id,
                notes=payload.notes,
            )
        )

    order.status = RentalOrderStatus.CHECKED_OUT.value
    order.version += 1
    order.updated_at = now
    db.flush()

    response_obj = WholeOrderHandoverResponse(
        order=_build_order_dto(order, all_items),
        custody_events=[CustodyEventResponse.model_validate(ev) for ev in events],
    )
    if cleaned_key is not None:
        db.add(
            RentalCommandIdempotency(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                command_name="order_handover",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
                response_status_code=200,
                response_body_json=response_obj.model_dump(mode="json", by_alias=False),
                created_by_user_id=ctx.user_id,
            )
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == PG_UNIQUE_VIOLATION and cleaned_key is not None:
            cached = lookup_idempotent_result(
                db,
                tenant_id=ctx.tenant_id,
                command_name="order_handover",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
            )
            if cached is not None:
                return WholeOrderHandoverResponse.model_validate(cached)
            raise IdempotencyConflictError() from None
        raise

    return response_obj


def record_order_return(
    db: Session,
    ctx: TenantContext,
    order_id: UUID,
    payload: OrderReturnRequest,
    *,
    idempotency_key: str | None = None,
) -> OrderReturnResponse:
    """Record partial or remaining item returns with mandatory inspection evidence.

    - Supports partial return (-> order.status = 'partially_returned') and full return
      of remaining items (-> order.status = 'returned').
    - Keeps financial_settlement_status = 'pending_settlement' (never financially closed).
    - Rejects duplicate return of already-returned items.
    - Detects late returns, records damage/lost incidents requiring authorized resolution,
      reconciles cleaning buffers without overlaps, and surfaces all affected future
      reservations without deleting any future bookings.
    """
    ctx.require(PermissionCode.RENTAL_CUSTODY_MANAGE)
    cleaned_key = (
        idempotency_key.strip()
        if idempotency_key and idempotency_key.strip()
        else (payload.idempotency_key.strip() if payload.idempotency_key else None)
    )
    req_hash = compute_command_request_hash(
        {
            "command": "order_return",
            "orderId": str(order_id),
            "cleaningDurationHours": payload.cleaning_duration_hours,
            "items": sorted(
                [
                    {
                        "orderItemId": str(i.order_item_id),
                        "condition": i.inspection_condition,
                        "notes": i.inspection_notes.strip(),
                        "evidence": (i.evidence_reference or "").strip(),
                    }
                    for i in payload.items
                ],
                key=lambda x: x["orderItemId"],
            ),
        }
    )
    if cleaned_key is not None:
        cached = lookup_idempotent_result(
            db,
            tenant_id=ctx.tenant_id,
            command_name="order_return",
            idempotency_key=cleaned_key,
            request_hash=req_hash,
        )
        if cached is not None:
            return OrderReturnResponse.model_validate(cached)

    returned_at = payload.returned_at or datetime.now(UTC)
    now = datetime.now(UTC)

    order = db.execute(
        select(RentalOrder)
        .where(RentalOrder.id == order_id, RentalOrder.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for this studio.")
    if order.status not in (
        RentalOrderStatus.CHECKED_OUT.value,
        RentalOrderStatus.PARTIALLY_RETURNED.value,
    ):
        raise InvalidStateTransitionError(
            f"Returns require an order in 'checked_out' or 'partially_returned' status "
            f"(current: '{order.status}')."
        )

    all_items = list(
        db.execute(
            select(RentalOrderItem)
            .where(
                RentalOrderItem.tenant_id == ctx.tenant_id,
                RentalOrderItem.order_id == order.id,
            )
            .order_by(RentalOrderItem.created_at, RentalOrderItem.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    items_by_id = {i.id: i for i in all_items}

    target_items: list[tuple[RentalOrderItem, str, str, str | None]] = []
    for req_item in payload.items:
        order_item = items_by_id.get(req_item.order_item_id)
        if order_item is None:
            raise ResourceNotFoundError(
                f"Order item '{req_item.order_item_id}' does not belong to this rental order."
            )
        if order_item.status != RentalOrderItemStatus.CHECKED_OUT.value:
            raise InvalidStateTransitionError(
                f"Order item '{order_item.id}' cannot be returned "
                f"(current status: '{order_item.status}')."
            )
        target_items.append(
            (
                order_item,
                req_item.inspection_condition,
                req_item.inspection_notes.strip(),
                req_item.evidence_reference.strip() if req_item.evidence_reference else None,
            )
        )

    asset_ids = sorted({oi.asset_id for oi, _, _, _ in target_items})
    locked_assets = list(
        db.execute(
            select(RentalAsset)
            .where(RentalAsset.tenant_id == ctx.tenant_id, RentalAsset.id.in_(asset_ids))
            .order_by(RentalAsset.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    assets_by_id = {a.id: a for a in locked_assets}

    reservations = list(
        db.execute(
            select(AssetReservation).where(
                AssetReservation.tenant_id == ctx.tenant_id,
                AssetReservation.order_item_id.in_([oi.id for oi, _, _, _ in target_items]),
            )
        )
        .scalars()
        .all()
    )
    res_by_item_id = {r.order_item_id: r for r in reservations if r.order_item_id is not None}

    outcomes: list[OrderReturnItemOutcome] = []
    all_affected_future_ids: set[UUID] = set()

    for order_item, condition, insp_notes, evidence_ref in target_items:
        asset = assets_by_id[order_item.asset_id]
        source_res = res_by_item_id.get(order_item.id)
        source_res_id = source_res.id if source_res is not None else None

        from_custody = asset.custody_status
        from_lifecycle = asset.lifecycle_status
        full_notes = f"{insp_notes} [evidence: {evidence_ref}]" if evidence_ref else insp_notes
        is_late = returned_at > order_item.ends_at
        is_early = returned_at < order_item.ends_at - timedelta(hours=1)

        item_incidents: list[tuple[RentalIncident, list[UUID]]] = []
        item_affected_ids: set[UUID] = set()
        cleaning_block: AssetOperationalBlock | None = None

        if condition == "damaged":
            asset.custody_status = AssetCustodyStatus.IN_STUDIO.value
            asset.lifecycle_status = AssetLifecycleStatus.DAMAGED.value
            asset.condition_grade = AssetConditionGrade.DAMAGED.value
            event_type = CustodyEventType.MARK_DAMAGED
        elif condition == "lost":
            asset.custody_status = AssetCustodyStatus.LOST.value
            asset.lifecycle_status = AssetLifecycleStatus.LOST.value
            event_type = CustodyEventType.MARK_LOST
        else:
            asset.condition_grade = condition
            asset.custody_status = AssetCustodyStatus.IN_LAUNDRY.value
            asset.lifecycle_status = AssetLifecycleStatus.CLEANING.value
            event_type = (
                CustodyEventType.RETURN_LATE
                if is_late
                else CustodyEventType.RETURN_EARLY
                if is_early
                else CustodyEventType.RETURN_ON_TIME
            )

        asset.updated_at = now
        order_item.status = RentalOrderItemStatus.RETURNED.value
        order_item.updated_at = now

        custody_event = _record_custody_event(
            db,
            ctx=ctx,
            asset=asset,
            event_type=event_type,
            from_custody=from_custody,
            to_custody=asset.custody_status,
            from_lifecycle=from_lifecycle,
            to_lifecycle=asset.lifecycle_status,
            occurred_at=returned_at,
            order_id=order.id,
            reservation_id=source_res_id,
            notes=full_notes,
        )

        # Reconcile cleaning buffer for non-damaged, non-lost returned assets
        if condition not in ("damaged", "lost"):
            clean_end = returned_at + timedelta(hours=payload.cleaning_duration_hours)
            cleaning_block = _reconcile_cleaning_block_for_return(
                db,
                ctx=ctx,
                asset=asset,
                source_reservation_id=source_res_id,
                starts_at=returned_at,
                ends_at=clean_end,
                notes=f"Post-return cleaning: {full_notes}",
                now=now,
            )
            overlapping_future = _find_overlapping_active_reservations(
                db,
                tenant_id=ctx.tenant_id,
                asset_id=asset.id,
                window_start=returned_at,
                window_end=clean_end,
                exclude_reservation_id=source_res_id,
            )
            for fut in overlapping_future:
                item_affected_ids.add(fut.id)

        # Create late_return incident if returned past ends_at (never deletes future bookings)
        if is_late:
            late_window_end = (
                returned_at + timedelta(hours=payload.cleaning_duration_hours)
                if condition not in ("damaged", "lost")
                else None
            )
            late_impacted = _find_overlapping_active_reservations(
                db,
                tenant_id=ctx.tenant_id,
                asset_id=asset.id,
                window_start=order_item.ends_at,
                window_end=late_window_end,
                exclude_reservation_id=source_res_id,
            )
            late_inc = RentalIncident(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                asset_id=asset.id,
                order_id=order.id,
                reservation_id=source_res_id,
                incident_type=IncidentType.LATE_RETURN.value,
                status=IncidentStatus.OPEN.value,
                severity=(
                    IncidentSeverity.HIGH.value
                    if late_impacted
                    else IncidentSeverity.MEDIUM.value
                ),
                description=f"Late return detected ({full_notes})",
                reported_by_user_id=ctx.user_id,
                reported_at=returned_at,
            )
            db.add(late_inc)
            db.flush()
            late_ids: list[UUID] = []
            for fut in late_impacted:
                db.add(
                    RentalIncidentAffectedReservation(
                        tenant_id=ctx.tenant_id,
                        incident_id=late_inc.id,
                        reservation_id=fut.id,
                    )
                )
                late_ids.append(fut.id)
                item_affected_ids.add(fut.id)
            item_incidents.append((late_inc, late_ids))

        # Create damage or lost_asset incident requiring authorized resolution
        if condition in ("damaged", "lost"):
            inc_type = (
                IncidentType.DAMAGE.value
                if condition == "damaged"
                else IncidentType.LOST_ASSET.value
            )
            severity = (
                IncidentSeverity.HIGH.value
                if condition == "damaged"
                else IncidentSeverity.CRITICAL.value
            )
            impacted_future = _find_overlapping_active_reservations(
                db,
                tenant_id=ctx.tenant_id,
                asset_id=asset.id,
                window_start=returned_at,
                exclude_reservation_id=source_res_id,
            )
            cond_inc = RentalIncident(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                asset_id=asset.id,
                order_id=order.id,
                reservation_id=source_res_id,
                incident_type=inc_type,
                status=IncidentStatus.OPEN.value,
                severity=severity,
                description=f"Return inspection reported {condition}: {full_notes}",
                reported_by_user_id=ctx.user_id,
                reported_at=returned_at,
            )
            db.add(cond_inc)
            db.flush()
            cond_ids: list[UUID] = []
            for fut in impacted_future:
                db.add(
                    RentalIncidentAffectedReservation(
                        tenant_id=ctx.tenant_id,
                        incident_id=cond_inc.id,
                        reservation_id=fut.id,
                    )
                )
                cond_ids.append(fut.id)
                item_affected_ids.add(fut.id)
            item_incidents.append((cond_inc, cond_ids))

        all_affected_future_ids.update(item_affected_ids)
        inc_dtos: list[IncidentResponse] = []
        for inc_obj, inc_rids in item_incidents:
            dto = IncidentResponse.model_validate(inc_obj)
            dto.affected_reservation_ids = inc_rids
            inc_dtos.append(dto)

        outcomes.append(
            OrderReturnItemOutcome(
                order_item_id=order_item.id,
                asset_id=asset.id,
                asset_code=asset.asset_code,
                inspection_condition=condition,  # type: ignore[arg-type]
                custody_event=CustodyEventResponse.model_validate(custody_event),
                cleaning_block=(
                    OperationalBlockResponse.model_validate(cleaning_block)
                    if cleaning_block is not None
                    else None
                ),
                incidents=inc_dtos,
                affected_future_reservation_ids=sorted(item_affected_ids),
            )
        )

    # Operational order status: NEVER close while checked_out items remain!
    # Financial settlement remains pending_settlement even after operational return.
    outstanding = sum(
        1 for i in all_items if i.status == RentalOrderItemStatus.CHECKED_OUT.value
    )
    order.status = (
        RentalOrderStatus.PARTIALLY_RETURNED.value
        if outstanding > 0
        else RentalOrderStatus.RETURNED.value
    )
    order.financial_settlement_status = FinancialSettlementStatus.PENDING_SETTLEMENT.value
    order.version += 1
    order.updated_at = now
    db.flush()

    response_obj = OrderReturnResponse(
        order=_build_order_dto(order, all_items),
        outstanding_item_count=outstanding,
        returned_items=outcomes,
        affected_future_reservation_ids=sorted(all_affected_future_ids),
    )

    if cleaned_key is not None:
        db.add(
            RentalCommandIdempotency(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                command_name="order_return",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
                response_status_code=200,
                response_body_json=response_obj.model_dump(mode="json", by_alias=False),
                created_by_user_id=ctx.user_id,
            )
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_EXCLUSION_VIOLATION:
            raise CleaningBlockConflictError() from None
        if sqlstate == PG_UNIQUE_VIOLATION and cleaned_key is not None:
            cached = lookup_idempotent_result(
                db,
                tenant_id=ctx.tenant_id,
                command_name="order_return",
                idempotency_key=cleaned_key,
                request_hash=req_hash,
            )
            if cached is not None:
                return OrderReturnResponse.model_validate(cached)
            raise IdempotencyConflictError() from None
        raise

    return response_obj
