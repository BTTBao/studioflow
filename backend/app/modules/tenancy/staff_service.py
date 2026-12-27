from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    InvalidCredentialsError,
    LastOwnerProtectedError,
    ResourceConflictError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.core.security import (
    generate_opaque_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.modules.identity.models import User
from app.modules.identity.service import normalize_email, revoke_all_user_sessions
from app.modules.rbac.constants import PermissionCode, RoleCode
from app.modules.rbac.models import Role
from app.modules.rbac.service import get_role_by_code
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import (
    InviteStatus,
    MembershipAuditAction,
    TenantMembership,
    TenantMembershipAuditLog,
    TenantMembershipInvite,
)
from app.modules.tenancy.service import TenantMemberSummary
from app.modules.tenancy.staff_schemas import (
    AcceptInviteRequest,
    CreateInviteRequest,
    ProvisionMemberRequest,
    UpdateMemberRoleRequest,
)


class InvalidInviteError(AppError):
    status_code = 422
    code = "INVALID_INVITE"
    message = "Staff invite is invalid, expired, or no longer pending."


def _lock_tenant_row(db: Session, tenant_id: UUID) -> None:
    """Serialize owner/membership state transitions per tenant to protect last-owner invariant."""
    db.execute(
        text("SELECT id FROM tenants WHERE id = :tenant_id FOR UPDATE"),
        {"tenant_id": tenant_id},
    )


def _count_active_owners(db: Session, *, tenant_id: UUID, owner_role_id: UUID) -> int:
    return int(
        db.execute(
            select(func.count(TenantMembership.id)).where(
                TenantMembership.tenant_id == tenant_id,
                TenantMembership.role_id == owner_role_id,
                TenantMembership.is_active.is_(True),
            )
        ).scalar_one()
    )


def _write_audit(
    db: Session,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    action: MembershipAuditAction,
    membership_id: UUID | None = None,
    invite_id: UUID | None = None,
    target_user_id: UUID | None = None,
    from_role_code: str | None = None,
    to_role_code: str | None = None,
    from_is_active: bool | None = None,
    to_is_active: bool | None = None,
    reason: str | None = None,
) -> TenantMembershipAuditLog:
    entry = TenantMembershipAuditLog(
        id=uuid4(),
        tenant_id=tenant_id,
        membership_id=membership_id,
        invite_id=invite_id,
        target_user_id=target_user_id,
        actor_user_id=actor_user_id,
        action=action.value,
        from_role_code=from_role_code,
        to_role_code=to_role_code,
        from_is_active=from_is_active,
        to_is_active=to_is_active,
        reason=reason.strip() if reason and reason.strip() else None,
    )
    db.add(entry)
    return entry


def _has_other_active_tenant_memberships(
    db: Session,
    *,
    user_id: UUID,
    exclude_tenant_id: UUID,
) -> bool:
    return (
        db.execute(
            select(TenantMembership.id)
            .where(
                TenantMembership.user_id == user_id,
                TenantMembership.tenant_id != exclude_tenant_id,
                TenantMembership.is_active.is_(True),
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _to_member_summary(
    membership: TenantMembership,
    user: User,
    role: Role,
) -> TenantMemberSummary:
    return TenantMemberSummary(
        membership_id=membership.id,
        tenant_id=membership.tenant_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role_code=role.code,
        is_active=membership.is_active,
    )


def provision_staff_member(
    db: Session,
    ctx: TenantContext,
    payload: ProvisionMemberRequest,
) -> TenantMemberSummary:
    """Owner-controlled provisioning of a staff member for the authenticated tenant."""
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    role = get_role_by_code(db, payload.role)
    if role is None:
        raise ResourceNotFoundError("Target role does not exist.")

    email = normalize_email(str(payload.email))
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        if not payload.initial_password:
            raise InvalidInviteError(
                "initialPassword is required when provisioning a new user account."
            )
        user = User(
            id=uuid4(),
            email=email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.initial_password),
            is_active=True,
        )
        db.add(user)
        db.flush()

    existing = db.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == ctx.tenant_id,
            TenantMembership.user_id == user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ResourceConflictError("User already has a membership in this studio.")

    membership = TenantMembership(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        user_id=user.id,
        role_id=role.id,
        is_active=True,
    )
    db.add(membership)
    db.flush()

    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.MEMBER_PROVISIONED,
        membership_id=membership.id,
        target_user_id=user.id,
        to_role_code=role.code,
        to_is_active=True,
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError("User already has a membership in this studio.") from None
        raise

    return _to_member_summary(membership, user, role)


def create_staff_invite(
    db: Session,
    ctx: TenantContext,
    payload: CreateInviteRequest,
) -> tuple[TenantMembershipInvite, Role, str]:
    """Create a secure, time-limited pending invite (stores only SHA-256 hash in DB)."""
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    role = get_role_by_code(db, payload.role)
    if role is None:
        raise ResourceNotFoundError("Target role does not exist.")

    email = normalize_email(str(payload.email))
    existing_user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing_user is not None:
        existing_membership = db.execute(
            select(TenantMembership).where(
                TenantMembership.tenant_id == ctx.tenant_id,
                TenantMembership.user_id == existing_user.id,
            )
        ).scalar_one_or_none()
        if existing_membership is not None:
            raise ResourceConflictError("User already belongs to this studio.")

    raw_token = generate_opaque_refresh_token()
    now = datetime.now(UTC)
    invite = TenantMembershipInvite(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        email=email,
        full_name=payload.full_name.strip(),
        role_id=role.id,
        token_hash=hash_refresh_token(raw_token),
        status=InviteStatus.PENDING.value,
        expires_at=now + timedelta(hours=payload.expires_in_hours),
        invited_by_user_id=ctx.user_id,
    )
    db.add(invite)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                "A pending invite already exists for this email in this studio."
            ) from None
        raise

    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.INVITE_CREATED,
        invite_id=invite.id,
        to_role_code=role.code,
    )
    db.commit()
    db.refresh(invite)
    return invite, role, raw_token


def list_staff_invites(
    db: Session,
    ctx: TenantContext,
) -> list[tuple[TenantMembershipInvite, Role]]:
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    rows = db.execute(
        select(TenantMembershipInvite, Role)
        .join(Role, Role.id == TenantMembershipInvite.role_id)
        .where(TenantMembershipInvite.tenant_id == ctx.tenant_id)
        .order_by(TenantMembershipInvite.created_at.desc())
    ).all()
    return [(inv, role) for inv, role in rows]


def revoke_staff_invite(
    db: Session,
    ctx: TenantContext,
    invite_id: UUID,
) -> None:
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    invite = db.execute(
        select(TenantMembershipInvite)
        .where(
            TenantMembershipInvite.id == invite_id,
            TenantMembershipInvite.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if invite is None:
        raise ResourceNotFoundError("Staff invite was not found for this studio.")
    if invite.status != InviteStatus.PENDING.value:
        raise InvalidInviteError("Only pending invites can be revoked.")

    invite.status = InviteStatus.REVOKED.value
    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.INVITE_REVOKED,
        invite_id=invite.id,
    )
    db.commit()


def accept_staff_invite(
    db: Session,
    payload: AcceptInviteRequest,
) -> TenantMemberSummary:
    """Accept a pending invite using the one-time opaque invite token."""
    now = datetime.now(UTC)
    token_digest = hash_refresh_token(payload.invite_token)

    invite = db.execute(
        select(TenantMembershipInvite)
        .where(TenantMembershipInvite.token_hash == token_digest)
        .with_for_update()
    ).scalar_one_or_none()
    if invite is None or invite.status != InviteStatus.PENDING.value:
        raise InvalidInviteError()

    if invite.expires_at <= now:
        invite.status = InviteStatus.EXPIRED.value
        db.commit()
        raise InvalidInviteError("Staff invite has expired.")

    role = db.get(Role, invite.role_id)
    if role is None:
        raise ResourceNotFoundError("Invited role no longer exists.")

    user = db.execute(select(User).where(User.email == invite.email)).scalar_one_or_none()
    if user is None:
        user = User(
            id=uuid4(),
            email=invite.email,
            full_name=(payload.full_name.strip() if payload.full_name else invite.full_name),
            password_hash=hash_password(payload.password),
            is_active=True,
        )
        db.add(user)
        db.flush()
    elif not verify_password(payload.password, user.password_hash):
        raise InvalidCredentialsError(
            "Existing account password verification failed while accepting studio invite."
        )

    existing = db.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == invite.tenant_id,
            TenantMembership.user_id == user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ResourceConflictError("User already belongs to this studio.")

    membership = TenantMembership(
        id=uuid4(),
        tenant_id=invite.tenant_id,
        user_id=user.id,
        role_id=role.id,
        is_active=True,
    )
    db.add(membership)
    db.flush()

    invite.status = InviteStatus.ACCEPTED.value
    invite.accepted_by_user_id = user.id
    invite.accepted_at = now

    _write_audit(
        db,
        tenant_id=invite.tenant_id,
        actor_user_id=user.id,
        action=MembershipAuditAction.INVITE_ACCEPTED,
        membership_id=membership.id,
        invite_id=invite.id,
        target_user_id=user.id,
        to_role_code=role.code,
        to_is_active=True,
    )
    db.commit()
    return _to_member_summary(membership, user, role)


def update_member_role(
    db: Session,
    ctx: TenantContext,
    membership_id: UUID,
    payload: UpdateMemberRoleRequest,
) -> TenantMemberSummary:
    """Update a staff member's role with serialized last-owner protection and audit log."""
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    membership = db.execute(
        select(TenantMembership)
        .where(
            TenantMembership.id == membership_id,
            TenantMembership.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("Staff membership was not found for this studio.")

    owner_role = get_role_by_code(db, RoleCode.OWNER)
    new_role = get_role_by_code(db, payload.role)
    current_role = db.get(Role, membership.role_id)
    user = db.get(User, membership.user_id)
    if owner_role is None or new_role is None or current_role is None or user is None:
        raise ResourceNotFoundError("Membership references missing role or user.")

    # Last active owner invariant: never demote the final active Owner
    if (
        membership.is_active
        and current_role.code == RoleCode.OWNER.value
        and new_role.code != RoleCode.OWNER.value
        and _count_active_owners(db, tenant_id=ctx.tenant_id, owner_role_id=owner_role.id) <= 1
    ):
        raise LastOwnerProtectedError()

    if membership.role_id == new_role.id:
        return _to_member_summary(membership, user, new_role)

    old_role_code = current_role.code
    membership.role_id = new_role.id
    membership.updated_at = datetime.now(UTC)

    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.ROLE_UPDATED,
        membership_id=membership.id,
        target_user_id=user.id,
        from_role_code=old_role_code,
        to_role_code=new_role.code,
        from_is_active=membership.is_active,
        to_is_active=membership.is_active,
        reason=payload.reason,
    )
    db.commit()

    # Promptly invalidate target user's refresh sessions when downgrading another user
    if user.id != ctx.user_id and not _has_other_active_tenant_memberships(
        db, user_id=user.id, exclude_tenant_id=ctx.tenant_id
    ):
        revoke_all_user_sessions(db, user_id=user.id)

    db.refresh(membership)
    return _to_member_summary(membership, user, new_role)


def disable_member(
    db: Session,
    ctx: TenantContext,
    membership_id: UUID,
    *,
    reason: str | None = None,
) -> TenantMemberSummary:
    """Disable a studio membership while protecting the last active Owner under row lock."""
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    membership = db.execute(
        select(TenantMembership)
        .where(
            TenantMembership.id == membership_id,
            TenantMembership.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("Staff membership was not found for this studio.")

    owner_role = get_role_by_code(db, RoleCode.OWNER)
    current_role = db.get(Role, membership.role_id)
    user = db.get(User, membership.user_id)
    if owner_role is None or current_role is None or user is None:
        raise ResourceNotFoundError("Membership references missing role or user.")

    if not membership.is_active:
        return _to_member_summary(membership, user, current_role)

    if (
        current_role.code == RoleCode.OWNER.value
        and _count_active_owners(db, tenant_id=ctx.tenant_id, owner_role_id=owner_role.id) <= 1
    ):
        raise LastOwnerProtectedError()

    membership.is_active = False
    membership.updated_at = datetime.now(UTC)

    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.MEMBERSHIP_DISABLED,
        membership_id=membership.id,
        target_user_id=user.id,
        from_role_code=current_role.code,
        to_role_code=current_role.code,
        from_is_active=True,
        to_is_active=False,
        reason=reason,
    )
    db.commit()

    # Revoke sessions if user has no other active tenant memberships
    if not _has_other_active_tenant_memberships(
        db, user_id=user.id, exclude_tenant_id=ctx.tenant_id
    ):
        revoke_all_user_sessions(db, user_id=user.id)

    db.refresh(membership)
    return _to_member_summary(membership, user, current_role)


def reactivate_member(
    db: Session,
    ctx: TenantContext,
    membership_id: UUID,
    *,
    reason: str | None = None,
) -> TenantMemberSummary:
    """Reactivate a previously disabled membership in the authenticated studio."""
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    _lock_tenant_row(db, ctx.tenant_id)

    membership = db.execute(
        select(TenantMembership)
        .where(
            TenantMembership.id == membership_id,
            TenantMembership.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("Staff membership was not found for this studio.")

    current_role = db.get(Role, membership.role_id)
    user = db.get(User, membership.user_id)
    if current_role is None or user is None:
        raise ResourceNotFoundError("Membership references missing role or user.")

    if membership.is_active:
        return _to_member_summary(membership, user, current_role)

    membership.is_active = True
    membership.updated_at = datetime.now(UTC)

    _write_audit(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user_id,
        action=MembershipAuditAction.MEMBERSHIP_REACTIVATED,
        membership_id=membership.id,
        target_user_id=user.id,
        from_role_code=current_role.code,
        to_role_code=current_role.code,
        from_is_active=False,
        to_is_active=True,
        reason=reason,
    )
    db.commit()
    db.refresh(membership)
    return _to_member_summary(membership, user, current_role)


def list_membership_audit_logs(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 100,
) -> list[TenantMembershipAuditLog]:
    ctx.require(PermissionCode.TENANT_MEMBER_MANAGE)
    return list(
        db.execute(
            select(TenantMembershipAuditLog)
            .where(TenantMembershipAuditLog.tenant_id == ctx.tenant_id)
            .order_by(TenantMembershipAuditLog.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
