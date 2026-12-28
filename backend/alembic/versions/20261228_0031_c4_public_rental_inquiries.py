"""Batch C4 Branch B: Public DressRent rental inquiries, items, notification type & RBAC.

Revision ID: 20261228_0031
Revises: 20261228_0030
Create Date: 2026-12-28 23:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0031"
down_revision: str | None = "20261228_0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_C4_PERMISSIONS: list[tuple[str, str]] = [
    (
        "rental.inquiry:read",
        "View incoming public DressRent costume rental inquiries.",
    ),
    (
        "rental.inquiry:manage",
        "Update, assign, reject, and convert DressRent rental inquiries to draft orders.",
    ),
]

_C4_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": ["rental.inquiry:read", "rental.inquiry:manage"],
    "manager": ["rental.inquiry:read", "rental.inquiry:manage"],
    "staff": ["rental.inquiry:read", "rental.inquiry:manage"],
}

_OLD_NOTIF_EVENT_CHECK = (
    "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
    "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
    "'photo_album_access_link_issued', 'photo_album_access_expiring', "
    "'photo_delivery_completed', 'rental_return_overdue', "
    "'public_booking_inquiry_received')"
)

_NEW_NOTIF_EVENT_CHECK = (
    "event_type IN ('studio_booking_confirmed', 'studio_booking_rescheduled', "
    "'studio_booking_cancelled', 'photo_production_ready_for_delivery', "
    "'photo_album_access_link_issued', 'photo_album_access_expiring', "
    "'photo_delivery_completed', 'rental_return_overdue', "
    "'public_booking_inquiry_received', 'public_rental_inquiry_received')"
)


def upgrade() -> None:
    op.create_table(
        "public_rental_inquiries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("inquiry_code", sa.String(32), nullable=False),
        sa.Column("customer_name", sa.String(160), nullable=False),
        sa.Column("customer_phone", sa.String(40), nullable=False),
        sa.Column("customer_phone_normalized", sa.String(40), nullable=False),
        sa.Column("customer_email", sa.String(254), nullable=True),
        sa.Column("requested_start_date", sa.Date(), nullable=False),
        sa.Column("requested_end_date", sa.Date(), nullable=False),
        sa.Column("customer_notes", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(20),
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
        sa.Column("rejection_reason", sa.String(300), nullable=True),
        sa.Column("linked_customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("linked_rental_order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("request_fingerprint", sa.String(64), nullable=True),
        sa.Column("dedupe_hash", sa.String(64), nullable=False),
        sa.Column("conversion_idempotency_key", sa.String(128), nullable=True),
        sa.Column("conversion_fingerprint", sa.String(64), nullable=True),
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
        sa.UniqueConstraint("tenant_id", "id", name="uq_pub_rental_inquiries_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "inquiry_code", name="uq_pub_rental_inquiries_tenant_code"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_pub_rental_inquiries_tenant_customer",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_rental_order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_pub_rental_inquiries_tenant_order",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "requested_end_date >= requested_start_date",
            name="ck_pub_rental_inquiries_date_range",
        ),
        sa.CheckConstraint(
            "status IN ('new', 'contacting', 'converted', 'rejected', 'cancelled')",
            name="ck_pub_rental_inquiries_status",
        ),
        sa.CheckConstraint(
            "version >= 1",
            name="ck_pub_rental_inquiries_version_pos",
        ),
    )
    op.create_index(
        "ix_pub_rental_inquiries_tenant_status_created",
        "public_rental_inquiries",
        ["tenant_id", "status", "created_at"],
    )
    op.create_index(
        "ix_pub_rental_inquiries_tenant_dedupe",
        "public_rental_inquiries",
        ["tenant_id", "dedupe_hash", "created_at"],
    )
    op.create_index(
        "uq_pub_rental_inquiries_tenant_idem",
        "public_rental_inquiries",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "public_rental_inquiry_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("inquiry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("costume_listing_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("public_slug_snapshot", sa.String(80), nullable=False),
        sa.Column("product_name_snapshot", sa.String(200), nullable=False),
        sa.Column("preferred_size_label", sa.String(50), nullable=True),
        sa.Column("preferred_color", sa.String(80), nullable=True),
        sa.Column(
            "quantity",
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
        sa.ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["public_rental_inquiries.tenant_id", "public_rental_inquiries.id"],
            name="fk_pub_rental_inquiry_items_tenant_inq",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "costume_listing_id"],
            ["public_costume_listings.tenant_id", "public_costume_listings.id"],
            name="fk_pub_rental_inquiry_items_tenant_listing",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["rental_products.tenant_id", "rental_products.id"],
            name="fk_pub_rental_inquiry_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "quantity >= 1 AND quantity <= 5",
            name="ck_pub_rental_inquiry_items_qty",
        ),
    )
    op.create_index(
        "ix_pub_rental_inquiry_items_tenant_inq",
        "public_rental_inquiry_items",
        ["tenant_id", "inquiry_id"],
    )

    # Extend notification_outbox_events event_type check constraint
    op.drop_constraint(
        "ck_notif_outbox_event_type", "notification_outbox_events", type_="check"
    )
    op.create_check_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        _NEW_NOTIF_EVENT_CHECK,
    )

    conn = op.get_bind()
    for code, desc in _C4_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perms in _C4_ROLE_GRANTS.items():
        for perm_code in perms:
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
    for code, _ in _C4_PERMISSIONS:
        conn.execute(
            sa.text(
                "DELETE FROM role_permissions "
                "WHERE permission_id IN (SELECT id FROM permissions WHERE code = :code)"
            ),
            {"code": code},
        )
        conn.execute(
            sa.text("DELETE FROM permissions WHERE code = :code"),
            {"code": code},
        )

    conn.execute(
        sa.text(
            "DELETE FROM notification_deliveries WHERE outbox_event_id IN ("
            "SELECT id FROM notification_outbox_events "
            "WHERE event_type = 'public_rental_inquiry_received')"
        )
    )
    conn.execute(
        sa.text(
            "DELETE FROM notification_outbox_events "
            "WHERE event_type = 'public_rental_inquiry_received'"
        )
    )
    op.drop_constraint(
        "ck_notif_outbox_event_type", "notification_outbox_events", type_="check"
    )
    op.create_check_constraint(
        "ck_notif_outbox_event_type",
        "notification_outbox_events",
        _OLD_NOTIF_EVENT_CHECK,
    )

    op.drop_index(
        "ix_pub_rental_inquiry_items_tenant_inq",
        table_name="public_rental_inquiry_items",
    )
    op.drop_table("public_rental_inquiry_items")

    op.drop_index(
        "uq_pub_rental_inquiries_tenant_idem",
        table_name="public_rental_inquiries",
    )
    op.drop_index(
        "ix_pub_rental_inquiries_tenant_dedupe",
        table_name="public_rental_inquiries",
    )
    op.drop_index(
        "ix_pub_rental_inquiries_tenant_status_created",
        table_name="public_rental_inquiries",
    )
    op.drop_table("public_rental_inquiries")
