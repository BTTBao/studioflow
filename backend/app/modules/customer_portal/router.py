from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol
from app.core.errors import JourneyAccessDeniedError, RateLimitExceededError
from app.db.session import get_db
from app.modules.customer_portal.access_service import (
    VerifiedJourneySession,
    authorize_journey_album_access,
    create_journey_access_grant,
    decode_journey_jwt,
    exchange_journey_token_for_session,
    hash_client_ip,
    list_booking_journey_access,
    replace_journey_access_grant,
    revoke_journey_access_grant,
    revoke_journey_album_access,
    update_customer_preparation_notes,
    verify_live_journey_session,
)
from app.modules.customer_portal.read_service import (
    get_customer_journey_overview,
    open_journey_linked_album_session,
    stream_journey_album_cover_thumbnail,
)
from app.modules.customer_portal.schemas import (
    AuthorizeJourneyAlbumRequest,
    BookingJourneyAccessOverviewResponse,
    CreatedJourneyAccessGrantResponse,
    CreateJourneyAccessGrantRequest,
    CustomerJourneyOverviewResponse,
    JourneyAccessGrantResponse,
    JourneyAlbumOpenSessionResponse,
    JourneySessionExchangeRequest,
    JourneySessionExchangeResponse,
    ReplaceJourneyAccessGrantRequest,
    UpdateCustomerPreparationRequest,
)
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

staff_router = APIRouter(
    prefix="/api/v1/studio/service-bookings",
    tags=["customer-journey-manage"],
)
portal_router = APIRouter(
    prefix="/api/v1/portal/journey",
    tags=["customer-journey-portal"],
)

_JOURNEY_SECURITY_HEADERS: dict[str, str] = {
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "private, no-store, max-age=0",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
}


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _apply_journey_rate_limit(request: Request, bucket: str, *, fail_closed: bool) -> None:
    settings: Settings = request.app.state.settings
    limiter: RateLimiterProtocol = request.app.state.portal_rate_limiter
    ip_hash = hash_client_ip(_client_ip(request)) or "anon"
    try:
        limiter.check_and_consume(
            f"{bucket}:{ip_hash}",
            limit=settings.customer_journey_rate_limit_per_minute,
            fail_closed=fail_closed,
        )
    except RateLimitExceededError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("portal_rate_limit_denied_total", {"bucket": bucket})
        raise


def _extract_journey_session(request: Request) -> VerifiedJourneySession:
    settings: Settings = request.app.state.settings
    raw_jwt = request.cookies.get(settings.customer_journey_cookie_name)
    if not raw_jwt:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_jwt = auth_header[7:].strip()
    if not raw_jwt:
        raise JourneyAccessDeniedError()
    return decode_journey_jwt(settings, raw_jwt)


# ---------------------------------------------------------------------------
# Staff Management Endpoints (/api/v1/studio/service-bookings/{id}/...)
# ---------------------------------------------------------------------------


