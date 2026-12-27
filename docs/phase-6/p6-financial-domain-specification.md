# StudioFlow — Batch P6 Financial Domain Specification & Architecture Notes

**Status:** Implemented & Verified (Non-Production / Isolated Dev & Test Sandbox Only)  
**Migrations:** `20261227_0014_p6_financial_ledger.py`, `20261227_0015_p6_manual_settlement.py`  
**Related ADR:** [ADR-008](../adr/ADR-008-append-only-financial-ledger-and-manual-settlement.md)

---

## 1. Ledger Posting Rules & Chart of Accounts

Each tenant receives an idempotently provisioned canonical chart of accounts (`financial_accounts`, unique `(tenant_id, code)`):

| Account Code | Type | Normal Balance | Accounting Role |
| --- | --- | --- | --- |
| `CASH_CLEARING` | `asset` | `debit` | Manually recorded cash receipts & disbursements (unverified) |
| `BANK_TRANSFER_CLEARING` | `asset` | `debit` | Manually recorded bank transfers (unverified externally) |
| `AR_RENTAL_RECEIVABLE` | `asset` | `debit` | Rental charges and approved damage/late charges receivable |
| `LIABILITY_RESERVATION_DEPOSIT` | `liability` | `credit` | Customer reservation deposits held (`đặt cọc giữ lịch`) |
| `LIABILITY_RENTAL_PREPAYMENT` | `liability` | `credit` | Customer rental prepayments held (`tiền thuê trả trước`) |
| `LIABILITY_SECURITY_DEPOSIT` | `liability` | `credit` | Refundable security deposits (`ký cược / thế chân`, NEVER revenue) |
| `REVENUE_RENTAL` | `revenue` | `credit` | Rental service charge obligation |
| `REVENUE_DAMAGE_CHARGE` | `revenue` | `credit` | Authorized damage compensation charge |
| `REVENUE_LATE_CHARGE` | `revenue` | `credit` | Authorized late-return charge |

### Double-Entry Posting Matrix

Every posted entry satisfies `sum(debit lines) == sum(credit lines) > 0` in exact integer VND:

| Operation Type | Debit Account | Credit Account | Financial Category | Verification Status |
| --- | --- | --- | --- | --- |
| `post_rental_charge` | `AR_RENTAL_RECEIVABLE` | `REVENUE_RENTAL` | `rental_charge` | `internal_obligation` |
| `record_reservation_deposit_receipt` | `CASH_CLEARING` / `BANK_TRANSFER_CLEARING` | `LIABILITY_RESERVATION_DEPOSIT` | `reservation_deposit` | `manually_recorded_unverified` |
| `record_rental_prepayment_receipt` | `CASH_CLEARING` / `BANK_TRANSFER_CLEARING` | `LIABILITY_RENTAL_PREPAYMENT` | `rental_prepayment` | `manually_recorded_unverified` |
| `record_security_deposit_receipt` | `CASH_CLEARING` / `BANK_TRANSFER_CLEARING` | `LIABILITY_SECURITY_DEPOSIT` | `security_deposit` | `manually_recorded_unverified` |
| `post_approved_damage_charge` | `AR_RENTAL_RECEIVABLE` | `REVENUE_DAMAGE_CHARGE` | `damage_charge` | `internal_obligation` |
| `post_approved_late_charge` | `AR_RENTAL_RECEIVABLE` | `REVENUE_LATE_CHARGE` | `late_charge` | `internal_obligation` |
| `record_refund` | `LIABILITY_{CATEGORY}` | `CASH_CLEARING` / `BANK_TRANSFER_CLEARING` | `refund` | `manually_recorded_unverified` |
| `post_reversal` | Exact mirror of original credit lines | Exact mirror of original debit lines | `reversal` | Inherits original |

---

## 2. Finance Permission Matrix (RBAC — Default Deny)

| Permission Code | Owner | Manager | Staff | Cashier | Purpose |
| --- | :---: | :---: | :---: | :---: | --- |
| `finance.ledger:read` | YES | YES | NO | YES | Read accounts, journal entries, and order financial summary |
| `finance.receipt:record` | YES | YES | NO | YES | Record manual cash/bank-transfer receipts (`manually_recorded_unverified`) |
| `finance.refund:request` | YES | YES | YES | YES | Submit refund requests against refundable deposit/prepayment obligations |
| `finance.refund:approve` | YES | YES | NO | NO | Approve or reject refund requests (subject to distinct-approver SoD) |
| `finance.refund:record` | YES | YES | NO | YES | Record manual disbursement evidence for an approved refund |
| `finance.charge:propose` | YES | YES | YES | NO | Propose damage or late-return charges linked to operational incidents |
| `finance.charge:decide` | YES | YES | NO | NO | Approve or reject proposed damage/late charges |
| `finance.reversal:post` | YES | NO | NO | NO | Post append-only balancing reversal entries |
| `finance.settlement:finalize` | YES | YES | NO | NO | Transition order `pending_settlement -> settled` once blockers are zero |

