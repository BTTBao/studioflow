from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.errors import StudioResourceConflictError
from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.rbac.constants import PermissionCode
from app.modules.scheduling.models import StudioBookingStatus, StudioResourceType
from app.modules.scheduling.schemas import (
    CancelStudioBookingRequest,
    CompleteStudioBookingRequest,
    ConfirmStudioBookingRequest,
    CreateResourceUnavailabilityRequest,
    CreateStudioBookingRequest,
    CreateStudioResourceRequest,
    StudioAvailabilityCalendarResponse,
    StudioBookingResponse,
    StudioResourceResponse,
    StudioUnavailabilityResponse,
    UpdateStudioBookingRequest,
    UpdateStudioResourceRequest,
)
from app.modules.scheduling.service import (
    cancel_studio_booking,
    complete_studio_booking,
    confirm_studio_booking,
    create_draft_booking,
    create_resource,
    create_resource_unavailability,
    get_studio_availability,
    list_bookings,
    list_resources,
    update_draft_booking,
    update_resource,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/studio", tags=["studio-scheduling"])


@router.get(
    "/resources",
    response_model=list[StudioResourceResponse],
    status_code=status.HTTP_200_OK,
)
def get_studio_resources(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_RESOURCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    resource_type: Annotated[StudioResourceType | None, Query(alias="resourceType")] = None,
    active_only: Annotated[bool, Query(alias="activeOnly")] = False,
) -> list[StudioResourceResponse]:
    return list_resources(db, ctx, resource_type=resource_type, active_only=active_only)


@router.post(
    "/resources",
    response_model=StudioResourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_studio_resource(
    payload: CreateStudioResourceRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_RESOURCE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioResourceResponse:
    return create_resource(db, ctx, payload=payload)


@router.patch(
    "/resources/{resource_id}",
    response_model=StudioResourceResponse,
    status_code=status.HTTP_200_OK,
)
def patch_studio_resource(
    resource_id: UUID,
    payload: UpdateStudioResourceRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_RESOURCE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioResourceResponse:
    return update_resource(db, ctx, resource_id=resource_id, payload=payload)


@router.post(
    "/resources/{resource_id}/unavailability",
    response_model=StudioUnavailabilityResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_resource_unavailability(
    resource_id: UUID,
    payload: CreateResourceUnavailabilityRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_RESOURCE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioUnavailabilityResponse:
    return create_resource_unavailability(db, ctx, resource_id=resource_id, payload=payload)


@router.get(
    "/bookings",
    response_model=PaginatedResponse[StudioBookingResponse],
    status_code=status.HTTP_200_OK,
)
def get_studio_bookings(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[StudioBookingStatus | None, Query(alias="status")] = None,
    resource_id: Annotated[UUID | None, Query(alias="resourceId")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[StudioBookingResponse]:
    items, total = list_bookings(
        db,
        ctx,
        status_filter=status_filter,
        resource_id=resource_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/bookings",
    response_model=StudioBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_studio_booking(
    payload: CreateStudioBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioBookingResponse:
    return create_draft_booking(db, ctx, payload=payload)


@router.patch(
    "/bookings/{booking_id}",
    response_model=StudioBookingResponse,
    status_code=status.HTTP_200_OK,
)
def patch_studio_booking(
    booking_id: UUID,
    payload: UpdateStudioBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioBookingResponse:
    return update_draft_booking(db, ctx, booking_id=booking_id, payload=payload)


@router.post(
    "/bookings/{booking_id}/confirm",
    response_model=StudioBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_confirm_studio_booking(
    booking_id: UUID,
    payload: ConfirmStudioBookingRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_CONFIRM)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioBookingResponse:
    try:
        return confirm_studio_booking(db, ctx, booking_id=booking_id, payload=payload)
    except StudioResourceConflictError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("studio_scheduling_conflict_total")
        raise


@router.post(
    "/bookings/{booking_id}/cancel",
    response_model=StudioBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_cancel_studio_booking(
    booking_id: UUID,
    payload: CancelStudioBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioBookingResponse:
    return cancel_studio_booking(db, ctx, booking_id=booking_id, payload=payload)


@router.post(
    "/bookings/{booking_id}/complete",
    response_model=StudioBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_complete_studio_booking(
    booking_id: UUID,
    payload: CompleteStudioBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StudioBookingResponse:
    return complete_studio_booking(db, ctx, booking_id=booking_id, payload=payload)


@router.get(
    "/availability",
    response_model=StudioAvailabilityCalendarResponse,
    status_code=status.HTTP_200_OK,
)
def get_studio_resource_availability(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_RESOURCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    starts_at: Annotated[datetime, Query(alias="startsAt")],
    ends_at: Annotated[datetime, Query(alias="endsAt")],
    resource_type: Annotated[StudioResourceType | None, Query(alias="resourceType")] = None,
    resource_id: Annotated[UUID | None, Query(alias="resourceId")] = None,
) -> StudioAvailabilityCalendarResponse:
    return get_studio_availability(
        db,
        ctx,
        starts_at=starts_at,
        ends_at=ends_at,
        resource_type=resource_type,
        resource_id=resource_id,
    )
