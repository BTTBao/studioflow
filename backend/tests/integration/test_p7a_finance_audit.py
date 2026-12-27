from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.modules.finance.ledger_service import ensure_tenant_accounts
from app.modules.finance.models import (
    FinancialAccountCode,
    FinancialJournalEntry,
    FinancialManualReceipt,
    LedgerOperationType,
)
from app.modules.rbac.constants import RoleCode
from tests.conftest import (
    TEST_JWT_SECRET,
    _run_uvicorn_server,
    run_alembic_downgrade,
    run_alembic_upgrade,
)
from tests.integration.test_p6b_manual_settlement import _login, _seed_quoted_order


@pytest.fixture(scope="module")
def p7_audit_server_url(migrated_database_url: str) -> Iterator[str]:
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        DB_POOL_SIZE=25,
        DB_MAX_OVERFLOW=10,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
        FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER=True,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def test_db_enforces_line_balance_partial_posting_parent_totals_immutability_and_tenancy(
    db_session_factory: sessionmaker[Session],
    db_engine: Engine,
    clean_db: None,
) -> None:
    """Direct SQL audit: PostgreSQL triggers & FKs reject invalid ledger mutations at COMMIT."""
    with db_session_factory() as db:
        tenant_a, order_a, _, _ = _seed_quoted_order(db, prefix="db-audit-a")
        tenant_b, order_b, _, _ = _seed_quoted_order(db, prefix="db-audit-b")
        accounts_a = ensure_tenant_accounts(db, tenant_a)
        accounts_b = ensure_tenant_accounts(db, tenant_b)
        actor_id = db.scalar(text("SELECT id FROM users LIMIT 1"))
        db.commit()

    assert actor_id is not None
    cash_a = accounts_a[FinancialAccountCode.CASH_CLEARING.value].id
    liab_a = accounts_a[FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value].id
    liab_b = accounts_b[FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value].id

    # 1. Partial posting (header with 0 child lines) MUST fail at COMMIT
    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO financial_journal_entries "
                "(id, tenant_id, order_id, entry_number, operation_type, business_reference, "
                "verification_status, currency, total_debit_vnd, total_credit_vnd, description, "
                "posted_by_user_id) "
                "VALUES (:id, :tid, :oid, 'JE-PARTIAL-01', 'record_security_deposit_receipt', "
                "'REF-P1', 'manually_recorded_unverified', 'VND', 500000, 500000, 'Partial', :uid)"
            ),
            {"id": uuid4(), "tid": tenant_a, "oid": order_a, "uid": actor_id},
        )

    # 2. Unbalanced child lines (DR 500k vs CR 300k) MUST fail at COMMIT
    entry_unbal = uuid4()
    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO financial_journal_entries "
                "(id, tenant_id, order_id, entry_number, operation_type, business_reference, "
                "verification_status, currency, total_debit_vnd, total_credit_vnd, description, "
                "posted_by_user_id) "
                "VALUES (:id, :tid, :oid, 'JE-UNBAL-01', 'record_security_deposit_receipt', "
                "'REF-U1', 'manually_recorded_unverified', 'VND', 500000, 500000, 'Unbal', :uid)"
            ),
            {"id": entry_unbal, "tid": tenant_a, "oid": order_a, "uid": actor_id},
        )
        conn.execute(
            text(
                "INSERT INTO financial_journal_lines "
                "(id, tenant_id, journal_entry_id, account_id, order_id, line_index, direction, "
                "amount_vnd, financial_category) VALUES "
                "(:l1, :tid, :eid, :cash, :oid, 1, 'debit', 500000, 'security_deposit'), "
                "(:l2, :tid, :eid, :liab, :oid, 2, 'credit', 300000, 'security_deposit')"
            ),
            {
                "l1": uuid4(),
                "l2": uuid4(),
                "tid": tenant_a,
                "eid": entry_unbal,
                "cash": cash_a,
                "liab": liab_a,
                "oid": order_a,
            },
        )

    # 3. Parent header totals disagreeing with balanced child lines (header 500k vs lines 400k)
    entry_mismatch = uuid4()
    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO financial_journal_entries "
                "(id, tenant_id, order_id, entry_number, operation_type, business_reference, "
                "verification_status, currency, total_debit_vnd, total_credit_vnd, description, "
                "posted_by_user_id) "
                "VALUES (:id, :tid, :oid, 'JE-MISMATCH-01', 'record_security_deposit_receipt', "
                "'REF-M1', 'manually_recorded_unverified', 'VND', 500000, 500000, 'Mismatch', :uid)"
            ),
            {"id": entry_mismatch, "tid": tenant_a, "oid": order_a, "uid": actor_id},
        )
        conn.execute(
            text(
                "INSERT INTO financial_journal_lines "
                "(id, tenant_id, journal_entry_id, account_id, order_id, line_index, direction, "
                "amount_vnd, financial_category) VALUES "
                "(:l1, :tid, :eid, :cash, :oid, 1, 'debit', 400000, 'security_deposit'), "
                "(:l2, :tid, :eid, :liab, :oid, 2, 'credit', 400000, 'security_deposit')"
            ),
            {
                "l1": uuid4(),
                "l2": uuid4(),
                "tid": tenant_a,
                "eid": entry_mismatch,
                "cash": cash_a,
                "liab": liab_a,
                "oid": order_a,
            },
        )

    # 4. Cross-tenant account reference in child line MUST fail composite FK
    entry_xtenant = uuid4()
    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO financial_journal_entries "
                "(id, tenant_id, order_id, entry_number, operation_type, business_reference, "
                "verification_status, currency, total_debit_vnd, total_credit_vnd, description, "
                "posted_by_user_id) "
                "VALUES (:id, :tid, :oid, 'JE-XTEN-01', 'record_security_deposit_receipt', "
                "'REF-X1', 'manually_recorded_unverified', 'VND', 200000, 200000, 'Xten', :uid)"
            ),
            {"id": entry_xtenant, "tid": tenant_a, "oid": order_a, "uid": actor_id},
        )
        conn.execute(
            text(
                "INSERT INTO financial_journal_lines "
                "(id, tenant_id, journal_entry_id, account_id, order_id, line_index, direction, "
                "amount_vnd, financial_category) VALUES "
                "(:l1, :tid, :eid, :cash, :oid, 1, 'debit', 200000, 'security_deposit'), "
                "(:l2, :tid, :eid, :liab_b, :oid, 2, 'credit', 200000, 'security_deposit')"
            ),
            {
                "l1": uuid4(),
                "l2": uuid4(),
                "tid": tenant_a,
                "eid": entry_xtenant,
                "cash": cash_a,
                "liab_b": liab_b,
                "oid": order_a,
            },
        )
    assert order_b != order_a

    # 5. Valid posting commits cleanly; manual receipt immutability trigger blocks UPDATE/DELETE
    entry_valid = uuid4()
    receipt_id = uuid4()
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO financial_journal_entries "
                "(id, tenant_id, order_id, entry_number, operation_type, business_reference, "
                "verification_status, currency, total_debit_vnd, total_credit_vnd, description, "
                "posted_by_user_id) "
                "VALUES (:id, :tid, :oid, 'JE-VALID-01', 'record_security_deposit_receipt', "
                "'REF-V1', 'manually_recorded_unverified', 'VND', 200000, 200000, 'Valid', :uid)"
            ),
            {"id": entry_valid, "tid": tenant_a, "oid": order_a, "uid": actor_id},
        )
        conn.execute(
            text(
                "INSERT INTO financial_journal_lines "
                "(id, tenant_id, journal_entry_id, account_id, order_id, line_index, direction, "
                "amount_vnd, financial_category) VALUES "
                "(:l1, :tid, :eid, :cash, :oid, 1, 'debit', 200000, 'security_deposit'), "
                "(:l2, :tid, :eid, :liab, :oid, 2, 'credit', 200000, 'security_deposit')"
            ),
            {
                "l1": uuid4(),
                "l2": uuid4(),
                "tid": tenant_a,
                "eid": entry_valid,
                "cash": cash_a,
                "liab": liab_a,
                "oid": order_a,
            },
        )
        conn.execute(
            text(
                "INSERT INTO financial_manual_receipts "
                "(id, tenant_id, order_id, journal_entry_id, category, amount_vnd, "
                "payment_method, verification_status, idempotency_key, recorded_by_user_id, "
                "recorded_at) VALUES "
                "(:rid, :tid, :oid, :eid, 'security_deposit', 200000, 'cash', "
                "'manually_recorded_unverified', 'sql-rcpt-01', :uid, :now)"
            ),
            {
                "rid": receipt_id,
                "tid": tenant_a,
                "oid": order_a,
                "eid": entry_valid,
                "uid": actor_id,
                "now": datetime.now(UTC),
            },
        )

    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text("UPDATE financial_manual_receipts SET amount_vnd = 1 WHERE id = :rid"),
            {"rid": receipt_id},
        )
    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM financial_manual_receipts WHERE id = :rid"),
            {"rid": receipt_id},
        )


