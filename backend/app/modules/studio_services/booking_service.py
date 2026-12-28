from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    IdempotencyConflictError,
    InvalidQueryParameterError,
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
from app.modules.rental.models import RentalOrder
from app.modules.scheduling.models import (
    StudioAssignmentStatus,
    StudioBooking,
    StudioBookingResourceAssignment,
    StudioBookingStatus,
    StudioResource,
    StudioResourceUnavailability,
    StudioUnavailabilityStatus,
)
from app.modules.scheduling.schemas import (
    StudioBookingAssignmentResponse,
    StudioBookingResponse,
)
from app.modules.studio_services.booking_schemas import (
    CancelServiceBookingRequest,
    CompleteServiceSessionRequest,
    ConfirmServiceBookingRequest,
    CreateServiceBookingRequest,
    LinkedRentalStatusResponse,
    RescheduleServiceBookingSessionRequest,
    ServiceBookingResponse,
    ServiceBookingSessionResponse,
)
from app.modules.studio_services.models import (
    ServiceBookingStatus,
    ServicePackageItemType,
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
    StudioServiceIdempotencyRecord,
    StudioServicePackage,
    StudioServicePackageItem,
    StudioServicePackageVersion,
)
from app.modules.tenancy.context import TenantContext


def _fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _check_idempotency(
    db: Session,
    *,
    tenant_id: UUID,
    operation: str,
    idempotency_key: str | None,
    fingerprint: str,
) -> ServiceBookingResponse | None:
    if not idempotency_key or not idempotency_key.strip():
        return None
    rec = db.scalar(
        select(StudioServiceIdempotencyRecord).where(
            StudioServiceIdempotencyRecord.tenant_id == tenant_id,
            StudioServiceIdempotencyRecord.operation == operation,
            StudioServiceIdempotencyRecord.idempotency_key == idempotency_key.strip(),
        )
    )
    if rec is None:
        return None
    if rec.request_fingerprint != fingerprint:
        raise IdempotencyConflictError()
    return ServiceBookingResponse.model_validate(rec.response_body_json)


def _save_idempotency(
    db: Session,
    *,
    tenant_id: UUID,
    operation: str,
    idempotency_key: str | None,
    fingerprint: str,
    status_code: int,
    response: ServiceBookingResponse,
) -> None:
    if not idempotency_key or not idempotency_key.strip():
        return
    db.add(
        StudioServiceIdempotencyRecord(
            tenant_id=tenant_id,
            operation=operation,
            idempotency_key=idempotency_key.strip(),
            request_fingerprint=fingerprint,
            response_status_code=status_code,
            response_body_json=response.model_dump(mode="json", by_alias=False),
        )
    )


def _build_studio_booking_dto(
    db: Session,
    tenant_id: UUID,
    booking: StudioBooking,
    customer_name: str,
) -> StudioBookingResponse:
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
    res_map: dict[UUID, StudioResource] = {}
    if res_ids:
        res_map = {
            r.id: r
            for r in db.scalars(
                select(StudioResource).where(
                    StudioResource.tenant_id == tenant_id,
                    StudioResource.id.in_(res_ids),
                )
            ).all()
        }
    resp = StudioBookingResponse.model_validate(booking)
    resp.customer_name = customer_name
    resp.assignments = [
        StudioBookingAssignmentResponse(
            id=a.id,
            resource_id=a.resource_id,
            resource_code=res_map[a.resource_id].code if a.resource_id in res_map else "",
            resource_name=res_map[a.resource_id].name if a.resource_id in res_map else "",
            resource_type=(
                res_map[a.resource_id].resource_type if a.resource_id in res_map else ""
            ),
            role_label=a.role_label,
            starts_at=a.starts_at,
            ends_at=a.ends_at,
            status=StudioAssignmentStatus(a.status),
        )
        for a in assignments
    ]
    return resp


def _build_service_booking_response(
    db: Session,
    tenant_id: UUID,
    svc: StudioServiceBooking,
) -> ServiceBookingResponse:
    customer_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == tenant_id,
                Customer.id == svc.customer_id,
            )
        )
        or ""
    )

    session_links = list(
        db.scalars(
            select(StudioServiceBookingSession)
            .where(
                StudioServiceBookingSession.tenant_id == tenant_id,
                StudioServiceBookingSession.service_booking_id == svc.id,
            )
            .order_by(
                StudioServiceBookingSession.session_sequence.asc(),
                StudioServiceBookingSession.created_at.asc(),
            )
        ).all()
    )
    booking_ids = [s.studio_booking_id for s in session_links]
    bookings_by_id: dict[UUID, StudioBooking] = {}
    if booking_ids:
        bookings_by_id = {
            b.id: b
            for b in db.scalars(
                select(StudioBooking).where(
                    StudioBooking.tenant_id == tenant_id,
                    StudioBooking.id.in_(booking_ids),
                )
            ).all()
        }

    includes_costume = bool(svc.package_snapshot_json.get("includesCostumeRental", False))
    rental_order: RentalOrder | None = None
    if svc.linked_rental_order_id is not None:
        rental_order = db.scalar(
            select(RentalOrder).where(
                RentalOrder.tenant_id == tenant_id,
                RentalOrder.id == svc.linked_rental_order_id,
            )
        )

    if rental_order is not None:
        secured = rental_order.status in ("confirmed", "checked_out")
        rental_notice = (
            "Linked DressRent order is confirmed."
            if secured
            else (
                f"Linked DressRent order {rental_order.order_code} is '{rental_order.status}'. "
                "Costume inventory is NOT secured by photo session confirmation."
            )
        )
    elif includes_costume:
        secured = False
        rental_notice = (
            "Package includes a costume component, but no DressRent order is linked yet. "
            "Costume inventory is NOT secured until DressRent confirmation policy is approved."
        )
    else:
        secured = False
        rental_notice = "Package does not include a DressRent costume component."

    linked_rental = LinkedRentalStatusResponse(
        rental_order_id=rental_order.id if rental_order else None,
        rental_order_code=rental_order.order_code if rental_order else None,
        rental_order_status=rental_order.status if rental_order else None,
        includes_costume_in_package=includes_costume,
        costume_secured=secured,
        notice=rental_notice,
    )

    resp = ServiceBookingResponse.model_validate(svc)
    resp.customer_name = customer_name
    resp.package_snapshot = dict(svc.package_snapshot_json)
    resp.linked_rental = linked_rental
    resp.sessions = [
        ServiceBookingSessionResponse(
            id=link.id,
            session_sequence=link.session_sequence,
            is_current=link.is_current,
            rescheduled_from_session_id=link.rescheduled_from_session_id,
            studio_booking=_build_studio_booking_dto(
                db, tenant_id, bookings_by_id[link.studio_booking_id], customer_name
            ),
        )
        for link in session_links
        if link.studio_booking_id in bookings_by_id
    ]
    return resp


def _validate_resources_in_tenant(
    db: Session,
    tenant_id: UUID,
    resource_ids: set[UUID],
) -> dict[UUID, StudioResource]:
    if not resource_ids:
        return {}
    rows = list(
        db.scalars(
            select(StudioResource).where(
                StudioResource.tenant_id == tenant_id,
                StudioResource.id.in_(resource_ids),
            )
        ).all()
    )
    by_id = {r.id: r for r in rows}
    if len(by_id) != len(resource_ids):
        raise ResourceNotFoundError(
            "One or more assigned studio resources do not exist in this tenant."
        )
    return by_id


def _verify_required_resource_types(
    package_snapshot: dict[str, Any],
    assigned_resources: list[StudioResource],
) -> None:
    required_counts: dict[str, int] = {}
    for req in package_snapshot.get("requiredResourceRequirements", []):
        rt = str(req["resourceType"])
        qty = int(req.get("quantity", 1))
        required_counts[rt] = required_counts.get(rt, 0) + qty

    actual_counts: dict[str, int] = {}
    for res in assigned_resources:
        actual_counts[res.resource_type] = actual_counts.get(res.resource_type, 0) + 1

    missing = [
        f"{rt} (need {need}, assigned {actual_counts.get(rt, 0)})"
        for rt, need in required_counts.items()
        if actual_counts.get(rt, 0) < need
    ]
    if missing:
        raise InvalidStateTransitionError(
            "Assigned resources do not satisfy package requirements: " + ", ".join(missing)
        )


def _lock_and_validate_resources_for_window(
    db: Session,
    *,
    tenant_id: UUID,
    resource_ids: list[UUID],
    starts_at: datetime,
    ends_at: datetime,
) -> dict[UUID, StudioResource]:
    """Deterministic ascending UUID locking + active & unavailability verification."""
    sorted_ids = sorted(set(resource_ids))
    if not sorted_ids:
        raise InvalidStateTransitionError(
            "At least one studio resource must be assigned before confirmation."
        )
    locked = list(
        db.scalars(
            select(StudioResource)
            .where(
                StudioResource.tenant_id == tenant_id,
                StudioResource.id.in_(sorted_ids),
            )
            .order_by(StudioResource.id.asc())
            .with_for_update()
        ).all()
    )
    by_id = {r.id: r for r in locked}
    if len(by_id) != len(sorted_ids):
        raise ResourceNotFoundError("One or more assigned resources no longer exist.")
    for res in locked:
        if not res.is_active:
            raise StudioResourceUnavailableError(
                f"Resource '{res.code}' is inactive and cannot be confirmed."
            )

    unav = db.scalar(
        select(StudioResourceUnavailability).where(
            StudioResourceUnavailability.tenant_id == tenant_id,
            StudioResourceUnavailability.resource_id.in_(sorted_ids),
            StudioResourceUnavailability.status == StudioUnavailabilityStatus.ACTIVE.value,
            StudioResourceUnavailability.starts_at < ends_at,
            StudioResourceUnavailability.ends_at > starts_at,
        )
    )
    if unav is not None:
        raise StudioResourceUnavailableError(
            f"Assigned resource has an active unavailability block ({unav.reason_type}) "
            "overlapping the requested session window."
        )
    return by_id


