from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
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
    TenantMemberSummary,
    get_tenant_branding,
    list_tenant_members,
    update_tenant_branding,
)
from app.modules.tenancy.staff_schemas import (
    AcceptInviteRequest,
    CreateInviteRequest,
    InviteCreatedResponse,
    InviteResponse,
    MembershipActionReasonRequest,
    MembershipAuditLogResponse,
    ProvisionMemberRequest,
    UpdateMemberRoleRequest,
)
from app.modules.tenancy.staff_service import (
    accept_staff_invite,
    create_staff_invite,
    disable_member,
    list_membership_audit_logs,
    list_staff_invites,
    provision_staff_member,
    reactivate_member,
    revoke_staff_invite,
    update_member_role,
)

router = APIRouter(prefix="/api/v1/tenants", tags=["tenancy"])


def _to_member_response(m: TenantMemberSummary) -> TenantMemberResponse:
    return TenantMemberResponse(
        membership_id=m.membership_id,
        tenant_id=m.tenant_id,
        user_id=m.user_id,
        email=m.email,
        full_name=m.full_name,
        role=m.role_code,
        is_active=m.is_active,
    )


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
    return [_to_member_response(m) for m in members]


@router.post(
    "/current/members",
    response_model=TenantMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_provision_tenant_member(
    payload: ProvisionMemberRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> TenantMemberResponse:
    return _to_member_response(provision_staff_member(db=db, ctx=ctx, payload=payload))


@router.patch(
    "/current/members/{membership_id}/role",
    response_model=TenantMemberResponse,
    status_code=status.HTTP_200_OK,
)
def patch_tenant_member_role(
    membership_id: UUID,
    payload: UpdateMemberRoleRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> TenantMemberResponse:
    return _to_member_response(
        update_member_role(db=db, ctx=ctx, membership_id=membership_id, payload=payload)
    )


@router.post(
    "/current/members/{membership_id}/disable",
    response_model=TenantMemberResponse,
    status_code=status.HTTP_200_OK,
)
def post_disable_tenant_member(
    membership_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    payload: MembershipActionReasonRequest | None = None,
) -> TenantMemberResponse:
    return _to_member_response(
        disable_member(
            db=db,
            ctx=ctx,
            membership_id=membership_id,
            reason=payload.reason if payload else None,
        )
    )


@router.post(
    "/current/members/{membership_id}/reactivate",
    response_model=TenantMemberResponse,
    status_code=status.HTTP_200_OK,
)
def post_reactivate_tenant_member(
    membership_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    payload: MembershipActionReasonRequest | None = None,
) -> TenantMemberResponse:
    return _to_member_response(
        reactivate_member(
            db=db,
            ctx=ctx,
            membership_id=membership_id,
            reason=payload.reason if payload else None,
        )
    )


@router.get(
    "/current/members/invites",
    response_model=list[InviteResponse],
    status_code=status.HTTP_200_OK,
)
def get_tenant_member_invites(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[InviteResponse]:
    entries = list_staff_invites(db=db, ctx=ctx)
    return [
        InviteResponse(
            id=inv.id,
            tenant_id=inv.tenant_id,
            email=inv.email,
            full_name=inv.full_name,
            role=role.code,
            status=inv.status,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
        )
        for inv, role in entries
    ]


@router.post(
    "/current/members/invites",
    response_model=InviteCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_tenant_member_invite(
    payload: CreateInviteRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InviteCreatedResponse:
    inv, role, raw_token = create_staff_invite(db=db, ctx=ctx, payload=payload)
    return InviteCreatedResponse(
        id=inv.id,
        tenant_id=inv.tenant_id,
        email=inv.email,
        full_name=inv.full_name,
        role=role.code,
        status=inv.status,
        expires_at=inv.expires_at,
        created_at=inv.created_at,
        invite_token=raw_token,
    )


@router.delete(
    "/current/members/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_tenant_member_invite(
    invite_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    revoke_staff_invite(db=db, ctx=ctx, invite_id=invite_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invites/accept",
    response_model=TenantMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_accept_staff_invite(
    payload: AcceptInviteRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TenantMemberResponse:
    return _to_member_response(accept_staff_invite(db=db, payload=payload))


@router.get(
    "/current/members/audit",
    response_model=list[MembershipAuditLogResponse],
    status_code=status.HTTP_200_OK,
)
def get_tenant_member_audit_logs(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.TENANT_MEMBER_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[MembershipAuditLogResponse]:
    logs = list_membership_audit_logs(db=db, ctx=ctx, limit=limit)
    return [MembershipAuditLogResponse.model_validate(entry) for entry in logs]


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
