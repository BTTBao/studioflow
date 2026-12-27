from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.rbac.constants import PermissionCode
from app.modules.studio_services.models import ServicePackageStatus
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
