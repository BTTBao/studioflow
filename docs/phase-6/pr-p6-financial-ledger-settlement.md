# Batch P6 — Append-Only Financial Ledger & Controlled Manual Settlement

## Summary

Implements StudioFlow's tenant-scoped, balanced double-entry financial ledger and controlled manual settlement workflow for DressRent **strictly in isolated development/test environments** while keeping production rental confirmation and real-money settlement fail-closed.

## Feature Branches Included

1. **`feature/p6-financial-ledger`** (`20261227_0014_p6_financial_ledger.py`):
   - Balanced double-entry chart of accounts (`financial_accounts`), immutable journal entries (`financial_journal_entries`), exact integer VND lines (`financial_journal_lines`), reversal audit table (`financial_reversals`), and recoverable idempotency store (`financial_idempotency_records`).
   - PostgreSQL `BEFORE UPDATE OR DELETE` immutability triggers (`prevent_financial_ledger_mutation()`) enforcing append-only ledger history at the database level.
   - Database-level double-reversal prevention (`UNIQUE (tenant_id, original_entry_id)`) and service-level non-negative obligation validation.
   - 9 granular `finance.*` RBAC permissions seeded consistently across PostgreSQL migrations and `ROLE_PERMISSION_MATRIX`.
   - New `import-linter` contract enforcing unidirectional module boundary (`Lower modules do not depend on Finance`).

2. **`feature/p6-manual-settlement`** (`20261227_0015_p6_manual_settlement.py`):
   - Controlled manual receipt recording (`financial_manual_receipts`) for `reservation_deposit`, `rental_prepayment`, and `security_deposit` with DB-level check `verification_status = 'manually_recorded_unverified'`.
   - Explicit multi-step refund workflow (`financial_refund_requests`: `requested -> approved/rejected -> recorded_as_refunded`) with distinct-approver separation of duties (`FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER=true`) and `SELECT ... FOR UPDATE` protection against concurrent over-refund and duplicate disbursement.
   - Proposed damage and late-return charges (`financial_proposed_charges`) linked to operational incidents and requiring explicit authorized decision before posting AR receivable (never auto-deducted from refundable security deposits).
   - Order settlement finalization (`pending_settlement -> settled`) requiring operational `returned`/`cancelled` status, zero pending refunds/charges/incidents, zero unpaid rental obligations, and zero unrefunded refundable security deposits.
   - Explicit fail-closed non-production gate (`FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` default; rejected in `staging` and `production` regardless of env toggle).

3. **`feature/p6-finance-ui-e2e`**:
   - Shared React `FinanceSettlementPage` (Order Financial Summary with explicitly separated due/received/refundable/refunded/outstanding amounts — no single ambiguous balance field; Manual Receipt Form; Refund Request, Approval & Recording controls; Proposed Charges; Append-Only Ledger Movement History with Owner-only Reversal; Settlement Readiness Warnings & Finalize action).
   - Playwright E2E coverage for controlled manual receipts, duplicate submission idempotency, distinct-approver refund workflow, order settlement, RBAC UI/API restrictions, and cross-tenant financial isolation.
   - Architecture & specification documentation: [ADR-008](../adr/ADR-008-append-only-financial-ledger-and-manual-settlement.md) and [p6-financial-domain-specification.md](./p6-financial-domain-specification.md).

## Safety & Financial Guardrails

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (unchanged default — production confirmation remains blocked with HTTP `409`).
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (unchanged default — fail-closed in `staging`/`production`).
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (default — fail-closed in `staging`/`production`).
- Zero payment gateways integrated; zero claims of external bank verification; zero binary floats used for monetary amounts.

## Verification Checklist

- [x] `uv run ruff check .`
- [x] `uv run pyright`
- [x] `uv run lint-imports` (7/7 contracts kept)
- [x] `uv run pytest -v` (full P0–P6 unit + PostgreSQL 16 integration + concurrency + security + migration suite)
- [x] Alembic fresh-DB `upgrade head` (`20261227_0015`) -> `downgrade 20261227_0013` -> `upgrade head`
- [x] `npm run typecheck && npm run build`
- [x] `npm run test:e2e` (all 10 Playwright Chromium E2E scenarios)
- [x] `docker compose config --quiet`
