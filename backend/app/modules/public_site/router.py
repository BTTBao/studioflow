from __future__ import annotations

import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol
from app.core.errors import RateLimitExceededError
from app.db.session import get_db
from app.modules.public_site.schemas import (
    OwnerPublicStudioProfileResponse,
    PublicStudioSiteResponse,
    UpdatePublicStudioProfileRequest,
)
from app.modules.public_site.service import (
    get_owner_draft_preview,
    get_owner_public_profile,
    get_published_studio_site_by_slug,
    publish_public_profile,
    unpublish_public_profile,
    upsert_owner_public_profile,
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
    "Cache-Control": "public, max-age=30, must-revalidate",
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
