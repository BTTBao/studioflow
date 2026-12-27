import secrets
from typing import Annotated
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AuthenticationError, CsrfValidationError
from app.core.security import generate_csrf_token
from app.db.session import get_db
from app.modules.identity.dependencies import (
    AuthenticatedPrincipal,
    get_current_principal,
    get_current_user,
)
from app.modules.identity.models import User
from app.modules.identity.schemas import (
    ActiveSessionResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RevokeOtherSessionsResponse,
    TokenPairResponse,
    UserProfileResponse,
)
from app.modules.identity.service import (
    authenticate_user,
    list_active_sessions,
    revoke_other_user_sessions,
    revoke_refresh_session,
    revoke_user_session_by_id,
    rotate_refresh_token,
)

router = APIRouter(prefix="/api/v1/auth", tags=["identity"])


def _extract_origin_from_referer(referer: str) -> str | None:
    parsed = urlparse(referer)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _validate_request_origin(request: Request, settings: Settings) -> None:
    """Reject cross-origin browser requests not in the explicit CORS allowlist."""
    allowed = {origin.rstrip("/").lower() for origin in settings.cors_origins}
    origin = request.headers.get("origin")
    if origin is not None:
        if origin.rstrip("/").lower() not in allowed:
            raise CsrfValidationError("Cross-origin request is not allowed.")
        return

    referer = request.headers.get("referer")
    if referer is not None:
        ref_origin = _extract_origin_from_referer(referer)
        if ref_origin is None or ref_origin not in allowed:
            raise CsrfValidationError("Cross-origin referer is not allowed.")


def _validate_csrf_double_submit(request: Request, settings: Settings) -> None:
    """Verify Origin/Referer and constant-time double-submit CSRF cookie == X-CSRF-Token."""
    _validate_request_origin(request, settings)
    cookie_csrf = request.cookies.get(settings.auth_csrf_cookie_name)
    header_csrf = request.headers.get("x-csrf-token")
    if not cookie_csrf or not header_csrf:
        raise CsrfValidationError("Missing CSRF token for cookie-authenticated operation.")
    if not secrets.compare_digest(cookie_csrf, header_csrf):
        raise CsrfValidationError("Invalid CSRF token.")


def _set_auth_cookies(
    response: Response,
    settings: Settings,
    *,
    raw_refresh_token: str,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=settings.auth_refresh_cookie_name,
        value=raw_refresh_token,
        max_age=settings.refresh_token_ttl_seconds,
        path=settings.auth_cookie_path,
        domain=settings.auth_cookie_domain,
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
    )
    response.set_cookie(
        key=settings.auth_csrf_cookie_name,
        value=csrf_token,
        max_age=settings.refresh_token_ttl_seconds,
        path="/",
        domain=settings.auth_cookie_domain,
        secure=settings.auth_cookie_secure,
        httponly=False,
        samesite=settings.auth_cookie_samesite,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.auth_refresh_cookie_name,
        path=settings.auth_cookie_path,
        domain=settings.auth_cookie_domain,
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
    )
    response.delete_cookie(
        key=settings.auth_csrf_cookie_name,
        path="/",
        domain=settings.auth_cookie_domain,
        secure=settings.auth_cookie_secure,
        httponly=False,
        samesite=settings.auth_cookie_samesite,
    )


def _is_cookie_only_transport(request: Request) -> bool:
    return request.headers.get("x-auth-transport", "").strip().lower() == "cookie"


def _extract_client_ip(request: Request) -> str | None:
    if request.client is None:
        return None
    return request.client.host


@router.post("/login", response_model=TokenPairResponse, status_code=status.HTTP_200_OK)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> TokenPairResponse:
    settings: Settings = request.app.state.settings
    _validate_request_origin(request, settings)
    bundle = authenticate_user(
        db=db,
        settings=settings,
        email=str(payload.email),
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=_extract_client_ip(request),
    )
    csrf_token = generate_csrf_token()
    _set_auth_cookies(
        response,
        settings,
        raw_refresh_token=bundle.refresh_token,
        csrf_token=csrf_token,
    )
    return TokenPairResponse(
        access_token=bundle.access_token,
        refresh_token=None if _is_cookie_only_transport(request) else bundle.refresh_token,
        expires_in=bundle.expires_in,
        csrf_token=csrf_token,
        session_family_id=bundle.session_family_id,
    )


