"""Batch C3: Customer journey access grants, audit events, customer prep notes & RBAC.

Revision ID: 20261228_0029
Revises: 20261228_0028
Create Date: 2026-12-28 21:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0029"
down_revision: str | None = "20261228_0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_C3_PERMISSIONS: list[tuple[str, str]] = [
    (
        "customer_journey:read",
        "View customer journey portal access links and status for tenant service bookings.",
    ),
    (
        "customer_journey:manage",
        "Issue, replace, and revoke booking-scoped customer journey portal access links.",
    ),
]

_C3_ROLE_GRANTS: dict[str, list[str]] = {
    "owner": ["customer_journey:read", "customer_journey:manage"],
    "manager": ["customer_journey:read", "customer_journey:manage"],
    "staff": ["customer_journey:read"],
}


def upgrade() -> None:
    op.add_column(
        "studio_service_bookings",
        sa.Column("customer_preparation_notes", sa.Text(), nullable=True),
    )

    op.create_table(
        "customer_journey_access_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("service_booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("label", sa.String(120), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "replaced_by_grant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_journey_access_grants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "authorized_album_grant_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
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
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cust_journey_grants_tenant_id"),
        sa.UniqueConstraint("token_hash", name="uq_cust_journey_grants_token_hash"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_cust_journey_grants_tenant_booking",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "authorized_album_grant_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_cust_journey_grants_tenant_album_grant",
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "ix_cust_journey_grants_tenant_booking",
        "customer_journey_access_grants",
        ["tenant_id", "service_booking_id", "created_at"],
    )

    op.create_table(
        "customer_journey_access_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("service_booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("grant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("client_ip_hash", sa.String(64), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_cust_journey_events_tenant_booking",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["customer_journey_access_grants.tenant_id", "customer_journey_access_grants.id"],
            name="fk_cust_journey_events_tenant_grant",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "event_type IN ('grant_issued', 'grant_replaced', 'grant_revoked', "
            "'album_access_authorized', 'album_access_revoked', "
            "'session_exchanged', 'journey_viewed', 'album_bridge_issued', 'access_denied')",
            name="ck_cust_journey_events_type",
        ),
        sa.CheckConstraint(
            "actor_type IN ('staff', 'customer')",
            name="ck_cust_journey_events_actor",
        ),
    )
    op.create_index(
        "ix_cust_journey_events_tenant_booking",
        "customer_journey_access_events",
        ["tenant_id", "service_booking_id", "occurred_at"],
    )

    conn = op.get_bind()
    for code, desc in _C3_PERMISSIONS:
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "desc": desc},
        )
    for role_code, perm_codes in _C3_ROLE_GRANTS.items():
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
    perm_codes = [c for c, _ in _C3_PERMISSIONS]
    conn.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN ("
            "SELECT id FROM permissions WHERE code = ANY(:codes))"
        ),
        {"codes": perm_codes},
    )
    conn.execute(
        sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"),
        {"codes": perm_codes},
    )

    op.drop_index(
        "ix_cust_journey_events_tenant_booking",
        table_name="customer_journey_access_events",
    )
    op.drop_table("customer_journey_access_events")

    op.drop_index(
        "ix_cust_journey_grants_tenant_booking",
        table_name="customer_journey_access_grants",
    )
    op.drop_table("customer_journey_access_grants")

    op.drop_column("studio_service_bookings", "customer_preparation_notes")
