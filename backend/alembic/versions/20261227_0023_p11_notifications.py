"""Phase 11-A: Notification Outbox, Deliveries, Templates, Preferences, and P11 RBAC permissions.

Revision ID: 20261227_0023
Revises: 20261227_0022
Create Date: 2026-12-27 19:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0023"
down_revision: str | None = "20261227_0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_P11_PERMISSIONS: list[tuple[str, str]] = [
    (
        "notification:read",
        "View tenant-scoped in-app notifications and unread state.",
    ),
    (
        "notification:manage",
        "Manage tenant notification preferences, inspect delivery failures, and resend.",
    ),
    (
        "analytics:read",
        "View tenant-scoped studio operations analytics, utilization, and workload dashboards.",
    ),
]

_P11_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": ["notification:read", "notification:manage", "analytics:read"],
    "manager": ["notification:read", "notification:manage", "analytics:read"],
    "staff": ["notification:read"],
    "cashier": ["notification:read"],
}


def upgrade() -> None:
    # 1. notification_templates
    op.create_table(
        "notification_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("subject_template", sa.String(length=200), nullable=False),
        sa.Column("body_template", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        sa.UniqueConstraint(
            "tenant_id",
            "event_type",
            "channel",
            name="uq_notif_templates_tenant_evt_channel",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'mock_email', 'smtp_email')",
            name="ck_notif_templates_channel",
        ),
    )

    # 2. tenant_notification_preferences
    op.create_table(
        "tenant_notification_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "event_type",
            name="uq_tenant_notif_prefs_tenant_evt",
        ),
    )

    # 3. notification_outbox_events
    op.create_table(
        "notification_outbox_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=160), nullable=False),
        sa.Column("source_entity_type", sa.String(length=64), nullable=False),
        sa.Column("source_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "recipient_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("recipient_label", sa.String(length=160), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_notif_outbox_tenant_id"),
        sa.UniqueConstraint("tenant_id", "dedupe_key", name="uq_notif_outbox_tenant_dedupe"),
        sa.CheckConstraint(
            "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
            "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
            "'photo_album_access_link_issued', 'photo_album_access_expiring', "
            "'photo_delivery_completed', 'rental_return_overdue')",
            name="ck_notif_outbox_event_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'processed', 'failed_retryable', 'dead_letter')",
            name="ck_notif_outbox_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0 AND max_attempts >= 1",
            name="ck_notif_outbox_attempts",
        ),
    )
    op.create_index(
        "ix_notif_outbox_tenant_status_next",
        "notification_outbox_events",
        ["tenant_id", "status", "next_attempt_at"],
    )

    # 4. notification_deliveries
    op.create_table(
        "notification_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("outbox_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column(
            "recipient_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("subject", sa.String(length=240), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("provider_message_id", sa.String(length=160), nullable=True),
        sa.Column("idempotency_key", sa.String(length=180), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("sanitized_error", sa.Text(), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_notif_deliveries_tenant_idem",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "outbox_event_id"],
            ["notification_outbox_events.tenant_id", "notification_outbox_events.id"],
            name="fk_notif_deliveries_tenant_outbox",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'mock_email', 'smtp_email')",
            name="ck_notif_deliveries_channel",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'dead_letter')",
            name="ck_notif_deliveries_status",
        ),
    )
    op.create_index(
        "ix_notif_deliveries_tenant_channel_read",
        "notification_deliveries",
        ["tenant_id", "channel", "is_read"],
    )

    # 5. Seed P11 RBAC permissions & role grants
    conn = op.get_bind()
    for code, desc in _P11_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perm_codes in _P11_ROLE_GRANTS.items():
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
    perm_codes = [p[0] for p in _P11_PERMISSIONS]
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
    op.drop_index("ix_notif_deliveries_tenant_channel_read", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")
    op.drop_index("ix_notif_outbox_tenant_status_next", table_name="notification_outbox_events")
    op.drop_table("notification_outbox_events")
    op.drop_table("tenant_notification_preferences")
    op.drop_table("notification_templates")
