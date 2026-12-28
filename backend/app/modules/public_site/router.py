from __future__ import annotations

import hashlib
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol
from app.core.errors import RateLimitExceededError
from app.db.session import get_db
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.public_site.costume_schemas import (
    OwnerPublicCostumeListingResponse,
    PublicCostumeCatalogResponse,
    PublicCostumeListingView,
    UpsertPublicCostumeListingRequest,
)
from app.modules.public_site.costume_service import (
    get_published_costume_detail_by_slug,
    list_owner_public_costumes,
    list_published_costumes_by_slug,
    upsert_owner_public_costume,
)
from app.modules.public_site.schemas import (
    OwnerPortfolioAssetResponse,
    OwnerPublicServiceListingResponse,
    OwnerPublicStudioProfileResponse,
    PublicServicePackageView,
    PublicStudioSiteResponse,
    UpdatePortfolioAssetRequest,
    UpdatePublicStudioProfileRequest,
    UpsertPublicServiceListingRequest,
)
from app.modules.public_site.service import (
    delete_owner_portfolio_asset,
    get_owner_draft_preview,
    get_owner_public_profile,
    get_published_service_detail_by_slug,
    get_published_studio_site_by_slug,
    list_owner_portfolio_assets,
    list_owner_public_services,
    publish_public_profile,
    stream_owner_portfolio_asset,
    stream_published_portfolio_asset,
    unpublish_public_profile,
    update_owner_portfolio_asset,
    upload_owner_portfolio_asset,
    upsert_owner_public_profile,
    upsert_owner_public_service,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

manage_router = APIRouter(prefix="/api/v1/public-site", tags=["public-site-manage"])
public_router = APIRouter(prefix="/api/v1/public/studios", tags=["public-site"])

_PREVIEW_SECURITY_HEADERS: dict[str, str] = {
    "Cache-Control": "private, no-store, max-age=0",
    "Pragma": "no-cache",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

_PUBLIC_SECURITY_HEADERS: dict[str, str] = {
    "Cache-Control": "no-cache, must-revalidate",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}

_PUBLIC_MEDIA_HEADERS: dict[str, str] = {
    "Cache-Control": "public, max-age=60, must-revalidate",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


def _client_ip_hash(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        raw_ip = forwarded.split(",")[0].strip()
    elif request.client and request.client.host:
        raw_ip = request.client.host
    else:
        raw_ip = "unknown"
    return hashlib.sha256(raw_ip.encode("utf-8")).hexdigest()[:32]


def apply_public_site_rate_limit(request: Request, bucket: str) -> None:
    settings: Settings = request.app.state.settings
    limiter: RateLimiterProtocol = request.app.state.portal_rate_limiter
    ip_hash = _client_ip_hash(request)
    try:
        limiter.check_and_consume(
            f"{bucket}:{ip_hash}",
            limit=settings.public_site_rate_limit_per_minute,
            fail_closed=False,
        )
    except RateLimitExceededError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("public_site_rate_limit_denied_total", {"bucket": bucket})
        raise


def _get_storage(request: Request) -> PhotoStorageAdapter:
    return request.app.state.photo_storage


# ---------------------------------------------------------------------------
# Owner Management Endpoints (/api/v1/public-site/*)
# ---------------------------------------------------------------------------


@manage_router.get(
    "/profile",
    response_model=OwnerPublicStudioProfileResponse,
    status_code=status.HTTP_200_OK,
)
def get_manage_public_profile(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicStudioProfileResponse:
    return get_owner_public_profile(db, ctx)


@manage_router.put(
    "/profile",
    response_model=OwnerPublicStudioProfileResponse,
    status_code=status.HTTP_200_OK,
)
def put_manage_public_profile(
    payload: UpdatePublicStudioProfileRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicStudioProfileResponse:
    return upsert_owner_public_profile(db, ctx, payload)


@manage_router.post(
    "/publish",
    response_model=OwnerPublicStudioProfileResponse,
    status_code=status.HTTP_200_OK,
)
def post_publish_public_profile(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicStudioProfileResponse:
    return publish_public_profile(db, ctx)


@manage_router.post(
    "/unpublish",
    response_model=OwnerPublicStudioProfileResponse,
    status_code=status.HTTP_200_OK,
)
def post_unpublish_public_profile(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicStudioProfileResponse:
    return unpublish_public_profile(db, ctx)


@manage_router.get(
    "/preview",
    response_model=PublicStudioSiteResponse,
    status_code=status.HTTP_200_OK,
)
def get_manage_public_preview(
    response: Response,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PublicStudioSiteResponse:
    for k, v in _PREVIEW_SECURITY_HEADERS.items():
        response.headers[k] = v
    return get_owner_draft_preview(db, ctx)


@manage_router.get(
    "/assets",
    response_model=list[OwnerPortfolioAssetResponse],
    status_code=status.HTTP_200_OK,
)
def get_manage_portfolio_assets(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[OwnerPortfolioAssetResponse]:
    return list_owner_portfolio_assets(db, ctx)


@manage_router.post(
    "/assets",
    response_model=OwnerPortfolioAssetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_upload_portfolio_asset(
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    caption: Annotated[str | None, Form()] = None,
    category: Annotated[str | None, Form()] = None,
    alt_text: Annotated[str | None, Form(alias="altText")] = None,
    is_published: Annotated[bool, Form(alias="isPublished")] = False,
    display_order: Annotated[int, Form(alias="displayOrder")] = 0,
) -> OwnerPortfolioAssetResponse:
    raw_bytes = await file.read()
    return upload_owner_portfolio_asset(
        db,
        ctx,
        storage=_get_storage(request),
        raw_bytes=raw_bytes,
        title=title,
        caption=caption,
        category=category,
        alt_text=alt_text,
        is_published=is_published,
        display_order=display_order,
    )


@manage_router.patch(
    "/assets/{asset_id}",
    response_model=OwnerPortfolioAssetResponse,
    status_code=status.HTTP_200_OK,
)
def patch_manage_portfolio_asset(
    asset_id: UUID,
    payload: UpdatePortfolioAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPortfolioAssetResponse:
    return update_owner_portfolio_asset(db, ctx, asset_id=asset_id, payload=payload)


@manage_router.delete(
    "/assets/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_manage_portfolio_asset(
    asset_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_owner_portfolio_asset(db, ctx, storage=_get_storage(request), asset_id=asset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@manage_router.get(
    "/assets/{asset_id}/content",
    status_code=status.HTTP_200_OK,
)
def get_manage_portfolio_asset_content(
    asset_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    variant: Annotated[Literal["display", "thumb"], Query()] = "display",
) -> StreamingResponse:
    stream, mime_type = stream_owner_portfolio_asset(
        db,
        ctx,
        storage=_get_storage(request),
        asset_id=asset_id,
        variant=variant,
    )
    return StreamingResponse(
        stream,
        media_type=mime_type,
        headers=_PREVIEW_SECURITY_HEADERS,
    )


@manage_router.get(
    "/services",
    response_model=list[OwnerPublicServiceListingResponse],
    status_code=status.HTTP_200_OK,
)
def get_manage_public_services(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[OwnerPublicServiceListingResponse]:
    return list_owner_public_services(db, ctx)


@manage_router.put(
    "/services/{package_id}",
    response_model=OwnerPublicServiceListingResponse,
    status_code=status.HTTP_200_OK,
)
def put_manage_public_service(
    package_id: UUID,
    payload: UpsertPublicServiceListingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicServiceListingResponse:
    return upsert_owner_public_service(db, ctx, package_id=package_id, payload=payload)


@manage_router.get(
    "/costumes",
    response_model=list[OwnerPublicCostumeListingResponse],
    status_code=status.HTTP_200_OK,
)
def get_owner_public_costumes(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[OwnerPublicCostumeListingResponse]:
    return list_owner_public_costumes(db, ctx)


@manage_router.put(
    "/costumes/{product_id}",
    response_model=OwnerPublicCostumeListingResponse,
    status_code=status.HTTP_200_OK,
)
def put_owner_public_costume(
    product_id: UUID,
    payload: UpsertPublicCostumeListingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_SITE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OwnerPublicCostumeListingResponse:
    return upsert_owner_public_costume(
        db, ctx, product_id=product_id, payload=payload
    )


# ---------------------------------------------------------------------------
# Unauthenticated Read-Only Public Endpoints (/api/v1/public/studios/*)
# ---------------------------------------------------------------------------


@public_router.get(
    "/{slug}",
    response_model=PublicStudioSiteResponse,
    status_code=status.HTTP_200_OK,
)
def get_public_studio_site(
    slug: str,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PublicStudioSiteResponse:
    apply_public_site_rate_limit(request, "public_site_read")
    for k, v in _PUBLIC_SECURITY_HEADERS.items():
        response.headers[k] = v
    return get_published_studio_site_by_slug(db, raw_slug=slug)


@public_router.get(
    "/{slug}/services/{service_slug}",
    response_model=PublicServicePackageView,
    status_code=status.HTTP_200_OK,
)
def get_public_service_detail(
    slug: str,
    service_slug: str,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PublicServicePackageView:
    apply_public_site_rate_limit(request, "public_site_read")
    for k, v in _PUBLIC_SECURITY_HEADERS.items():
        response.headers[k] = v
    return get_published_service_detail_by_slug(
        db,
        raw_slug=slug,
        raw_service_slug=service_slug,
    )


@public_router.get(
    "/{slug}/costumes",
    response_model=PublicCostumeCatalogResponse,
    status_code=status.HTTP_200_OK,
)
def get_public_costume_catalog(
    slug: str,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    search: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
    offset: Annotated[int, Query(ge=0, le=5000)] = 0,
) -> PublicCostumeCatalogResponse:
    apply_public_site_rate_limit(request, "public_site_read")
    for k, v in _PUBLIC_SECURITY_HEADERS.items():
        response.headers[k] = v
    return list_published_costumes_by_slug(
        db,
        raw_slug=slug,
        search=search,
        category_slug=category,
        limit=limit,
        offset=offset,
    )


@public_router.get(
    "/{slug}/costumes/{costume_slug}",
    response_model=PublicCostumeListingView,
    status_code=status.HTTP_200_OK,
)
def get_public_costume_detail(
    slug: str,
    costume_slug: str,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PublicCostumeListingView:
    apply_public_site_rate_limit(request, "public_site_read")
    for k, v in _PUBLIC_SECURITY_HEADERS.items():
        response.headers[k] = v
    return get_published_costume_detail_by_slug(
        db,
        raw_slug=slug,
        raw_costume_slug=costume_slug,
    )


@public_router.get(
    "/{slug}/assets/{asset_id}",
    status_code=status.HTTP_200_OK,
)
def get_public_portfolio_asset_content(
    slug: str,
    asset_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    variant: Annotated[Literal["display", "thumb"], Query()] = "display",
) -> StreamingResponse:
    apply_public_site_rate_limit(request, "public_site_asset")
    stream, mime_type = stream_published_portfolio_asset(
        db,
        storage=_get_storage(request),
        raw_slug=slug,
        asset_id=asset_id,
        variant=variant,
    )
    return StreamingResponse(
        stream,
        media_type=mime_type,
        headers=_PUBLIC_MEDIA_HEADERS,
    )