MAX_CALENDAR_QUERY_DAYS = 93


def _validate_calendar_range(
    starts_at: datetime | None,
    ends_at: datetime | None,
) -> tuple[datetime, datetime] | None:
    if starts_at is None and ends_at is None:
        return None
    if starts_at is None or ends_at is None:
        raise InvalidQueryParameterError(
            "Both startsAt and endsAt must be provided together when filtering by date range."
        )
    if (
        starts_at.tzinfo is None
        or starts_at.utcoffset() is None
        or ends_at.tzinfo is None
        or ends_at.utcoffset() is None
    ):
        raise InvalidQueryParameterError(
            "startsAt and endsAt must include an explicit timezone offset."
        )
    starts_utc = starts_at.astimezone(UTC)
    ends_utc = ends_at.astimezone(UTC)
    if ends_utc <= starts_utc:
        raise InvalidQueryParameterError("endsAt must be strictly greater than startsAt.")
    if (ends_utc - starts_utc) > timedelta(days=MAX_CALENDAR_QUERY_DAYS):
        raise InvalidQueryParameterError(
            f"Date range cannot exceed {MAX_CALENDAR_QUERY_DAYS} days."
        )
    return starts_utc, ends_utc


def _build_service_booking_responses_batch(
    db: Session,
    tenant_id: UUID,
    svcs: list[StudioServiceBooking],
) -> list[ServiceBookingResponse]:
    """Batch-hydrate a page of service bookings in O(1) SQL round-trips."""
    if not svcs:
        return []

    svc_ids = [s.id for s in svcs]
    customer_ids = {s.customer_id for s in svcs}
    rental_order_ids = {
        s.linked_rental_order_id for s in svcs if s.linked_rental_order_id is not None
    }

    customer_names: dict[UUID, str] = {
        cid: name
        for cid, name in db.execute(
            select(Customer.id, Customer.full_name).where(
                Customer.tenant_id == tenant_id,
                Customer.id.in_(customer_ids),
            )
        ).all()
    }

    rental_orders_by_id: dict[UUID, RentalOrder] = {}
    if rental_order_ids:
        rental_orders_by_id = {
            o.id: o
            for o in db.scalars(
                select(RentalOrder).where(
                    RentalOrder.tenant_id == tenant_id,
                    RentalOrder.id.in_(rental_order_ids),
                )
            ).all()
        }

    all_links = list(
        db.scalars(
            select(StudioServiceBookingSession)
            .where(
                StudioServiceBookingSession.tenant_id == tenant_id,
                StudioServiceBookingSession.service_booking_id.in_(svc_ids),
            )
            .order_by(
                StudioServiceBookingSession.session_sequence.asc(),
                StudioServiceBookingSession.created_at.asc(),
            )
        ).all()
    )
    links_by_svc: dict[UUID, list[StudioServiceBookingSession]] = {}
    booking_ids: set[UUID] = set()
    for lnk in all_links:
        links_by_svc.setdefault(lnk.service_booking_id, []).append(lnk)
        booking_ids.add(lnk.studio_booking_id)

    bookings_by_id: dict[UUID, StudioBooking] = {}
    assignments_by_booking: dict[UUID, list[StudioBookingResourceAssignment]] = {}
    res_map: dict[UUID, StudioResource] = {}
    if booking_ids:
        bookings_by_id = {
            b.id: b
            for b in db.scalars(
                select(StudioBooking).where(
                    StudioBooking.tenant_id == tenant_id,
                    StudioBooking.id.in_(booking_ids),
                )
            ).all()
        }
        all_assignments = list(
            db.scalars(
                select(StudioBookingResourceAssignment)
                .where(
                    StudioBookingResourceAssignment.tenant_id == tenant_id,
                    StudioBookingResourceAssignment.booking_id.in_(booking_ids),
                )
                .order_by(StudioBookingResourceAssignment.created_at.asc())
            ).all()
        )
        res_ids: set[UUID] = set()
        for a in all_assignments:
            assignments_by_booking.setdefault(a.booking_id, []).append(a)
            res_ids.add(a.resource_id)
        if res_ids:
            res_map = {
                r.id: r
                for r in db.scalars(
                    select(StudioResource).where(
                        StudioResource.tenant_id == tenant_id,
                        StudioResource.id.in_(res_ids),
                    )
                ).all()
            }

    results: list[ServiceBookingResponse] = []
    for svc in svcs:
        customer_name = customer_names.get(svc.customer_id, "")
        includes_costume = bool(svc.package_snapshot_json.get("includesCostumeRental", False))
        rental_order = (
            rental_orders_by_id.get(svc.linked_rental_order_id)
            if svc.linked_rental_order_id is not None
            else None
        )
        if rental_order is not None:
            secured = rental_order.status in ("confirmed", "checked_out")
            rental_notice = (
                "Linked DressRent order is confirmed."
                if secured
                else (
                    f"Linked DressRent order {rental_order.order_code} is '{rental_order.status}'. "
                    "Costume inventory is NOT secured by photo session confirmation."
                )
            )
        elif includes_costume:
            secured = False
            rental_notice = (
                "Package includes a costume component, but no DressRent order is linked yet. "
                "Costume inventory is NOT secured until DressRent confirmation policy is approved."
            )
        else:
            secured = False
            rental_notice = "Package does not include a DressRent costume component."

        linked_rental = LinkedRentalStatusResponse(
            rental_order_id=rental_order.id if rental_order else None,
            rental_order_code=rental_order.order_code if rental_order else None,
            rental_order_status=rental_order.status if rental_order else None,
            includes_costume_in_package=includes_costume,
            costume_secured=secured,
            notice=rental_notice,
        )

        resp = ServiceBookingResponse.model_validate(svc)
        resp.customer_name = customer_name
        resp.package_snapshot = dict(svc.package_snapshot_json)
        resp.linked_rental = linked_rental
        session_dtos: list[ServiceBookingSessionResponse] = []
        for link in links_by_svc.get(svc.id, []):
            sb = bookings_by_id.get(link.studio_booking_id)
            if sb is None:
                continue
            sb_dto = StudioBookingResponse.model_validate(sb)
            sb_dto.customer_name = customer_name
            sb_dto.assignments = [
                StudioBookingAssignmentResponse(
                    id=a.id,
                    resource_id=a.resource_id,
                    resource_code=res_map[a.resource_id].code if a.resource_id in res_map else "",
                    resource_name=res_map[a.resource_id].name if a.resource_id in res_map else "",
                    resource_type=(
                        res_map[a.resource_id].resource_type if a.resource_id in res_map else ""
                    ),
                    role_label=a.role_label,
                    starts_at=a.starts_at,
                    ends_at=a.ends_at,
                    status=StudioAssignmentStatus(a.status),
                )
                for a in assignments_by_booking.get(sb.id, [])
            ]
            session_dtos.append(
                ServiceBookingSessionResponse(
                    id=link.id,
                    session_sequence=link.session_sequence,
                    is_current=link.is_current,
                    rescheduled_from_session_id=link.rescheduled_from_session_id,
                    studio_booking=sb_dto,
                )
            )
        resp.sessions = session_dtos
        results.append(resp)
    return results