def test_settlement_blocks_unapplied_funds_pending_refund_and_reopens_on_reversal(
    p7_audit_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, order_a, _, emails_a = _seed_quoted_order(
            db,
            prefix="alloc-a",
            rental_charge_vnd=1_000_000,
            reservation_deposit_vnd=300_000,
            security_deposit_vnd=500_000,
        )
        tenant_b, _, _, emails_b = _seed_quoted_order(db, prefix="alloc-b")

    with httpx.Client(base_url=p7_audit_server_url, timeout=15.0) as client:
        owner_a = _login(client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        cashier_a = _login(client, email=emails_a[RoleCode.CASHIER], tenant_id=tenant_a)
        owner_b = _login(client, email=emails_b[RoleCode.OWNER], tenant_id=tenant_b)

        # Record all 3 receipts: 300k res dep + 700k prepayment + 500k security deposit
        r_dep = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "audit-res-01"},
            json={
                "category": "reservation_deposit",
                "amountVnd": 300_000,
                "paymentMethod": "cash",
            },
        )
        assert r_dep.status_code == 201
        dep_entry_id = r_dep.json()["journalEntryId"]

        assert (
            client.post(
                f"/api/v1/finance/orders/{order_a}/receipts",
                headers={**cashier_a, "Idempotency-Key": "audit-prep-01"},
                json={
                    "category": "rental_prepayment",
                    "amountVnd": 700_000,
                    "paymentMethod": "bank_transfer",
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/finance/orders/{order_a}/receipts",
                headers={**cashier_a, "Idempotency-Key": "audit-sec-01"},
                json={
                    "category": "security_deposit",
                    "amountVnd": 500_000,
                    "paymentMethod": "bank_transfer",
                },
            ).status_code
            == 201
        )

        # 1. Settlement MUST be blocked for unresolved reservation deposit & unapplied prepayment
        s_unapplied = client.get(
            f"/api/v1/finance/orders/{order_a}/summary", headers=owner_a
        ).json()
        assert s_unapplied["canSettle"] is False
        joined_blockers = " ".join(s_unapplied["settlementBlockers"]).lower()
        assert "unresolved reservation deposit" in joined_blockers
        assert "unapplied rental prepayment" in joined_blockers
        assert "security deposit" in joined_blockers

        # 2. Invalid manual adjustment: security_deposit CANNOT be allocated to AR (422)
        r_bad_alloc = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "bad-sec-alloc"},
            json={
                "sourceCategory": "security_deposit",
                "amountVnd": 500_000,
                "reason": "Must be rejected",
            },
        )
        assert r_bad_alloc.status_code == 422

        # Cross-tenant allocation attempt -> 404
        assert (
            client.post(
                f"/api/v1/finance/orders/{order_a}/allocations",
                headers={**owner_b, "Idempotency-Key": "xtenant-alloc"},
                json={
                    "sourceCategory": "reservation_deposit",
                    "amountVnd": 300_000,
                    "reason": "Cross tenant attempt",
                },
            ).status_code
            == 404
        )

        # 3. Allocate reservation deposit (300k); duplicate with different key fails 409
        r_alloc1 = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "alloc-res-01"},
            json={
                "sourceCategory": "reservation_deposit",
                "amountVnd": 300_000,
                "reason": "Explicit reservation deposit allocation",
            },
        )
        assert r_alloc1.status_code == 201, r_alloc1.text
        alloc_entry_id = r_alloc1.json()["id"]

        # Same idempotency key replays cleanly
        r_alloc1_replay = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "alloc-res-01"},
            json={
                "sourceCategory": "reservation_deposit",
                "amountVnd": 300_000,
                "reason": "Explicit reservation deposit allocation",
            },
        )
        assert r_alloc1_replay.status_code == 201
        assert r_alloc1_replay.json()["id"] == alloc_entry_id

        # Duplicate allocation with a DIFFERENT key fails 409 FINANCIAL_OBLIGATION_EXCEEDED
        r_dup_alloc = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "alloc-res-02-dup"},
            json={
                "sourceCategory": "reservation_deposit",
                "amountVnd": 300_000,
                "reason": "Duplicate allocation attempt",
            },
        )
        assert r_dup_alloc.status_code == 409
        assert r_dup_alloc.json()["error"]["code"] == "FINANCIAL_OBLIGATION_EXCEEDED"

        # 4. Concurrent prepayment allocation race (4 workers x 500k against 700k prepayment)
        def _race_apply(idx: int) -> int:
            with httpx.Client(base_url=p7_audit_server_url, timeout=15.0) as w:
                return w.post(
                    f"/api/v1/finance/orders/{order_a}/allocations",
                    headers={**owner_a, "Idempotency-Key": f"race-apply-{idx}"},
                    json={
                        "sourceCategory": "rental_prepayment",
                        "amountVnd": 500_000,
                        "reason": f"Concurrent apply {idx}",
                    },
                ).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            race_codes = list(pool.map(_race_apply, range(4)))
        assert race_codes.count(201) == 1
        assert race_codes.count(409) == 3

        # Apply remaining 200k prepayment so AR is fully covered
        assert (
            client.post(
                f"/api/v1/finance/orders/{order_a}/allocations",
                headers={**owner_a, "Idempotency-Key": "apply-prep-rem"},
                json={
                    "sourceCategory": "rental_prepayment",
                    "amountVnd": 200_000,
                    "reason": "Apply remaining prepayment to AR",
                },
            ).status_code
            == 201
        )

        # 5. Refund pending verification/recording MUST still block settlement
        r_ref_req = client.post(
            f"/api/v1/finance/orders/{order_a}/refund-requests",
            headers={**cashier_a, "Idempotency-Key": "audit-ref-req-01"},
            json={
                "depositCategory": "security_deposit",
                "amountVnd": 500_000,
                "reason": "Return full security deposit",
            },
        )
        assert r_ref_req.status_code == 201
        refund_id = r_ref_req.json()["id"]
        assert (
            client.post(
                f"/api/v1/finance/refund-requests/{refund_id}/approve",
                headers=owner_a,
                json={"decisionNotes": "Approved for payout"},
            ).status_code
            == 200
        )

        # Approved but NOT yet recorded as refunded -> settlement MUST fail 409!
        r_settle_pending_ref = client.post(
            f"/api/v1/finance/orders/{order_a}/settle", headers=owner_a
        )
        assert r_settle_pending_ref.status_code == 409
        assert r_settle_pending_ref.json()["error"]["code"] == "SETTLEMENT_BLOCKED"

        # Record refund disbursement -> now ready to settle!
        assert (
            client.post(
                f"/api/v1/finance/refund-requests/{refund_id}/record",
                headers={**cashier_a, "Idempotency-Key": "audit-ref-rec-01"},
                json={"paymentMethod": "bank_transfer", "evidenceReference": "REF-AUDIT-1"},
            ).status_code
            == 200
        )

        # 6. Concurrent settlement attempts (6 parallel requests) all serialize safely to 'settled'
        def _race_settle(_idx: int) -> tuple[int, str]:
            with httpx.Client(base_url=p7_audit_server_url, timeout=15.0) as w:
                res = w.post(f"/api/v1/finance/orders/{order_a}/settle", headers=owner_a)
                return res.status_code, res.json().get("financialSettlementStatus", "")

        with ThreadPoolExecutor(max_workers=6) as pool:
            settle_results = list(pool.map(_race_settle, range(6)))
        assert all(code == 200 and st == "settled" for code, st in settle_results)

        # 7. Historical reversal audit:
        #    (a) Cannot reverse deposit receipt while already allocated (net liability would go < 0)
        r_rev_blocked = client.post(
            f"/api/v1/finance/journal-entries/{dep_entry_id}/reverse",
            headers={**owner_a, "Idempotency-Key": "rev-dep-blocked"},
            json={"reason": "Attempt to reverse allocated deposit directly"},
        )
        assert r_rev_blocked.status_code == 409
        assert r_rev_blocked.json()["error"]["code"] == "LEDGER_REVERSAL_REJECTED"

        #    (b) Reversing the allocation entry succeeds AND atomically reopens settled order
        #        back to 'pending_settlement'!
        r_rev_alloc = client.post(
            f"/api/v1/finance/journal-entries/{alloc_entry_id}/reverse",
            headers={**owner_a, "Idempotency-Key": "rev-alloc-01"},
            json={"reason": "Audit correction: reverse erroneous allocation"},
        )
        assert r_rev_alloc.status_code == 201, r_rev_alloc.text

        s_after_rev = client.get(
            f"/api/v1/finance/orders/{order_a}/summary", headers=owner_a
        ).json()
        assert s_after_rev["financialSettlementStatus"] == "pending_settlement"
        assert s_after_rev["outstandingRentalObligationVnd"] == 300_000
        assert s_after_rev["reservationDepositRefundableVnd"] == 300_000
        assert s_after_rev["canSettle"] is False

    # Verify DB entries include explicit rental charge recognition & allocation & reversal
    with db_session_factory() as db:
        op_types = set(
            db.scalars(
                select(FinancialJournalEntry.operation_type).where(
                    FinancialJournalEntry.tenant_id == tenant_a,
                    FinancialJournalEntry.order_id == order_a,
                )
            ).all()
        )
        assert LedgerOperationType.POST_RENTAL_CHARGE.value in op_types
        assert LedgerOperationType.ALLOCATE_RESERVATION_DEPOSIT.value in op_types
        assert LedgerOperationType.APPLY_RENTAL_PREPAYMENT.value in op_types
        assert LedgerOperationType.POST_REVERSAL.value in op_types
        assert (
            db.scalar(
                select(FinancialManualReceipt.id).where(
                    FinancialManualReceipt.tenant_id == tenant_a
                )
            )
            is not None
        )


def test_p7a_fresh_migration_0001_to_0016_and_downgrade() -> None:
    with PostgresContainer("postgres:16-alpine") as container:
        db_url = normalize_postgres_url(container.get_connection_url())
        run_alembic_upgrade(db_url, "20261227_0016")
        run_alembic_downgrade(db_url, "20261227_0015")
        run_alembic_upgrade(db_url, "20261227_0016")
