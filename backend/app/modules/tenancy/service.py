from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError
from app.modules.identity.models import User
from app.modules.rbac.constants import PermissionCode, RoleCode
from app.modules.rbac.models import Role
from app.modules.rbac.service import get_permissions_for_role_id, get_role_by_code
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership


@dataclass(frozen=True, slots=True)
class TenantMemberSummary:
    membership_id: UUID
    tenant_id: UUID
    user_id: UUID
    email: str
    full_name: str
    role_code: str
    is_active: bool


def create_tenant_membership(
    db: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    role_code: RoleCode | str,
    is_active: bool = True,
) -> TenantMembership:
    """Create a user membership for a tenant bound to a canonical RBAC role."""
    role = get_role_by_code(db, role_code)
    if role is None:
        raise ValueError(f"Unknown role code: {role_code}")

    membership = TenantMembership(
        id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        role_id=role.id,
        is_active=is_active,
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


def resolve_tenant_context(
    db: Session,
    *,
    user: User,
    requested_tenant_id: UUID | None = None,
) -> TenantContext:
    """Resolve server-side TenantContext strictly from database memberships."""
    if requested_tenant_id is not None:
        membership = db.execute(
            select(TenantMembership).where(
                TenantMembership.user_id == user.id,
                TenantMembership.tenant_id == requested_tenant_id,
            )
        ).scalar_one_or_none()
        if membership is None:
            raise AuthorizationError("No tenant membership for the requested tenant.")
        if not membership.is_active:
            raise AuthorizationError("Tenant membership is disabled.")
    else:
        memberships = (
            db.execute(
                select(TenantMembership).where(TenantMembership.user_id == user.id)
            )
            .scalars()
            .all()
        )
        if not memberships:
            raise AuthorizationError("User has no tenant membership.")

        active_memberships = [m for m in memberships if m.is_active]
        if not active_memberships:
            raise AuthorizationError("Tenant membership is disabled.")
        if len(active_memberships) > 1:
            raise AuthorizationError(
                "Multiple active tenant memberships found; specify X-Tenant-Id header."
            )
        membership = active_memberships[0]

    role = db.get(Role, membership.role_id)
    if role is None:
        raise AuthorizationError("Assigned role does not exist.")

    try:
        role_code = RoleCode(role.code)
    except ValueError:
        raise AuthorizationError("Assigned role is not recognized.") from None

    permissions = get_permissions_for_role_id(db, role.id)
    return TenantContext(
        tenant_id=membership.tenant_id,
        user_id=user.id,
        membership_id=membership.id,
        role_code=role_code,
        permissions=permissions,
    )


def list_tenant_members(
    db: Session,
    ctx: TenantContext,
) -> list[TenantMemberSummary]:
    """Return all memberships scoped strictly to the authenticated tenant."""
    ctx.require(PermissionCode.TENANT_MEMBER_READ)

    rows = db.execute(
        select(TenantMembership, User, Role)
        .join(User, User.id == TenantMembership.user_id)
        .join(Role, Role.id == TenantMembership.role_id)
        .where(TenantMembership.tenant_id == ctx.tenant_id)
        .order_by(User.email)
    ).all()

    return [
        TenantMemberSummary(
            membership_id=membership.id,
            tenant_id=membership.tenant_id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role_code=role.code,
            is_active=membership.is_active,
        )
        for membership, user, role in rows
    ]
