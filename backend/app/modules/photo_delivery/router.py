import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ImagePayloadTooLargeError
from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.photo_delivery.models import PhotoAlbumStatus
from app.modules.photo_delivery.reconciliation import (
    StorageReconciliationReport,
    StorageReconciliationRequest,
    reconcile_tenant_photo_storage,
)
from app.modules.photo_delivery.schemas import (
    CreateAccessLinkRequest,
    CreatedAccessLinkResponse,
    CreatePhotoAlbumRequest,
    PhotoAlbumAccessTokenResponse,
    PhotoAlbumResponse,
    PhotoAssetResponse,
    UpdatePhotoAlbumRequest,
    UpdatePhotoAssetRequest,
)
from app.modules.photo_delivery.service import (
    archive_album,
    create_album,
    create_album_access_link,
    delete_unpublished_photo_asset,
    get_album_detail,
    get_staff_asset_bytes,
    list_albums,
    publish_album,
    replace_unpublished_photo_asset,
    revoke_album_access_link,
    update_album,
    update_photo_asset_metadata,
    upload_photo_asset,
)
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/photo-albums", tags=["photo-delivery"])


def _get_storage(request: Request) -> PhotoStorageAdapter:
    return request.app.state.photo_storage


def _read_bounded_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Read upload stream with an explicit hard upper bound to prevent memory exhaustion."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = upload.file.read(256 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ImagePayloadTooLargeError(
                f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes)."
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.get(
    "",
    response_model=PaginatedResponse[PhotoAlbumResponse],
    status_code=status.HTTP_200_OK,
)
def get_photo_albums(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[PhotoAlbumStatus | None, Query(alias="status")] = None,
    customer_id: Annotated[UUID | None, Query(alias="customerId")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[PhotoAlbumResponse]:
    items, total = list_albums(
        db,
        ctx,
        status_filter=status_filter,
        customer_id=customer_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=PhotoAlbumResponse, status_code=status.HTTP_201_CREATED)
def post_photo_album(
    payload: CreatePhotoAlbumRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumResponse:
    return create_album(db, ctx, payload=payload)


@router.post(
    "/reconcile-storage",
    response_model=StorageReconciliationReport,
    status_code=status.HTTP_200_OK,
)
def post_reconcile_photo_storage(
    payload: StorageReconciliationRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_PUBLISH)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StorageReconciliationReport:
    """Owner-only report-only-by-default Object Storage <-> PostgreSQL orphan reconciliation."""
    settings: Settings = request.app.state.settings
    storage = _get_storage(request)
    grace = (
        payload.grace_period_seconds
        if payload.grace_period_seconds is not None
        else settings.photo_reconcile_grace_period_seconds
    )
    report = reconcile_tenant_photo_storage(
        db,
        ctx,
        storage=storage,
        dry_run=payload.dry_run,
        confirm_delete_orphans=payload.confirm_delete_orphans,
        grace_period_seconds=grace,
    )
    metrics = getattr(request.app.state, "metrics", None)
    if metrics is not None:
        metrics.inc(
            "storage_reconciliation_runs_total",
            {"mode": "dry_run" if report.dry_run else "cleanup"},
        )
        if report.orphan_storage_objects:
            metrics.inc(
                "storage_reconciliation_orphans_found_total",
                amount=len(report.orphan_storage_objects),
            )
        if report.deleted_orphan_objects:
            metrics.inc(
                "storage_reconciliation_orphans_deleted_total",
                amount=len(report.deleted_orphan_objects),
            )
    return report


@router.get("/{album_id}", response_model=PhotoAlbumResponse, status_code=status.HTTP_200_OK)
def get_photo_album_detail(
    album_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumResponse:
    return get_album_detail(db, ctx, album_id=album_id)


@router.patch("/{album_id}", response_model=PhotoAlbumResponse, status_code=status.HTTP_200_OK)
def patch_photo_album(
    album_id: UUID,
    payload: UpdatePhotoAlbumRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumResponse:
    return update_album(db, ctx, album_id=album_id, payload=payload)


@router.post(
    "/{album_id}/assets",
    response_model=PhotoAssetResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_upload_photo_asset(
    album_id: UUID,
    request: Request,
    file: Annotated[UploadFile, File(...)],
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    is_customer_visible: Annotated[bool, Form(alias="isCustomerVisible")] = True,
    allow_download: Annotated[bool, Form(alias="allowDownload")] = True,
) -> PhotoAssetResponse:
    settings: Settings = request.app.state.settings
    storage = _get_storage(request)
    raw_bytes = _read_bounded_upload(file, settings.photo_max_upload_bytes)
    started = time.monotonic()
    asset = upload_photo_asset(
        db,
        ctx,
        album_id=album_id,
        raw_bytes=raw_bytes,
        original_filename=file.filename,
        is_customer_visible=is_customer_visible,
        allow_download=allow_download,
        storage=storage,
        settings=settings,
    )
    metrics = getattr(request.app.state, "metrics", None)
    if metrics is not None:
        metrics.inc("photo_upload_total", {"outcome": "success"})
        metrics.observe_storage_latency_ms(
            backend=storage.backend_name,
            operation="put",
            duration_ms=(time.monotonic() - started) * 1000.0,
        )
    return asset


@router.put(
    "/{album_id}/assets/{asset_id}",
    response_model=PhotoAssetResponse,
    status_code=status.HTTP_200_OK,
)
def put_replace_photo_asset(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    file: Annotated[UploadFile, File(...)],
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAssetResponse:
    settings: Settings = request.app.state.settings
    raw_bytes = _read_bounded_upload(file, settings.photo_max_upload_bytes)
    return replace_unpublished_photo_asset(
        db,
        ctx,
        album_id=album_id,
        asset_id=asset_id,
        raw_bytes=raw_bytes,
        original_filename=file.filename,
        storage=_get_storage(request),
        settings=settings,
    )


@router.patch(
    "/{album_id}/assets/{asset_id}",
    response_model=PhotoAssetResponse,
    status_code=status.HTTP_200_OK,
)
def patch_photo_asset(
    album_id: UUID,
    asset_id: UUID,
    payload: UpdatePhotoAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAssetResponse:
    return update_photo_asset_metadata(
        db,
        ctx,
        album_id=album_id,
        asset_id=asset_id,
        payload=payload,
    )


@router.delete(
    "/{album_id}/assets/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_photo_asset(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_unpublished_photo_asset(
        db,
        ctx,
        album_id=album_id,
        asset_id=asset_id,
        storage=_get_storage(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{album_id}/assets/{asset_id}/thumbnail")
def get_staff_asset_thumbnail(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    data, mime, _ = get_staff_asset_bytes(
        db,
        ctx,
        album_id=album_id,
        asset_id=asset_id,
        variant="thumb",
        storage=_get_storage(request),
    )
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/{album_id}/publish",
    response_model=PhotoAlbumResponse,
    status_code=status.HTTP_200_OK,
)
def post_publish_photo_album(
    album_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_PUBLISH)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumResponse:
    return publish_album(db, ctx, album_id=album_id)


@router.post(
    "/{album_id}/archive",
    response_model=PhotoAlbumResponse,
    status_code=status.HTTP_200_OK,
)
def post_archive_photo_album(
    album_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ALBUM_PUBLISH)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumResponse:
    return archive_album(db, ctx, album_id=album_id)


@router.post(
    "/{album_id}/access-links",
    response_model=CreatedAccessLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_access_link(
    album_id: UUID,
    payload: CreateAccessLinkRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ACCESS_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CreatedAccessLinkResponse:
    return create_album_access_link(db, ctx, album_id=album_id, payload=payload)


@router.post(
    "/{album_id}/access-links/{grant_id}/revoke",
    response_model=PhotoAlbumAccessTokenResponse,
    status_code=status.HTTP_200_OK,
)
def post_revoke_access_link(
    album_id: UUID,
    grant_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PHOTO_ACCESS_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PhotoAlbumAccessTokenResponse:
    return revoke_album_access_link(db, ctx, album_id=album_id, grant_id=grant_id)
