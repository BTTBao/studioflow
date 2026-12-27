from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidReservationRangeError,
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    ResourceConflictError,
    ResourceNotFoundError,
    StudioResourceConflictError,
    StudioResourceUnavailableError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import Customer
from app.modules.notifications.models import NotificationEventType
from app.modules.notifications.service import enqueue_notification_event
from app.modules.scheduling.models import (
    StudioAssignmentStatus,
    StudioBooking,
    StudioBookingResourceAssignment,
    StudioBookingStatus,
    StudioLocation,
    StudioResource,
    StudioResourceType,
    StudioResourceUnavailability,
    StudioRoom,
    StudioUnavailabilityStatus,
)
from app.modules.scheduling.schemas import (
    AffectedBookingSummary,
    BookingAssignmentInput,
    CancelStudioBookingRequest,
    CompleteStudioBookingRequest,
    ConfirmStudioBookingRequest,
    CreateResourceUnavailabilityRequest,
    CreateStudioBookingRequest,
    CreateStudioResourceRequest,
    StudioAvailabilityCalendarResponse,
    StudioAvailabilitySlotResponse,
    StudioBookingAssignmentResponse,
    StudioBookingResponse,
    StudioResourceAvailabilityResponse,
    StudioResourceResponse,
    StudioUnavailabilityResponse,
    UpdateStudioBookingRequest,
    UpdateStudioResourceRequest,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership

MAX_AVAILABILITY_WINDOW = timedelta(days=90)


def _to_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)


def _build_booking_response(
    db: Session,
    tenant_id: UUID,
    booking: StudioBooking,
) -> StudioBookingResponse:
    customer_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == tenant_id,
                Customer.id == booking.customer_id,
            )
        )
        or ""
    )
    assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment)
            .where(
                StudioBookingResourceAssignment.tenant_id == tenant_id,
                StudioBookingResourceAssignment.booking_id == booking.id,
            )
            .order_by(StudioBookingResourceAssignment.created_at.asc())
        ).all()
    )
    res_ids = {a.resource_id for a in assignments}
    resources_by_id: dict[UUID, StudioResource] = {}
    if res_ids:
        rows = db.scalars(
            select(StudioResource).where(
                StudioResource.tenant_id == tenant_id,
                StudioResource.id.in_(res_ids),
            )
        ).all()
        resources_by_id = {r.id: r for r in rows}

    resp = StudioBookingResponse.model_validate(booking)
    resp.customer_name = customer_name
    resp.assignments = [
        StudioBookingAssignmentResponse(
            id=a.id,
            resource_id=a.resource_id,
            resource_code=resources_by_id[a.resource_id].code,
            resource_name=resources_by_id[a.resource_id].name,
            resource_type=resources_by_id[a.resource_id].resource_type,
            role_label=a.role_label,
            starts_at=a.starts_at,
            ends_at=a.ends_at,
            status=StudioAssignmentStatus(a.status),
        )
        for a in assignments
    ]
    return resp


def _validate_tenant_resources(
    db: Session,
    tenant_id: UUID,
    assignments: list[BookingAssignmentInput],
) -> list[BookingAssignmentInput]:
    if not assignments:
        return []
    seen: set[UUID] = set()
    deduped: list[BookingAssignmentInput] = []
    for item in assignments:
        if item.resource_id not in seen:
            seen.add(item.resource_id)
            deduped.append(item)

    found_ids = set(
        db.scalars(
            select(StudioResource.id).where(
                StudioResource.tenant_id == tenant_id,
                StudioResource.id.in_(seen),
            )
        ).all()
    )
    if len(found_ids) != len(seen):
        raise ResourceNotFoundError(
            "One or more studio resources were not found for the current tenant."
        )
    return deduped


def list_resources(
    db: Session,
    ctx: TenantContext,
    *,
    resource_type: StudioResourceType | None = None,
    active_only: bool = False,
) -> list[StudioResourceResponse]:
    filters = [StudioResource.tenant_id == ctx.tenant_id]
    if resource_type is not None:
        filters.append(StudioResource.resource_type == resource_type.value)
    if active_only:
        filters.append(StudioResource.is_active.is_(True))

    rows = list(
        db.scalars(
            select(StudioResource)
            .where(*filters)
            .order_by(StudioResource.resource_type.asc(), StudioResource.code.asc())
        ).all()
    )
    return [StudioResourceResponse.model_validate(r) for r in rows]


