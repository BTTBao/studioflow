from __future__ import annotations

import hashlib
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol
from app.core.errors import RateLimitExceededError
from app.db.session import get_db
from app.modules.public_site.inquiry_schemas import (
    ConvertInquiryToDraftBookingRequest,
    ConvertInquiryToDraftBookingResponse,
    CreatePublicBookingInquiryRequest,
    PublicBookingInquiryReceiptResponse,
    StaffBookingInquiryListResponse,
    StaffBookingInquiryResponse,
    UpdateBookingInquiryRequest,
)
from app.modules.public_site.inquiry_service import (
    convert_inquiry_to_draft_booking,
    get_staff_booking_inquiry_detail,
    list_staff_booking_inquiries,
    submit_public_booking_inquiry,
    update_staff_booking_inquiry,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

inquiry_public_router = APIRouter(prefix="/api/v1/public/studios", tags=["public-inquiries"])
inquiry_manage_router = APIRouter(prefix="/api/v1/studio/inquiries", tags=["studio-inquiries"])

_PUBLIC_SUBMIT_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store",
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


def _apply_inquiry_rate_limit(request: Request) -> None:
    settings: Settings = request.app.state.settings
    limiter: RateLimiterProtocol = request.app.state.portal_rate_limiter
    ip_hash = _client_ip_hash(request)
    try:
        limiter.check_and_consume(
            f"public_inquiry_submit:{ip_hash}",
            limit=settings.public_inquiry_rate_limit_per_minute,
            fail_closed=settings.redis_enabled,
        )
    except RateLimitExceededError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("public_inquiry_rate_limit_denied_total")
        raise


@inquiry_public_router.post(
    "/{slug}/booking-requests",
    response_model=PublicBookingInquiryReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_public_booking_inquiry(
    slug: str,
    payload: CreatePublicBookingInquiryRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> PublicBookingInquiryReceiptResponse:
    """Anonymous online booking inquiry submission for a published studio website."""
    _apply_inquiry_rate_limit(request)
    for k, v in _PUBLIC_SUBMIT_HEADERS.items():
        response.headers[k] = v

    receipt, was_created = submit_public_booking_inquiry(
        db,
        raw_slug=slug,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    if not was_created:
        response.status_code = status.HTTP_200_OK
    return receipt


@inquiry_manage_router.get(
    "",
    response_model=StaffBookingInquiryListResponse,
    status_code=status.HTTP_200_OK,
)
def get_studio_inquiries(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_INQUIRY_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[
        Literal["all", "new", "contacting", "converted", "rejected", "cancelled"] | None,
        Query(alias="status"),
    ] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> StaffBookingInquiryListResponse:
    return list_staff_booking_inquiries(
        db,
        ctx,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


@inquiry_manage_router.get(
    "/{inquiry_id}",
    response_model=StaffBookingInquiryResponse,
    status_code=status.HTTP_200_OK,
)
def get_studio_inquiry_detail(
    inquiry_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_INQUIRY_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StaffBookingInquiryResponse:
    return get_staff_booking_inquiry_detail(db, ctx, inquiry_id=inquiry_id)


@inquiry_manage_router.patch(
    "/{inquiry_id}",
    response_model=StaffBookingInquiryResponse,
    status_code=status.HTTP_200_OK,
)
def patch_studio_inquiry(
    inquiry_id: UUID,
    payload: UpdateBookingInquiryRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_INQUIRY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> StaffBookingInquiryResponse:
    return update_staff_booking_inquiry(db, ctx, inquiry_id=inquiry_id, payload=payload)


@inquiry_manage_router.post(
    "/{inquiry_id}/convert",
    response_model=ConvertInquiryToDraftBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_convert_studio_inquiry(
    inquiry_id: UUID,
    payload: ConvertInquiryToDraftBookingRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.PUBLIC_INQUIRY_CONVERT)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ConvertInquiryToDraftBookingResponse:
    return convert_inquiry_to_draft_booking(
        db,
        ctx,
        inquiry_id=inquiry_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )
