from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError
from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User
from app.modules.rbac.constants import PermissionCode
from app.modules.rbac.policy import enforce_permission
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.service import resolve_tenant_context


def get_tenant_context(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    x_tenant_id: Annotated[str | None, Header(alias="X-Tenant-Id")] = None,
) -> TenantContext:
    """Resolve and validate the caller's server-side TenantContext."""
    requested_tenant_id: UUID | None = None
    if x_tenant_id is not None and x_tenant_id.strip():
        try:
            requested_tenant_id = UUID(x_tenant_id.strip())
        except ValueError:
            raise AuthorizationError("Invalid X-Tenant-Id header.") from None

    ctx = resolve_tenant_context(
        db=db,
        user=current_user,
        requested_tenant_id=requested_tenant_id,
    )
    request.state.tenant_id = ctx.tenant_id
    return ctx


def require_tenant_permission(
    permission: PermissionCode,
) -> Callable[..., TenantContext]:
    """FastAPI dependency enforcing an authenticated tenant capability (default deny)."""

    def _dependency(
        ctx: Annotated[TenantContext, Depends(get_tenant_context)],
    ) -> TenantContext:
        enforce_permission(ctx.permissions, permission)
        return ctx

    return _dependency
