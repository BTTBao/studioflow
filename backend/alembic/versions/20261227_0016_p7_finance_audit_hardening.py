"""Phase 7-A: Financial ledger DB balance constraint triggers, receipt immutability, and explicit allocation types.

Revision ID: 20261227_0016
Revises: 20261227_0015
Create Date: 2026-12-27 14:25:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261227_0016"
down_revision: str | None = "20261227_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend allowed ledger operation types and financial categories for explicit allocation.
    op.drop_constraint(
        "ck_fin_entries_operation_type",
        "financial_journal_entries",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fin_entries_operation_type",
        "financial_journal_entries",
        "operation_type IN ("
        "'post_rental_charge', 'record_reservation_deposit_receipt', "
        "'record_rental_prepayment_receipt', 'record_security_deposit_receipt', "
        "'allocate_reservation_deposit', 'apply_rental_prepayment', "
        "'post_approved_damage_charge', 'post_approved_late_charge', "
        "'record_refund', 'post_reversal')",
    )

    op.drop_constraint(
        "ck_fin_lines_category",
        "financial_journal_lines",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fin_lines_category",
        "financial_journal_lines",
        "financial_category IN ("
        "'rental_charge', 'reservation_deposit', 'rental_prepayment', "
        "'security_deposit', 'deposit_allocation', 'prepayment_application', "
        "'damage_charge', 'late_charge', 'refund', 'reversal')",
    )

    # 2. Enforce append-only immutability on financial_manual_receipts at DB level as well.
    op.execute(
        """
        CREATE TRIGGER trg_immutable_financial_manual_receipts
        BEFORE UPDATE OR DELETE ON financial_manual_receipts
        FOR EACH ROW EXECUTE FUNCTION prevent_financial_ledger_mutation();
        """
    )

    # 3. Deferred constraint trigger verifying at COMMIT that every journal entry has:
    #    - at least 2 child lines (prevents partial/header-only postings)
    #    - sum(debit lines) == sum(credit lines) > 0
    #    - parent total_debit_vnd == sum(debit lines) and total_credit_vnd == sum(credit lines)
    #    - all child lines have order_id matching parent entry.order_id
    op.execute(
        """
        CREATE OR REPLACE FUNCTION verify_financial_journal_entry_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_entry_id uuid;
            v_tenant_id uuid;
            v_entry record;
            v_line_count integer;
            v_debit_sum bigint;
            v_credit_sum bigint;
            v_order_mismatch integer;
        BEGIN
            IF TG_TABLE_NAME = 'financial_journal_entries' THEN
                v_entry_id := NEW.id;
                v_tenant_id := NEW.tenant_id;
            ELSE
                v_entry_id := NEW.journal_entry_id;
                v_tenant_id := NEW.tenant_id;
            END IF;

            SELECT id, tenant_id, order_id, total_debit_vnd, total_credit_vnd
            INTO v_entry
            FROM financial_journal_entries
            WHERE tenant_id = v_tenant_id AND id = v_entry_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Financial journal entry % does not exist for tenant %.',
                    v_entry_id, v_tenant_id
                    USING ERRCODE = '23503';
            END IF;

            SELECT
                COUNT(*)::integer,
                COALESCE(SUM(CASE WHEN direction = 'debit' THEN amount_vnd ELSE 0 END), 0)::bigint,
                COALESCE(SUM(CASE WHEN direction = 'credit' THEN amount_vnd ELSE 0 END), 0)::bigint,
                COALESCE(
                    SUM(CASE WHEN order_id IS DISTINCT FROM v_entry.order_id THEN 1 ELSE 0 END),
                    0
                )::integer
            INTO v_line_count, v_debit_sum, v_credit_sum, v_order_mismatch
            FROM financial_journal_lines
            WHERE tenant_id = v_tenant_id AND journal_entry_id = v_entry_id;

            IF v_line_count < 2 THEN
                RAISE EXCEPTION
                    'Partial journal entry % rejected: expected >= 2 lines, found %.',
                    v_entry_id, v_line_count
                    USING ERRCODE = '23514';
            END IF;

            IF v_order_mismatch > 0 THEN
                RAISE EXCEPTION
                    'Journal entry % rejected: child line order_id disagrees with header.',
                    v_entry_id
                    USING ERRCODE = '23514';
            END IF;

            IF v_debit_sum <= 0 OR v_credit_sum <= 0 OR v_debit_sum <> v_credit_sum THEN
                RAISE EXCEPTION
                    'Unbalanced journal entry % rejected: debits=% credits=%.',
                    v_entry_id, v_debit_sum, v_credit_sum
                    USING ERRCODE = '23514';
            END IF;

            IF v_debit_sum <> v_entry.total_debit_vnd
               OR v_credit_sum <> v_entry.total_credit_vnd THEN
                RAISE EXCEPTION
                    'Journal entry % header totals (% / %) disagree with child lines (% / %).',
                    v_entry_id,
                    v_entry.total_debit_vnd,
                    v_entry.total_credit_vnd,
                    v_debit_sum,
                    v_credit_sum
                    USING ERRCODE = '23514';
            END IF;

            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_verify_journal_entry_balanced_on_entry
        AFTER INSERT ON financial_journal_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION verify_financial_journal_entry_balanced();
        """
    )

    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_verify_journal_entry_balanced_on_line
        AFTER INSERT ON financial_journal_lines
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION verify_financial_journal_entry_balanced();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_verify_journal_entry_balanced_on_line "
        "ON financial_journal_lines;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_verify_journal_entry_balanced_on_entry "
        "ON financial_journal_entries;"
    )
    op.execute("DROP FUNCTION IF EXISTS verify_financial_journal_entry_balanced();")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_immutable_financial_manual_receipts "
        "ON financial_manual_receipts;"
    )

    op.drop_constraint(
        "ck_fin_lines_category",
        "financial_journal_lines",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fin_lines_category",
        "financial_journal_lines",
        "financial_category IN ("
        "'rental_charge', 'reservation_deposit', 'rental_prepayment', "
        "'security_deposit', 'damage_charge', 'late_charge', 'refund', 'reversal')",
    )

    op.drop_constraint(
        "ck_fin_entries_operation_type",
        "financial_journal_entries",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fin_entries_operation_type",
        "financial_journal_entries",
        "operation_type IN ("
        "'post_rental_charge', 'record_reservation_deposit_receipt', "
        "'record_rental_prepayment_receipt', 'record_security_deposit_receipt', "
        "'post_approved_damage_charge', 'post_approved_late_charge', "
        "'record_refund', 'post_reversal')",
    )
