"""Phase 6-A: Append-only balanced double-entry financial ledger & finance RBAC permissions.

Revision ID: 20261227_0014
Revises: 20261227_0013
Create Date: 2026-12-27 11:45:00+00:00
"""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0014"
down_revision: str | None = "20261227_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FINANCE_PERMISSIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "finance.ledger:read",
        "View tenant-scoped financial ledger accounts, entries, and order summaries.",
        ("owner", "manager", "cashier"),
    ),
    (
        "finance.receipt:record",
        "Record manual cash or bank-transfer receipts in controlled non-production workflows.",
        ("owner", "manager", "cashier"),
    ),
    (
        "finance.refund:request",
        "Submit refund requests linked to refundable deposit or prepayment obligations.",
        ("owner", "manager", "staff", "cashier"),
    ),
    (
        "finance.refund:approve",
        "Approve or reject submitted refund requests.",
        ("owner", "manager"),
    ),
    (
        "finance.refund:record",
        "Record disbursement evidence for an approved refund request.",
        ("owner", "manager", "cashier"),
    ),
    (
        "finance.charge:propose",
        "Propose manual damage or late-return charges linked to operational incidents.",
        ("owner", "manager", "staff"),
    ),
    (
        "finance.charge:decide",
        "Approve or reject proposed damage or late-return charges.",
        ("owner", "manager"),
    ),
    (
        "finance.reversal:post",
        "Post append-only balancing reversal entries for erroneous ledger postings.",
        ("owner",),
    ),
    (
        "finance.settlement:finalize",
        "Finalize order financial settlement status from pending_settlement to settled.",
        ("owner", "manager"),
    ),
)