def list_service_bookings(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: ServiceBookingStatus | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ServiceBookingResponse], int]:
    validated_range = _validate_calendar_range(starts_at, ends_at)

    filters: list[Any] = [StudioServiceBooking.tenant_id == ctx.tenant_id]
    if status_filter is not None:
        filters.append(StudioServiceBooking.status == status_filter.value)

    if validated_range is not None:
        starts_utc, ends_utc = validated_range
        # Half-open interval overlap [starts_utc, ends_utc):
        # A service booking intersects iff at least one current session satisfies:
        #   session.starts_at < ends_utc AND session.ends_at > starts_utc
        # EXISTS semi-join guarantees exact deduplication for multi-session bookings.
        overlap_exists = exists(
            select(1)
            .select_from(StudioServiceBookingSession)
            .join(
                StudioBooking,
                and_(
                    StudioBooking.tenant_id == StudioServiceBookingSession.tenant_id,
                    StudioBooking.id == StudioServiceBookingSession.studio_booking_id,
                ),
            )
            .where(
                StudioServiceBookingSession.tenant_id == StudioServiceBooking.tenant_id,
                StudioServiceBookingSession.service_booking_id == StudioServiceBooking.id,
                StudioServiceBookingSession.is_current.is_(True),
                StudioBooking.starts_at < ends_utc,
                StudioBooking.ends_at > starts_utc,
            )
        )
        filters.append(overlap_exists)

    count_stmt = select(func.count(StudioServiceBooking.id)).where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    rows = list(
        db.scalars(
            select(StudioServiceBooking)
            .where(*filters)
            .order_by(
                StudioServiceBooking.created_at.desc(),
                StudioServiceBooking.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return _build_service_booking_responses_batch(db, ctx.tenant_id, rows), total


def get_service_booking(
    db: Session,
    ctx: TenantContext,
    *,
    service_booking_id: UUID,
) -> ServiceBookingResponse:
    svc = db.scalar(
        select(StudioServiceBooking).where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == service_booking_id,
        )
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found.")
    return _build_service_booking_response(db, ctx.tenant_id, svc)


def create_service_booking_draft(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreateServiceBookingRequest,
    idempotency_key: str | None = None,
    auto_commit: bool = True,
) -> ServiceBookingResponse:
    fp = _fingerprint(payload.model_dump(mode="json"))
    cached = _check_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="create_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
    )
    if cached is not None:
        return cached

    # Verify customer in tenant
    cust = db.scalar(
        select(Customer).where(
            Customer.tenant_id == ctx.tenant_id,
            Customer.id == payload.customer_id,
        )
    )
    if cust is None:
        raise ResourceNotFoundError("Customer not found in this tenant.")

    # Verify published package version in tenant
    ver = db.scalar(
        select(StudioServicePackageVersion).where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.id == payload.package_version_id,
        )
    )
    if ver is None:
        raise ResourceNotFoundError("Service package version not found in this tenant.")
    if ver.status != ServicePackageVersionStatus.PUBLISHED.value:
        raise InvalidStateTransitionError(
            "Service bookings can only be created from a published package version."
        )
    pkg = db.scalar(
        select(StudioServicePackage).where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == ver.package_id,
        )
    )
    if pkg is None or pkg.status == ServicePackageStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Cannot book an archived service package.")

    # Verify optional linked DressRent order belongs to same tenant & customer (NEVER confirm it!)
    if payload.linked_rental_order_id is not None:
        order = db.scalar(
            select(RentalOrder).where(
                RentalOrder.tenant_id == ctx.tenant_id,
                RentalOrder.id == payload.linked_rental_order_id,
            )
        )
        if order is None:
            raise ResourceNotFoundError("Linked DressRent order not found in this tenant.")
        if order.customer_id != payload.customer_id:
            raise InvalidStateTransitionError(
                "Linked DressRent order belongs to a different customer."
            )

    # Validate all referenced resources belong to this tenant
    all_res_ids = {a.resource_id for s in payload.sessions for a in s.assignments}
    _validate_resources_in_tenant(db, ctx.tenant_id, all_res_ids)

    # Build immutable package snapshot frozen onto the booking
    pkg_items = list(
        db.scalars(
            select(StudioServicePackageItem).where(
                StudioServicePackageItem.tenant_id == ctx.tenant_id,
                StudioServicePackageItem.package_version_id == ver.id,
            )
        ).all()
    )
    req_reqs = [
        {
            "resourceType": item.resource_type,
            "quantity": item.quantity,
            "label": item.label,
        }
        for item in pkg_items
        if item.item_type == ServicePackageItemType.RESOURCE_REQUIREMENT
        and item.resource_type is not None
        and item.is_required
    ]
    snapshot: dict[str, Any] = {
        "packageCode": pkg.code,
        "packageName": ver.name_snapshot,
        "versionNumber": ver.version_number,
        "category": ver.category_snapshot,
        "plannedDurationMinutes": ver.planned_duration_minutes,
        "requiredSessionsCount": ver.required_sessions_count,
        "includedEditedPhotosCount": ver.included_edited_photos_count,
        "includedDeliveredPhotosCount": ver.included_delivered_photos_count,
        "includesMakeup": ver.includes_makeup,
        "includesCostumeRental": ver.includes_costume_rental,
        "costumeAllowanceCount": ver.costume_allowance_count,
        "referencePriceVnd": ver.reference_price_vnd,
        "currency": ver.currency,
        "requiredResourceRequirements": req_reqs,
    }

    svc = StudioServiceBooking(
        tenant_id=ctx.tenant_id,
        booking_code=payload.booking_code,
        customer_id=payload.customer_id,
        package_id=pkg.id,
        package_version_id=ver.id,
        package_snapshot_json=snapshot,
        linked_rental_order_id=payload.linked_rental_order_id,
        status=ServiceBookingStatus.DRAFT.value,
        version=1,
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
    )
    db.add(svc)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                f"Service booking code '{payload.booking_code}' already exists in this tenant."
            ) from exc
        raise

    # Create draft P9 studio_bookings + draft assignments (drafts NEVER consume availability!)
    for idx, sess_in in enumerate(payload.sessions, start=1):
        starts_utc = sess_in.starts_at.astimezone(UTC)
        ends_utc = sess_in.ends_at.astimezone(UTC)
        sb_code = (
            f"{payload.booking_code}-S{idx}"
            if len(payload.sessions) > 1
            else f"{payload.booking_code}-S1"
        )
        sb = StudioBooking(
            tenant_id=ctx.tenant_id,
            customer_id=payload.customer_id,
            booking_code=sb_code,
            session_type=f"{ver.name_snapshot} (Session {idx})",
            status=StudioBookingStatus.DRAFT.value,
            starts_at=starts_utc,
            ends_at=ends_utc,
            studio_timezone=sess_in.studio_timezone,
            notes=sess_in.notes,
            version=1,
            created_by_user_id=ctx.user_id,
            updated_by_user_id=ctx.user_id,
        )
        db.add(sb)
        db.flush()

        seen_res: set[UUID] = set()
        for asgn in sess_in.assignments:
            if asgn.resource_id in seen_res:
                continue
            seen_res.add(asgn.resource_id)
            db.add(
                StudioBookingResourceAssignment(
                    tenant_id=ctx.tenant_id,
                    booking_id=sb.id,
                    resource_id=asgn.resource_id,
                    role_label=asgn.role_label,
                    starts_at=starts_utc,
                    ends_at=ends_utc,
                    status=StudioAssignmentStatus.DRAFT.value,
                )
            )

        db.add(
            StudioServiceBookingSession(
                tenant_id=ctx.tenant_id,
                service_booking_id=svc.id,
                studio_booking_id=sb.id,
                session_sequence=idx,
                is_current=True,
            )
        )

    db.flush()
    resp = _build_service_booking_response(db, ctx.tenant_id, svc)
    _save_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="create_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
        status_code=201,
        response=resp,
    )
    if not auto_commit:
        db.flush()
        return resp
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            replayed = _check_idempotency(
                db,
                tenant_id=ctx.tenant_id,
                operation="create_service_booking",
                idempotency_key=idempotency_key,
                fingerprint=fp,
            )
            if replayed is not None:
                return replayed
            raise ResourceConflictError("Duplicate booking or session code.") from exc
        raise
    return resp


