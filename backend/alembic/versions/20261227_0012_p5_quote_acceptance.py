"""Phase 5-A immutable order quotes and customer terms acceptance tables.

Revision ID: 20261227_0012
Revises: 20261227_0011
Create Date: 2026-12-27 04:20:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0012"
down_revision: str | Sequence[str] | None = "20261227_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rental_order_quotes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version_id", sa.Uuid(), nullable=False),
        sa.Column("quote_version", sa.Integer(), nullable=False),
        sa.Column("order_version_snapshot", sa.Integer(), nullable=False),
        sa.Column("quote_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("billable_units", sa.Integer(), nullable=False),
        sa.Column("rental_charge_vnd", sa.BigInteger(), nullable=False),
        sa.Column("reservation_deposit_vnd", sa.BigInteger(), nullable=False),
        sa.Column("rental_prepayment_vnd", sa.BigInteger(), nullable=False),
        sa.Column("remaining_rental_balance_vnd", sa.BigInteger(), nullable=False),
        sa.Column("refundable_security_deposit_vnd", sa.BigInteger(), nullable=False),
        sa.Column("total_due_before_handover_vnd", sa.BigInteger(), nullable=False),
        sa.Column(
            "quote_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("quote_version >= 1", name="ck_roq_positive_quote_version"),
        sa.CheckConstraint(
            "order_version_snapshot >= 1", name="ck_roq_positive_order_version_snapshot"
        ),
        sa.CheckConstraint(
            "status IN ('active', 'accepted', 'superseded', 'expired')",
            name="ck_roq_status",
        ),
        sa.CheckConstraint("billable_units >= 1", name="ck_roq_positive_billable_units"),
        sa.CheckConstraint("rental_charge_vnd >= 0", name="ck_roq_non_neg_rental_charge"),
        sa.CheckConstraint("reservation_deposit_vnd >= 0", name="ck_roq_non_neg_res_deposit"),
        sa.CheckConstraint("rental_prepayment_vnd >= 0", name="ck_roq_non_neg_prepayment"),
        sa.CheckConstraint(
            "remaining_rental_balance_vnd >= 0", name="ck_roq_non_neg_rem_balance"
        ),
        sa.CheckConstraint(
            "refundable_security_deposit_vnd >= 0", name="ck_roq_non_neg_sec_deposit"
        ),
        sa.CheckConstraint(
            "total_due_before_handover_vnd >= 0", name="ck_roq_non_neg_total_due"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_rental_order_quotes_tenant_order",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_version_id"],
            ["rental_policy_versions.tenant_id", "rental_policy_versions.id"],
            name="fk_rental_order_quotes_tenant_policy_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_rental_order_quotes_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_order_quotes"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_rental_order_quotes_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "order_id",
            "quote_version",
            name="uq_rental_order_quotes_order_version",
        ),
    )
    op.create_index(
        "ix_rental_order_quotes_tenant_order",
        "rental_order_quotes",
        ["tenant_id", "order_id", "quote_version"],
    )

    op.create_table(
        "rental_quote_acceptances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("quote_id", sa.Uuid(), nullable=False),
        sa.Column("accepted_policy_version_id", sa.Uuid(), nullable=False),
        sa.Column("accepted_by_customer_name", sa.String(length=255), nullable=False),
        sa.Column("acceptance_method", sa.String(length=40), nullable=False),
        sa.Column("evidence_reference", sa.String(length=500), nullable=False),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "payment_received_claimed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.CheckConstraint(
            "acceptance_method IN ('in_studio_signature', 'zalo_confirmed', "
            "'sms_otp_record', 'email_confirmation', 'staff_witnessed_verbal')",
            name="ck_rqa_acceptance_method",
        ),
        sa.CheckConstraint("payment_received_claimed = false", name="ck_rqa_no_payment_claimed"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_quote_acceptances_tenant_order",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["rental_order_quotes.tenant_id", "rental_order_quotes.id"],
            name="fk_quote_acceptances_tenant_quote",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "accepted_policy_version_id"],
            ["rental_policy_versions.tenant_id", "rental_policy_versions.id"],
            name="fk_quote_acceptances_tenant_policy_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["users.id"],
            name="fk_quote_acceptances_recorded_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rental_quote_acceptances"),
        sa.UniqueConstraint("tenant_id", "quote_id", name="uq_rental_quote_acceptances_quote"),
    )
    op.create_index(
        "ix_rental_quote_acceptances_tenant_order",
        "rental_quote_acceptances",
        ["tenant_id", "order_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rental_quote_acceptances_tenant_order", table_name="rental_quote_acceptances"
    )
    op.drop_table("rental_quote_acceptances")
    op.drop_index("ix_rental_order_quotes_tenant_order", table_name="rental_order_quotes")
    op.drop_table("rental_order_quotes")