def upgrade() -> None:
    op.create_table(
        "financial_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("account_type", sa.String(length=24), nullable=False),
        sa.Column("normal_balance", sa.String(length=10), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "account_type IN ('asset', 'liability', 'revenue', 'contra_revenue')",
            name="ck_fin_accounts_type",
        ),
        sa.CheckConstraint(
            "normal_balance IN ('debit', 'credit')",
            name="ck_fin_accounts_normal_balance",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_financial_accounts_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_accounts"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_financial_accounts_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_financial_accounts_tenant_code"),
    )

    op.create_table(
        "financial_journal_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("entry_number", sa.String(length=80), nullable=False),
        sa.Column("operation_type", sa.String(length=64), nullable=False),
        sa.Column("business_reference", sa.String(length=200), nullable=False),
        sa.Column("verification_status", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'VND'"), nullable=False),
        sa.Column("total_debit_vnd", sa.BigInteger(), nullable=False),
        sa.Column("total_credit_vnd", sa.BigInteger(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("posted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "posted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "operation_type IN ("
            "'post_rental_charge', 'record_reservation_deposit_receipt', "
            "'record_rental_prepayment_receipt', 'record_security_deposit_receipt', "
            "'post_approved_damage_charge', 'post_approved_late_charge', "
            "'record_refund', 'post_reversal')",
            name="ck_fin_entries_operation_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ("
            "'internal_obligation', 'manually_recorded_unverified', 'verified_external')",
            name="ck_fin_entries_verification_status",
        ),
        sa.CheckConstraint("currency = 'VND'", name="ck_fin_entries_currency_vnd"),
        sa.CheckConstraint("total_debit_vnd > 0", name="ck_fin_entries_pos_debit"),
        sa.CheckConstraint("total_credit_vnd > 0", name="ck_fin_entries_pos_credit"),
        sa.CheckConstraint(
            "total_debit_vnd = total_credit_vnd",
            name="ck_fin_entries_balanced",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_fin_entries_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_entries_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["posted_by_user_id"],
            ["users.id"],
            name="fk_fin_entries_posted_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_journal_entries"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fin_entries_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "entry_number", name="uq_fin_entries_tenant_number"),
    )
    op.create_index(
        "ix_fin_entries_tenant_order_posted",
        "financial_journal_entries",
        ["tenant_id", "order_id", "posted_at"],
    )

    op.create_table(
        "financial_journal_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("line_index", sa.Integer(), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("financial_category", sa.String(length=40), nullable=False),
        sa.Column("memo", sa.Text(), nullable=True),
        sa.CheckConstraint("line_index >= 1", name="ck_fin_lines_line_index"),
        sa.CheckConstraint("direction IN ('debit', 'credit')", name="ck_fin_lines_direction"),
        sa.CheckConstraint("amount_vnd > 0", name="ck_fin_lines_positive_amount"),
        sa.CheckConstraint(
            "financial_category IN ("
            "'rental_charge', 'reservation_deposit', 'rental_prepayment', "
            "'security_deposit', 'damage_charge', 'late_charge', 'refund', 'reversal')",
            name="ck_fin_lines_category",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_lines_tenant_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["financial_accounts.tenant_id", "financial_accounts.id"],
            name="fk_fin_lines_tenant_account",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_lines_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_journal_lines"),
        sa.UniqueConstraint(
            "tenant_id",
            "journal_entry_id",
            "line_index",
            name="uq_fin_lines_entry_line_index",
        ),
    )
    op.create_index(
        "ix_fin_lines_tenant_order_category",
        "financial_journal_lines",
        ["tenant_id", "order_id", "financial_category"],
    )
    op.create_index(
        "ix_fin_lines_tenant_entry",
        "financial_journal_lines",
        ["tenant_id", "journal_entry_id"],
    )

    op.create_table(
        "financial_reversals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("original_entry_id", sa.Uuid(), nullable=False),
        sa.Column("reversal_entry_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "original_entry_id <> reversal_entry_id",
            name="ck_fin_reversals_distinct_entries",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "original_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_reversals_tenant_original",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reversal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_reversals_tenant_reversal",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_fin_reversals_actor_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_reversals"),
        sa.UniqueConstraint(
            "tenant_id",
            "original_entry_id",
            name="uq_fin_reversals_one_per_original",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "reversal_entry_id",
            name="uq_fin_reversals_one_per_reversal",
        ),
    )

    op.create_table(
        "financial_idempotency_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'processing'"),
            nullable=False,
        ),
        sa.Column("result_entry_id", sa.Uuid(), nullable=True),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_body_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'failed')",
            name="ck_fin_idem_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_fin_idem_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "result_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_idem_tenant_result_entry",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_fin_idem_actor_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_financial_idempotency_records"),
        sa.UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_fin_idem_tenant_op_key",
        ),
    )
    op.create_index(
        "ix_fin_idem_tenant_status_expires",
        "financial_idempotency_records",
        ["tenant_id", "status", "expires_at"],
    )

    # PostgreSQL append-only immutability trigger on posted journal entries, lines, and reversals.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_financial_ledger_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'Posted financial ledger records are append-only and cannot be modified or deleted.'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_immutable_financial_journal_entries
        BEFORE UPDATE OR DELETE ON financial_journal_entries
        FOR EACH ROW EXECUTE FUNCTION prevent_financial_ledger_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_immutable_financial_journal_lines
        BEFORE UPDATE OR DELETE ON financial_journal_lines
        FOR EACH ROW EXECUTE FUNCTION prevent_financial_ledger_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_immutable_financial_reversals
        BEFORE UPDATE OR DELETE ON financial_reversals
        FOR EACH ROW EXECUTE FUNCTION prevent_financial_ledger_mutation();
        """
    )

    # Seed granular finance RBAC permissions & role assignments.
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
    perm_rows: list[dict[str, object]] = []
    rp_rows: list[dict[str, object]] = []
    for code, desc, roles in _FINANCE_PERMISSIONS:
        perm_id = uuid5(NAMESPACE_URL, f"studioflow:perm:{code}")
        perm_rows.append({"id": perm_id, "code": code, "description": desc})
        for role_code in roles:
            role_id = uuid5(NAMESPACE_URL, f"studioflow:role:{role_code}")
            rp_rows.append({"role_id": role_id, "permission_id": perm_id})

    op.bulk_insert(permissions_table, perm_rows)
    op.bulk_insert(role_permissions_table, rp_rows)


def downgrade() -> None:
    bind = op.get_bind()
    codes = [code for code, _, _ in _FINANCE_PERMISSIONS]
    for code in codes:
        bind.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ),
            {"code": code},
        )
        bind.execute(
            sa.text("DELETE FROM permissions WHERE code = :code"),
            {"code": code},
        )

    op.execute("DROP TRIGGER IF EXISTS trg_immutable_financial_reversals ON financial_reversals;")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_immutable_financial_journal_lines ON financial_journal_lines;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_immutable_financial_journal_entries "
        "ON financial_journal_entries;"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_financial_ledger_mutation();")

    op.drop_index("ix_fin_idem_tenant_status_expires", table_name="financial_idempotency_records")
    op.drop_table("financial_idempotency_records")
    op.drop_table("financial_reversals")
    op.drop_index("ix_fin_lines_tenant_entry", table_name="financial_journal_lines")
    op.drop_index("ix_fin_lines_tenant_order_category", table_name="financial_journal_lines")
    op.drop_table("financial_journal_lines")
    op.drop_index("ix_fin_entries_tenant_order_posted", table_name="financial_journal_entries")
    op.drop_table("financial_journal_entries")
    op.drop_table("financial_accounts")