def confirm_service_booking(
    db: Session,
    ctx: TenantContext,
    *,
    service_booking_id: UUID,
    payload: ConfirmServiceBookingRequest,
    idempotency_key: str | None = None,
) -> ServiceBookingResponse:
    """Atomically confirm a service booking and ALL linked P9 studio sessions in one transaction."""
    fp = _fingerprint({"serviceBookingId": str(service_booking_id), **payload.model_dump()})
    cached = _check_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="confirm_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
    )
    if cached is not None:
        return cached

    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == service_booking_id,
        )
        .with_for_update()
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found.")
    if svc.version != payload.expected_version:
        raise OptimisticConcurrencyError(
            "Service booking was modified concurrently. Refresh and retry."
        )
    if svc.status != ServiceBookingStatus.DRAFT.value:
        raise InvalidStateTransitionError(
            f"Only draft service bookings can be confirmed (current status: '{svc.status}')."
        )

    session_links = list(
        db.scalars(
            select(StudioServiceBookingSession)
            .where(
                StudioServiceBookingSession.tenant_id == ctx.tenant_id,
                StudioServiceBookingSession.service_booking_id == svc.id,
                StudioServiceBookingSession.is_current.is_(True),
            )
            .order_by(StudioServiceBookingSession.session_sequence.asc())
        ).all()
    )
    if not session_links:
        raise InvalidStateTransitionError("Service booking has no scheduled sessions to confirm.")

    now = datetime.now(UTC)
    for link in session_links:
        sb = db.scalar(
            select(StudioBooking)
            .where(
                StudioBooking.tenant_id == ctx.tenant_id,
                StudioBooking.id == link.studio_booking_id,
            )
            .with_for_update()
        )
        if sb is None or sb.status != StudioBookingStatus.DRAFT.value:
            raise InvalidStateTransitionError("Linked studio session is not in draft state.")

        assignments = list(
            db.scalars(
                select(StudioBookingResourceAssignment).where(
                    StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                    StudioBookingResourceAssignment.booking_id == sb.id,
                )
            ).all()
        )
        res_map = _lock_and_validate_resources_for_window(
            db,
            tenant_id=ctx.tenant_id,
            resource_ids=[a.resource_id for a in assignments],
            starts_at=sb.starts_at,
            ends_at=sb.ends_at,
        )
        _verify_required_resource_types(
            svc.package_snapshot_json,
            [res_map[a.resource_id] for a in assignments],
        )

        for asgn in assignments:
            asgn.status = StudioAssignmentStatus.ACTIVE.value
        sb.status = StudioBookingStatus.CONFIRMED.value
        sb.version += 1
        sb.confirmed_by_user_id = ctx.user_id
        sb.confirmed_at = now
        sb.updated_by_user_id = ctx.user_id
        sb.updated_at = now

    svc.status = ServiceBookingStatus.CONFIRMED.value
    svc.version += 1
    svc.confirmed_by_user_id = ctx.user_id
    svc.confirmed_at = now
    svc.updated_by_user_id = ctx.user_id
    svc.updated_at = now

    try:
        # Flush triggers P9 PostgreSQL GiST exclusion constraint atomically for ALL sessions!
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23P01":
            raise StudioResourceConflictError() from exc
        raise

    resp = _build_service_booking_response(db, ctx.tenant_id, svc)
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.STUDIO_BOOKING_CONFIRMED,
        dedupe_key=f"service_booking:{svc.id}:confirmed:v{svc.version}",
        source_entity_type="studio_service_booking",
        source_entity_id=svc.id,
        payload={
            "bookingCode": svc.booking_code,
            "sessionType": str(svc.package_snapshot_json.get("packageName", "Studio Session")),
            "customerName": resp.customer_name,
        },
        recipient_label=resp.customer_name,
    )
    _save_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="confirm_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
        status_code=200,
        response=resp,
    )
    db.commit()
    return resp


