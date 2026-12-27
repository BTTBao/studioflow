"""Phase 7-B: Photo Delivery Core schema (albums, assets, hashed access tokens, delivery events, RBAC).

Revision ID: 20261227_0017
Revises: 20261227_0016
Create Date: 2026-12-27 14:40:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0017"
down_revision: str | None = "20261227_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PHOTO_PERMISSIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "photo.album:read",
        "View tenant-scoped photo delivery albums, assets, and delivery audit events.",
        ("owner", "manager", "staff", "cashier"),
    ),
    (
        "photo.album:write",
        "Create/edit photo albums and upload, replace, or remove unpublished photo assets.",
        ("owner", "manager", "staff"),
    ),
    (
        "photo.album:publish",
        "Publish or archive photo delivery albums for customer delivery.",
        ("owner", "manager"),
    ),
    (
        "photo.access:manage",
        "Generate and revoke customer album delivery access links.",
        ("owner", "manager"),
    ),
)


def upgrade() -> None:
    op.create_table(
        "photo_albums",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column(
            "allow_full_res_download",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("cover_asset_id", sa.Uuid(), nullable=True),
        sa.Column("published_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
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
            "status IN ('draft', 'published', 'archived')",
            name="ck_photo_albums_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_photo_albums_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_photo_albums_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_photo_albums_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["published_by_user_id"],
            ["users.id"],
            name="fk_photo_albums_published_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photo_albums"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_photo_albums_tenant_id_id"),
    )
    op.create_index(
        "ix_photo_albums_tenant_customer",
        "photo_albums",
        ["tenant_id", "customer_id"],
    )
    op.create_index(
        "ix_photo_albums_tenant_status",
        "photo_albums",
        ["tenant_id", "status", "created_at"],
    )

    op.create_table(
        "photo_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("album_id", sa.Uuid(), nullable=False),
        sa.Column("display_filename", sa.String(length=255), nullable=False),
        sa.Column("detected_mime_type", sa.String(length=40), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("original_storage_key", sa.String(length=512), nullable=False),
        sa.Column("preview_storage_key", sa.String(length=512), nullable=False),
        sa.Column("thumbnail_storage_key", sa.String(length=512), nullable=False),
        sa.Column(
            "is_customer_visible",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "allow_download",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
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
            "detected_mime_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_photo_assets_mime_type",
        ),
        sa.CheckConstraint("width > 0", name="ck_photo_assets_pos_width"),
        sa.CheckConstraint("height > 0", name="ck_photo_assets_pos_height"),
        sa.CheckConstraint("byte_size > 0", name="ck_photo_assets_pos_bytes"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_assets_tenant_album",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_user_id"],
            ["users.id"],
            name="fk_photo_assets_uploaded_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photo_assets"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_photo_assets_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "original_storage_key",
            name="uq_photo_assets_tenant_storage_key",
        ),
    )
    op.create_index(
        "ix_photo_assets_tenant_album",
        "photo_assets",
        ["tenant_id", "album_id", "sort_order", "created_at"],
    )

    op.create_table(
        "photo_album_access_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("album_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column(
            "allow_download",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_access_tokens_tenant_album",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_photo_access_tokens_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by_user_id"],
            ["users.id"],
            name="fk_photo_access_tokens_revoked_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photo_album_access_tokens"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_photo_access_tokens_tenant_id_id"),
        sa.UniqueConstraint("token_hash", name="uq_photo_access_tokens_hash"),
    )
    op.create_index(
        "ix_photo_access_tokens_tenant_album",
        "photo_album_access_tokens",
        ["tenant_id", "album_id", "created_at"],
    )

    op.create_table(
        "photo_delivery_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("album_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("access_token_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("client_ip_hash", sa.String(length=64), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ("
            "'album_published', 'album_archived', 'access_granted', 'access_revoked', "
            "'portal_session_exchanged', 'album_viewed', 'asset_previewed', "
            "'asset_downloaded', 'access_denied')",
            name="ck_photo_events_type",
        ),
        sa.CheckConstraint(
            "actor_type IN ('staff', 'customer')",
            name="ck_photo_events_actor_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_events_tenant_album",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["photo_assets.tenant_id", "photo_assets.id"],
            name="fk_photo_events_tenant_asset",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "access_token_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_photo_events_tenant_token",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_photo_events_actor_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_photo_delivery_events"),
    )
    op.create_index(
        "ix_photo_delivery_events_tenant_album",
        "photo_delivery_events",
        ["tenant_id", "album_id", "occurred_at"],
    )

    # Seed Photo Delivery RBAC permissions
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
    perm_rows: list[dict[str, object]] = []
    rp_rows: list[dict[str, object]] = []
    for code, desc, roles in _PHOTO_PERMISSIONS:
        perm_id = uuid5(NAMESPACE_URL, f"studioflow:perm:{code}")
        perm_rows.append({"id": perm_id, "code": code, "description": desc})
        for role_code in roles:
            role_id = uuid5(NAMESPACE_URL, f"studioflow:role:{role_code}")
            rp_rows.append({"role_id": role_id, "permission_id": perm_id})

    op.bulk_insert(permissions_table, perm_rows)
    op.bulk_insert(role_permissions_table, rp_rows)


def downgrade() -> None:
    bind = op.get_bind()
    for code, _, _ in _PHOTO_PERMISSIONS:
        bind.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ),
            {"code": code},
        )
        bind.execute(
            sa.text("DELETE FROM permissions WHERE code = :code"),
            {"code": code},
        )

    op.drop_index("ix_photo_delivery_events_tenant_album", table_name="photo_delivery_events")
    op.drop_table("photo_delivery_events")
    op.drop_index("ix_photo_access_tokens_tenant_album", table_name="photo_album_access_tokens")
    op.drop_table("photo_album_access_tokens")
    op.drop_index("ix_photo_assets_tenant_album", table_name="photo_assets")
    op.drop_table("photo_assets")
    op.drop_index("ix_photo_albums_tenant_status", table_name="photo_albums")
    op.drop_index("ix_photo_albums_tenant_customer", table_name="photo_albums")
    op.drop_table("photo_albums")