def create_resource(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreateStudioResourceRequest,
) -> StudioResourceResponse:
    if payload.location_id is not None:
        loc = db.scalar(
            select(StudioLocation.id).where(
                StudioLocation.tenant_id == ctx.tenant_id,
                StudioLocation.id == payload.location_id,
            )
        )
        if loc is None:
            raise ResourceNotFoundError("Studio location was not found for the current tenant.")
    if payload.room_id is not None:
        room = db.scalar(
            select(StudioRoom.id).where(
                StudioRoom.tenant_id == ctx.tenant_id,
                StudioRoom.id == payload.room_id,
            )
        )
        if room is None:
            raise ResourceNotFoundError("Studio room was not found for the current tenant.")
    if payload.staff_user_id is not None:
        member = db.scalar(
            select(TenantMembership.id).where(
                TenantMembership.tenant_id == ctx.tenant_id,
                TenantMembership.user_id == payload.staff_user_id,
            )
        )
        if member is None:
            raise ResourceNotFoundError(
                "Staff user does not belong to the current tenant."
            )

    now = datetime.now(UTC)
    resource = StudioResource(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        location_id=payload.location_id,
        room_id=payload.room_id,
        staff_user_id=payload.staff_user_id,
        resource_type=payload.resource_type.value,
        code=payload.code,
        name=payload.name,
        notes=payload.notes,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(resource)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                f"Studio resource code '{payload.code}' already exists for this tenant."
            ) from exc
        raise
    return StudioResourceResponse.model_validate(resource)


def update_resource(
    db: Session,
    ctx: TenantContext,
    *,
    resource_id: UUID,
    payload: UpdateStudioResourceRequest,
) -> StudioResourceResponse:
    resource = db.scalar(
        select(StudioResource).where(
            StudioResource.tenant_id == ctx.tenant_id,
            StudioResource.id == resource_id,
        )
    )
    if resource is None:
        raise ResourceNotFoundError("Studio resource was not found for the current tenant.")

    if payload.staff_user_id is not None:
        member = db.scalar(
            select(TenantMembership.id).where(
                TenantMembership.tenant_id == ctx.tenant_id,
                TenantMembership.user_id == payload.staff_user_id,
            )
        )
        if member is None:
            raise ResourceNotFoundError("Staff user does not belong to the current tenant.")
        resource.staff_user_id = payload.staff_user_id
    if payload.name is not None:
        resource.name = payload.name.strip()
    if payload.notes is not None:
        resource.notes = payload.notes
    if payload.is_active is not None:
        resource.is_active = payload.is_active
    resource.updated_at = datetime.now(UTC)
    db.commit()
    return StudioResourceResponse.model_validate(resource)