@router.post("/refresh", response_model=TokenPairResponse, status_code=status.HTTP_200_OK)
def refresh(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[RefreshRequest | None, Body()] = None,
) -> TokenPairResponse:
    settings: Settings = request.app.state.settings
    explicit_token = payload.refresh_token if payload is not None else None
    cookie_token = request.cookies.get(settings.auth_refresh_cookie_name)

    if explicit_token is not None:
        # Non-browser explicit JSON token flow still checks Origin if present.
        _validate_request_origin(request, settings)
        raw_token = explicit_token
    else:
        # Browser cookie-authenticated flow requires Origin + double-submit CSRF validation.
        _validate_csrf_double_submit(request, settings)
        if not cookie_token:
            raise AuthenticationError("Refresh cookie is missing.")
        raw_token = cookie_token

    try:
        bundle = rotate_refresh_token(
            db=db,
            settings=settings,
            raw_refresh_token=raw_token,
            user_agent=request.headers.get("user-agent"),
            ip_address=_extract_client_ip(request),
        )
    except Exception:
        if explicit_token is None:
            _clear_auth_cookies(response, settings)
        raise

    csrf_token = generate_csrf_token()
    _set_auth_cookies(
        response,
        settings,
        raw_refresh_token=bundle.refresh_token,
        csrf_token=csrf_token,
    )
    return TokenPairResponse(
        access_token=bundle.access_token,
        refresh_token=(
            None
            if (_is_cookie_only_transport(request) or explicit_token is None)
            else bundle.refresh_token
        ),
        expires_in=bundle.expires_in,
        csrf_token=csrf_token,
        session_family_id=bundle.session_family_id,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[LogoutRequest | None, Body()] = None,
) -> Response:
    settings: Settings = request.app.state.settings
    explicit_token = payload.refresh_token if payload is not None else None
    cookie_token = request.cookies.get(settings.auth_refresh_cookie_name)

    if explicit_token is not None:
        _validate_request_origin(request, settings)
        revoke_refresh_session(db=db, raw_refresh_token=explicit_token)
    elif cookie_token is not None:
        _validate_csrf_double_submit(request, settings)
        revoke_refresh_session(db=db, raw_refresh_token=cookie_token)
    else:
        _validate_request_origin(request, settings)

    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(resp, settings)
    return resp


@router.get("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserProfileResponse:
    return UserProfileResponse.model_validate(current_user)


@router.get("/sessions", response_model=list[ActiveSessionResponse], status_code=status.HTTP_200_OK)
def get_active_sessions(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ActiveSessionResponse]:
    sessions = list_active_sessions(db=db, user_id=principal.user.id)
    return [
        ActiveSessionResponse(
            id=s.id,
            family_id=s.family_id,
            created_at=s.created_at,
            last_used_at=s.last_used_at,
            expires_at=s.expires_at,
            user_agent=s.user_agent,
            ip_address=s.ip_address,
            is_current=(
                principal.session_family_id is not None
                and s.family_id == principal.session_family_id
            ),
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_active_session(
    session_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    revoke_user_session_by_id(
        db=db,
        user_id=principal.user.id,
        session_id=session_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sessions/revoke-others",
    response_model=RevokeOtherSessionsResponse,
    status_code=status.HTTP_200_OK,
)
def post_revoke_other_sessions(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> RevokeOtherSessionsResponse:
    if principal.session_family_id is None:
        raise AuthenticationError("Current access token is not bound to an active session.")
    count = revoke_other_user_sessions(
        db=db,
        user_id=principal.user.id,
        keep_family_id=principal.session_family_id,
    )
    return RevokeOtherSessionsResponse(revoked_count=count)
