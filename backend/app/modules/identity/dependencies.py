from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AccountDisabledError, AuthenticationError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.identity.models import User

_BEARER_SCHEME = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER_SCHEME)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authenticate the caller via Bearer JWT and return an active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError()

    settings: Settings = request.app.state.settings
    claims = decode_access_token(token=credentials.credentials, settings=settings)

    user = db.get(User, claims.user_id)
    if user is None:
        raise AuthenticationError("User not found.")
    if not user.is_active:
        raise AccountDisabledError()
    return user