def create_resource_unavailability(
    db: Session,
    ctx: TenantContext,
    *,
    resource_id: UUID,
    payload: CreateResourceUnavailabilityRequest,
) -> StudioUnavailabilityResponse:
    """Record leave/maintenance/closure; NEVER silently deletes confirmed bookings."""
    resource = db.scalar(
        select(StudioResource).where(
            StudioResource.tenant_id == ctx.tenant_id,
            StudioResource.id == resource_id,
        )
    )
    if resource is None:
        raise ResourceNotFoundError("Studio resource was not found for the current tenant.")

    starts_utc = _to_utc(payload.starts_at)
    ends_utc = _to_utc(payload.ends_at)
    now = datetime.now(UTC)

    block = StudioResourceUnavailability(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        resource_id=resource.id,
        reason_type=payload.reason_type.value,
        status=StudioUnavailabilityStatus.ACTIVE.value,
        starts_at=starts_utc,
        ends_at=ends_utc,
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(block)
    db.commit()

    # Explicitly surface any overlapping active confirmed bookings (never silently removed!)
    affected_rows = db.execute(
        select(StudioBooking)
        .join(
            StudioBookingResourceAssignment,
            (StudioBookingResourceAssignment.tenant_id == StudioBooking.tenant_id)
            & (StudioBookingResourceAssignment.booking_id == StudioBooking.id),
        )
        .where(
            StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
            StudioBookingResourceAssignment.resource_id == resource.id,
            StudioBookingResourceAssignment.status == StudioAssignmentStatus.ACTIVE.value,
            StudioBookingResourceAssignment.starts_at < ends_utc,
            StudioBookingResourceAssignment.ends_at > starts_utc,
        )
        .order_by(StudioBooking.starts_at.asc())
    ).scalars().all()

    resp = StudioUnavailabilityResponse.model_validate(block)
    resp.affected_bookings = [
        AffectedBookingSummary(
            booking_id=b.id,
            booking_code=b.booking_code,
            session_type=b.session_type,
            starts_at=b.starts_at,
            ends_at=b.ends_at,
        )
        for b in affected_rows
    ]
    return resp


def list_bookings(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: StudioBookingStatus | None = None,
    resource_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[StudioBookingResponse], int]:
    filters = [StudioBooking.tenant_id == ctx.tenant_id]
    if status_filter is not None:
        filters.append(StudioBooking.status == status_filter.value)

    base_stmt = select(StudioBooking).where(*filters)
    count_stmt = select(func.count(StudioBooking.id)).where(*filters)

    if resource_id is not None:
        base_stmt = base_stmt.join(
            StudioBookingResourceAssignment,
            (StudioBookingResourceAssignment.tenant_id == StudioBooking.tenant_id)
            & (StudioBookingResourceAssignment.booking_id == StudioBooking.id),
        ).where(StudioBookingResourceAssignment.resource_id == resource_id)
        count_stmt = count_stmt.join(
            StudioBookingResourceAssignment,
            (StudioBookingResourceAssignment.tenant_id == StudioBooking.tenant_id)
            & (StudioBookingResourceAssignment.booking_id == StudioBooking.id),
        ).where(StudioBookingResourceAssignment.resource_id == resource_id)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            base_stmt.order_by(StudioBooking.starts_at.asc(), StudioBooking.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_build_booking_response(db, ctx.tenant_id, b) for b in rows], total


def create_draft_booking(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreateStudioBookingRequest,
) -> StudioBookingResponse:
    """Create a draft booking; draft assignments NEVER block resource availability."""
    customer = db.scalar(
        select(Customer.id).where(
            Customer.tenant_id == ctx.tenant_id,
            Customer.id == payload.customer_id,
        )
    )
    if customer is None:
        raise ResourceNotFoundError("Customer was not found for the current tenant.")

    deduped = _validate_tenant_resources(db, ctx.tenant_id, payload.assignments)
    starts_utc = _to_utc(payload.starts_at)
    ends_utc = _to_utc(payload.ends_at)
    now = datetime.now(UTC)

    booking = StudioBooking(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        booking_code=payload.booking_code.strip(),
        session_type=payload.session_type.strip(),
        status=StudioBookingStatus.DRAFT.value,
        starts_at=starts_utc,
        ends_at=ends_utc,
        studio_timezone=payload.studio_timezone,
        notes=payload.notes,
        version=1,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                f"Booking code '{payload.booking_code}' already exists for this tenant."
            ) from exc
        raise

    for assign in deduped:
        db.add(
            StudioBookingResourceAssignment(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                booking_id=booking.id,
                resource_id=assign.resource_id,
                role_label=assign.role_label,
                starts_at=starts_utc,
                ends_at=ends_utc,
                status=StudioAssignmentStatus.DRAFT.value,
                created_at=now,
                updated_at=now,
            )
        )
    db.commit()
    return _build_booking_response(db, ctx.tenant_id, booking)


def update_draft_booking(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: UpdateStudioBookingRequest,
) -> StudioBookingResponse:
    booking = db.scalar(
        select(StudioBooking)
        .where(StudioBooking.tenant_id == ctx.tenant_id, StudioBooking.id == booking_id)
        .with_for_update()
    )
    if booking is None:
        raise ResourceNotFoundError("Studio booking was not found for the current tenant.")
    if booking.status != StudioBookingStatus.DRAFT.value:
        raise InvalidStateTransitionError("Only draft studio bookings can be edited.")
    if booking.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    new_starts = _to_utc(payload.starts_at) if payload.starts_at is not None else booking.starts_at
    new_ends = _to_utc(payload.ends_at) if payload.ends_at is not None else booking.ends_at
    if new_ends <= new_starts:
        raise InvalidReservationRangeError()

    now = datetime.now(UTC)
    if payload.session_type is not None:
        booking.session_type = payload.session_type.strip()
    if payload.studio_timezone is not None:
        booking.studio_timezone = payload.studio_timezone
    if payload.notes is not None:
        booking.notes = payload.notes
    booking.starts_at = new_starts
    booking.ends_at = new_ends
    booking.version += 1
    booking.updated_by_user_id = ctx.user_id
    booking.updated_at = now

    if payload.assignments is not None:
        deduped = _validate_tenant_resources(db, ctx.tenant_id, payload.assignments)
        db.execute(
            delete(StudioBookingResourceAssignment).where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == booking.id,
            )
        )
        db.flush()
        for assign in deduped:
            db.add(
                StudioBookingResourceAssignment(
                    id=uuid4(),
                    tenant_id=ctx.tenant_id,
                    booking_id=booking.id,
                    resource_id=assign.resource_id,
                    role_label=assign.role_label,
                    starts_at=new_starts,
                    ends_at=new_ends,
                    status=StudioAssignmentStatus.DRAFT.value,
                    created_at=now,
                    updated_at=now,
                )
            )
    else:
        existing_assigns = list(
            db.scalars(
                select(StudioBookingResourceAssignment).where(
                    StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                    StudioBookingResourceAssignment.booking_id == booking.id,
                )
            ).all()
        )
        for ea in existing_assigns:
            ea.starts_at = new_starts
            ea.ends_at = new_ends
            ea.updated_at = now

    db.commit()
    return _build_booking_response(db, ctx.tenant_id, booking)


