import time
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import RateLimiterProtocol, ZipLeaseLimiterProtocol
from app.core.errors import PortalAccessDeniedError, RateLimitExceededError
from app.db.session import get_db
from app.modules.photo_delivery.schemas import (
    PortalAlbumViewResponse,
    PortalDownloadDescriptorResponse,
    PortalFavoritesResponse,
    PortalSessionExchangeRequest,
    PortalSessionExchangeResponse,
    PortalZipExportRequest,
)
from app.modules.photo_delivery.service import (
    VerifiedPortalSession,
    add_portal_favorite,
    create_portal_download_descriptor,
    decode_portal_jwt,
    exchange_access_token_for_portal_session,
    get_portal_album_view,
    hash_client_ip,
    list_portal_favorites,
    prepare_portal_zip_export,
    remove_portal_favorite,
    stream_portal_asset_bytes,
)
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.photo_delivery.zip_exporter import iter_and_cleanup_file

router = APIRouter(prefix="/api/v1/portal", tags=["photo-portal"])

_PORTAL_SECURITY_HEADERS: dict[str, str] = {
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


_FAIL_CLOSED_BUCKETS = frozenset({"portal_exchange", "portal_zip"})


def _apply_rate_limit(request: Request, bucket: str) -> None:
    settings: Settings = request.app.state.settings
    limiter: RateLimiterProtocol = request.app.state.portal_rate_limiter
    ip_hash = hash_client_ip(_client_ip(request)) or "anon"
    try:
        limiter.check_and_consume(
            f"{bucket}:{ip_hash}",
            limit=settings.photo_portal_rate_limit_per_minute,
            fail_closed=bucket in _FAIL_CLOSED_BUCKETS,
        )
    except RateLimitExceededError:
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.inc("portal_rate_limit_denied_total", {"bucket": bucket})
        raise


def _extract_portal_session(request: Request) -> VerifiedPortalSession:
    settings: Settings = request.app.state.settings
    raw_jwt = request.cookies.get(settings.photo_portal_cookie_name)
    if not raw_jwt:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_jwt = auth_header[7:].strip()
    if not raw_jwt:
        raise PortalAccessDeniedError()
    return decode_portal_jwt(settings, raw_jwt)


def _get_storage(request: Request) -> PhotoStorageAdapter:
    return request.app.state.photo_storage


def _get_zip_limiter(request: Request) -> ZipLeaseLimiterProtocol:
    return request.app.state.zip_export_limiter


@router.post(
    "/photo-sessions/exchange",
    response_model=PortalSessionExchangeResponse,
    status_code=status.HTTP_200_OK,
)
def post_exchange_portal_session(
    payload: PortalSessionExchangeRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalSessionExchangeResponse:
    """Exchange a high-entropy album link token for a short-lived HttpOnly album-scoped session."""
    _apply_rate_limit(request, "portal_exchange")
    settings: Settings = request.app.state.settings

    portal_jwt, album_id, ttl, allow_download = exchange_access_token_for_portal_session(
        db,
        raw_access_token=payload.access_token,
        settings=settings,
        client_ip=_client_ip(request),
    )

    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v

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
    return PortalSessionExchangeResponse(
        album_id=album_id,
        expires_in=ttl,
        allow_download=allow_download,
    )


@router.get(
    "/albums/{album_id}",
    response_model=PortalAlbumViewResponse,
    status_code=status.HTTP_200_OK,
)
def get_portal_album(
    album_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalAlbumViewResponse:
    _apply_rate_limit(request, "portal_view")
    session = _extract_portal_session(request)
    settings: Settings = request.app.state.settings
    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v
    return get_portal_album_view(
        db,
        session=session,
        requested_album_id=album_id,
        client_ip=_client_ip(request),
        settings=settings,
    )


@router.get("/albums/{album_id}/assets/{asset_id}/thumbnail")
def get_portal_asset_thumbnail(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    _apply_rate_limit(request, "portal_media")
    session = _extract_portal_session(request)
    data, mime, _ = stream_portal_asset_bytes(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        variant="thumb",
        storage=_get_storage(request),
        client_ip=_client_ip(request),
    )
    return Response(content=data, media_type=mime, headers=_PORTAL_SECURITY_HEADERS)


@router.get("/albums/{album_id}/assets/{asset_id}/preview")
def get_portal_asset_preview(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    _apply_rate_limit(request, "portal_media")
    session = _extract_portal_session(request)
    data, mime, _ = stream_portal_asset_bytes(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        variant="preview",
        storage=_get_storage(request),
        client_ip=_client_ip(request),
    )
    return Response(content=data, media_type=mime, headers=_PORTAL_SECURITY_HEADERS)


@router.get("/albums/{album_id}/assets/{asset_id}/download")
def get_portal_asset_download(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    _apply_rate_limit(request, "portal_download")
    session = _extract_portal_session(request)
    storage = _get_storage(request)
    started = time.monotonic()
    data, mime, safe_filename = stream_portal_asset_bytes(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        variant="download",
        storage=storage,
        client_ip=_client_ip(request),
    )
    metrics = getattr(request.app.state, "metrics", None)
    if metrics is not None:
        metrics.inc("photo_download_total", {"variant": "original"})
        metrics.observe_storage_latency_ms(
            backend=storage.backend_name,
            operation="get",
            duration_ms=(time.monotonic() - started) * 1000.0,
        )
    headers = {
        **_PORTAL_SECURITY_HEADERS,
        "Content-Disposition": f'attachment; filename="{safe_filename}"',
    }
    return Response(content=data, media_type=mime, headers=headers)


@router.get(
    "/albums/{album_id}/assets/{asset_id}/download-link",
    response_model=PortalDownloadDescriptorResponse,
    status_code=status.HTTP_200_OK,
)
def get_portal_asset_download_link(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalDownloadDescriptorResponse:
    _apply_rate_limit(request, "portal_download")
    session = _extract_portal_session(request)
    settings: Settings = request.app.state.settings
    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v
    descriptor = create_portal_download_descriptor(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        storage=_get_storage(request),
        settings=settings,
        client_ip=_client_ip(request),
    )
    return PortalDownloadDescriptorResponse.model_validate(descriptor)


@router.get(
    "/albums/{album_id}/favorites",
    response_model=PortalFavoritesResponse,
    status_code=status.HTTP_200_OK,
)
def get_portal_favorites(
    album_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalFavoritesResponse:
    _apply_rate_limit(request, "portal_view")
    session = _extract_portal_session(request)
    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v
    return list_portal_favorites(
        db,
        session=session,
        requested_album_id=album_id,
        client_ip=_client_ip(request),
    )


@router.put(
    "/albums/{album_id}/assets/{asset_id}/favorite",
    response_model=PortalFavoritesResponse,
    status_code=status.HTTP_200_OK,
)
def put_portal_favorite(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalFavoritesResponse:
    _apply_rate_limit(request, "portal_view")
    session = _extract_portal_session(request)
    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v
    return add_portal_favorite(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        client_ip=_client_ip(request),
    )


@router.delete(
    "/albums/{album_id}/assets/{asset_id}/favorite",
    response_model=PortalFavoritesResponse,
    status_code=status.HTTP_200_OK,
)
def delete_portal_favorite(
    album_id: UUID,
    asset_id: UUID,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> PortalFavoritesResponse:
    _apply_rate_limit(request, "portal_view")
    session = _extract_portal_session(request)
    for header_k, header_v in _PORTAL_SECURITY_HEADERS.items():
        response.headers[header_k] = header_v
    return remove_portal_favorite(
        db,
        session=session,
        requested_album_id=album_id,
        asset_id=asset_id,
        client_ip=_client_ip(request),
    )


@router.post("/albums/{album_id}/download-zip")
def post_portal_download_zip(
    album_id: UUID,
    payload: PortalZipExportRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    _apply_rate_limit(request, "portal_download")
    session = _extract_portal_session(request)
    settings: Settings = request.app.state.settings
    zip_path, download_filename, zip_size = prepare_portal_zip_export(
        db,
        session=session,
        requested_album_id=album_id,
        payload=payload,
        storage=_get_storage(request),
        limiter=_get_zip_limiter(request),
        settings=settings,
        client_ip=_client_ip(request),
    )
    metrics = getattr(request.app.state, "metrics", None)
    if metrics is not None:
        metrics.inc("photo_download_total", {"variant": "zip"})
    assert isinstance(zip_path, Path)
    headers = {
        **_PORTAL_SECURITY_HEADERS,
        "Content-Disposition": f'attachment; filename="{download_filename}"',
        "Content-Length": str(zip_size),
    }
    return StreamingResponse(
        iter_and_cleanup_file(zip_path),
        media_type="application/zip",
        headers=headers,
    )