@staff_router.get(
    "/{booking_id}/journey-access",
    response_model=BookingJourneyAccessOverviewResponse,
    status_code=status.HTTP_200_OK,
)
def get_booking_journey_access(
    booking_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> BookingJourneyAccessOverviewResponse:
    return list_booking_journey_access(db, ctx, booking_id=booking_id)


@staff_router.post(
    "/{booking_id}/journey-access",
    response_model=CreatedJourneyAccessGrantResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_booking_journey_access(
    booking_id: UUID,
    payload: CreateJourneyAccessGrantRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CreatedJourneyAccessGrantResponse:
    return create_journey_access_grant(db, ctx, booking_id=booking_id, payload=payload)


@staff_router.post(
    "/{booking_id}/journey-access/{grant_id}/revoke",
    response_model=JourneyAccessGrantResponse,
    status_code=status.HTTP_200_OK,
)
def post_revoke_booking_journey_access(
    booking_id: UUID,
    grant_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> JourneyAccessGrantResponse:
    return revoke_journey_access_grant(db, ctx, booking_id=booking_id, grant_id=grant_id)


@staff_router.post(
    "/{booking_id}/journey-access/{grant_id}/replace",
    response_model=CreatedJourneyAccessGrantResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_replace_booking_journey_access(
    booking_id: UUID,
    grant_id: UUID,
    payload: ReplaceJourneyAccessGrantRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CreatedJourneyAccessGrantResponse:
    return replace_journey_access_grant(
        db, ctx, booking_id=booking_id, grant_id=grant_id, payload=payload
    )


@staff_router.post(
    "/{booking_id}/journey-access/{grant_id}/authorize-album",
    response_model=JourneyAccessGrantResponse,
    status_code=status.HTTP_200_OK,
)
def post_authorize_journey_album_access(
    booking_id: UUID,
    grant_id: UUID,
    payload: AuthorizeJourneyAlbumRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> JourneyAccessGrantResponse:
    return authorize_journey_album_access(
        db, ctx, booking_id=booking_id, grant_id=grant_id, payload=payload
    )


@staff_router.post(
    "/{booking_id}/journey-access/{grant_id}/revoke-album",
    response_model=JourneyAccessGrantResponse,
    status_code=status.HTTP_200_OK,
)
def post_revoke_journey_album_access(
    booking_id: UUID,
    grant_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.CUSTOMER_JOURNEY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> JourneyAccessGrantResponse:
    return revoke_journey_album_access(
        db, ctx, booking_id=booking_id, grant_id=grant_id
    )


@staff_router.patch(
    "/{booking_id}/customer-preparation",
    response_model=BookingJourneyAccessOverviewResponse,
    status_code=status.HTTP_200_OK,
)
def patch_booking_customer_preparation(
    booking_id: UUID,
    payload: UpdateCustomerPreparationRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> BookingJourneyAccessOverviewResponse:
    return update_customer_preparation_notes(db, ctx, booking_id=booking_id, payload=payload)


# ---------------------------------------------------------------------------
# Customer Portal Exchange & Session Verification Endpoints
# ---------------------------------------------------------------------------


@portal_router.post(
    "/{journey_id}/exchange",
    response_model=JourneySessionExchangeResponse,
    status_code=status.HTTP_200_OK,
)
def post_exchange_journey_session(
    journey_id: UUID,
    payload: JourneySessionExchangeRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> JourneySessionExchangeResponse:
    """Exchange a booking-scoped opaque link token for an HttpOnly journey session cookie."""
    _apply_journey_rate_limit(request, "journey_exchange", fail_closed=True)
    settings: Settings = request.app.state.settings

    journey_jwt, verified_id, ttl = exchange_journey_token_for_session(
        db,
        journey_id=journey_id,
        raw_access_token=payload.access_token,
        settings=settings,
        client_ip=_client_ip(request),
    )

    for k, v in _JOURNEY_SECURITY_HEADERS.items():
        response.headers[k] = v

    response.set_cookie(
        key=settings.customer_journey_cookie_name,
        value=journey_jwt,
        max_age=ttl,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/api/v1/portal/journey",
        domain=settings.auth_cookie_domain,
    )
    return JourneySessionExchangeResponse(journeyId=verified_id, expiresIn=ttl)


@portal_router.get(
    "/{journey_id}/session",
    response_model=JourneySessionExchangeResponse,
    status_code=status.HTTP_200_OK,
)
def get_journey_session_status(
    journey_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> JourneySessionExchangeResponse:
    """Live session verification probe (re-validates DB grant status on every call)."""
    _apply_journey_rate_limit(request, "journey_view", fail_closed=False)
    session = _extract_journey_session(request)
    settings: Settings = request.app.state.settings
    for k, v in _JOURNEY_SECURITY_HEADERS.items():
        response.headers[k] = v
    grant = verify_live_journey_session(
        db,
        session=session,
        requested_journey_id=journey_id,
        client_ip=_client_ip(request),
    )
    return JourneySessionExchangeResponse(
        journeyId=grant.id,
        expiresIn=settings.customer_journey_session_ttl_seconds,
    )


@portal_router.get(
    "/{journey_id}",
    response_model=CustomerJourneyOverviewResponse,
    status_code=status.HTTP_200_OK,
)
def get_journey_overview(
    journey_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> CustomerJourneyOverviewResponse:
    """Return strict allowlisted customer journey view for an active journey session."""
    _apply_journey_rate_limit(request, "journey_view", fail_closed=False)
    session = _extract_journey_session(request)
    for k, v in _JOURNEY_SECURITY_HEADERS.items():
        response.headers[k] = v
    grant = verify_live_journey_session(
        db,
        session=session,
        requested_journey_id=journey_id,
        client_ip=_client_ip(request),
    )
    return get_customer_journey_overview(db, grant=grant, client_ip=_client_ip(request))


@portal_router.post(
    "/{journey_id}/albums/{album_id}/open-session",
    response_model=JourneyAlbumOpenSessionResponse,
    status_code=status.HTTP_200_OK,
)
def post_open_journey_album_session(
    journey_id: UUID,
    album_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> JourneyAlbumOpenSessionResponse:
    """Bridge an authorized journey session to an explicitly linked & authorized album."""
    _apply_journey_rate_limit(request, "journey_album_bridge", fail_closed=True)
    session = _extract_journey_session(request)
    settings: Settings = request.app.state.settings
    for k, v in _JOURNEY_SECURITY_HEADERS.items():
        response.headers[k] = v

    grant = verify_live_journey_session(
        db,
        session=session,
        requested_journey_id=journey_id,
        client_ip=_client_ip(request),
    )
    portal_jwt, resolved_album_id, ttl, allow_download = open_journey_linked_album_session(
        db,
        grant=grant,
        album_id=album_id,
        settings=settings,
        client_ip=_client_ip(request),
    )
    response.set_cookie(
        key=settings.photo_portal_cookie_name,
        value=portal_jwt,
        max_age=ttl,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/api/v1/portal",
        domain=settings.auth_cookie_domain,
    )
    return JourneyAlbumOpenSessionResponse(
        albumId=resolved_album_id,
        expiresIn=ttl,
        allowDownload=allow_download,
    )


@portal_router.get("/{journey_id}/albums/{album_id}/cover")
def get_journey_album_cover(
    journey_id: UUID,
    album_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Stream EXIF-stripped thumbnail for an explicitly authorized linked album."""
    _apply_journey_rate_limit(request, "journey_media", fail_closed=False)
    session = _extract_journey_session(request)
    grant = verify_live_journey_session(
        db,
        session=session,
        requested_journey_id=journey_id,
        client_ip=_client_ip(request),
    )
    storage: PhotoStorageAdapter = request.app.state.photo_storage
    data, mime = stream_journey_album_cover_thumbnail(
        db, grant=grant, album_id=album_id, storage=storage
    )
    return Response(content=data, media_type=mime, headers=_JOURNEY_SECURITY_HEADERS)
