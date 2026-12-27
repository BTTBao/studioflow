from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    PortalAccessDeniedError,
    ProductionDeliveryNotReadyError,
    ResourceConflictError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.notifications.models import NotificationEventType
from app.modules.notifications.service import enqueue_notification_event
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAlbumStatus,
    PhotoAsset,
    PhotoAssetSelection,
    PhotoSelectionType,
)
from app.modules.photo_delivery.service import VerifiedPortalSession
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetReservation,
    RentalAsset,
    ReservationStatus,
    Tenant,
)
from app.modules.scheduling.models import StudioBooking, StudioBookingStatus
from app.modules.studio_services.models import (
    OperationalCompletionStatus,
    PhotoProductionEvent,
    PhotoProductionJob,
    PhotoProductionStatus,
    PhotoProductionTask,
    PhotoProductionTaskStatus,
    ServiceBookingStatus,
    StudioServiceBooking,
    StudioServiceBookingSession,
)
from app.modules.studio_services.production_schemas import (
    CreateProductionJobRequest,
    CreateProductionTaskRequest,
    LinkProductionAlbumRequest,
    PhotoProductionEventResponse,
    PhotoProductionJobResponse,
    PhotoProductionTaskResponse,
    PortalDeliveryStatusResponse,
    RecordProductionDeliveryRequest,
    ReopenProductionJobRequest,
    TransitionProductionStatusRequest,
    UpdateProductionJobRequest,
    UpdateProductionTaskRequest,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership

_ALLOWED_FORWARD_TRANSITIONS: dict[str, set[str]] = {
    PhotoProductionStatus.NOT_STARTED.value: {PhotoProductionStatus.IN_PROGRESS.value},
    PhotoProductionStatus.IN_PROGRESS.value: {PhotoProductionStatus.READY_FOR_REVIEW.value},
    PhotoProductionStatus.READY_FOR_REVIEW.value: {
        PhotoProductionStatus.READY_FOR_DELIVERY.value,
    },
    PhotoProductionStatus.READY_FOR_DELIVERY.value: set(),
    PhotoProductionStatus.DELIVERED.value: set(),
}


def _validate_tenant_staff_member(db: Session, tenant_id: UUID, user_id: UUID) -> None:
    member = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
            TenantMembership.is_active.is_(True),
        )
    )
    if member is None:
        raise ResourceNotFoundError("Assigned staff member does not belong to this tenant.")


def _evaluate_delivery_readiness(
    db: Session,
    tenant_id: UUID,
    job: PhotoProductionJob,
) -> tuple[PhotoAlbum | None, int, int, int, list[str]]:
    now = datetime.now(UTC)
    blockers: list[str] = []
    album: PhotoAlbum | None = None
    visible_assets = 0
    active_grants = 0
    favorites_count = 0

    if job.photo_album_id is not None:
        album = db.scalar(
            select(PhotoAlbum).where(
                PhotoAlbum.tenant_id == tenant_id,
                PhotoAlbum.id == job.photo_album_id,
            )
        )

    if album is None:
        blockers.append("No photo delivery album is linked to this production job.")
    else:
        visible_assets = int(
            db.scalar(
                select(func.count(PhotoAsset.id)).where(
                    PhotoAsset.tenant_id == tenant_id,
                    PhotoAsset.album_id == album.id,
                    PhotoAsset.is_customer_visible.is_(True),
                )
            )
            or 0
        )
        active_grants = int(
            db.scalar(
                select(func.count(PhotoAlbumAccessToken.id)).where(
                    PhotoAlbumAccessToken.tenant_id == tenant_id,
                    PhotoAlbumAccessToken.album_id == album.id,
                    PhotoAlbumAccessToken.revoked_at.is_(None),
                    PhotoAlbumAccessToken.expires_at > now,
                )
            )
            or 0
        )
        favorites_count = int(
            db.scalar(
                select(func.count(PhotoAssetSelection.id)).where(
                    PhotoAssetSelection.tenant_id == tenant_id,
                    PhotoAssetSelection.album_id == album.id,
                    PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
                )
            )
            or 0
        )
        if album.status != PhotoAlbumStatus.PUBLISHED.value:
            blockers.append(
                f"Linked album '{album.title}' must be published before delivery "
                f"(current status: '{album.status}')."
            )
        if active_grants < 1:
            blockers.append(
                "At least one active, non-revoked customer access link is required for delivery."
            )
        if visible_assets < job.required_delivered_photos_count:
            blockers.append(
                f"Album has {visible_assets} customer-visible photo(s), below required target "
                f"of {job.required_delivered_photos_count}."
            )

    if job.edited_photos_completed_count < job.required_edited_photos_count:
        blockers.append(
            f"Edited photos completed ({job.edited_photos_completed_count}) is below required "
            f"target ({job.required_edited_photos_count})."
        )

    if job.status not in (
        PhotoProductionStatus.READY_FOR_DELIVERY.value,
        PhotoProductionStatus.DELIVERED.value,
    ):
        blockers.append(
            f"Production job must reach 'ready_for_delivery' before finalizing delivery "
            f"(current status: '{job.status}')."
        )

    return album, visible_assets, active_grants, favorites_count, blockers


def _build_job_response(
    db: Session,
    tenant_id: UUID,
    job: PhotoProductionJob,
) -> PhotoProductionJobResponse:
    svc = db.scalar(
        select(StudioServiceBooking).where(
            StudioServiceBooking.tenant_id == tenant_id,
            StudioServiceBooking.id == job.service_booking_id,
        )
    )
    cust_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == tenant_id,
                Customer.id == job.customer_id,
            )
        )
        or ""
    )
    staff_name: str | None = None
    if job.assigned_staff_user_id is not None:
        staff_name = db.scalar(
            select(User.full_name).where(User.id == job.assigned_staff_user_id)
        )

    album, visible_assets, active_grants, favorites_count, blockers = (
        _evaluate_delivery_readiness(db, tenant_id, job)
    )
    tasks = list(
        db.scalars(
            select(PhotoProductionTask)
            .where(
                PhotoProductionTask.tenant_id == tenant_id,
                PhotoProductionTask.job_id == job.id,
            )
            .order_by(PhotoProductionTask.created_at.asc())
        ).all()
    )
    events = list(
        db.scalars(
            select(PhotoProductionEvent)
            .where(
                PhotoProductionEvent.tenant_id == tenant_id,
                PhotoProductionEvent.job_id == job.id,
            )
            .order_by(PhotoProductionEvent.occurred_at.desc())
            .limit(30)
        ).all()
    )

    resp = PhotoProductionJobResponse.model_validate(job)
    resp.service_booking_code = svc.booking_code if svc else ""
    resp.service_booking_status = svc.status if svc else ""
    resp.operational_completion_status = (
        svc.operational_completion_status if svc else OperationalCompletionStatus.PENDING.value
    )
    resp.financial_settlement_status = (
        svc.financial_settlement_status if svc else "unbilled_reference_only"
    )
    resp.customer_name = cust_name
    resp.assigned_staff_name = staff_name
    resp.album_title = album.title if album else None
    resp.album_status = album.status if album else None
    resp.visible_album_assets_count = visible_assets
    resp.active_access_grants_count = active_grants
    resp.customer_favorites_count = favorites_count
    resp.delivery_ready = len(blockers) == 0
    resp.delivery_blockers = blockers
    resp.tasks = [PhotoProductionTaskResponse.model_validate(t) for t in tasks]
    resp.events = [PhotoProductionEventResponse.model_validate(e) for e in events]
    return resp


def _append_event(
    db: Session,
    *,
    tenant_id: UUID,
    job_id: UUID,
    event_type: str,
    actor_user_id: UUID,
    from_status: str | None = None,
    to_status: str | None = None,
    notes: str | None = None,
) -> None:
    db.add(
        PhotoProductionEvent(
            tenant_id=tenant_id,
            job_id=job_id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            actor_user_id=actor_user_id,
            notes=notes,
        )
    )


def list_production_jobs(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: PhotoProductionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[PhotoProductionJobResponse], int]:
    stmt = select(PhotoProductionJob).where(PhotoProductionJob.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(PhotoProductionJob.id)).where(
        PhotoProductionJob.tenant_id == ctx.tenant_id
    )
    if status_filter is not None:
        stmt = stmt.where(PhotoProductionJob.status == status_filter.value)
        count_stmt = count_stmt.where(PhotoProductionJob.status == status_filter.value)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(PhotoProductionJob.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [_build_job_response(db, ctx.tenant_id, r) for r in rows], total


def get_production_job(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
) -> PhotoProductionJobResponse:
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    return _build_job_response(db, ctx.tenant_id, job)


def create_production_job(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreateProductionJobRequest,
) -> PhotoProductionJobResponse:
    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == payload.service_booking_id,
        )
        .with_for_update()
    )
    if svc is None:
        raise ResourceNotFoundError("Studio service booking not found in this tenant.")
    if svc.status not in (
        ServiceBookingStatus.CONFIRMED.value,
        ServiceBookingStatus.IN_PRODUCTION.value,
    ):
        raise InvalidStateTransitionError(
            "Production jobs can only be created from confirmed service bookings."
        )

    if payload.assigned_staff_user_id is not None:
        _validate_tenant_staff_member(db, ctx.tenant_id, payload.assigned_staff_user_id)

    req_edited = int(svc.package_snapshot_json.get("includedEditedPhotosCount", 0))
    req_delivered = int(svc.package_snapshot_json.get("includedDeliveredPhotosCount", 0))

    job = PhotoProductionJob(
        tenant_id=ctx.tenant_id,
        service_booking_id=svc.id,
        customer_id=svc.customer_id,
        assigned_staff_user_id=payload.assigned_staff_user_id,
        status=PhotoProductionStatus.NOT_STARTED.value,
        required_edited_photos_count=req_edited,
        required_delivered_photos_count=req_delivered,
        edited_photos_completed_count=0,
        version=1,
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                "A photo production job already exists for this service booking."
            ) from exc
        raise

    now = datetime.now(UTC)
    if svc.status == ServiceBookingStatus.CONFIRMED.value:
        svc.status = ServiceBookingStatus.IN_PRODUCTION.value
        svc.version += 1
        svc.updated_by_user_id = ctx.user_id
        svc.updated_at = now

    _append_event(
        db,
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        event_type="job_created",
        actor_user_id=ctx.user_id,
        to_status=PhotoProductionStatus.NOT_STARTED.value,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def update_production_job(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: UpdateProductionJobRequest,
) -> PhotoProductionJobResponse:
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
        .with_for_update()
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if job.version != payload.expected_version:
        raise OptimisticConcurrencyError("Production job modified concurrently. Refresh and retry.")
    if job.status == PhotoProductionStatus.DELIVERED.value:
        raise InvalidStateTransitionError(
            "Delivered production jobs cannot be edited directly; reopen with a reason first."
        )

    now = datetime.now(UTC)
    if payload.assigned_staff_user_id is not None:
        _validate_tenant_staff_member(db, ctx.tenant_id, payload.assigned_staff_user_id)
        job.assigned_staff_user_id = payload.assigned_staff_user_id
        _append_event(
            db,
            tenant_id=ctx.tenant_id,
            job_id=job.id,
            event_type="staff_assigned",
            actor_user_id=ctx.user_id,
            notes=f"Assigned staff {payload.assigned_staff_user_id}",
        )
    if payload.edited_photos_completed_count is not None:
        job.edited_photos_completed_count = payload.edited_photos_completed_count
        _append_event(
            db,
            tenant_id=ctx.tenant_id,
            job_id=job.id,
            event_type="progress_updated",
            actor_user_id=ctx.user_id,
            notes=f"Edited photos completed: {payload.edited_photos_completed_count}",
        )
    if payload.notes is not None:
        job.notes = payload.notes

    job.version += 1
    job.updated_at = now
    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def link_production_album(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: LinkProductionAlbumRequest,
) -> PhotoProductionJobResponse:
    """Link an existing tenant & customer-matched photo album (never auto-publishes it!)."""
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
        .with_for_update()
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if job.version != payload.expected_version:
        raise OptimisticConcurrencyError("Production job modified concurrently. Refresh and retry.")
    if job.status == PhotoProductionStatus.DELIVERED.value:
        raise InvalidStateTransitionError("Cannot re-link album on a delivered production job.")

    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == ctx.tenant_id,
            PhotoAlbum.id == payload.photo_album_id,
        )
    )
    if album is None:
        raise ResourceNotFoundError("Photo album not found in this tenant.")
    if album.customer_id != job.customer_id:
        raise InvalidStateTransitionError(
            "Photo album belongs to a different customer than the service booking."
        )

    job.photo_album_id = album.id
    job.version += 1
    job.updated_at = datetime.now(UTC)
    _append_event(
        db,
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        event_type="album_linked",
        actor_user_id=ctx.user_id,
        notes=f"Linked album '{album.title}' ({album.id})",
    )
    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def transition_production_status(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: TransitionProductionStatusRequest,
) -> PhotoProductionJobResponse:
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
        .with_for_update()
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if job.version != payload.expected_version:
        raise OptimisticConcurrencyError("Production job modified concurrently. Refresh and retry.")

    target = payload.target_status.value
    if target == PhotoProductionStatus.DELIVERED.value:
        raise InvalidStateTransitionError(
            "Use the authorized /deliver endpoint to verify deliverables and finalize delivery."
        )
    allowed = _ALLOWED_FORWARD_TRANSITIONS.get(job.status, set())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Invalid production status transition from '{job.status}' to '{target}'."
        )

    prev_status = job.status
    job.status = target
    job.version += 1
    job.updated_at = datetime.now(UTC)
    _append_event(
        db,
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        event_type="status_changed",
        actor_user_id=ctx.user_id,
        from_status=prev_status,
        to_status=target,
        notes=payload.notes,
    )
    if target == PhotoProductionStatus.READY_FOR_DELIVERY.value:
        svc_code = (
            db.scalar(
                select(StudioServiceBooking.booking_code).where(
                    StudioServiceBooking.tenant_id == ctx.tenant_id,
                    StudioServiceBooking.id == job.service_booking_id,
                )
            )
            or str(job.service_booking_id)
        )
        cust_name = (
            db.scalar(
                select(Customer.full_name).where(
                    Customer.tenant_id == ctx.tenant_id,
                    Customer.id == job.customer_id,
                )
            )
            or "Customer"
        )
        enqueue_notification_event(
            db,
            tenant_id=ctx.tenant_id,
            event_type=NotificationEventType.PHOTO_PRODUCTION_READY_FOR_DELIVERY,
            dedupe_key=f"production_job:{job.id}:ready_for_delivery:v{job.version}",
            source_entity_type="photo_production_job",
            source_entity_id=job.id,
            payload={
                "bookingCode": svc_code,
                "customerName": cust_name,
            },
            recipient_label=cust_name,
        )
    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def reopen_production_job(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: ReopenProductionJobRequest,
) -> PhotoProductionJobResponse:
    """Reopen a reviewed, ready, or delivered job for revisions while preserving full history."""
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
        .with_for_update()
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if job.version != payload.expected_version:
        raise OptimisticConcurrencyError("Production job modified concurrently. Refresh and retry.")
    if job.status not in (
        PhotoProductionStatus.READY_FOR_REVIEW.value,
        PhotoProductionStatus.READY_FOR_DELIVERY.value,
        PhotoProductionStatus.DELIVERED.value,
    ):
        raise InvalidStateTransitionError(
            f"Production job in status '{job.status}' cannot be reopened."
        )

    prev_status = job.status
    now = datetime.now(UTC)
    job.status = PhotoProductionStatus.IN_PROGRESS.value
    job.version += 1
    job.updated_at = now

    # If reopening a previously delivered job, revert operational completion to pending
    if prev_status == PhotoProductionStatus.DELIVERED.value:
        svc = db.scalar(
            select(StudioServiceBooking)
            .where(
                StudioServiceBooking.tenant_id == ctx.tenant_id,
                StudioServiceBooking.id == job.service_booking_id,
            )
            .with_for_update()
        )
        if svc is not None and svc.status == ServiceBookingStatus.COMPLETED.value:
            svc.status = ServiceBookingStatus.IN_PRODUCTION.value
            svc.operational_completion_status = OperationalCompletionStatus.PENDING.value
            svc.version += 1
            svc.updated_by_user_id = ctx.user_id
            svc.updated_at = now

    _append_event(
        db,
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        event_type="job_reopened",
        actor_user_id=ctx.user_id,
        from_status=prev_status,
        to_status=PhotoProductionStatus.IN_PROGRESS.value,
        notes=payload.reason,
    )
    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def record_production_delivery(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: RecordProductionDeliveryRequest,
) -> PhotoProductionJobResponse:
    """Verify all deliverables, album publication, and active customer access grant, then deliver.

    Marks the service booking operationally completed when all scheduled sessions are completed,
    while keeping financial settlement strictly separate (`unbilled_reference_only`).
    """
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
        .with_for_update()
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if job.version != payload.expected_version:
        raise OptimisticConcurrencyError("Production job modified concurrently. Refresh and retry.")
    if job.status == PhotoProductionStatus.DELIVERED.value:
        raise InvalidStateTransitionError("Production job has already been delivered.")

    _, _, _, _, blockers = _evaluate_delivery_readiness(db, ctx.tenant_id, job)
    if blockers:
        raise ProductionDeliveryNotReadyError(" ".join(blockers))

    now = datetime.now(UTC)
    prev_status = job.status
    job.status = PhotoProductionStatus.DELIVERED.value
    job.delivery_notes = payload.delivery_notes
    job.delivered_by_user_id = ctx.user_id
    job.delivered_at = now
    job.version += 1
    job.updated_at = now

    _append_event(
        db,
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        event_type="delivery_recorded",
        actor_user_id=ctx.user_id,
        from_status=prev_status,
        to_status=PhotoProductionStatus.DELIVERED.value,
        notes=payload.delivery_notes,
    )

    # Check whether all current studio sessions are completed -> operational service completion!
    svc = db.scalar(
        select(StudioServiceBooking)
        .where(
            StudioServiceBooking.tenant_id == ctx.tenant_id,
            StudioServiceBooking.id == job.service_booking_id,
        )
        .with_for_update()
    )
    if svc is not None:
        current_sb_ids = list(
            db.scalars(
                select(StudioServiceBookingSession.studio_booking_id).where(
                    StudioServiceBookingSession.tenant_id == ctx.tenant_id,
                    StudioServiceBookingSession.service_booking_id == svc.id,
                    StudioServiceBookingSession.is_current.is_(True),
                )
            ).all()
        )
        if current_sb_ids:
            incomplete_sessions = int(
                db.scalar(
                    select(func.count(StudioBooking.id)).where(
                        StudioBooking.tenant_id == ctx.tenant_id,
                        StudioBooking.id.in_(current_sb_ids),
                        StudioBooking.status != StudioBookingStatus.COMPLETED.value,
                    )
                )
                or 0
            )
            if incomplete_sessions == 0:
                svc.status = ServiceBookingStatus.COMPLETED.value
                svc.operational_completion_status = OperationalCompletionStatus.COMPLETED.value
                svc.completed_by_user_id = ctx.user_id
                svc.completed_at = now
                svc.version += 1
                svc.updated_by_user_id = ctx.user_id
                svc.updated_at = now
                _append_event(
                    db,
                    tenant_id=ctx.tenant_id,
                    job_id=job.id,
                    event_type="service_completed",
                    actor_user_id=ctx.user_id,
                    notes=(
                        "All sessions completed and permitted photo delivery finalized. "
                        "Financial settlement remains separate (unbilled_reference_only)."
                    ),
                )

    cust_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == job.customer_id,
            )
        )
        or "Customer"
    )
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.PHOTO_DELIVERY_COMPLETED,
        dedupe_key=f"production_job:{job.id}:delivered:v{job.version}",
        source_entity_type="photo_production_job",
        source_entity_id=job.id,
        payload={
            "bookingCode": svc.booking_code if svc else str(job.service_booking_id),
            "customerName": cust_name,
        },
        recipient_label=cust_name,
    )

    db.commit()
    db.refresh(job)
    return _build_job_response(db, ctx.tenant_id, job)


def add_production_task(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    payload: CreateProductionTaskRequest,
) -> PhotoProductionTaskResponse:
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == ctx.tenant_id,
            PhotoProductionJob.id == job_id,
        )
    )
    if job is None:
        raise ResourceNotFoundError("Photo production job not found.")
    if payload.assigned_staff_user_id is not None:
        _validate_tenant_staff_member(db, ctx.tenant_id, payload.assigned_staff_user_id)

    task = PhotoProductionTask(
        tenant_id=ctx.tenant_id,
        job_id=job.id,
        title=payload.title.strip(),
        task_type=payload.task_type.value,
        status=PhotoProductionTaskStatus.TODO.value,
        assigned_staff_user_id=payload.assigned_staff_user_id,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return PhotoProductionTaskResponse.model_validate(task)


def update_production_task(
    db: Session,
    ctx: TenantContext,
    *,
    job_id: UUID,
    task_id: UUID,
    payload: UpdateProductionTaskRequest,
) -> PhotoProductionTaskResponse:
    task = db.scalar(
        select(PhotoProductionTask).where(
            PhotoProductionTask.tenant_id == ctx.tenant_id,
            PhotoProductionTask.job_id == job_id,
            PhotoProductionTask.id == task_id,
        )
    )
    if task is None:
        raise ResourceNotFoundError("Photo production task not found.")

    task.status = payload.status.value
    task.completed_at = (
        datetime.now(UTC) if payload.status == PhotoProductionTaskStatus.DONE else None
    )
    db.commit()
    db.refresh(task)
    return PhotoProductionTaskResponse.model_validate(task)


def get_portal_album_delivery_status(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
) -> PortalDeliveryStatusResponse:
    """Return customer-safe production delivery status for an authorized published album."""
    now = datetime.now(UTC)
    if session.album_id != requested_album_id:
        raise PortalAccessDeniedError()

    grant = db.scalar(
        select(PhotoAlbumAccessToken).where(
            PhotoAlbumAccessToken.tenant_id == session.tenant_id,
            PhotoAlbumAccessToken.album_id == session.album_id,
            PhotoAlbumAccessToken.id == session.access_token_id,
        )
    )
    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == session.tenant_id,
            PhotoAlbum.id == session.album_id,
        )
    )
    if (
        grant is None
        or album is None
        or grant.revoked_at is not None
        or grant.expires_at <= now
        or album.status != PhotoAlbumStatus.PUBLISHED.value
    ):
        raise PortalAccessDeniedError()

    visible_count = int(
        db.scalar(
            select(func.count(PhotoAsset.id)).where(
                PhotoAsset.tenant_id == album.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.is_customer_visible.is_(True),
            )
        )
        or 0
    )
    job = db.scalar(
        select(PhotoProductionJob)
        .where(
            PhotoProductionJob.tenant_id == album.tenant_id,
            PhotoProductionJob.photo_album_id == album.id,
        )
        .order_by(PhotoProductionJob.created_at.desc())
        .limit(1)
    )
    if job is None:
        return PortalDeliveryStatusResponse(
            album_id=album.id,
            has_production_job=False,
            visible_photos_count=visible_count,
        )

    return PortalDeliveryStatusResponse(
        album_id=album.id,
        has_production_job=True,
        production_status=PhotoProductionStatus(job.status),
        edited_photos_target=job.required_edited_photos_count,
        delivered_photos_target=job.required_delivered_photos_count,
        visible_photos_count=visible_count,
        is_delivered=job.status == PhotoProductionStatus.DELIVERED.value,
        delivered_at=job.delivered_at,
    )


_VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _fmt_vn_dt(dt: datetime) -> str:
    return dt.astimezone(_VN_TZ).strftime("%d/%m/%Y %H:%M (+07:00)")


def scan_operational_reminders_for_tenant(
    db: Session,
    *,
    tenant_id: UUID,
    expiring_within_hours: int = 48,
) -> dict[str, int]:
    """Enqueue idempotent operational reminders for one tenant (expiring links & overdue rentals).

    Strictly operational reminders only: never stores raw tokens and never assesses late fees.
    """
    now = datetime.now(UTC)
    expiry_horizon = now + timedelta(hours=max(1, min(168, expiring_within_hours)))

    expiring_grants = list(
        db.execute(
            select(PhotoAlbumAccessToken, PhotoAlbum.title)
            .join(
                PhotoAlbum,
                (PhotoAlbum.tenant_id == PhotoAlbumAccessToken.tenant_id)
                & (PhotoAlbum.id == PhotoAlbumAccessToken.album_id),
            )
            .where(
                PhotoAlbumAccessToken.tenant_id == tenant_id,
                PhotoAlbumAccessToken.revoked_at.is_(None),
                PhotoAlbumAccessToken.expires_at > now,
                PhotoAlbumAccessToken.expires_at <= expiry_horizon,
                PhotoAlbum.status == PhotoAlbumStatus.PUBLISHED.value,
            )
        ).all()
    )

    enqueued_expiring = 0
    for grant, album_title in expiring_grants:
        inserted = enqueue_notification_event(
            db,
            tenant_id=tenant_id,
            event_type=NotificationEventType.PHOTO_ALBUM_ACCESS_EXPIRING,
            dedupe_key=f"album_grant:{grant.id}:expiring",
            source_entity_type="photo_album_access_token",
            source_entity_id=grant.id,
            payload={
                "albumTitle": album_title,
                "expiresAt": _fmt_vn_dt(grant.expires_at),
            },
            recipient_label=grant.label or "Customer",
        )
        if inserted:
            enqueued_expiring += 1

    # Overdue rental returns: asset physically with_customer past its active reservation end
    overdue_assets = list(
        db.scalars(
            select(RentalAsset).where(
                RentalAsset.tenant_id == tenant_id,
                RentalAsset.custody_status == AssetCustodyStatus.WITH_CUSTOMER.value,
            )
        ).all()
    )
    enqueued_overdue = 0
    today_tag = now.astimezone(_VN_TZ).date().isoformat()
    for asset in overdue_assets:
        latest_res = db.scalar(
            select(AssetReservation)
            .where(
                AssetReservation.tenant_id == tenant_id,
                AssetReservation.asset_id == asset.id,
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.ends_at < now,
            )
            .order_by(AssetReservation.ends_at.desc())
            .limit(1)
        )
        if latest_res is not None:
            inserted = enqueue_notification_event(
                db,
                tenant_id=tenant_id,
                event_type=NotificationEventType.RENTAL_RETURN_OVERDUE,
                dedupe_key=f"rental_overdue:{asset.id}:{latest_res.id}:{today_tag}",
                source_entity_type="rental_asset",
                source_entity_id=asset.id,
                payload={
                    "assetCode": asset.asset_code,
                    "endsAt": _fmt_vn_dt(latest_res.ends_at),
                },
                recipient_label="Studio Operations",
            )
            if inserted:
                enqueued_overdue += 1

    db.commit()
    return {
        "enqueuedExpiringAlbumLinks": enqueued_expiring,
        "enqueuedOverdueRentals": enqueued_overdue,
    }


def scan_operational_reminders(
    db: Session,
    ctx: TenantContext,
    *,
    expiring_within_hours: int = 48,
) -> dict[str, int]:
    return scan_operational_reminders_for_tenant(
        db,
        tenant_id=ctx.tenant_id,
        expiring_within_hours=expiring_within_hours,
    )


def scan_all_tenants_operational_reminders(
    db: Session,
    *,
    expiring_within_hours: int = 48,
) -> dict[str, int]:
    """Periodic worker hook scanning every tenant safely in isolated tenant-scoped queries."""
    tenant_ids = list(db.scalars(select(Tenant.id)).all())
    total_expiring = 0
    total_overdue = 0
    for tid in tenant_ids:
        res = scan_operational_reminders_for_tenant(
            db,
            tenant_id=tid,
            expiring_within_hours=expiring_within_hours,
        )
        total_expiring += res["enqueuedExpiringAlbumLinks"]
        total_overdue += res["enqueuedOverdueRentals"]
    return {
        "tenantsScanned": len(tenant_ids),
        "enqueuedExpiringAlbumLinks": total_expiring,
        "enqueuedOverdueRentals": total_overdue,
    }
