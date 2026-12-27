"""Phase 2-C physical custody events, canonical operational blocks, and incidents.

Revision ID: 20261227_0007
Revises: 20261227_0006
Create Date: 2026-12-27 02:45:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0007"
down_revision: str | Sequence[str] | None = "20261227_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_PERMISSIONS: list[tuple[str, str]] = [
    (
        "rental.custody:manage",
        "Manage physical asset handover, return, cleaning, and maintenance transitions.",
    ),
    ("rental.incident:read", "View operational rental incidents and booking impacts."),
    ("rental.incident:write", "Report late return, damage, loss, or maintenance issues."),
    ("rental.incident:resolve", "Resolve operational rental incidents with audit reason."),
]

_NEW_ROLE_MAPPINGS: dict[str, list[str]] = {
    "owner": [
        "rental.custody:manage",
        "rental.incident:read",
        "rental.incident:write",
        "rental.incident:resolve",
    ],
    "manager": [
        "rental.custody:manage",
        "rental.incident:read",
        "rental.incident:write",
        "rental.incident:resolve",
    ],
    "staff": [
        "rental.custody:manage",
        "rental.incident:read",
        "rental.incident:write",
    ],
    "cashier": [
        "rental.incident:read",
    ],
}


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_asset_reservations_tenant_id_id",
        "asset_reservations",
        ["tenant_id", "id"],
    )

    op.create_table(
        "asset_custody_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("reservation_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("from_custody_status", sa.String(length=20), nullable=False),
        sa.Column("to_custody_status", sa.String(length=20), nullable=False),
        sa.Column("from_lifecycle_status", sa.String(length=20), nullable=False),
        sa.Column("to_lifecycle_status", sa.String(length=20), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_custody_events_tenant_asset",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_asset_custody_events_tenant_order",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_asset_custody_events_tenant_reservation",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_asset_custody_events_actor_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_asset_custody_events"),
    )
    op.create_index(
        "ix_asset_custody_events_tenant_asset",
        "asset_custody_events",
        ["tenant_id", "asset_id", "occurred_at"],
    )

    op.create_table(
        "asset_operational_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("source_reservation_id", sa.Uuid(), nullable=True),
        sa.Column("block_type", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("ends_at > starts_at", name="valid_range"),
        sa.CheckConstraint("block_type IN ('cleaning', 'maintenance')", name="block_type"),
        sa.CheckConstraint("status IN ('active', 'completed', 'cancelled')", name="status"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_asset_blocks_tenant_asset",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_asset_blocks_tenant_source_reservation",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_asset_blocks_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_asset_operational_blocks"),
    )
    op.create_index(
        "uq_asset_blocks_active_cleaning_source",
        "asset_operational_blocks",
        ["tenant_id", "source_reservation_id"],
        unique=True,
        postgresql_where=sa.text(
            "block_type = 'cleaning' AND status = 'active' AND source_reservation_id IS NOT NULL"
        ),
    )
    op.create_index(
        "ix_asset_blocks_tenant_asset",
        "asset_operational_blocks",
        ["tenant_id", "asset_id", "starts_at", "ends_at"],
    )
    # Prevent contradictory overlapping active cleaning blocks for the same asset.
    # Maintenance blocks are intentionally NOT excluded so physical damage/repair is never hidden.
    op.execute(
        """
        ALTER TABLE asset_operational_blocks
        ADD CONSTRAINT excl_asset_blocks_no_overlapping_cleaning
        EXCLUDE USING gist (
            tenant_id WITH =,
            asset_id WITH =,
            tstzrange(starts_at, ends_at, '[)') WITH &&
        )
        WHERE (block_type = 'cleaning' AND status = 'active');
        """
    )

    op.create_table(
        "rental_incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("reservation_id", sa.Uuid(), nullable=True),
        sa.Column("incident_type", sa.String(length=30), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'open'"),
        ),
        sa.Column(
            "severity",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reported_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "reported_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("resolved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("resolution_reason", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "incident_type IN ('late_return', 'damage', 'lost_asset', 'maintenance_conflict')",
            name="incident_type",
        ),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="status"),
        sa.CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="severity"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["rental_assets.tenant_id", "rental_assets.id"],
            name="fk_rental_incidents_tenant_asset",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_incidents_tenant_order",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_rental_incidents_tenant_reservation",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reported_by_user_id"],
            ["users.id"],
            name="fk_rental_incidents_reported_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_user_id"],
            ["users.id"],
            name="fk_rental_incidents_resolved_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_incidents"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_incidents_tenant_id_id"),
    )
    op.create_index(
        "ix_rental_incidents_tenant_asset_status",
        "rental_incidents",
        ["tenant_id", "asset_id", "status"],
    )

    op.create_table(
        "rental_incident_affected_reservations",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("reservation_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["rental_incidents.tenant_id", "rental_incidents.id"],
            name="fk_incident_affected_res_incident",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["asset_reservations.tenant_id", "asset_reservations.id"],
            name="fk_incident_affected_res_reservation",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            "incident_id",
            "reservation_id",
            name="pk_rental_incident_affected_reservations",
        ),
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

    perm_ids = {
        code: uuid5(NAMESPACE_URL, f"studioflow:perm:{code}") for code, _ in _NEW_PERMISSIONS
    }
    role_ids = {
        role_code: uuid5(NAMESPACE_URL, f"studioflow:role:{role_code}")
        for role_code in _NEW_ROLE_MAPPINGS
    }

    op.bulk_insert(
        permissions_table,
        [{"id": perm_ids[code], "code": code, "description": desc} for code, desc in _NEW_PERMISSIONS],
    )
    op.bulk_insert(
        role_permissions_table,
        [
            {"role_id": role_ids[role_code], "permission_id": perm_ids[perm_code]}
            for role_code, perms in _NEW_ROLE_MAPPINGS.items()
            for perm_code in perms
        ],
    )


def downgrade() -> None:
    perm_codes = [code for code, _ in _NEW_PERMISSIONS]
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code = ANY(:codes))"
        ),
        {"codes": perm_codes},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"),
        {"codes": perm_codes},
    )

    op.drop_table("rental_incident_affected_reservations")
    op.drop_index("ix_rental_incidents_tenant_asset_status", table_name="rental_incidents")
    op.drop_table("rental_incidents")

    op.execute(
        "ALTER TABLE asset_operational_blocks "
        "DROP CONSTRAINT IF EXISTS excl_asset_blocks_no_overlapping_cleaning;"
    )
    op.drop_index("ix_asset_blocks_tenant_asset", table_name="asset_operational_blocks")
    op.drop_index(
        "uq_asset_blocks_active_cleaning_source", table_name="asset_operational_blocks"
    )
    op.drop_table("asset_operational_blocks")

    op.drop_index("ix_asset_custody_events_tenant_asset", table_name="asset_custody_events")
    op.drop_table("asset_custody_events")

    op.drop_constraint(
        "uq_asset_reservations_tenant_id_id", "asset_reservations", type_="unique"
    )
