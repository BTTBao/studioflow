# ADR-008: Append-Only Double-Entry Financial Ledger & Controlled Manual Settlement

- **Status:** Accepted (Phase 6 — Non-Production / Isolated Development & Test Only)
- **Date:** 2026-12-27
- **Context:** StudioFlow Platform — DressRent-first Multi-Tenant SaaS

## Context & Problem Statement

In Batch P5, rental orders gained immutable quotes, customer terms acceptance, atomic multi-asset reservation confirmation (sandbox-only), whole-order handover, partial/full returns, and explicit separation of operational status (`returned`) from financial status (`pending_settlement` vs `settled`).

To support accurate DressRent studio accounting without prematurely activating real-money payment gateways or production confirmation, Batch P6 introduces a tenant-scoped financial ledger and controlled manual settlement workflow.

## Architectural Decisions

### 1. Balanced Double-Entry Append-Only Ledger (`app.modules.finance`)
- Every financial movement is recorded as a balanced double-entry journal entry (`financial_journal_entries` + `financial_journal_lines`) where `total_debit_vnd == total_credit_vnd` and every amount is an exact positive integer in VND (`BigInteger`, Pydantic `StrictInt`; binary floats strictly rejected).
- PostgreSQL `BEFORE UPDATE OR DELETE` row triggers (`prevent_financial_ledger_mutation()`) enforce append-only immutability on `financial_journal_entries`, `financial_journal_lines`, and `financial_reversals`.
- Corrections NEVER mutate posted entries; they append an exact mirror reversal entry recorded in `financial_reversals` with a database-level `UNIQUE (tenant_id, original_entry_id)` constraint preventing double reversals and service-level checks preventing negative obligations.

### 2. Strict Separation of Eight Financial Concepts
StudioFlow NEVER collapses deposits, prepayments, revenue, and refunds into a single ambiguous `balance` column:
1. `rental_charge` (`AR_RENTAL_RECEIVABLE` / `REVENUE_RENTAL`)
2. `reservation_deposit` (`LIABILITY_RESERVATION_DEPOSIT`)
3. `rental_prepayment` (`LIABILITY_RENTAL_PREPAYMENT`)
4. `security_deposit` (`LIABILITY_SECURITY_DEPOSIT` — refundable liability, NEVER rental revenue)
5. `damage_charge` (`AR_RENTAL_RECEIVABLE` / `REVENUE_DAMAGE_CHARGE` — requires authorized approval; NEVER auto-deducted from security deposit)
6. `late_charge` (`AR_RENTAL_RECEIVABLE` / `REVENUE_LATE_CHARGE` — requires authorized approval)
7. `refund` (debits deposit/prepayment liability, credits clearing account)
8. `reversal` (exact mirror of an original journal entry)

### 3. Explicit External-Verification Honesty
- All manual receipts (`financial_manual_receipts`) enforce a PostgreSQL check constraint `verification_status = 'manually_recorded_unverified'`.
- StudioFlow does not integrate payment gateways or bank reconciliation APIs in P6 and explicitly labels manual cash and bank-transfer records as unverified.

### 4. Recoverable Idempotency & Concurrency Protection
- `financial_idempotency_records` enforces `UNIQUE (tenant_id, operation, idempotency_key)` with `request_hash` fingerprinting, `processing` / `completed` / `failed` lifecycle states, and a 5-minute processing lease (`expires_at`) allowing safe recovery of abandoned requests.
- Same key + same payload replays the stored result without duplicating ledger postings.
- Same key + different payload returns HTTP `409 IDEMPOTENCY_KEY_CONFLICT`.
- Different keys racing on the same order serialize on `SELECT ... FOR UPDATE` against `rental_orders` (and `financial_refund_requests`), preventing overpayment, concurrent over-refund, and duplicate refund disbursement.

### 5. Fail-Closed Non-Production Safety Gates
- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` remains default.
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` remains default and fails closed whenever `APP_ENV not in ("development", "test")`.
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` remains default and fails closed whenever `APP_ENV not in ("development", "test")`.

### 6. Unidirectional Modular Boundary
- A new `import-linter` contract enforces that `identity`, `rbac`, `tenancy`, `catalog`, and `rental` cannot import `app.modules.finance`.

## Consequences
- Studios gain an auditable, exact-VND financial ledger and manual settlement workflow verifiable end-to-end in isolated test environments.
- Production activation remains explicitly gated behind formal stakeholder approval of commercial deposit/cancellation/refund policies, real payment verification/reconciliation architecture, and legal/tax compliance.
