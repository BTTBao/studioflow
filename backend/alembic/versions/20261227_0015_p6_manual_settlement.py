"""Phase 6-B: Controlled manual settlement (receipts, refund workflow, proposed charges).

Revision ID: 20261227_0015
Revises: 20261227_0014
Create Date: 2026-12-27 12:15:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0015"
down_revision: str | None = "20261227_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "financial_manual_receipts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("payment_method", sa.String(length=20), nullable=False),
        sa.Column("evidence_reference", sa.String(length=500), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=40),
            server_default=sa.text("'manually_recorded_unverified'"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('reservation_deposit', 'rental_prepayment', 'security_deposit')",
            name="ck_fin_receipts_category",
        ),
        sa.CheckConstraint("amount_vnd > 0", name="ck_fin_receipts_pos_amount"),
        sa.CheckConstraint(
            "payment_method IN ('cash', 'bank_transfer')",
            name="ck_fin_receipts_payment_method",
        ),
        sa.CheckConstraint(
            "verification_status = 'manually_recorded_unverified'",
            name="ck_fin_receipts_unverified_only",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_receipts_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_receipts_tenant_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["users.id"],
            name="fk_fin_receipts_recorded_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_manual_receipts"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fin_receipts_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "journal_entry_id",
            name="uq_fin_receipts_tenant_entry",
        ),
    )
    op.create_index(
        "ix_fin_receipts_tenant_order",
        "financial_manual_receipts",
        ["tenant_id", "order_id", "recorded_at"],
    )

    op.create_table(
        "financial_refund_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("deposit_category", sa.String(length=40), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'requested'"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_notes", sa.Text(), nullable=True),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_method", sa.String(length=20), nullable=True),
        sa.Column("evidence_reference", sa.String(length=500), nullable=True),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "deposit_category IN ('reservation_deposit', 'rental_prepayment', 'security_deposit')",
            name="ck_fin_refunds_category",
        ),
        sa.CheckConstraint("amount_vnd > 0", name="ck_fin_refunds_pos_amount"),
        sa.CheckConstraint(
            "status IN ('requested', 'approved', 'rejected', 'recorded_as_refunded')",
            name="ck_fin_refunds_status",
        ),
        sa.CheckConstraint(
            "payment_method IS NULL OR payment_method IN ('cash', 'bank_transfer')",
            name="ck_fin_refunds_payment_method",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_refunds_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_refunds_tenant_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name="fk_fin_refunds_requested_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_user_id"],
            ["users.id"],
            name="fk_fin_refunds_decided_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["users.id"],
            name="fk_fin_refunds_recorded_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_refund_requests"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fin_refunds_tenant_id_id"),
    )
    op.create_index(
        "uq_fin_refunds_tenant_entry",
        "financial_refund_requests",
        ["tenant_id", "journal_entry_id"],
        unique=True,
        postgresql_where=sa.text("journal_entry_id IS NOT NULL"),
    )
    op.create_index(
        "ix_fin_refunds_tenant_order_status",
        "financial_refund_requests",
        ["tenant_id", "order_id", "status"],
    )

    op.create_table(
        "financial_proposed_charges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("charge_type", sa.String(length=30), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'proposed'"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence_reference", sa.String(length=500), nullable=True),
        sa.Column("proposed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "proposed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_notes", sa.Text(), nullable=True),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "charge_type IN ('damage_charge', 'late_charge')",
            name="ck_fin_charges_type",
        ),
        sa.CheckConstraint("amount_vnd > 0", name="ck_fin_charges_pos_amount"),
        sa.CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected')",
            name="ck_fin_charges_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_charges_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["rental_incidents.tenant_id", "rental_incidents.id"],
            name="fk_fin_charges_tenant_incident",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_charges_tenant_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by_user_id"],
            ["users.id"],
            name="fk_fin_charges_proposed_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_user_id"],
            ["users.id"],
            name="fk_fin_charges_decided_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_proposed_charges"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fin_charges_tenant_id_id"),
    )
    op.create_index(
        "uq_fin_charges_tenant_entry",
        "financial_proposed_charges",
        ["tenant_id", "journal_entry_id"],
        unique=True,
        postgresql_where=sa.text("journal_entry_id IS NOT NULL"),
    )
    op.create_index(
        "ix_fin_charges_tenant_order_status",
        "financial_proposed_charges",
        ["tenant_id", "order_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_fin_charges_tenant_order_status", table_name="financial_proposed_charges")
    op.drop_index("uq_fin_charges_tenant_entry", table_name="financial_proposed_charges")
    op.drop_table("financial_proposed_charges")

    op.drop_index("ix_fin_refunds_tenant_order_status", table_name="financial_refund_requests")
    op.drop_index("uq_fin_refunds_tenant_entry", table_name="financial_refund_requests")
    op.drop_table("financial_refund_requests")

    op.drop_index("ix_fin_receipts_tenant_order", table_name="financial_manual_receipts")
    op.drop_table("financial_manual_receipts")
