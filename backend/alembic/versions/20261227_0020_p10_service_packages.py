"""Phase 10-A: Studio Service Packages, immutable versions, items, and P10 RBAC permissions.

Revision ID: 20261227_0020
Revises: 20261227_0019
Create Date: 2026-12-27 18:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0020"
down_revision: str | None = "20261227_0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_P10_PERMISSIONS: list[tuple[str, str]] = [
    (
        "studio.package:read",
        "View tenant-scoped studio service packages, versions, and previews.",
    ),
    (
        "studio.package:manage",
        "Create, edit drafts, publish immutable versions, and archive studio service packages.",
    ),
    (
        "studio.service_booking:read",
        "View tenant-scoped studio service bookings, sessions, and package snapshots.",
    ),
    (
        "studio.service_booking:manage",
        "Create draft service bookings, reschedule, cancel, and complete sessions.",
    ),
    (
        "studio.service_booking:confirm",
        "Confirm studio service bookings and atomically reserve required resources.",
    ),
    (
        "photo.production:read",
        "View tenant-scoped photo production jobs, tasks, progress, and delivery readiness.",
    ),
    (
        "photo.production:manage",
        "Create photo production jobs, assign staff, update progress, link albums, and reopen.",
    ),
    (
        "photo.production:deliver",
        "Finalize verified customer photo delivery and operational service completion.",
    ),
]

_P10_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": [
        "studio.package:read",
        "studio.package:manage",
        "studio.service_booking:read",
        "studio.service_booking:manage",
        "studio.service_booking:confirm",
        "photo.production:read",
        "photo.production:manage",
        "photo.production:deliver",
    ],
    "manager": [
        "studio.package:read",
        "studio.package:manage",
        "studio.service_booking:read",
        "studio.service_booking:manage",
        "studio.service_booking:confirm",
        "photo.production:read",
        "photo.production:manage",
        "photo.production:deliver",
    ],
    "staff": [
        "studio.package:read",
        "studio.service_booking:read",
        "studio.service_booking:manage",
        "photo.production:read",
        "photo.production:manage",
    ],
    "cashier": [
        "studio.package:read",
        "studio.service_booking:read",
        "photo.production:read",
    ],
}


def upgrade() -> None:
    # 1. studio_service_packages
    op.create_table(
        "studio_service_packages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("customer_description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("active_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_service_packages_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_studio_service_packages_tenant_code"),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_studio_service_packages_status",
        ),
        sa.CheckConstraint(
            "category IN ('wedding_studio', 'bridal_portrait', 'pre_wedding', 'family', "
            "'editorial', 'lookbook', 'commercial', 'other')",
            name="ck_studio_service_packages_category",
        ),
        sa.CheckConstraint("version >= 1", name="ck_studio_service_packages_version_pos"),
    )
    op.create_index(
        "ix_studio_service_packages_tenant_status",
        "studio_service_packages",
        ["tenant_id", "status"],
    )

    # 2. studio_service_package_versions
    op.create_table(
        "studio_service_package_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("package_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("name_snapshot", sa.String(length=180), nullable=False),
        sa.Column("category_snapshot", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("customer_description", sa.Text(), nullable=True),
        sa.Column("planned_duration_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "required_sessions_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("included_edited_photos_count", sa.Integer(), nullable=False),
        sa.Column("included_delivered_photos_count", sa.Integer(), nullable=False),
        sa.Column(
            "includes_makeup",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "includes_costume_rental",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "costume_allowance_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("reference_price_vnd", sa.BigInteger(), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            nullable=False,
            server_default=sa.text("'VND'"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "published_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_pkg_versions_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "package_id",
            "version_number",
            name="uq_studio_pkg_versions_tenant_pkg_num",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_studio_pkg_versions_tenant_package",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'superseded', 'archived')",
            name="ck_studio_pkg_versions_status",
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_studio_pkg_versions_num_pos"),
        sa.CheckConstraint(
            "planned_duration_minutes > 0 AND planned_duration_minutes <= 2880",
            name="ck_studio_pkg_versions_duration",
        ),
        sa.CheckConstraint(
            "required_sessions_count >= 1 AND required_sessions_count <= 20",
            name="ck_studio_pkg_versions_sessions",
        ),
        sa.CheckConstraint(
            "included_edited_photos_count >= 0 AND included_delivered_photos_count >= 0",
            name="ck_studio_pkg_versions_photos_nonneg",
        ),
        sa.CheckConstraint(
            "costume_allowance_count >= 0",
            name="ck_studio_pkg_versions_costume_nonneg",
        ),
        sa.CheckConstraint(
            "reference_price_vnd >= 0",
            name="ck_studio_pkg_versions_price_nonneg",
        ),
        sa.CheckConstraint("currency = 'VND'", name="ck_studio_pkg_versions_currency"),
    )
    op.create_index(
        "ix_studio_pkg_versions_tenant_pkg_status",
        "studio_service_package_versions",
        ["tenant_id", "package_id", "status"],
    )

    # 3. studio_service_package_items
    op.create_table(
        "studio_service_package_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("package_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("item_type", sa.String(length=32), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=True),
        sa.Column("rental_variant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("label", sa.String(length=160), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "is_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            [
                "studio_service_package_versions.tenant_id",
                "studio_service_package_versions.id",
            ],
            name="fk_studio_pkg_items_tenant_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rental_variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_studio_pkg_items_tenant_variant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "item_type IN ('resource_requirement', 'deliverable', 'makeup_service', "
            "'costume_component', 'addon')",
            name="ck_studio_pkg_items_type",
        ),
        sa.CheckConstraint(
            "resource_type IS NULL OR resource_type IN "
            "('studio_room', 'photographer', 'makeup_artist', 'equipment', 'other')",
            name="ck_studio_pkg_items_resource_type",
        ),
        sa.CheckConstraint("quantity >= 1", name="ck_studio_pkg_items_qty_pos"),
    )
    op.create_index(
        "ix_studio_pkg_items_tenant_version",
        "studio_service_package_items",
        ["tenant_id", "package_version_id"],
    )

    # 4. PostgreSQL immutability trigger on published package versions
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_published_package_version_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.status IN ('published', 'superseded', 'archived') THEN
                IF NEW.name_snapshot IS DISTINCT FROM OLD.name_snapshot
                   OR NEW.category_snapshot IS DISTINCT FROM OLD.category_snapshot
                   OR NEW.description IS DISTINCT FROM OLD.description
                   OR NEW.customer_description IS DISTINCT FROM OLD.customer_description
                   OR NEW.planned_duration_minutes IS DISTINCT FROM OLD.planned_duration_minutes
                   OR NEW.required_sessions_count IS DISTINCT FROM OLD.required_sessions_count
                   OR NEW.included_edited_photos_count IS DISTINCT FROM OLD.included_edited_photos_count
                   OR NEW.included_delivered_photos_count IS DISTINCT FROM OLD.included_delivered_photos_count
                   OR NEW.includes_makeup IS DISTINCT FROM OLD.includes_makeup
                   OR NEW.includes_costume_rental IS DISTINCT FROM OLD.includes_costume_rental
                   OR NEW.costume_allowance_count IS DISTINCT FROM OLD.costume_allowance_count
                   OR NEW.reference_price_vnd IS DISTINCT FROM OLD.reference_price_vnd
                   OR NEW.version_number IS DISTINCT FROM OLD.version_number
                   OR NEW.published_at IS DISTINCT FROM OLD.published_at
                THEN
                    RAISE EXCEPTION 'Published studio service package versions are immutable.'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_studio_pkg_version_immutable
        BEFORE UPDATE ON studio_service_package_versions
        FOR EACH ROW
        EXECUTE FUNCTION prevent_published_package_version_mutation();
        """
    )

    # 5. Seed P10 RBAC permissions and role grants
    conn = op.get_bind()
    for code, desc in _P10_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perm_codes in _P10_ROLE_GRANTS.items():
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
    perm_codes = [p[0] for p in _P10_PERMISSIONS]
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
    op.execute(
        "DROP TRIGGER IF EXISTS trg_studio_pkg_version_immutable "
        "ON studio_service_package_versions"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_published_package_version_mutation()")
    op.drop_index("ix_studio_pkg_items_tenant_version", table_name="studio_service_package_items")
    op.drop_table("studio_service_package_items")
    op.drop_index(
        "ix_studio_pkg_versions_tenant_pkg_status",
        table_name="studio_service_package_versions",
    )
    op.drop_table("studio_service_package_versions")
    op.drop_index(
        "ix_studio_service_packages_tenant_status",
        table_name="studio_service_packages",
    )
    op.drop_table("studio_service_packages")
