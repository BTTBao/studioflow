"""Batch C4 Branch A: Tenant-controlled public DressRent costume catalog listings.

Revision ID: 20261228_0030
Revises: 20261228_0029
Create Date: 2026-12-28 22:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0030"
down_revision: str | None = "20261228_0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "public_costume_listings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("public_slug", sa.String(80), nullable=False),
        sa.Column(
            "is_published",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "show_reference_price",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("reference_price_vnd", sa.BigInteger(), nullable=True),
        sa.Column(
            "reference_price_unit",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'per_day'"),
        ),
        sa.Column("public_title", sa.String(160), nullable=True),
        sa.Column("public_description", sa.Text(), nullable=True),
        sa.Column("cover_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "gallery_asset_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "display_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "search_text",
            sa.Text(),
            nullable=False,
            server_default=sa.text("''"),
        ),
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pub_costume_listings_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "product_id", name="uq_pub_costume_listings_tenant_product"
        ),
        sa.UniqueConstraint(
            "tenant_id", "public_slug", name="uq_pub_costume_listings_tenant_slug"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["rental_products.tenant_id", "rental_products.id"],
            name="fk_pub_costume_listings_tenant_product",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cover_asset_id"],
            ["public_portfolio_assets.tenant_id", "public_portfolio_assets.id"],
            name="fk_pub_costume_listings_tenant_cover",
            ondelete="NO ACTION",
        ),
        sa.CheckConstraint(
            "public_slug ~ '^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$'",
            name="ck_pub_costume_listings_slug_format",
        ),
        sa.CheckConstraint(
            "reference_price_vnd IS NULL OR reference_price_vnd >= 0",
            name="ck_pub_costume_listings_price_nonneg",
        ),
        sa.CheckConstraint(
            "reference_price_unit IN ('per_day', 'per_session', 'per_event')",
            name="ck_pub_costume_listings_price_unit",
        ),
    )
    op.create_index(
        "ix_pub_costume_listings_tenant_pub_order",
        "public_costume_listings",
        ["tenant_id", "is_published", "display_order", "created_at"],
    )
    op.execute(
        "CREATE INDEX ix_pub_costume_listings_search_trgm "
        "ON public_costume_listings USING gin (search_text gin_trgm_ops)"
    )


def downgrade() -> None:
    op.drop_index("ix_pub_costume_listings_search_trgm", table_name="public_costume_listings")
    op.drop_index(
        "ix_pub_costume_listings_tenant_pub_order", table_name="public_costume_listings"
    )
    op.drop_table("public_costume_listings")