def reschedule_service_booking_session(
    db: Session,
    ctx: TenantContext,
    *,
    service_booking_id: UUID,
    payload: RescheduleServiceBookingSessionRequest,
    idempotency_key: str | None = None,
) -> ServiceBookingResponse:
    """Atomically reschedule one session without silently destroying prior confirmed history.

    If the new slot/resources fail availability or PostgreSQL 23P01 exclusion constraints, the
    entire transaction rolls back so the original confirmed booking remains intact!
    """
    fp = _fingerprint(
        {"serviceBookingId": str(service_booking_id), **payload.model_dump(mode="json")}
    )
    cached = _check_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="reschedule_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
    )
    if cached is not None:
        return cached

    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == service_booking_id,
        )
        .with_for_update()
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found.")
    if svc.version != payload.expected_version:
        raise OptimisticConcurrencyError(
            "Service booking was modified concurrently. Refresh and retry."
        )
    if svc.status not in (
        ServiceBookingStatus.CONFIRMED.value,
        ServiceBookingStatus.IN_PRODUCTION.value,
    ):
        raise InvalidStateTransitionError(
            "Only confirmed or in-production service bookings can be rescheduled."
        )

    old_link = db.scalar(
        select(StudioServiceBookingSession)
        .where(
            StudioServiceBookingSession.tenant_id == ctx.tenant_id,
            StudioServiceBookingSession.service_booking_id == svc.id,
            StudioServiceBookingSession.id == payload.session_link_id,
            StudioServiceBookingSession.is_current.is_(True),
        )
        .with_for_update()
    )
    if old_link is None:
        raise ResourceNotFoundError("Active service booking session not found.")

    old_sb = db.scalar(
        select(StudioBooking)
        .where(
            StudioBooking.tenant_id == ctx.tenant_id,
            StudioBooking.id == old_link.studio_booking_id,
        )
        .with_for_update()
    )
    if old_sb is None or old_sb.status != StudioBookingStatus.CONFIRMED.value:
        raise InvalidStateTransitionError(
            "Only confirmed sessions can be rescheduled (completed/cancelled sessions cannot)."
        )

    starts_utc = payload.new_starts_at.astimezone(UTC)
    ends_utc = payload.new_ends_at.astimezone(UTC)
    now = datetime.now(UTC)

    # Release old session assignments first inside the SAME transaction (so moving a slot slightly
    # forward for the same resource won't self-conflict, while any external conflict rolls back!)
    old_assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment).where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == old_sb.id,
            )
        ).all()
    )
    for oa in old_assignments:
        oa.status = StudioAssignmentStatus.RELEASED.value
    old_sb.status = StudioBookingStatus.CANCELLED.value
    old_sb.cancellation_reason = f"Rescheduled: {payload.reason}"
    old_sb.cancelled_by_user_id = ctx.user_id
    old_sb.cancelled_at = now
    old_sb.version += 1
    old_sb.updated_by_user_id = ctx.user_id
    old_sb.updated_at = now
    old_link.is_current = False

    # Validate & lock new resources in deterministic order
    res_map = _lock_and_validate_resources_for_window(
        db,
        tenant_id=ctx.tenant_id,
        resource_ids=[a.resource_id for a in payload.assignments],
        starts_at=starts_utc,
        ends_at=ends_utc,
    )
    _verify_required_resource_types(
        svc.package_snapshot_json,
        [res_map[a.resource_id] for a in payload.assignments],
    )

    # Create new confirmed studio_booking preserving full history link
    resched_suffix = int(now.timestamp()) % 100000
    new_sb = StudioBooking(
        tenant_id=ctx.tenant_id,
        customer_id=svc.customer_id,
        booking_code=f"{svc.booking_code}-S{old_link.session_sequence}-R{resched_suffix}",
        session_type=old_sb.session_type,
        status=StudioBookingStatus.CONFIRMED.value,
        starts_at=starts_utc,
        ends_at=ends_utc,
        studio_timezone=payload.studio_timezone,
        notes=old_sb.notes,
        version=1,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
        confirmed_by_user_id=ctx.user_id,
        confirmed_at=now,
    )
    db.add(new_sb)
    db.flush()

    seen_res: set[UUID] = set()
    for asgn in payload.assignments:
        if asgn.resource_id in seen_res:
            continue
        seen_res.add(asgn.resource_id)
        db.add(
            StudioBookingResourceAssignment(
                tenant_id=ctx.tenant_id,
                booking_id=new_sb.id,
                resource_id=asgn.resource_id,
                role_label=asgn.role_label,
                starts_at=starts_utc,
                ends_at=ends_utc,
                status=StudioAssignmentStatus.ACTIVE.value,
            )
        )

    db.add(
        StudioServiceBookingSession(
            tenant_id=ctx.tenant_id,
            service_booking_id=svc.id,
            studio_booking_id=new_sb.id,
            session_sequence=old_link.session_sequence,
            is_current=True,
            rescheduled_from_session_id=old_link.id,
        )
    )
    svc.version += 1
    svc.updated_by_user_id = ctx.user_id
    svc.updated_at = now

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23P01":
            raise StudioResourceConflictError() from exc
        raise

    resp = _build_service_booking_response(db, ctx.tenant_id, svc)
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.STUDIO_BOOKING_RESCHEDULED,
        dedupe_key=f"service_booking:{svc.id}:rescheduled:{new_sb.id}",
        source_entity_type="studio_service_booking",
        source_entity_id=svc.id,
        payload={
            "bookingCode": svc.booking_code,
            "customerName": resp.customer_name,
            "reason": payload.reason,
        },
        recipient_label=resp.customer_name,
    )
    _save_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        operation="reschedule_service_booking",
        idempotency_key=idempotency_key,
        fingerprint=fp,
        status_code=200,
        response=resp,
    )
    db.commit()
    return resp