def confirm_studio_booking(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: ConfirmStudioBookingRequest,
) -> StudioBookingResponse:
    """Atomically confirm a booking and reserve all assigned resources via GiST exclusion."""
    booking = db.scalar(
        select(StudioBooking)
        .where(StudioBooking.tenant_id == ctx.tenant_id, StudioBooking.id == booking_id)
        .with_for_update()
    )
    if booking is None:
        raise ResourceNotFoundError("Studio booking was not found for the current tenant.")
    if booking.status != StudioBookingStatus.DRAFT.value:
        raise InvalidStateTransitionError(
            f"Booking in status '{booking.status}' cannot be confirmed."
        )
    if booking.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment)
            .where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == booking.id,
            )
            .order_by(StudioBookingResourceAssignment.resource_id.asc())
        ).all()
    )
    if not assignments:
        raise InvalidStateTransitionError(
            "Assign at least one studio resource before confirming a booking."
        )

    # Deterministic ascending UUID lock order across assigned resources to prevent deadlocks
    resource_ids = sorted({a.resource_id for a in assignments})
    locked_resources = list(
        db.scalars(
            select(StudioResource)
            .where(
                StudioResource.tenant_id == ctx.tenant_id,
                StudioResource.id.in_(resource_ids),
            )
            .order_by(StudioResource.id.asc())
            .with_for_update()
        ).all()
    )
    if len(locked_resources) != len(resource_ids):
        raise ResourceNotFoundError("One or more assigned resources no longer exist.")
    for res in locked_resources:
        if not res.is_active:
            raise StudioResourceUnavailableError(
                f"Resource '{res.code}' is inactive and cannot be booked."
            )

    # Check active resource unavailability blocks overlapping [starts_at, ends_at)
    overlapping_unavail = db.scalar(
        select(StudioResourceUnavailability).where(
            StudioResourceUnavailability.tenant_id == ctx.tenant_id,
            StudioResourceUnavailability.resource_id.in_(resource_ids),
            StudioResourceUnavailability.status == StudioUnavailabilityStatus.ACTIVE.value,
            StudioResourceUnavailability.starts_at < booking.ends_at,
            StudioResourceUnavailability.ends_at > booking.starts_at,
        )
    )
    if overlapping_unavail is not None:
        raise StudioResourceUnavailableError(
            f"Resource unavailability ({overlapping_unavail.reason_type}) overlaps this booking."
        )

    now = datetime.now(UTC)
    for assign in assignments:
        assign.starts_at = booking.starts_at
        assign.ends_at = booking.ends_at
        assign.status = StudioAssignmentStatus.ACTIVE.value
        assign.updated_at = now

    booking.status = StudioBookingStatus.CONFIRMED.value
    booking.version += 1
    booking.confirmed_by_user_id = ctx.user_id
    booking.confirmed_at = now
    booking.updated_by_user_id = ctx.user_id
    booking.updated_at = now

    customer_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == booking.customer_id,
            )
        )
        or "Customer"
    )
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
        dedupe_key=f"studio_booking:{booking.id}:confirmed:v{booking.version}",
        source_entity_type="studio_booking",
        source_entity_id=booking.id,
        payload={
            "bookingCode": booking.booking_code,
            "sessionType": booking.session_type,
            "customerName": customer_name,
        },
        recipient_label=customer_name,
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23P01":
            raise StudioResourceConflictError() from exc
        raise

    return _build_booking_response(db, ctx.tenant_id, booking)


