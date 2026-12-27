"""Phase 8-B: Per-grant customer photo selections (favorites) and ZIP delivery audit event types.

Revision ID: 20261227_0018
Revises: 20261227_0017
Create Date: 2026-12-27 15:15:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0018"
down_revision: str | None = "20261227_0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "photo_asset_selections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("album_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("access_token_id", sa.Uuid(), nullable=False),
        sa.Column(
            "selection_type",
            sa.String(length=20),
            server_default=sa.text("'favorite'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "selection_type IN ('favorite')",
            name="ck_photo_selections_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_selections_tenant_album",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["photo_assets.tenant_id", "photo_assets.id"],
            name="fk_photo_selections_tenant_asset",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "access_token_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_photo_selections_tenant_grant",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photo_asset_selections"),
        sa.UniqueConstraint(
            "tenant_id",
            "album_id",
            "access_token_id",
            "asset_id",
            "selection_type",
            name="uq_photo_selections_grant_asset_type",
        ),
    )
    op.create_index(
        "ix_photo_selections_tenant_grant",
        "photo_asset_selections",
        ["tenant_id", "album_id", "access_token_id"],
    )

    op.drop_constraint("ck_photo_events_type", "photo_delivery_events", type_="check")
    op.create_check_constraint(
        "ck_photo_events_type",
        "photo_delivery_events",
        "event_type IN ("
        "'album_published', 'album_archived', 'access_granted', 'access_revoked', "
        "'portal_session_exchanged', 'album_viewed', 'asset_previewed', "
        "'asset_downloaded', 'zip_downloaded', 'zip_denied', 'access_denied')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_photo_events_type", "photo_delivery_events", type_="check")
    op.create_check_constraint(
        "ck_photo_events_type",
        "photo_delivery_events",
        "event_type IN ("
        "'album_published', 'album_archived', 'access_granted', 'access_revoked', "
        "'portal_session_exchanged', 'album_viewed', 'asset_previewed', "
        "'asset_downloaded', 'access_denied')",
    )

    op.drop_index("ix_photo_selections_tenant_grant", table_name="photo_asset_selections")
    op.drop_table("photo_asset_selections")