def cancel_service_booking(
    db: Session,
    ctx: TenantContext,
    *,
    service_booking_id: UUID,
    payload: CancelServiceBookingRequest,
) -> ServiceBookingResponse:
    """Cancel a service booking, releasing all active P9 resource slots without deleting albums."""
    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == service_booking_id,
        )
        .with_for_update()
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found.")
    if svc.version != payload.expected_version:
        raise OptimisticConcurrencyError(
            "Service booking was modified concurrently. Refresh and retry."
        )
    if svc.status in (ServiceBookingStatus.COMPLETED.value, ServiceBookingStatus.CANCELLED.value):
        raise InvalidStateTransitionError(
            f"Service booking in status '{svc.status}' cannot be cancelled."
        )

    now = datetime.now(UTC)
    links = list(
        db.scalars(
            select(StudioServiceBookingSession).where(
                StudioServiceBookingSession.tenant_id == ctx.tenant_id,
                StudioServiceBookingSession.service_booking_id == svc.id,
                StudioServiceBookingSession.is_current.is_(True),
            )
        ).all()
    )
    for link in links:
        sb = db.scalar(
            select(StudioBooking)
            .where(
                StudioBooking.tenant_id == ctx.tenant_id,
                StudioBooking.id == link.studio_booking_id,
            )
            .with_for_update()
        )
        if sb is not None and sb.status in (
            StudioBookingStatus.DRAFT.value,
            StudioBookingStatus.CONFIRMED.value,
        ):
            assignments = list(
                db.scalars(
                    select(StudioBookingResourceAssignment).where(
                        StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                        StudioBookingResourceAssignment.booking_id == sb.id,
                    )
                ).all()
            )
            for asgn in assignments:
                asgn.status = StudioAssignmentStatus.RELEASED.value
            sb.status = StudioBookingStatus.CANCELLED.value
            sb.cancellation_reason = payload.reason
            sb.cancelled_by_user_id = ctx.user_id
            sb.cancelled_at = now
            sb.version += 1
            sb.updated_by_user_id = ctx.user_id
            sb.updated_at = now

    svc.status = ServiceBookingStatus.CANCELLED.value
    svc.cancellation_reason = payload.reason
    svc.cancelled_by_user_id = ctx.user_id
    svc.cancelled_at = now
    svc.version += 1
    svc.updated_by_user_id = ctx.user_id
    svc.updated_at = now

    cust_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == svc.customer_id,
            )
        )
        or "Customer"
    )
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.STUDIO_BOOKING_CANCELLED,
        dedupe_key=f"service_booking:{svc.id}:cancelled",
        source_entity_type="studio_service_booking",
        source_entity_id=svc.id,
        payload={
            "bookingCode": svc.booking_code,
            "customerName": cust_name,
            "reason": payload.reason,
        },
        recipient_label=cust_name,
    )

    db.commit()
    db.refresh(svc)
    return _build_service_booking_response(db, ctx.tenant_id, svc)


