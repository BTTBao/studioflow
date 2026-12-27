from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.policy_schemas import (
    CreateRentalPolicyDraftRequest,
    CurrentRentalPolicyResponse,
    QuotePreviewRequest,
    QuotePreviewResponse,
    RentalPolicyVersionResponse,
    UpdateRentalPolicyDraftRequest,
)
from app.modules.rental.policy_service import (
    create_policy_draft,
    get_current_published_policy,
    list_policy_versions,
    preview_rental_quote,
    publish_policy_draft,
    update_policy_draft,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import get_tenant_context, require_tenant_permission

router = APIRouter(prefix="/api/v1/rental-policies", tags=["rental-policies"])


@router.get(
    "/current",
    response_model=CurrentRentalPolicyResponse,
    status_code=status.HTTP_200_OK,
)
def get_current_rental_policy(
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    db: Annotated[Session, Depends(get_db)],
) -> CurrentRentalPolicyResponse:
    published = get_current_published_policy(db, tenant_id=ctx.tenant_id)
    return CurrentRentalPolicyResponse(
        tenant_id=ctx.tenant_id,
        has_published_policy=published is not None,
        policy=(
            RentalPolicyVersionResponse.model_validate(published)
            if published is not None
            else None
        ),
    )


@router.get(
    "/versions",
    response_model=list[RentalPolicyVersionResponse],
    status_code=status.HTTP_200_OK,
)
def get_rental_policy_versions(
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RentalPolicyVersionResponse]:
    versions = list_policy_versions(db, ctx)
    return [RentalPolicyVersionResponse.model_validate(v) for v in versions]


@router.post(
    "/drafts",
    response_model=RentalPolicyVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_rental_policy_draft(
    payload: CreateRentalPolicyDraftRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_POLICY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalPolicyVersionResponse:
    version = create_policy_draft(db, ctx, payload)
    return RentalPolicyVersionResponse.model_validate(version)


@router.patch(
    "/drafts/{version_id}",
    response_model=RentalPolicyVersionResponse,
    status_code=status.HTTP_200_OK,
)
def patch_update_rental_policy_draft(
    version_id: UUID,
    payload: UpdateRentalPolicyDraftRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_POLICY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalPolicyVersionResponse:
    version = update_policy_draft(db, ctx, version_id, payload)
    return RentalPolicyVersionResponse.model_validate(version)


@router.post(
    "/drafts/{version_id}/publish",
    response_model=RentalPolicyVersionResponse,
    status_code=status.HTTP_200_OK,
)
def post_publish_rental_policy_draft(
    version_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_POLICY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalPolicyVersionResponse:
    version = publish_policy_draft(db, ctx, version_id)
    return RentalPolicyVersionResponse.model_validate(version)


@router.post(
    "/quotes/preview",
    response_model=QuotePreviewResponse,
    status_code=status.HTTP_200_OK,
)
def post_preview_rental_quote(
    payload: QuotePreviewRequest,
    ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    db: Annotated[Session, Depends(get_db)],
) -> QuotePreviewResponse:
    return preview_rental_quote(db, ctx, payload)
