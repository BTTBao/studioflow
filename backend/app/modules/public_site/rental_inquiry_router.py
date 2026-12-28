from __future__ import annotations

import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol
from app.core.errors import RateLimitExceededError
from app.db.session import get_db
from app.modules.public_site.rental_inquiry_schemas import (
    ConvertRentalInquiryToDraftOrderRequest,
    ConvertRentalInquiryToDraftOrderResponse,
    CreatePublicRentalInquiryRequest,
    PublicRentalInquiryReceiptResponse,
    StaffRentalInquiryListResponse,
    StaffRentalInquiryResponse,
    UpdateRentalInquiryRequest,
)
from app.modules.public_site.rental_inquiry_service import (
    convert_rental_inquiry_to_draft_order,
    get_staff_rental_inquiry_detail,
    list_staff_rental_inquiries,
    submit_public_rental_inquiry,
    update_staff_rental_inquiry,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

rental_inquiry_public_router = APIRouter(
    prefix="/api/v1/public/studios",
    tags=["public-rental-inquiries"],
)

rental_inquiry_manage_router = APIRouter(
    prefix="/api/v1/rental/inquiries",
    tags=["rental-inquiries-manage"],
)

_PUBLIC_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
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


def _apply_rental_inquiry_rate_limit(request: Request, slug: str) -> None:
    """Fail-closed shared Redis rate limiter protecting anonymous rental inquiry intake."""
    settings: Settings = request.app.state.settings
    limiter: RateLimiterProtocol = request.app.state.portal_rate_limiter
    ip_hash = _client_ip_hash(request)
    slug_norm = slug.strip().lower()[:64]
    try:
        limiter.check_and_consume(
            f"pub_rental_inq:{slug_norm}:{ip_hash}",
            limit=settings.public_inquiry_rate_limit_per_minute,
            fail_closed=True,
        )
    except RateLimitExceededError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("public_site_rate_limit_denied_total", {"bucket": "pub_rental_inq"})
        raise


@rental_inquiry_public_router.post(
    "/{slug}/rental-inquiries",
    response_model=PublicRentalInquiryReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_public_rental_inquiry(
    slug: str,
    payload: CreatePublicRentalInquiryRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> PublicRentalInquiryReceiptResponse:
    _apply_rental_inquiry_rate_limit(request, slug)
    for k, v in _PUBLIC_HEADERS.items():
        response.headers[k] = v

    receipt, was_created = submit_public_rental_inquiry(
        db,
        raw_slug=slug,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    if not was_created:
        response.status_code = status.HTTP_200_OK
    return receipt


@rental_inquiry_manage_router.get(
    "",
    response_model=StaffRentalInquiryListResponse,
    status_code=status.HTTP_200_OK,
)
def get_staff_rental_inquiries(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INQUIRY_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> StaffRentalInquiryListResponse:
    return list_staff_rental_inquiries(
        db,
        ctx,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


@rental_inquiry_manage_router.get(
    "/{inquiry_id}",
    response_model=StaffRentalInquiryResponse,
    status_code=status.HTTP_200_OK,
)
def get_staff_rental_inquiry(
    inquiry_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INQUIRY_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StaffRentalInquiryResponse:
    return get_staff_rental_inquiry_detail(db, ctx, inquiry_id=inquiry_id)


@rental_inquiry_manage_router.patch(
    "/{inquiry_id}",
    response_model=StaffRentalInquiryResponse,
    status_code=status.HTTP_200_OK,
)
def patch_staff_rental_inquiry(
    inquiry_id: UUID,
    payload: UpdateRentalInquiryRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INQUIRY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StaffRentalInquiryResponse:
    return update_staff_rental_inquiry(
        db, ctx, inquiry_id=inquiry_id, payload=payload
    )


@rental_inquiry_manage_router.post(
    "/{inquiry_id}/convert-to-draft-order",
    response_model=ConvertRentalInquiryToDraftOrderResponse,
    status_code=status.HTTP_200_OK,
)
def post_convert_rental_inquiry_to_draft_order(
    inquiry_id: UUID,
    payload: ConvertRentalInquiryToDraftOrderRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INQUIRY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ConvertRentalInquiryToDraftOrderResponse:
    return convert_rental_inquiry_to_draft_order(
        db,
        ctx,
        inquiry_id=inquiry_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )
