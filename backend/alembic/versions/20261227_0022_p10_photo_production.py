"""Phase 10-C: Photo Production Workflow jobs, tasks, and append-only audit events.

Revision ID: 20261227_0022
Revises: 20261227_0021
Create Date: 2026-12-27 19:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0022"
down_revision: str | None = "20261227_0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "photo_production_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("service_booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "assigned_staff_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("photo_album_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=28),
            nullable=False,
            server_default=sa.text("'not_started'"),
        ),
        sa.Column("required_edited_photos_count", sa.Integer(), nullable=False),
        sa.Column("required_delivered_photos_count", sa.Integer(), nullable=False),
        sa.Column(
            "edited_photos_completed_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("delivery_notes", sa.Text(), nullable=True),
        sa.Column(
            "delivered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_photo_prod_jobs_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "service_booking_id",
            name="uq_photo_prod_jobs_tenant_svc_booking",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_photo_prod_jobs_tenant_svc_booking",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_photo_prod_jobs_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "photo_album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_prod_jobs_tenant_album",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('not_started', 'in_progress', 'ready_for_review', "
            "'ready_for_delivery', 'delivered')",
            name="ck_photo_prod_jobs_status",
        ),
        sa.CheckConstraint(
            "required_edited_photos_count >= 0 AND required_delivered_photos_count >= 0 "
            "AND edited_photos_completed_count >= 0",
            name="ck_photo_prod_jobs_counts_nonneg",
        ),
        sa.CheckConstraint("version >= 1", name="ck_photo_prod_jobs_version_pos"),
    )
    op.create_index(
        "ix_photo_prod_jobs_tenant_status",
        "photo_production_jobs",
        ["tenant_id", "status"],
    )

    op.create_table(
        "photo_production_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'todo'"),
        ),
        sa.Column(
            "assigned_staff_user_id",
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
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["photo_production_jobs.tenant_id", "photo_production_jobs.id"],
            name="fk_photo_prod_tasks_tenant_job",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "task_type IN ('culling', 'retouching', 'color_grading', 'qa_review', "
            "'delivery_prep', 'revision')",
            name="ck_photo_prod_tasks_type",
        ),
        sa.CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')",
            name="ck_photo_prod_tasks_status",
        ),
    )
    op.create_index(
        "ix_photo_prod_tasks_tenant_job",
        "photo_production_tasks",
        ["tenant_id", "job_id"],
    )

    op.create_table(
        "photo_production_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("from_status", sa.String(length=28), nullable=True),
        sa.Column("to_status", sa.String(length=28), nullable=True),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["photo_production_jobs.tenant_id", "photo_production_jobs.id"],
            name="fk_photo_prod_events_tenant_job",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_photo_prod_events_tenant_job",
        "photo_production_events",
        ["tenant_id", "job_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_photo_prod_events_tenant_job", table_name="photo_production_events")
    op.drop_table("photo_production_events")
    op.drop_index("ix_photo_prod_tasks_tenant_job", table_name="photo_production_tasks")
    op.drop_table("photo_production_tasks")
    op.drop_index("ix_photo_prod_jobs_tenant_status", table_name="photo_production_jobs")
    op.drop_table("photo_production_jobs")
