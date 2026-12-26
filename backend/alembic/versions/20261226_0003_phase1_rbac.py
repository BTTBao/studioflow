"""Phase 1 RBAC schema and canonical role/permission seed.

Revision ID: 20261226_0003
Revises: 20261226_0002
Create Date: 2026-12-26 10:15:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0003"
down_revision: str | Sequence[str] | None = "20261226_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLES: list[tuple[str, str, str]] = [
    ("owner", "Owner", "Full studio administrative and operational access."),
    ("manager", "Manager", "Operational management of assets, reservations, and staff."),
    ("staff", "Staff", "Front-desk reservation creation and catalog viewing."),
    ("cashier", "Cashier", "Counter read-only visibility into rental catalog and bookings."),
]

_PERMISSIONS: list[tuple[str, str]] = [
    ("tenant.member:read", "View tenant memberships and assigned roles."),
    ("tenant.member:manage", "Create, update, or disable tenant memberships."),
    ("rbac.role:read", "View roles and capability permission mappings."),
    ("rental.asset:read", "View tenant-scoped rental assets."),
    ("rental.asset:write", "Create or update tenant-scoped rental assets."),
    ("rental.reservation:read", "View tenant-scoped asset reservations."),
    ("rental.reservation:write", "Create tenant-scoped asset reservations."),
    ("rental.reservation:release", "Release active tenant-scoped reservations."),
]

_MATRIX: dict[str, list[str]] = {
    "owner": [
        "tenant.member:read",
        "tenant.member:manage",
        "rbac.role:read",
        "rental.asset:read",
        "rental.asset:write",
        "rental.reservation:read",
        "rental.reservation:write",
        "rental.reservation:release",
    ],
    "manager": [
        "tenant.member:read",
        "rbac.role:read",
        "rental.asset:read",
        "rental.asset:write",
        "rental.reservation:read",
        "rental.reservation:write",
        "rental.reservation:release",
    ],
    "staff": [
        "rbac.role:read",
        "rental.asset:read",
        "rental.reservation:read",
        "rental.reservation:write",
    ],
    "cashier": [
        "rbac.role:read",
        "rental.asset:read",
        "rental.reservation:read",
    ],
}


def upgrade() -> None:
    roles_table = op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
        sa.UniqueConstraint("code", name="uq_roles_code"),
    )

    permissions_table = op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_permissions"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )

    role_permissions_table = op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name="fk_role_permissions_role_id_roles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name="fk_role_permissions_permission_id_permissions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name="pk_role_permissions"),
    )

    role_ids = {code: uuid5(NAMESPACE_URL, f"studioflow:role:{code}") for code, _, _ in _ROLES}
    perm_ids = {code: uuid5(NAMESPACE_URL, f"studioflow:perm:{code}") for code, _ in _PERMISSIONS}

    op.bulk_insert(
        roles_table,
        [
            {"id": role_ids[code], "code": code, "name": name, "description": desc}
            for code, name, desc in _ROLES
        ],
    )
    op.bulk_insert(
        permissions_table,
        [
            {"id": perm_ids[code], "code": code, "description": desc}
            for code, desc in _PERMISSIONS
        ],
    )
    op.bulk_insert(
        role_permissions_table,
        [
            {"role_id": role_ids[role_code], "permission_id": perm_ids[perm_code]}
            for role_code, perms in _MATRIX.items()
            for perm_code in perms
        ],
    )


def downgrade() -> None:
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
