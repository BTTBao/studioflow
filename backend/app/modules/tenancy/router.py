from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import get_tenant_context, require_tenant_permission
from app.modules.tenancy.schemas import (
    TenantBrandingResponse,
    TenantContextResponse,
    TenantMemberResponse,
    UpdateTenantBrandingRequest,
)
from app.modules.tenancy.service import (
    get_tenant_branding,
    list_tenant_members,
    update_tenant_branding,
)

router = APIRouter(prefix="/api/v1/tenants", tags=["tenancy"])


@router.get("/current", response_model=TenantContextResponse, status_code=status.HTTP_200_OK)
def get_current_tenant(
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
) -> TenantContextResponse:
    return TenantContextResponse(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        membership_id=ctx.membership_id,
        role=ctx.role_code.value,
        permissions=sorted(ctx.permissions),
    )


@router.get(
    "/current/members",
    response_model=list[TenantMemberResponse],
    status_code=status.HTTP_200_OK,
)
def get_current_tenant_members(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[TenantMemberResponse]:
    members = list_tenant_members(db=db, ctx=ctx)
    return [
        TenantMemberResponse(
            membership_id=m.membership_id,
            tenant_id=m.tenant_id,
            user_id=m.user_id,
            email=m.email,
            full_name=m.full_name,
            role=m.role_code,
            is_active=m.is_active,
        )
        for m in members
    ]


@router.get(
    "/current/branding",
    response_model=TenantBrandingResponse,
    status_code=status.HTTP_200_OK,
)
def get_current_tenant_branding(
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    db: Annotated[Session, Depends(get_db)],
) -> TenantBrandingResponse:
    return get_tenant_branding(db=db, ctx=ctx)


@router.patch(
    "/current/branding",
    response_model=TenantBrandingResponse,
    status_code=status.HTTP_200_OK,
)
def patch_current_tenant_branding(
    payload: UpdateTenantBrandingRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_BRANDING_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> TenantBrandingResponse:
    settings: Settings = request.app.state.settings
    return update_tenant_branding(
        db=db,
        ctx=ctx,
        payload=payload,
        trusted_logo_origins=settings.trusted_branding_logo_origins,
    )
