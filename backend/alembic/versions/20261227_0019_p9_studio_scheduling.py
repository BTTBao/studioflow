"""Phase 9-A: Studio Booking & Resource Scheduling schema, GiST exclusion constraint, and RBAC.

Revision ID: 20261227_0019
Revises: 20261227_0018
Create Date: 2026-12-27 15:50:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ExcludeConstraint

revision: str = "20261227_0019"
down_revision: str | None = "20261227_0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEDULING_PERMISSIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "studio.resource:read",
        "View tenant-scoped studio locations, rooms, resources, and availability.",
        ("owner", "manager", "staff", "cashier"),
    ),
    (
        "studio.resource:manage",
        "Create, update, and record unavailability for studio rooms and resources.",
        ("owner", "manager"),
    ),
    (
        "studio.booking:read",
        "View tenant-scoped studio session bookings and schedules.",
        ("owner", "manager", "staff", "cashier"),
    ),
    (
        "studio.booking:manage",
        "Create, update, cancel, and complete studio session bookings.",
        ("owner", "manager", "staff"),
    ),
    (
        "studio.booking:confirm",
        "Confirm studio bookings and atomically reserve assigned resources.",
        ("owner", "manager"),
    ),
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")

    op.create_table(
        "studio_locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("address", sa.String(length=400), nullable=True),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default=sa.text("'Asia/Ho_Chi_Minh'"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_studio_locations_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_locations"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_locations_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_studio_locations_tenant_name"),
    )

    op.create_table(
        "studio_rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("room_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("capacity", sa.Integer(), server_default=sa.text("4"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
        sa.CheckConstraint("capacity >= 1", name="ck_studio_rooms_capacity"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_rooms_tenant_location",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_rooms"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_rooms_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "room_code", name="uq_studio_rooms_tenant_code"),
    )

    op.create_table(
        "studio_resources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("room_id", sa.Uuid(), nullable=True),
        sa.Column("staff_user_id", sa.Uuid(), nullable=True),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
            "resource_type IN ('studio_room', 'photographer', 'makeup_artist', "
            "'equipment', 'other')",
            name="ck_studio_resources_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_studio_resources_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_resources_tenant_location",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "room_id"],
            ["studio_rooms.tenant_id", "studio_rooms.id"],
            name="fk_studio_resources_tenant_room",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["staff_user_id"],
            ["users.id"],
            name="fk_studio_resources_staff_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_resources"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_resources_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_studio_resources_tenant_code"),
    )
    op.create_index(
        "ix_studio_resources_tenant_type",
        "studio_resources",
        ["tenant_id", "resource_type", "is_active"],
    )

    op.create_table(
        "studio_bookings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("booking_code", sa.String(length=80), nullable=False),
        sa.Column("session_type", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "studio_timezone",
            sa.String(length=64),
            server_default=sa.text("'Asia/Ho_Chi_Minh'"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("ends_at > starts_at", name="ck_studio_bookings_valid_range"),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'completed', 'cancelled')",
            name="ck_studio_bookings_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_studio_bookings_positive_version"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_studio_bookings_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_studio_bookings_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["studio_locations.tenant_id", "studio_locations.id"],
            name="fk_studio_bookings_tenant_location",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_studio_bookings_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name="fk_studio_bookings_updated_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by_user_id"],
            ["users.id"],
            name="fk_studio_bookings_confirmed_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by_user_id"],
            ["users.id"],
            name="fk_studio_bookings_cancelled_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["completed_by_user_id"],
            ["users.id"],
            name="fk_studio_bookings_completed_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_bookings"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_bookings_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "booking_code", name="uq_studio_bookings_tenant_code"),
    )
    op.create_index(
        "ix_studio_bookings_tenant_window",
        "studio_bookings",
        ["tenant_id", "starts_at", "ends_at", "status"],
    )

    op.create_table(
        "studio_booking_resource_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("role_label", sa.String(length=80), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'draft'"),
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
        sa.CheckConstraint("ends_at > starts_at", name="ck_studio_assign_valid_range"),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'released', 'completed')",
            name="ck_studio_assign_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["studio_bookings.tenant_id", "studio_bookings.id"],
            name="fk_studio_assign_tenant_booking",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["studio_resources.tenant_id", "studio_resources.id"],
            name="fk_studio_assign_tenant_resource",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_booking_resource_assignments"),
        sa.UniqueConstraint(
            "tenant_id",
            "booking_id",
            "resource_id",
            name="uq_studio_assign_booking_resource",
        ),
        ExcludeConstraint(
            (sa.column("tenant_id"), "="),
            (sa.column("resource_id"), "="),
            (sa.func.tstzrange(sa.column("starts_at"), sa.column("ends_at"), "[)"), "&&"),
            name="excl_studio_assignments_no_overlap",
            using="gist",
            where=sa.text("status = 'active'"),
        ),
    )
    op.create_index(
        "ix_studio_assign_availability",
        "studio_booking_resource_assignments",
        ["tenant_id", "resource_id", "starts_at", "ends_at"],
    )

    op.create_table(
        "studio_resource_unavailability",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("reason_type", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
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
        sa.CheckConstraint("ends_at > starts_at", name="ck_studio_unavail_valid_range"),
        sa.CheckConstraint(
            "reason_type IN ('leave', 'maintenance', 'studio_closure', 'other')",
            name="ck_studio_unavail_reason_type",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'cancelled')",
            name="ck_studio_unavail_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["studio_resources.tenant_id", "studio_resources.id"],
            name="fk_studio_unavail_tenant_resource",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_studio_unavail_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_studio_resource_unavailability"),
    )
    op.create_index(
        "ix_studio_unavail_tenant_resource_window",
        "studio_resource_unavailability",
        ["tenant_id", "resource_id", "starts_at", "ends_at"],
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
    perm_rows: list[dict[str, object]] = []
    rp_rows: list[dict[str, object]] = []
    for code, desc, roles in _SCHEDULING_PERMISSIONS:
        perm_id = uuid5(NAMESPACE_URL, f"studioflow:perm:{code}")
        perm_rows.append({"id": perm_id, "code": code, "description": desc})
        for role_code in roles:
            role_id = uuid5(NAMESPACE_URL, f"studioflow:role:{role_code}")
            rp_rows.append({"role_id": role_id, "permission_id": perm_id})

    op.bulk_insert(permissions_table, perm_rows)
    op.bulk_insert(role_permissions_table, rp_rows)


def downgrade() -> None:
    bind = op.get_bind()
    for code, _, _ in _SCHEDULING_PERMISSIONS:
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

    op.drop_index(
        "ix_studio_unavail_tenant_resource_window",
        table_name="studio_resource_unavailability",
    )
    op.drop_table("studio_resource_unavailability")

    op.drop_index(
        "ix_studio_assign_availability",
        table_name="studio_booking_resource_assignments",
    )
    op.drop_table("studio_booking_resource_assignments")

    op.drop_index("ix_studio_bookings_tenant_window", table_name="studio_bookings")
    op.drop_table("studio_bookings")

    op.drop_index("ix_studio_resources_tenant_type", table_name="studio_resources")
    op.drop_table("studio_resources")

    op.drop_table("studio_rooms")
    op.drop_table("studio_locations")
