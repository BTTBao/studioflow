"""Phase 2-A catalog & inventory schema, asset lifecycle metadata, and RBAC permissions.

Revision ID: 20261227_0005
Revises: 20261226_0004
Create Date: 2026-12-27 02:00:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0005"
down_revision: str | Sequence[str] | None = "20261226_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_PERMISSIONS: list[tuple[str, str]] = [
    ("rental.customer:read", "View tenant-scoped customer records."),
    ("rental.customer:write", "Create or update tenant-scoped customer records."),
    ("rental.catalog:read", "View rental product categories, products, and variants."),
    ("rental.catalog:write", "Create or update rental categories, products, and variants."),
]

_NEW_ROLE_MAPPINGS: dict[str, list[str]] = {
    "owner": [
        "rental.customer:read",
        "rental.customer:write",
        "rental.catalog:read",
        "rental.catalog:write",
    ],
    "manager": [
        "rental.customer:read",
        "rental.customer:write",
        "rental.catalog:read",
        "rental.catalog:write",
    ],
    "staff": [
        "rental.customer:read",
        "rental.customer:write",
        "rental.catalog:read",
    ],
    "cashier": [
        "rental.customer:read",
        "rental.catalog:read",
    ],
}


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_customers_tenant_id_tenants", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_customers"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_customers_tenant_phone"),
    )
    op.create_index("ix_customers_tenant_name", "customers", ["tenant_id", "full_name"])

    op.create_table(
        "product_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_product_categories_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product_categories"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_product_categories_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_product_categories_tenant_slug"),
    )

    op.create_table(
        "rental_products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("sku", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_rental_products_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["product_categories.tenant_id", "product_categories.id"],
            name="fk_rental_products_tenant_category",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_products"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_products_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_rental_products_tenant_sku"),
    )
    op.create_index("ix_rental_products_tenant_name", "rental_products", ["tenant_id", "name"])

    op.create_table(
        "product_variants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("variant_code", sa.String(length=100), nullable=False),
        sa.Column("size_label", sa.String(length=50), nullable=False),
        sa.Column("color", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["rental_products.tenant_id", "rental_products.id"],
            name="fk_product_variants_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product_variants"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_product_variants_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "variant_code", name="uq_product_variants_tenant_code"),
    )
    op.create_index(
        "ix_product_variants_tenant_product", "product_variants", ["tenant_id", "product_id"]
    )

    # Extend rental_assets with variant link, physical metadata, lifecycle & custody states
    op.add_column("rental_assets", sa.Column("variant_id", sa.Uuid(), nullable=True))
    op.add_column("rental_assets", sa.Column("size_label", sa.String(length=50), nullable=True))
    op.add_column(
        "rental_assets",
        sa.Column(
            "condition_grade",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'good'"),
        ),
    )
    op.add_column(
        "rental_assets",
        sa.Column(
            "lifecycle_status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'available'"),
        ),
    )
    op.add_column(
        "rental_assets",
        sa.Column(
            "custody_status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'in_studio'"),
        ),
    )
    op.add_column("rental_assets", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column(
        "rental_assets",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.add_column(
        "rental_assets",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.create_foreign_key(
        "fk_rental_assets_tenant_variant",
        "rental_assets",
        "product_variants",
        ["tenant_id", "variant_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "condition_grade",
        "rental_assets",
        "condition_grade IN ('new', 'excellent', 'good', 'fair', 'damaged')",
    )
    op.create_check_constraint(
        "lifecycle_status",
        "rental_assets",
        "lifecycle_status IN "
        "('available', 'reserved', 'checked_out', 'cleaning', "
        "'maintenance', 'damaged', 'lost', 'retired')",
    )
    op.create_check_constraint(
        "custody_status",
        "rental_assets",
        "custody_status IN ('in_studio', 'with_customer', 'in_laundry', 'in_repair', 'lost')",
    )
    op.create_index(
        "ix_rental_assets_tenant_lifecycle",
        "rental_assets",
        ["tenant_id", "lifecycle_status"],
    )

    # Seed P2-A RBAC capabilities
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

    op.drop_index("ix_rental_assets_tenant_lifecycle", table_name="rental_assets")
    op.drop_constraint(op.f("ck_rental_assets_custody_status"), "rental_assets", type_="check")
    op.drop_constraint(op.f("ck_rental_assets_lifecycle_status"), "rental_assets", type_="check")
    op.drop_constraint(op.f("ck_rental_assets_condition_grade"), "rental_assets", type_="check")
    op.drop_constraint("fk_rental_assets_tenant_variant", "rental_assets", type_="foreignkey")
    op.drop_column("rental_assets", "updated_at")
    op.drop_column("rental_assets", "created_at")
    op.drop_column("rental_assets", "notes")
    op.drop_column("rental_assets", "custody_status")
    op.drop_column("rental_assets", "lifecycle_status")
    op.drop_column("rental_assets", "condition_grade")
    op.drop_column("rental_assets", "size_label")
    op.drop_column("rental_assets", "variant_id")

    op.drop_index("ix_product_variants_tenant_product", table_name="product_variants")
    op.drop_table("product_variants")
    op.drop_index("ix_rental_products_tenant_name", table_name="rental_products")
    op.drop_table("rental_products")
    op.drop_table("product_categories")
    op.drop_index("ix_customers_tenant_name", table_name="customers")
    op.drop_table("customers")
