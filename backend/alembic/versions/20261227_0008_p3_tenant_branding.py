"""Phase 3-B controlled tenant branding table and Owner-only RBAC permission.

Revision ID: 20261227_0008
Revises: 20261227_0007
Create Date: 2026-12-27 03:00:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0008"
down_revision: str | Sequence[str] | None = "20261227_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERM_CODE = "tenant.branding:manage"
_PERM_DESC = "Manage studio branding name, trusted logo reference, and controlled color palette."


def upgrade() -> None:
    op.create_table(
        "tenant_brandings",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("studio_name", sa.String(length=120), nullable=False),
        sa.Column("logo_url", sa.String(length=512), nullable=True),
        sa.Column("primary_color", sa.String(length=7), nullable=False),
        sa.Column("accent_color", sa.String(length=7), nullable=False),
        sa.Column("surface_color", sa.String(length=7), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "primary_color ~ '^#[0-9a-fA-F]{6}$'",
            name="ck_tenant_brandings_primary_color_hex",
        ),
        sa.CheckConstraint(
            "accent_color ~ '^#[0-9a-fA-F]{6}$'",
            name="ck_tenant_brandings_accent_color_hex",
        ),
        sa.CheckConstraint(
            "surface_color ~ '^#[0-9a-fA-F]{6}$'",
            name="ck_tenant_brandings_surface_color_hex",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_brandings_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name="fk_tenant_brandings_updated_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_tenant_brandings"),
    )

    permissions_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.String()),
    )
    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )

    perm_id = uuid5(NAMESPACE_URL, f"studioflow:perm:{_PERM_CODE}")
    owner_role_id = uuid5(NAMESPACE_URL, "studioflow:role:owner")

    op.bulk_insert(
        permissions_table,
        [{"id": perm_id, "code": _PERM_CODE, "description": _PERM_DESC}],
    )
    op.bulk_insert(
        role_permissions_table,
        [{"role_id": owner_role_id, "permission_id": perm_id}],
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code = :code)"
        ),
        {"code": _PERM_CODE},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code = :code"),
        {"code": _PERM_CODE},
    )
    op.drop_table("tenant_brandings")
