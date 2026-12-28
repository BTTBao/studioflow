"""Batch C1: Public studio website profile, draft/published separation, and Owner RBAC permission.

Revision ID: 20261228_0026
Revises: 20261228_0025
Create Date: 2026-12-28 14:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0026"
down_revision: str | None = "20261228_0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_C1_PERMISSIONS: list[tuple[str, str]] = [
    (
        "public_site:manage",
        "Configure, preview, publish, and unpublish the tenant's public studio website.",
    ),
]

_C1_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": ["public_site:manage"],
}


def upgrade() -> None:
    op.create_table(
        "public_studio_profiles",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("published_slug", sa.String(length=64), nullable=True),
        sa.Column("draft_display_name", sa.String(length=120), nullable=False),
        sa.Column("draft_tagline", sa.String(length=220), nullable=True),
        sa.Column("draft_description", sa.Text(), nullable=True),
        sa.Column("draft_about_story", sa.Text(), nullable=True),
        sa.Column("draft_contact_phone", sa.String(length=40), nullable=True),
        sa.Column("draft_contact_email", sa.String(length=254), nullable=True),
        sa.Column("draft_business_address", sa.String(length=300), nullable=True),
        sa.Column("draft_opening_hours", sa.String(length=180), nullable=True),
        sa.Column(
            "draft_social_links",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("draft_hero_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column(
            "publication_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "published_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "published_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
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
        sa.UniqueConstraint("slug", name="uq_public_studio_profiles_slug"),
        sa.UniqueConstraint("published_slug", name="uq_public_studio_profiles_published_slug"),
        sa.CheckConstraint(
            "slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
            name="ck_public_studio_profiles_slug_format",
        ),
        sa.CheckConstraint(
            "published_slug IS NULL OR published_slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
            name="ck_public_studio_profiles_pub_slug_format",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'unpublished')",
            name="ck_public_studio_profiles_status",
        ),
        sa.CheckConstraint(
            "publication_version >= 0",
            name="ck_public_studio_profiles_pub_version_nonneg",
        ),
    )
    op.create_index(
        "ix_public_studio_profiles_slug_status",
        "public_studio_profiles",
        ["slug", "status"],
    )
    op.create_index(
        "ix_public_studio_profiles_pub_slug_status",
        "public_studio_profiles",
        ["published_slug", "status"],
    )

    conn = op.get_bind()
    for code, desc in _C1_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perm_codes in _C1_ROLE_GRANTS.items():
        for perm_code in perm_codes:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p "
                    "WHERE r.code = :role_code AND p.code = :perm_code "
                    "ON CONFLICT DO NOTHING"
                ),
                {"role_code": role_code, "perm_code": perm_code},
            )


def downgrade() -> None:
    conn = op.get_bind()
    perm_codes = [p[0] for p in _C1_PERMISSIONS]
    conn.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code = ANY(:codes))"
        ),
        {"codes": perm_codes},
    )
    conn.execute(
        sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"),
        {"codes": perm_codes},
    )
    op.drop_index("ix_public_studio_profiles_pub_slug_status", table_name="public_studio_profiles")
    op.drop_index("ix_public_studio_profiles_slug_status", table_name="public_studio_profiles")
    op.drop_table("public_studio_profiles")