### Separation of Duties (SoD) & Single-Owner Studio Note
- By default (`FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER=true`), the approver of a refund request (`decided_by_user_id`) MUST differ from the requester (`requested_by_user_id`), returning HTTP `403 SELF_APPROVAL_NOT_ALLOWED` on self-approval.
- **Known operational caveat:** A solo studio with only one active Owner user cannot satisfy two-person SoD unless a second staff/manager account submits the request or the tenant explicitly approves a solo-operator override in a future production policy configuration.

---

## 3. Refund Workflow State Machine

```text
  [requested] ──(approve: Owner/Manager, distinct actor)──▶ [approved] ──(record: Owner/Manager/Cashier + Idempotency-Key)──▶ [recorded_as_refunded]
       │
       └──(reject: Owner/Manager)──▶ [rejected]
```

**Enforced Invariants:**
1. Cannot request a refund exceeding `refundable(category) - sum(other requested/approved requests for category)` under `SELECT ... FOR UPDATE` on `rental_orders`.
2. Cannot approve a refund already decided (`approved`, `rejected`, or `recorded_as_refunded`).
3. Cannot record disbursement unless `status == 'approved'`.
4. Cannot record the same refund twice (row lock + partial unique index `uq_fin_refunds_tenant_entry`).
5. Approval is strictly separated from evidence that money was actually returned (`recorded_as_refunded`).

---

## 4. Order Settlement State Machine (`pending_settlement -> settled`)

Operational `returned` does **NOT** automatically transition an order to financially `settled`.

`POST /api/v1/finance/orders/{orderId}/settle` succeeds ONLY when ALL blockers are resolved:
1. Operational order status is `returned` or `cancelled`.
2. `pending_refund_requests_count == 0` (no `requested` or `approved` refunds awaiting action).
3. `pending_proposed_charges_count == 0` (no undecided damage/late charges).
4. `open_incidents_count == 0` (no unresolved operational incidents on the order).
5. For `returned` orders: `outstanding_rental_obligation_vnd == 0`.
6. `security_deposit_refundable_vnd == 0` (held refundable security deposit has been refunded).
7. For `cancelled` orders: all held deposits (`reservation_deposit`, `rental_prepayment`, `security_deposit`) must be resolved/refunded (never silently forfeited).

---

## 5. Concurrency, Immutability & Idempotency Design

- **Database Immutability:** PL/pgSQL trigger `prevent_financial_ledger_mutation()` raises SQLSTATE `55000` on any `UPDATE` or `DELETE` against `financial_journal_entries`, `financial_journal_lines`, or `financial_reversals`.
- **Double-Reversal Guard:** `UNIQUE (tenant_id, original_entry_id)` on `financial_reversals`, plus rejection of reversing a `post_reversal` entry and rejection when reversing a receipt would produce negative net held liability after partial/full refund.
- **Recoverable Idempotency:** `financial_idempotency_records` keyed on `(tenant_id, operation, idempotency_key)` with SHA-256 request fingerprint (`409 IDEMPOTENCY_KEY_CONFLICT` on mismatch), 5-minute processing lease (`expires_at`) for safe recovery of crashed/abandoned `processing` rows, and `failed` recovery via nested PostgreSQL savepoints (`db.begin_nested()`).
- **Cross-Key Race Protection:** Concurrent requests with distinct idempotency keys targeting the same order lock `rental_orders` (`SELECT ... FOR UPDATE`), eliminating TOCTOU overpayment and over-refund races.

---

## 6. Migration Notes (`0014` & `0015`)

- **`20261227_0014_p6_financial_ledger.py`** (`down_revision = "20261227_0013"`):
  - Creates `financial_accounts`, `financial_journal_entries`, `financial_journal_lines`, `financial_reversals`, `financial_idempotency_records`.
  - Installs PostgreSQL immutability trigger function & triggers on journal entries, lines, and reversals.
  - Seeds 9 granular `finance.*` RBAC permissions and canonical role mappings.
- **`20261227_0015_p6_manual_settlement.py`** (`down_revision = "20261227_0014"`):
  - Creates `financial_manual_receipts` (with `CHECK (verification_status = 'manually_recorded_unverified')`), `financial_refund_requests`, and `financial_proposed_charges` (with composite FK `(tenant_id, incident_id) -> rental_incidents`).
- Both migrations verified cleanly from an empty PostgreSQL 16 database (`upgrade head` -> `downgrade 20261227_0013` -> `upgrade head`).

---

## 7. Production Activation Blockers (NO-GO for Real-Money Production Today)

The following business, security, and operational prerequisites MUST be completed before enabling production rental confirmation or real financial settlement:
1. **Formal Stakeholder Approval** of DressRent commercial deposit, cancellation refund, late-fee, and damage compensation policies (currently `RENTAL_CONFIRMATION_POLICY_APPROVED=false`).
2. **External Payment Verification / Reconciliation Architecture** (bank webhook/QR reconciliation or PSP integration with cryptographic signature verification) — manual unverified recording cannot prove bank settlement.
3. **Tax / E-Invoice & Accounting Export Compliance** for Vietnamese B2B studio operations.
4. **Solo-Studio SoD Policy Decision** for single-Owner tenants requesting and approving refunds.
5. **Backup, Point-in-Time Recovery (PITR), and Audit Retention Runbook** for immutable financial ledger tables in production PostgreSQL.
