from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Permission, Role, RolePermission


def get_role_by_code(db: Session, role_code: RoleCode | str) -> Role | None:
    return db.execute(select(Role).where(Role.code == str(role_code))).scalar_one_or_none()


def get_permissions_for_role_id(db: Session, role_id: UUID) -> frozenset[str]:
    rows = (
        db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        )
        .scalars()
        .all()
    )
    return frozenset(rows)


def get_permissions_for_role_code(db: Session, role_code: RoleCode | str) -> frozenset[str]:
    rows = (
        db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .where(Role.code == str(role_code))
        )
        .scalars()
        .all()
    )
    return frozenset(rows)


def list_roles_with_permissions(db: Session) -> list[tuple[Role, list[str]]]:
    roles = db.execute(select(Role).order_by(Role.code)).scalars().all()
    rows = db.execute(
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .order_by(Permission.code)
    ).all()

    by_role: dict[UUID, list[str]] = {role.id: [] for role in roles}
    for role_id, perm_code in rows:
        if role_id in by_role:
            by_role[role_id].append(perm_code)

    return [(role, by_role[role.id]) for role in roles]
