from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError, AuthorizationError
from app.modules.identity.models import User
from app.modules.rbac.constants import PermissionCode, RoleCode
from app.modules.rbac.models import Role
from app.modules.rbac.service import get_permissions_for_role_id, get_role_by_code
from app.modules.tenancy.branding_utils import (
    DEFAULT_ACCENT_COLOR,
    DEFAULT_PRIMARY_COLOR,
    DEFAULT_STUDIO_NAME,
    DEFAULT_SURFACE_COLOR,
    pick_accessible_foreground,
    validate_logo_url,
    validate_palette_contrast,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantBranding, TenantMembership
from app.modules.tenancy.schemas import TenantBrandingResponse, UpdateTenantBrandingRequest


class InvalidBrandingError(AppError):
    status_code = 422
    code = "INVALID_BRANDING"
    message = "Branding settings failed security or accessibility validation."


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


def _get_tenant_display_name(db: Session, tenant_id: UUID) -> str:
    name = db.execute(
        text("SELECT name FROM tenants WHERE id = :tenant_id"),
        {"tenant_id": tenant_id},
    ).scalar_one_or_none()
    if isinstance(name, str) and name.strip():
        return name.strip()[:120]
    return DEFAULT_STUDIO_NAME


def get_tenant_branding_by_id(db: Session, tenant_id: UUID) -> TenantBrandingResponse:
    """Return branding for a verified tenant ID, falling back to safe defaults."""
    record = db.get(TenantBranding, tenant_id)
    if record is None:
        studio_name = _get_tenant_display_name(db, tenant_id)
        return TenantBrandingResponse(
            tenant_id=tenant_id,
            studio_name=studio_name,
            logo_url=None,
            primary_color=DEFAULT_PRIMARY_COLOR,
            accent_color=DEFAULT_ACCENT_COLOR,
            surface_color=DEFAULT_SURFACE_COLOR,
            primary_foreground_color=pick_accessible_foreground(DEFAULT_PRIMARY_COLOR),
            accent_foreground_color=pick_accessible_foreground(DEFAULT_ACCENT_COLOR),
            surface_foreground_color=pick_accessible_foreground(DEFAULT_SURFACE_COLOR),
            is_default=True,
            updated_by_user_id=None,
            updated_at=None,
        )

    return TenantBrandingResponse(
        tenant_id=record.tenant_id,
        studio_name=record.studio_name,
        logo_url=record.logo_url,
        primary_color=record.primary_color,
        accent_color=record.accent_color,
        surface_color=record.surface_color,
        primary_foreground_color=pick_accessible_foreground(record.primary_color),
        accent_foreground_color=pick_accessible_foreground(record.accent_color),
        surface_foreground_color=pick_accessible_foreground(record.surface_color),
        is_default=False,
        updated_by_user_id=record.updated_by_user_id,
        updated_at=record.updated_at,
    )


def get_tenant_branding(db: Session, ctx: TenantContext) -> TenantBrandingResponse:
    """Return branding for the authenticated tenant, falling back to safe defaults."""
    return get_tenant_branding_by_id(db, ctx.tenant_id)


def update_tenant_branding(
    db: Session,
    ctx: TenantContext,
    payload: UpdateTenantBrandingRequest,
    *,
    trusted_logo_origins: Sequence[str],
) -> TenantBrandingResponse:
    """Update controlled branding for the authenticated tenant (Owner-only)."""
    ctx.require(PermissionCode.TENANT_BRANDING_MANAGE)

    record = db.execute(
        select(TenantBranding)
        .where(TenantBranding.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()

    fields_set = payload.model_fields_set
    current_name = (
        record.studio_name if record is not None else _get_tenant_display_name(db, ctx.tenant_id)
    )
    current_logo = record.logo_url if record is not None else None
    current_primary = record.primary_color if record is not None else DEFAULT_PRIMARY_COLOR
    current_accent = record.accent_color if record is not None else DEFAULT_ACCENT_COLOR
    current_surface = record.surface_color if record is not None else DEFAULT_SURFACE_COLOR

    new_name = (
        payload.studio_name
        if "studio_name" in fields_set and payload.studio_name is not None
        else current_name
    )
    new_primary = (
        payload.primary_color
        if "primary_color" in fields_set and payload.primary_color is not None
        else current_primary
    )
    new_accent = (
        payload.accent_color
        if "accent_color" in fields_set and payload.accent_color is not None
        else current_accent
    )
    new_surface = (
        payload.surface_color
        if "surface_color" in fields_set and payload.surface_color is not None
        else current_surface
    )

    try:
        new_logo = (
            validate_logo_url(payload.logo_url, trusted_origins=trusted_logo_origins)
            if "logo_url" in fields_set
            else current_logo
        )
        primary_fg, accent_fg, surface_fg = validate_palette_contrast(
            primary_color=new_primary,
            accent_color=new_accent,
            surface_color=new_surface,
        )
    except ValueError as exc:
        raise InvalidBrandingError(str(exc)) from None

    now = datetime.now(UTC)
    if record is None:
        record = TenantBranding(
            tenant_id=ctx.tenant_id,
            studio_name=new_name,
            logo_url=new_logo,
            primary_color=new_primary,
            accent_color=new_accent,
            surface_color=new_surface,
            updated_by_user_id=ctx.user_id,
            updated_at=now,
        )
        db.add(record)
    else:
        record.studio_name = new_name
        record.logo_url = new_logo
        record.primary_color = new_primary
        record.accent_color = new_accent
        record.surface_color = new_surface
        record.updated_by_user_id = ctx.user_id
        record.updated_at = now

    db.commit()
    db.refresh(record)

    return TenantBrandingResponse(
        tenant_id=record.tenant_id,
        studio_name=record.studio_name,
        logo_url=record.logo_url,
        primary_color=record.primary_color,
        accent_color=record.accent_color,
        surface_color=record.surface_color,
        primary_foreground_color=primary_fg,
        accent_foreground_color=accent_fg,
        surface_foreground_color=surface_fg,
        is_default=False,
        updated_by_user_id=record.updated_by_user_id,
        updated_at=record.updated_at,
    )
