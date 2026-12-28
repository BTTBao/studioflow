"""Batch C1: Public portfolio assets and explicit public service package listings.

Revision ID: 20261228_0027
Revises: 20261228_0026
Create Date: 2026-12-28 14:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0027"
down_revision: str | None = "20261228_0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "public_portfolio_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=160), nullable=True),
        sa.Column("caption", sa.String(length=400), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("alt_text", sa.String(length=240), nullable=False),
        sa.Column("mime_type", sa.String(length=32), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("thumb_storage_key", sa.String(length=512), nullable=False),
        sa.Column(
            "is_published",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "display_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "uploaded_by_user_id",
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_public_portfolio_assets_tenant_id"),
        sa.CheckConstraint(
            "width > 0 AND width <= 4096 AND height > 0 AND height <= 4096",
            name="ck_public_portfolio_assets_dimensions",
        ),
        sa.CheckConstraint("byte_size > 0", name="ck_public_portfolio_assets_size_pos"),
        sa.CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/webp')",
            name="ck_public_portfolio_assets_mime",
        ),
    )
    op.create_index(
        "ix_public_portfolio_assets_tenant_pub_order",
        "public_portfolio_assets",
        ["tenant_id", "is_published", "display_order", "created_at"],
    )

    op.create_foreign_key(
        "fk_public_studio_profiles_draft_hero",
        "public_studio_profiles",
        "public_portfolio_assets",
        ["tenant_id", "draft_hero_asset_id"],
        ["tenant_id", "id"],
        ondelete="NO ACTION",
    )

    op.create_table(
        "public_service_listings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("package_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("public_slug", sa.String(length=80), nullable=False),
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
        sa.Column("public_title", sa.String(length=160), nullable=True),
        sa.Column("public_description", sa.Text(), nullable=True),
        sa.Column("cover_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "display_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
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
        sa.UniqueConstraint("tenant_id", "package_id", name="uq_public_service_listings_tenant_pkg"),
        sa.UniqueConstraint(
            "tenant_id", "public_slug", name="uq_public_service_listings_tenant_slug"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_public_service_listings_tenant_package",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cover_asset_id"],
            ["public_portfolio_assets.tenant_id", "public_portfolio_assets.id"],
            name="fk_public_service_listings_tenant_cover",
            ondelete="NO ACTION",
        ),
        sa.CheckConstraint(
            "public_slug ~ '^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$'",
            name="ck_public_service_listings_slug_format",
        ),
    )
    op.create_index(
        "ix_public_service_listings_tenant_pub_order",
        "public_service_listings",
        ["tenant_id", "is_published", "display_order"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_public_service_listings_tenant_pub_order",
        table_name="public_service_listings",
    )
    op.drop_table("public_service_listings")
    op.drop_constraint(
        "fk_public_studio_profiles_draft_hero",
        "public_studio_profiles",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_public_portfolio_assets_tenant_pub_order",
        table_name="public_portfolio_assets",
    )
    op.drop_table("public_portfolio_assets")