def complete_service_booking_session(
    db: Session,
    ctx: TenantContext,
    *,
    service_booking_id: UUID,
    studio_booking_id: UUID,
    payload: CompleteServiceSessionRequest,
) -> ServiceBookingResponse:
    """Mark one confirmed studio session completed (preserving audit history)."""
    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == service_booking_id,
        )
        .with_for_update()
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found.")
    if svc.version != payload.expected_version:
        raise OptimisticConcurrencyError(
            "Service booking was modified concurrently. Refresh and retry."
        )

    link = db.scalar(
        select(StudioServiceBookingSession).where(
            StudioServiceBookingSession.tenant_id == ctx.tenant_id,
            StudioServiceBookingSession.service_booking_id == svc.id,
            StudioServiceBookingSession.studio_booking_id == studio_booking_id,
            StudioServiceBookingSession.is_current.is_(True),
        )
    )
    if link is None:
        raise ResourceNotFoundError("Current studio session not found for this service booking.")

    sb = db.scalar(
        select(StudioBooking)
        .where(
            StudioBooking.tenant_id == ctx.tenant_id,
            StudioBooking.id == studio_booking_id,
        )
        .with_for_update()
    )
    if sb is None or sb.status != StudioBookingStatus.CONFIRMED.value:
        raise InvalidStateTransitionError("Only confirmed studio sessions can be completed.")

    now = datetime.now(UTC)
    assignments = list(
        db.scalars(
            select(StudioBookingResourceAssignment).where(
                StudioBookingResourceAssignment.tenant_id == ctx.tenant_id,
                StudioBookingResourceAssignment.booking_id == sb.id,
            )
        ).all()
    )
    for asgn in assignments:
        asgn.status = StudioAssignmentStatus.COMPLETED.value

    sb.status = StudioBookingStatus.COMPLETED.value
    sb.completed_by_user_id = ctx.user_id
    sb.completed_at = now
    sb.version += 1
    sb.updated_by_user_id = ctx.user_id
    sb.updated_at = now

    svc.version += 1
    svc.updated_by_user_id = ctx.user_id
    svc.updated_at = now

    db.commit()
    db.refresh(svc)
    return _build_service_booking_response(db, ctx.tenant_id, svc)
