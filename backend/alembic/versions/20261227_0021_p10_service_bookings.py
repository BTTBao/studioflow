"""Phase 10-B: Studio Service Bookings, multi-session P9 linkage, and command idempotency.

Revision ID: 20261227_0021
Revises: 20261227_0020
Create Date: 2026-12-27 19:05:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0021"
down_revision: str | None = "20261227_0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "studio_service_bookings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("booking_code", sa.String(length=80), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("package_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("package_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("package_snapshot_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("linked_rental_order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column(
            "operational_completion_status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "financial_settlement_status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'unbilled_reference_only'"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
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
            "confirmed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "cancelled_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "completed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_studio_svc_bookings_tenant_id"),
        sa.UniqueConstraint("tenant_id", "booking_code", name="uq_studio_svc_bookings_tenant_code"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_studio_svc_bookings_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_studio_svc_bookings_tenant_pkg",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            [
                "studio_service_package_versions.tenant_id",
                "studio_service_package_versions.id",
            ],
            name="fk_studio_svc_bookings_tenant_pkg_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_rental_order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_studio_svc_bookings_tenant_rental_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'in_production', 'completed', 'cancelled')",
            name="ck_studio_svc_bookings_status",
        ),
        sa.CheckConstraint(
            "operational_completion_status IN ('pending', 'completed')",
            name="ck_studio_svc_bookings_op_status",
        ),
        sa.CheckConstraint(
            "financial_settlement_status IN ('unbilled_reference_only', 'pending_settlement')",
            name="ck_studio_svc_bookings_fin_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_studio_svc_bookings_version_pos"),
    )
    op.create_index(
        "ix_studio_svc_bookings_tenant_status",
        "studio_service_bookings",
        ["tenant_id", "status"],
    )

    op.create_table(
        "studio_service_booking_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("service_booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("studio_booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_sequence", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "rescheduled_from_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("studio_service_booking_sessions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "studio_booking_id",
            name="uq_studio_svc_sessions_tenant_booking",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_studio_svc_sessions_tenant_svc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "studio_booking_id"],
            ["studio_bookings.tenant_id", "studio_bookings.id"],
            name="fk_studio_svc_sessions_tenant_studio_booking",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("session_sequence >= 1", name="ck_studio_svc_sessions_seq_pos"),
    )
    op.create_index(
        "ix_studio_svc_sessions_tenant_svc",
        "studio_service_booking_sessions",
        ["tenant_id", "service_booking_id"],
    )

    op.create_table(
        "studio_service_idempotency_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("response_status_code", sa.Integer(), nullable=False),
        sa.Column("response_body_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_studio_svc_idem_tenant_op_key",
        ),
    )


def downgrade() -> None:
    op.drop_table("studio_service_idempotency_records")
    op.drop_index("ix_studio_svc_sessions_tenant_svc", table_name="studio_service_booking_sessions")
    op.drop_table("studio_service_booking_sessions")
    op.drop_index("ix_studio_svc_bookings_tenant_status", table_name="studio_service_bookings")
    op.drop_table("studio_service_bookings")
