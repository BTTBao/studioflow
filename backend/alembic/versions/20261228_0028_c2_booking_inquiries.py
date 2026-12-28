"""Batch C2: Online booking inquiries, state machine constraints, notification event type & RBAC.

Revision ID: 20261228_0028
Revises: 20261228_0027
Create Date: 2026-12-28 16:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0028"
down_revision: str | None = "20261228_0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_C2_PERMISSIONS: list[tuple[str, str]] = [
    (
        "public_inquiry:read",
        "View tenant-scoped incoming online booking inquiries from the public studio website.",
    ),
    (
        "public_inquiry:manage",
        "Update consultation notes, assignee, and status on online booking inquiries.",
    ),
    (
        "public_inquiry:convert",
        "Convert eligible online booking inquiries into draft studio service bookings.",
    ),
]

_C2_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": ["public_inquiry:read", "public_inquiry:manage", "public_inquiry:convert"],
    "manager": ["public_inquiry:read", "public_inquiry:manage", "public_inquiry:convert"],
    "staff": ["public_inquiry:read", "public_inquiry:manage", "public_inquiry:convert"],
}

_OLD_OUTBOX_EVENT_CHECK = (
    "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
    "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
    "'photo_album_access_link_issued', 'photo_album_access_expiring', "
    "'photo_delivery_completed', 'rental_return_overdue')"
)

_NEW_OUTBOX_EVENT_CHECK = (
    "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
    "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
    "'photo_album_access_link_issued', 'photo_album_access_expiring', "
    "'photo_delivery_completed', 'rental_return_overdue', "
    "'public_booking_inquiry_received')"
)


def upgrade() -> None:
    op.create_table(
        "public_booking_inquiries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("inquiry_code", sa.String(length=40), nullable=False),
        sa.Column("public_service_listing_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("package_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("package_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("service_name_snapshot", sa.String(length=180), nullable=True),
        sa.Column("customer_name", sa.String(length=120), nullable=False),
        sa.Column("customer_phone", sa.String(length=40), nullable=False),
        sa.Column("customer_phone_normalized", sa.String(length=32), nullable=False),
        sa.Column("customer_email", sa.String(length=254), nullable=True),
        sa.Column("preferred_date", sa.Date(), nullable=False),
        sa.Column("preferred_time_slot", sa.String(length=40), nullable=True),
        sa.Column("customer_message", sa.Text(), nullable=True),
        sa.Column(
            "request_source",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'public_website'"),
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'new'"),
        ),
        sa.Column(
            "assigned_staff_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("consultation_notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.String(length=300), nullable=True),
        sa.Column("linked_customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("linked_service_booking_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("dedupe_hash", sa.String(length=64), nullable=False),
        sa.Column("conversion_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("conversion_fingerprint", sa.String(length=64), nullable=True),
        sa.Column(
            "privacy_consent_accepted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_public_inquiries_tenant_id"),
        sa.UniqueConstraint("tenant_id", "inquiry_code", name="uq_public_inquiries_tenant_code"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_public_inquiries_tenant_pkg",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            ["studio_service_package_versions.tenant_id", "studio_service_package_versions.id"],
            name="fk_public_inquiries_tenant_pkg_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_public_inquiries_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_public_inquiries_tenant_svc_booking",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('new', 'contacting', 'converted', 'rejected', 'cancelled')",
            name="ck_public_inquiries_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_public_inquiries_version_pos"),
        sa.CheckConstraint(
            "request_source IN ('public_website')",
            name="ck_public_inquiries_source",
        ),
    )

    op.create_index(
        "uq_public_inquiries_tenant_idem",
        "public_booking_inquiries",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_public_inquiries_tenant_status_created",
        "public_booking_inquiries",
        ["tenant_id", "status", "created_at"],
    )
    op.create_index(
        "ix_public_inquiries_tenant_dedupe_created",
        "public_booking_inquiries",
        ["tenant_id", "dedupe_hash", "created_at"],
    )
    op.create_index(
        "ix_public_inquiries_tenant_phone",
        "public_booking_inquiries",
        ["tenant_id", "customer_phone_normalized"],
    )

    # Extend notification_outbox_events check constraint with public_booking_inquiry_received
    op.drop_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        _NEW_OUTBOX_EVENT_CHECK,
    )

    # Seed C2 RBAC permissions & role grants (owner, manager, staff — NOT cashier)
    conn = op.get_bind()
    for code, desc in _C2_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perm_codes in _C2_ROLE_GRANTS.items():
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
    perm_codes = [p[0] for p in _C2_PERMISSIONS]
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

    conn.execute(
        sa.text(
            "DELETE FROM notification_outbox_events "
            "WHERE event_type = 'public_booking_inquiry_received'"
        )
    )
    op.drop_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        _OLD_OUTBOX_EVENT_CHECK,
    )

    op.drop_index("ix_public_inquiries_tenant_phone", table_name="public_booking_inquiries")
    op.drop_index("ix_public_inquiries_tenant_dedupe_created", table_name="public_booking_inquiries")
    op.drop_index("ix_public_inquiries_tenant_status_created", table_name="public_booking_inquiries")
    op.drop_index("uq_public_inquiries_tenant_idem", table_name="public_booking_inquiries")
    op.drop_table("public_booking_inquiries")
