"""Phase 0 rental concurrency spike schema and exclusion constraint.

Revision ID: 20261226_0001
Revises:
Create Date: 2026-12-26 09:40:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261226_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")

    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
    )

    op.create_table(
        "rental_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_code", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_rental_assets_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_assets"),
        sa.UniqueConstraint("tenant_id", "asset_code", name="uq_rental_assets_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_assets_tenant_id_id"),
    )

    op.create_table(
        "asset_reservations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.CheckConstraint("ends_at > starts_at", name="valid_range"),
        sa.CheckConstraint(
            "status IN ('active', 'released')",
            name="status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_reservations_tenant_asset",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_asset_reservations"),
    )

    op.create_index(
        "ix_asset_reservations_availability",
        "asset_reservations",
        ["tenant_id", "asset_id", "starts_at", "ends_at"],
        unique=False,
    )

    op.execute(
        """
        ALTER TABLE asset_reservations
        ADD CONSTRAINT excl_asset_reservations_no_overlap
        EXCLUDE USING gist (
            tenant_id WITH =,
            asset_id WITH =,
            tstzrange(starts_at, ends_at, '[)') WITH &&
        )
        WHERE (status = 'active');
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE asset_reservations DROP CONSTRAINT IF EXISTS excl_asset_reservations_no_overlap;"
    )
    op.drop_index("ix_asset_reservations_availability", table_name="asset_reservations")
    op.drop_table("asset_reservations")
    op.drop_table("rental_assets")
    op.drop_table("tenants")