def cancel_studio_booking(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: CancelStudioBookingRequest,
) -> StudioBookingResponse:
    """Cancel a draft or confirmed booking and release all resource reservations."""
    booking = db.scalar(
        select(StudioBooking)
        .where(StudioBooking.tenant_id == ctx.tenant_id, StudioBooking.id == booking_id)
        .with_for_update()
    )
    if booking is None:
        raise ResourceNotFoundError("Studio booking was not found for the current tenant.")
    if booking.status not in (
        StudioBookingStatus.DRAFT.value,
        StudioBookingStatus.CONFIRMED.value,
    ):
        raise InvalidStateTransitionError(
            f"Booking in status '{booking.status}' cannot be cancelled."
        )
    if booking.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    now = datetime.now(UTC)
    assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment).where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == booking.id,
            )
        ).all()
    )
    for assign in assignments:
        assign.status = StudioAssignmentStatus.RELEASED.value
        assign.updated_at = now

    booking.status = StudioBookingStatus.CANCELLED.value
    booking.cancellation_reason = payload.reason
    booking.cancelled_by_user_id = ctx.user_id
    booking.cancelled_at = now
    booking.version += 1
    booking.updated_by_user_id = ctx.user_id
    booking.updated_at = now

    customer_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == booking.customer_id,
            )
        )
        or "Customer"
    )
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.STUDIO_BOOKING_CANCELLED,
        dedupe_key=f"studio_booking:{booking.id}:cancelled",
        source_entity_type="studio_booking",
        source_entity_id=booking.id,
        payload={
            "bookingCode": booking.booking_code,
            "customerName": customer_name,
            "reason": payload.reason,
        },
        recipient_label=customer_name,
    )
    db.commit()
    return _build_booking_response(db, ctx.tenant_id, booking)


def complete_studio_booking(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: CompleteStudioBookingRequest,
) -> StudioBookingResponse:
    """Mark a confirmed booking completed while retaining full historical auditability."""
    booking = db.scalar(
        select(StudioBooking)
        .where(StudioBooking.tenant_id == ctx.tenant_id, StudioBooking.id == booking_id)
        .with_for_update()
    )
    if booking is None:
        raise ResourceNotFoundError("Studio booking was not found for the current tenant.")
    if booking.status != StudioBookingStatus.CONFIRMED.value:
        raise InvalidStateTransitionError("Only confirmed studio bookings can be completed.")
    if booking.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    now = datetime.now(UTC)
    assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment).where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == booking.id,
            )
        ).all()
    )
    for assign in assignments:
        assign.status = StudioAssignmentStatus.COMPLETED.value
        assign.updated_at = now

    booking.status = StudioBookingStatus.COMPLETED.value
    booking.completed_by_user_id = ctx.user_id
    booking.completed_at = now
    booking.version += 1
    booking.updated_by_user_id = ctx.user_id
    booking.updated_at = now
    db.commit()
    return _build_booking_response(db, ctx.tenant_id, booking)


