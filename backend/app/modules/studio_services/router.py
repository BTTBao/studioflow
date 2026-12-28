from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import PortalAccessDeniedError, StudioResourceConflictError
from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.photo_delivery.service import decode_portal_jwt
from app.modules.rbac.constants import PermissionCode
from app.modules.studio_services.booking_schemas import (
    CancelServiceBookingRequest,
    CompleteServiceSessionRequest,
    ConfirmServiceBookingRequest,
    CreateServiceBookingRequest,
    RescheduleServiceBookingSessionRequest,
    ServiceBookingResponse,
)
from app.modules.studio_services.booking_service import (
    cancel_service_booking,
    complete_service_booking_session,
    confirm_service_booking,
    create_service_booking_draft,
    get_service_booking,
    list_service_bookings,
    reschedule_service_booking_session,
)
from app.modules.studio_services.models import (
    PhotoProductionStatus,
    ServiceBookingStatus,
    ServicePackageStatus,
)
from app.modules.studio_services.production_schemas import (
    CreateProductionJobRequest,
    CreateProductionTaskRequest,
    LinkProductionAlbumRequest,
    PhotoProductionJobResponse,
    PhotoProductionTaskResponse,
    PortalDeliveryStatusResponse,
    RecordProductionDeliveryRequest,
    ReopenProductionJobRequest,
    TransitionProductionStatusRequest,
    UpdateProductionJobRequest,
    UpdateProductionTaskRequest,
)
from app.modules.studio_services.production_service import (
    add_production_task,
    create_production_job,
    get_portal_album_delivery_status,
    get_production_job,
    link_production_album,
    list_production_jobs,
    record_production_delivery,
    reopen_production_job,
    scan_operational_reminders,
    transition_production_status,
    update_production_job,
    update_production_task,
)
from app.modules.studio_services.schemas import (
    CreateServicePackageRequest,
    ServicePackagePreviewResponse,
    ServicePackageResponse,
    ServicePackageVersionResponse,
    UpdateServicePackageDraftRequest,
)
from app.modules.studio_services.service import (
    archive_service_package,
    create_next_draft_version,
    create_service_package_draft,
    get_published_package_version,
    get_service_package,
    list_service_packages,
    preview_service_package,
    publish_service_package_version,
    update_service_package_draft,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/studio", tags=["studio-services"])


@router.get(
    "/packages",
    response_model=PaginatedResponse[ServicePackageResponse],
    status_code=status.HTTP_200_OK,
)
def get_studio_service_packages(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[ServicePackageStatus | None, Query(alias="status")] = None,
    category: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[ServicePackageResponse]:
    items, total = list_service_packages(
        db,
        ctx,
        status_filter=status_filter,
        category_filter=category,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/packages",
    response_model=ServicePackageResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_studio_service_package(
    payload: CreateServicePackageRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageResponse:
    return create_service_package_draft(db, ctx, payload=payload)


@router.get(
    "/packages/{package_id}",
    response_model=ServicePackageResponse,
    status_code=status.HTTP_200_OK,
)
def get_studio_service_package_detail(
    package_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageResponse:
    return get_service_package(db, ctx, package_id=package_id)


@router.post(
    "/packages/{package_id}/drafts",
    response_model=ServicePackageVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_studio_service_package_next_draft(
    package_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageVersionResponse:
    return create_next_draft_version(db, ctx, package_id=package_id)


@router.patch(
    "/packages/{package_id}/versions/{version_id}",
    response_model=ServicePackageResponse,
    status_code=status.HTTP_200_OK,
)
def patch_studio_service_package_draft(
    package_id: UUID,
    version_id: UUID,
    payload: UpdateServicePackageDraftRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageResponse:
    return update_service_package_draft(
        db,
        ctx,
        package_id=package_id,
        version_id=version_id,
        payload=payload,
    )


@router.post(
    "/packages/{package_id}/versions/{version_id}/publish",
    response_model=ServicePackageResponse,
    status_code=status.HTTP_200_OK,
)
def post_publish_studio_service_package(
    package_id: UUID,
    version_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageResponse:
    return publish_service_package_version(
        db,
        ctx,
        package_id=package_id,
        version_id=version_id,
    )


@router.post(
    "/packages/{package_id}/archive",
    response_model=ServicePackageResponse,
    status_code=status.HTTP_200_OK,
)
def post_archive_studio_service_package(
    package_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageResponse:
    return archive_service_package(db, ctx, package_id=package_id)


@router.get(
    "/packages/{package_id}/published",
    response_model=ServicePackageVersionResponse,
    status_code=status.HTTP_200_OK,
)
def get_published_studio_service_package(
    package_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServicePackageVersionResponse:
    return get_published_package_version(db, ctx, package_id=package_id)


@router.get(
    "/packages/{package_id}/preview",
    response_model=ServicePackagePreviewResponse,
    status_code=status.HTTP_200_OK,
)
def get_preview_studio_service_package(
    package_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    version_id: Annotated[UUID | None, Query(alias="versionId")] = None,
) -> ServicePackagePreviewResponse:
    return preview_service_package(db, ctx, package_id=package_id, version_id=version_id)


# --- Batch P10-B: Studio Service Bookings (Integrated Scheduling) ---


@router.get(
    "/service-bookings",
    response_model=PaginatedResponse[ServiceBookingResponse],
    status_code=status.HTTP_200_OK,
)
def get_studio_service_bookings(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[ServiceBookingStatus | None, Query(alias="status")] = None,
    starts_at: Annotated[datetime | None, Query(alias="startsAt")] = None,
    ends_at: Annotated[datetime | None, Query(alias="endsAt")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[ServiceBookingResponse]:
    items, total = list_service_bookings(
        db,
        ctx,
        status_filter=status_filter,
        starts_at=starts_at,
        ends_at=ends_at,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/service-bookings/{service_booking_id}",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_200_OK,
)
def get_studio_service_booking_detail(
    service_booking_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServiceBookingResponse:
    return get_service_booking(db, ctx, service_booking_id=service_booking_id)


@router.post(
    "/service-bookings",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_studio_service_booking(
    payload: CreateServiceBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ServiceBookingResponse:
    return create_service_booking_draft(
        db,
        ctx,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/service-bookings/{service_booking_id}/confirm",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_confirm_studio_service_booking(
    service_booking_id: UUID,
    payload: ConfirmServiceBookingRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_CONFIRM)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ServiceBookingResponse:
    try:
        return confirm_service_booking(
            db,
            ctx,
            service_booking_id=service_booking_id,
            payload=payload,
            idempotency_key=idempotency_key,
        )
    except StudioResourceConflictError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("studio_scheduling_conflict_total")
        raise


@router.post(
    "/service-bookings/{service_booking_id}/reschedule",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_reschedule_studio_service_booking(
    service_booking_id: UUID,
    payload: RescheduleServiceBookingSessionRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_CONFIRM)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ServiceBookingResponse:
    try:
        return reschedule_service_booking_session(
            db,
            ctx,
            service_booking_id=service_booking_id,
            payload=payload,
            idempotency_key=idempotency_key,
        )
    except StudioResourceConflictError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("studio_scheduling_conflict_total")
        raise


@router.post(
    "/service-bookings/{service_booking_id}/cancel",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_cancel_studio_service_booking(
    service_booking_id: UUID,
    payload: CancelServiceBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServiceBookingResponse:
    return cancel_service_booking(
        db,
        ctx,
        service_booking_id=service_booking_id,
        payload=payload,
    )


@router.post(
    "/service-bookings/{service_booking_id}/sessions/{studio_booking_id}/complete",
    response_model=ServiceBookingResponse,
    status_code=status.HTTP_200_OK,
)
def post_complete_studio_service_session(
    service_booking_id: UUID,
    studio_booking_id: UUID,
    payload: CompleteServiceSessionRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ServiceBookingResponse:
    return complete_service_booking_session(
        db,
        ctx,
        service_booking_id=service_booking_id,
        studio_booking_id=studio_booking_id,
        payload=payload,
    )


# --- Batch P10-C: Photo Production Workflow ---


@router.get(
    "/production-jobs",
    response_model=PaginatedResponse[PhotoProductionJobResponse],
    status_code=status.HTTP_200_OK,
)
def get_photo_production_jobs(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[PhotoProductionStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[PhotoProductionJobResponse]:
    items, total = list_production_jobs(
        db, ctx, status_filter=status_filter, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/production-jobs/{job_id}",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def get_photo_production_job_detail(
    job_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return get_production_job(db, ctx, job_id=job_id)


@router.post(
    "/production-jobs",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_photo_production_job(
    payload: CreateProductionJobRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return create_production_job(db, ctx, payload=payload)


@router.patch(
    "/production-jobs/{job_id}",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def patch_photo_production_job(
    job_id: UUID,
    payload: UpdateProductionJobRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return update_production_job(db, ctx, job_id=job_id, payload=payload)


@router.post(
    "/production-jobs/{job_id}/link-album",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def post_link_production_album(
    job_id: UUID,
    payload: LinkProductionAlbumRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return link_production_album(db, ctx, job_id=job_id, payload=payload)


@router.post(
    "/production-jobs/{job_id}/transition",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def post_transition_production_status(
    job_id: UUID,
    payload: TransitionProductionStatusRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return transition_production_status(db, ctx, job_id=job_id, payload=payload)


@router.post(
    "/production-jobs/{job_id}/reopen",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def post_reopen_production_job(
    job_id: UUID,
    payload: ReopenProductionJobRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return reopen_production_job(db, ctx, job_id=job_id, payload=payload)


@router.post(
    "/production-jobs/{job_id}/deliver",
    response_model=PhotoProductionJobResponse,
    status_code=status.HTTP_200_OK,
)
def post_record_production_delivery(
    job_id: UUID,
    payload: RecordProductionDeliveryRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_DELIVER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionJobResponse:
    return record_production_delivery(db, ctx, job_id=job_id, payload=payload)


@router.post(
    "/production-jobs/{job_id}/tasks",
    response_model=PhotoProductionTaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_production_task(
    job_id: UUID,
    payload: CreateProductionTaskRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionTaskResponse:
    return add_production_task(db, ctx, job_id=job_id, payload=payload)


@router.patch(
    "/production-jobs/{job_id}/tasks/{task_id}",
    response_model=PhotoProductionTaskResponse,
    status_code=status.HTTP_200_OK,
)
def patch_production_task(
    job_id: UUID,
    task_id: UUID,
    payload: UpdateProductionTaskRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_PRODUCTION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoProductionTaskResponse:
    return update_production_task(db, ctx, job_id=job_id, task_id=task_id, payload=payload)


@router.post(
    "/notifications/scan-reminders",
    status_code=status.HTTP_200_OK,
)
def post_scan_operational_reminders(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    expiring_within_hours: Annotated[int, Query(alias="expiringWithinHours", ge=1, le=168)] = 48,
) -> dict[str, int]:
    """Scan expiring album grants and overdue rental returns to enqueue operational reminders."""
    return scan_operational_reminders(
        db,
        ctx,
        expiring_within_hours=expiring_within_hours,
    )


portal_delivery_router = APIRouter(prefix="/api/v1/portal", tags=["photo-portal"])


@portal_delivery_router.get(
    "/albums/{album_id}/delivery-status",
    response_model=PortalDeliveryStatusResponse,
    status_code=status.HTTP_200_OK,
)
def get_customer_portal_delivery_status(
    album_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> PortalDeliveryStatusResponse:
    """Customer portal delivery state authenticated via existing HttpOnly portal session."""
    settings: Settings = request.app.state.settings
    raw_jwt = request.cookies.get(settings.photo_portal_cookie_name)
    if not raw_jwt:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_jwt = auth_header[7:].strip()
    if not raw_jwt:
        raise PortalAccessDeniedError()
    session = decode_portal_jwt(settings, raw_jwt)
    return get_portal_album_delivery_status(db, session=session, requested_album_id=album_id)
