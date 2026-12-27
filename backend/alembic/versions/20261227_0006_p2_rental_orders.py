"""Phase 2-B rental orders & items with optimistic concurrency and RBAC permissions.

Revision ID: 20261227_0006
Revises: 20261227_0005
Create Date: 2026-12-27 02:20:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0006"
down_revision: str | Sequence[str] | None = "20261227_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_PERMISSIONS: list[tuple[str, str]] = [
    ("rental.order:read", "View tenant-scoped rental orders and items."),
    ("rental.order:write", "Create and edit draft rental orders and items."),
    ("rental.order:confirm", "Confirm rental orders (subject to policy approval)."),
]

_NEW_ROLE_MAPPINGS: dict[str, list[str]] = {
    "owner": ["rental.order:read", "rental.order:write", "rental.order:confirm"],
    "manager": ["rental.order:read", "rental.order:write", "rental.order:confirm"],
    "staff": ["rental.order:read", "rental.order:write"],
    "cashier": ["rental.order:read"],
}


def upgrade() -> None:
    op.create_table(
        "rental_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("order_code", sa.String(length=80), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("ends_at > starts_at", name="valid_range"),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'checked_out', "
            "'partially_returned', 'returned', 'cancelled')",
            name="status",
        ),
        sa.CheckConstraint("version >= 1", name="positive_version"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_rental_orders_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_rental_orders_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_rental_orders_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_orders"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_orders_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "order_code", name="uq_rental_orders_tenant_code"),
    )
    op.create_index("ix_rental_orders_tenant_status", "rental_orders", ["tenant_id", "status"])

    op.create_table(
        "rental_order_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("unit_price_snapshot_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column(
            "price_snapshot_currency",
            sa.String(length=3),
            nullable=False,
            server_default=sa.text("'VND'"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("ends_at > starts_at", name="valid_range"),
        sa.CheckConstraint(
            "status IN ('draft', 'reserved', 'checked_out', 'returned', 'cancelled')",
            name="status",
        ),
        sa.CheckConstraint(
            "unit_price_snapshot_amount IS NULL OR unit_price_snapshot_amount >= 0",
            name="non_negative_price_snapshot",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_order_items_tenant_order",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_rental_order_items_tenant_asset",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_order_items"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_order_items_tenant_id_id"),
    )
    op.create_index(
        "uq_rental_order_items_active_asset_per_order",
        "rental_order_items",
        ["tenant_id", "order_id", "asset_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
    )
    op.create_index(
        "ix_rental_order_items_tenant_order", "rental_order_items", ["tenant_id", "order_id"]
    )

    op.add_column("asset_reservations", sa.Column("order_item_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_asset_reservations_tenant_order_item",
        "asset_reservations",
        "rental_order_items",
        ["tenant_id", "order_item_id"],
        ["tenant_id", "id"],
        ondelete="SET NULL",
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

    perm_ids = {
        code: uuid5(NAMESPACE_URL, f"studioflow:perm:{code}") for code, _ in _NEW_PERMISSIONS
    }
    role_ids = {
        role_code: uuid5(NAMESPACE_URL, f"studioflow:role:{role_code}")
        for role_code in _NEW_ROLE_MAPPINGS
    }

    op.bulk_insert(
        permissions_table,
        [{"id": perm_ids[code], "code": code, "description": desc} for code, desc in _NEW_PERMISSIONS],
    )
    op.bulk_insert(
        role_permissions_table,
        [
            {"role_id": role_ids[role_code], "permission_id": perm_ids[perm_code]}
            for role_code, perms in _NEW_ROLE_MAPPINGS.items()
            for perm_code in perms
        ],
    )


def downgrade() -> None:
    perm_codes = [code for code, _ in _NEW_PERMISSIONS]
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code = ANY(:codes))"
        ),
        {"codes": perm_codes},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"),
        {"codes": perm_codes},
    )

    op.drop_constraint(
        "fk_asset_reservations_tenant_order_item", "asset_reservations", type_="foreignkey"
    )
    op.drop_column("asset_reservations", "order_item_id")

    op.drop_index("ix_rental_order_items_tenant_order", table_name="rental_order_items")
    op.drop_index(
        "uq_rental_order_items_active_asset_per_order", table_name="rental_order_items"
    )
    op.drop_table("rental_order_items")
    op.drop_index("ix_rental_orders_tenant_status", table_name="rental_orders")
    op.drop_table("rental_orders")
