"""Phase 4-C tenant-specific versioned rental policies, order snapshot FK, and RBAC permission.

Revision ID: 20261227_0011
Revises: 20261227_0010
Create Date: 2026-12-27 03:55:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0011"
down_revision: str | Sequence[str] | None = "20261227_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERM_CODE = "rental.policy:manage"
_PERM_DESC = "Create, edit, and publish tenant-specific rental policy versions."


def upgrade() -> None:
    op.create_table(
        "rental_policies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "code",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'default'"),
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_rental_policies_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_rental_policies_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_policies"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_policies_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_rental_policies_tenant_code"),
    )

    op.create_table(
        "rental_policy_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("pricing_mode", sa.String(length=20), nullable=False),
        sa.Column("duration_rounding_rule", sa.String(length=30), nullable=False),
        sa.Column(
            "session_duration_hours",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("4"),
        ),
        sa.Column(
            "studio_timezone",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'Asia/Ho_Chi_Minh'"),
        ),
        sa.Column("reservation_deposit_mode", sa.String(length=20), nullable=False),
        sa.Column("reservation_deposit_fixed_vnd", sa.BigInteger(), nullable=True),
        sa.Column("reservation_deposit_percent", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("security_deposit_mode", sa.String(length=30), nullable=False),
        sa.Column("security_deposit_fixed_vnd", sa.BigInteger(), nullable=True),
        sa.Column("security_deposit_percent", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "rental_prepayment_mode",
            sa.String(length=30),
            nullable=False,
            server_default=sa.text("'full_at_handover'"),
        ),
        sa.Column("rental_prepayment_percent", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "cancellation_handling_mode",
            sa.String(length=30),
            nullable=False,
            server_default=sa.text("'manual_review'"),
        ),
        sa.Column("cancellation_policy_summary", sa.Text(), nullable=False),
        sa.Column(
            "late_return_handling_mode",
            sa.String(length=30),
            nullable=False,
            server_default=sa.text("'manual_decision'"),
        ),
        sa.Column(
            "late_return_grace_minutes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("30"),
        ),
        sa.Column("late_return_policy_summary", sa.Text(), nullable=False),
        sa.Column(
            "damage_handling_mode",
            sa.String(length=40),
            nullable=False,
            server_default=sa.text("'manual_inspection_charge'"),
        ),
        sa.Column("damage_policy_summary", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("published_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("version_number >= 1", name="ck_rpv_positive_version_number"),
        sa.CheckConstraint("status IN ('draft', 'published', 'retired')", name="ck_rpv_status"),
        sa.CheckConstraint(
            "pricing_mode IN ('per_day', 'per_session', 'per_hour')",
            name="ck_rpv_pricing_mode",
        ),
        sa.CheckConstraint(
            "duration_rounding_rule IN ('ceiling_24h_block', 'calendar_date_span', "
            "'session_block', 'ceiling_hour')",
            name="ck_rpv_duration_rounding_rule",
        ),
        sa.CheckConstraint(
            "session_duration_hours >= 1 AND session_duration_hours <= 24",
            name="ck_rpv_session_duration_hours",
        ),
        sa.CheckConstraint(
            "reservation_deposit_mode IN ('none', 'fixed', 'percentage')",
            name="ck_rpv_reservation_deposit_mode",
        ),
        sa.CheckConstraint(
            "reservation_deposit_fixed_vnd IS NULL OR reservation_deposit_fixed_vnd >= 0",
            name="ck_rpv_reservation_deposit_fixed_non_neg",
        ),
        sa.CheckConstraint(
            "reservation_deposit_percent IS NULL OR "
            "(reservation_deposit_percent >= 0 AND reservation_deposit_percent <= 100)",
            name="ck_rpv_reservation_deposit_percent_range",
        ),
        sa.CheckConstraint(
            "security_deposit_mode IN ('none', 'fixed', 'percentage_asset_value')",
            name="ck_rpv_security_deposit_mode",
        ),
        sa.CheckConstraint(
            "security_deposit_fixed_vnd IS NULL OR security_deposit_fixed_vnd >= 0",
            name="ck_rpv_security_deposit_fixed_non_neg",
        ),
        sa.CheckConstraint(
            "security_deposit_percent IS NULL OR "
            "(security_deposit_percent >= 0 AND security_deposit_percent <= 100)",
            name="ck_rpv_security_deposit_percent_range",
        ),
        sa.CheckConstraint(
            "rental_prepayment_mode IN ('none', 'full_at_handover', 'percentage')",
            name="ck_rpv_rental_prepayment_mode",
        ),
        sa.CheckConstraint(
            "rental_prepayment_percent IS NULL OR "
            "(rental_prepayment_percent >= 0 AND rental_prepayment_percent <= 100)",
            name="ck_rpv_rental_prepayment_percent_range",
        ),
        sa.CheckConstraint(
            "cancellation_handling_mode IN ('manual_review')",
            name="ck_rpv_cancellation_handling_mode",
        ),
        sa.CheckConstraint(
            "late_return_handling_mode IN ('manual_decision')",
            name="ck_rpv_late_return_handling_mode",
        ),
        sa.CheckConstraint(
            "late_return_grace_minutes >= 0 AND late_return_grace_minutes <= 1440",
            name="ck_rpv_late_return_grace_minutes",
        ),
        sa.CheckConstraint(
            "damage_handling_mode IN ('manual_inspection_charge')",
            name="ck_rpv_damage_handling_mode",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["rental_policies.tenant_id", "rental_policies.id"],
            name="fk_rental_policy_versions_tenant_policy",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_rental_policy_versions_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["published_by_user_id"],
            ["users.id"],
            name="fk_rental_policy_versions_published_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_policy_versions"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_policy_versions_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_id",
            "version_number",
            name="uq_rental_policy_versions_number",
        ),
    )
    op.create_index(
        "uq_rental_policy_versions_one_published_per_tenant",
        "rental_policy_versions",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("status = 'published'"),
    )
    op.create_index(
        "ix_rental_policy_versions_tenant_status",
        "rental_policy_versions",
        ["tenant_id", "status"],
    )

    op.add_column(
        "rental_orders",
        sa.Column("policy_version_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "rental_orders",
        sa.Column(
            "policy_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_rental_orders_tenant_policy_version",
        "rental_orders",
        "rental_policy_versions",
        ["tenant_id", "policy_version_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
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
    perm_id = uuid5(NAMESPACE_URL, f"studioflow:perm:{_PERM_CODE}")
    owner_role_id = uuid5(NAMESPACE_URL, "studioflow:role:owner")
    op.bulk_insert(
        permissions_table,
        [{"id": perm_id, "code": _PERM_CODE, "description": _PERM_DESC}],
    )
    op.bulk_insert(
        role_permissions_table,
        [{"role_id": owner_role_id, "permission_id": perm_id}],
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code = :code)"
        ),
        {"code": _PERM_CODE},
    )
    bind.execute(
        sa.text("DELETE FROM permissions WHERE code = :code"),
        {"code": _PERM_CODE},
    )

    op.drop_constraint(
        "fk_rental_orders_tenant_policy_version",
        "rental_orders",
        type_="foreignkey",
    )
    op.drop_column("rental_orders", "policy_snapshot_json")
    op.drop_column("rental_orders", "policy_version_id")

    op.drop_index("ix_rental_policy_versions_tenant_status", table_name="rental_policy_versions")
    op.drop_index(
        "uq_rental_policy_versions_one_published_per_tenant",
        table_name="rental_policy_versions",
    )
    op.drop_table("rental_policy_versions")
    op.drop_table("rental_policies")
