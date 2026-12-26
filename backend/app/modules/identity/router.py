from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User
from app.modules.identity.schemas import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenPairResponse,
    UserProfileResponse,
)
from app.modules.identity.service import (
    authenticate_user,
    revoke_refresh_session,
    rotate_refresh_token,
)

router = APIRouter(prefix="/api/v1/auth", tags=["identity"])


@router.post("/login", response_model=TokenPairResponse, status_code=status.HTTP_200_OK)
def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenPairResponse:
    settings: Settings = request.app.state.settings
    bundle = authenticate_user(
        db=db,
        settings=settings,
        email=str(payload.email),
        password=payload.password,
    )
    return TokenPairResponse(
        access_token=bundle.access_token,
        refresh_token=bundle.refresh_token,
        expires_in=bundle.expires_in,
    )


@router.post("/refresh", response_model=TokenPairResponse, status_code=status.HTTP_200_OK)
def refresh(
    payload: RefreshRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> TokenPairResponse:
    settings: Settings = request.app.state.settings
    bundle = rotate_refresh_token(
        db=db,
        settings=settings,
        raw_refresh_token=payload.refresh_token,
    )
    return TokenPairResponse(
        access_token=bundle.access_token,
        refresh_token=bundle.refresh_token,
        expires_in=bundle.expires_in,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: LogoutRequest,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    revoke_refresh_session(db=db, raw_refresh_token=payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserProfileResponse:
    return UserProfileResponse.model_validate(current_user)