def get_studio_availability(
    db: Session,
    ctx: TenantContext,
    *,
    starts_at: datetime,
    ends_at: datetime,
    resource_type: StudioResourceType | None = None,
    resource_id: UUID | None = None,
) -> StudioAvailabilityCalendarResponse:
    starts_utc = _to_utc(starts_at)
    ends_utc = _to_utc(ends_at)
    if ends_utc <= starts_utc:
        raise InvalidReservationRangeError()
    if ends_utc - starts_utc > MAX_AVAILABILITY_WINDOW:
        raise InvalidReservationRangeError("Availability window cannot exceed 90 days.")

    res_filters = [StudioResource.tenant_id == ctx.tenant_id]
    if resource_type is not None:
        res_filters.append(StudioResource.resource_type == resource_type.value)
    if resource_id is not None:
        res_filters.append(StudioResource.id == resource_id)

    resources = list(
        db.scalars(
            select(StudioResource)
            .where(*res_filters)
            .order_by(StudioResource.resource_type.asc(), StudioResource.code.asc())
        ).all()
    )
    res_ids = [r.id for r in resources]

    active_assignments: dict[UUID, list[tuple[StudioBookingResourceAssignment, StudioBooking]]] = {
        rid: [] for rid in res_ids
    }
    unavail_by_res: dict[UUID, list[StudioResourceUnavailability]] = {rid: [] for rid in res_ids}

    if res_ids:
        assign_rows = db.execute(
            select(StudioBookingResourceAssignment, StudioBooking)
            .join(
                StudioBooking,
                (StudioBooking.tenant_id == StudioBookingResourceAssignment.tenant_id)
                & (StudioBooking.id == StudioBookingResourceAssignment.booking_id),
            )
            .where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.resource_id.in_(res_ids),
                StudioBookingResourceAssignment.status == StudioAssignmentStatus.ACTIVE.value,
                StudioBookingResourceAssignment.starts_at < ends_utc,
                StudioBookingResourceAssignment.ends_at > starts_utc,
            )
            .order_by(StudioBookingResourceAssignment.starts_at.asc())
        ).all()
        for a_row, b_row in assign_rows:
            active_assignments[a_row.resource_id].append((a_row, b_row))

        unavail_rows = list(
            db.scalars(
                select(StudioResourceUnavailability)
                .where(
                    StudioResourceUnavailability.tenant_id == ctx.tenant_id,
                    StudioResourceUnavailability.resource_id.in_(res_ids),
                    StudioResourceUnavailability.status == StudioUnavailabilityStatus.ACTIVE.value,
                    StudioResourceUnavailability.starts_at < ends_utc,
                    StudioResourceUnavailability.ends_at > starts_utc,
                )
                .order_by(StudioResourceUnavailability.starts_at.asc())
            ).all()
        )
        for u_row in unavail_rows:
            unavail_by_res[u_row.resource_id].append(u_row)

    resource_entries: list[StudioResourceAvailabilityResponse] = []
    for res in resources:
        slots: list[StudioAvailabilitySlotResponse] = []
        has_conflicts = False

        for a_row, b_row in active_assignments[res.id]:
            slots.append(
                StudioAvailabilitySlotResponse(
                    kind="confirmed_booking",
                    reference_id=b_row.id,
                    label=f"{b_row.booking_code} — {b_row.session_type}",
                    starts_at=a_row.starts_at,
                    ends_at=a_row.ends_at,
                    conflict_booking_ids=[],
                )
            )

        for u_row in unavail_by_res[res.id]:
            conflicting = [
                b_row.id
                for a_row, b_row in active_assignments[res.id]
                if a_row.starts_at < u_row.ends_at and a_row.ends_at > u_row.starts_at
            ]
            if conflicting:
                has_conflicts = True
            slots.append(
                StudioAvailabilitySlotResponse(
                    kind="unavailability",
                    reference_id=u_row.id,
                    label=f"Unavailable ({u_row.reason_type})",
                    starts_at=u_row.starts_at,
                    ends_at=u_row.ends_at,
                    conflict_booking_ids=conflicting,
                )
            )

        slots.sort(key=lambda s: s.starts_at)
        resource_entries.append(
            StudioResourceAvailabilityResponse(
                resource=StudioResourceResponse.model_validate(res),
                slots=slots,
                has_conflicts=has_conflicts,
            )
        )

    return StudioAvailabilityCalendarResponse(
        starts_at=starts_utc,
        ends_at=ends_utc,
        default_timezone="Asia/Ho_Chi_Minh",
        resources=resource_entries,
    )
