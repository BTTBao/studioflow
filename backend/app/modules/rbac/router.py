from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User
from app.modules.rbac.schemas import PermissionMatrixResponse, RoleMatrixItemResponse
from app.modules.rbac.service import list_roles_with_permissions

router = APIRouter(prefix="/api/v1/rbac", tags=["rbac"])


@router.get("/matrix", response_model=PermissionMatrixResponse, status_code=status.HTTP_200_OK)
def get_permission_matrix(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PermissionMatrixResponse:
    role_entries = list_roles_with_permissions(db)
    return PermissionMatrixResponse(
        roles=[
            RoleMatrixItemResponse(
                code=role.code,
                name=role.name,
                description=role.description,
                permissions=permissions,
            )
            for role, permissions in role_entries
        ]
    )
