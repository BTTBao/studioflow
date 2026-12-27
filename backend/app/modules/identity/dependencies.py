from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AccountDisabledError, AuthenticationError, TokenRevokedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.identity.models import User
from app.modules.identity.service import is_session_family_active

_BEARER_SCHEME = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    user: User
    session_family_id: UUID | None


def get_current_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER_SCHEME)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedPrincipal:
    """Authenticate caller via Bearer JWT, verifying user active state & session revocation."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError()

    settings: Settings = request.app.state.settings
    claims = decode_access_token(token=credentials.credentials, settings=settings)

    user = db.get(User, claims.user_id)
    if user is None:
        raise AuthenticationError("User not found.")
    if not user.is_active:
        raise AccountDisabledError()

    if claims.session_family_id is not None and not is_session_family_active(
        db,
        user_id=user.id,
        family_id=claims.session_family_id,
    ):
        raise TokenRevokedError("Session has been revoked.")

    return AuthenticatedPrincipal(user=user, session_family_id=claims.session_family_id)


def get_current_user(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> User:
    """Return the active authenticated User."""
    return principal.user
