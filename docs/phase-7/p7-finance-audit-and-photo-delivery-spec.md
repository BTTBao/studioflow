# StudioFlow — Batch P7 Finance Audit & Photo Delivery Specification

**Migrations:** `20261227_0016_p7_finance_audit_hardening.py`, `20261227_0017_p7_photo_delivery.py`  
**Related ADRs:** [ADR-008](../adr/ADR-008-append-only-financial-ledger-and-manual-settlement.md), [ADR-009](../adr/ADR-009-photo-delivery-lite-and-customer-portal.md)

---

## 1. P6 Financial Correctness Audit Findings & Hardening (`20261227_0016`)

### Finding 1 (P0 — Fixed): Database-Level Enforcement of Line-Level Balance & Complete Postings
- **Audit finding:** Migration `0014` checked `total_debit_vnd = total_credit_vnd` on the header table, but direct SQL could commit a header with 0 child lines (partial posting), unbalanced child lines, header totals disagreeing with child lines, or mismatched `order_id`.
- **Fix:** Added PostgreSQL `DEFERRABLE INITIALLY DEFERRED` constraint triggers (`trg_verify_journal_entry_balanced_on_entry` and `trg_verify_journal_entry_balanced_on_line`) calling `verify_financial_journal_entry_balanced()` at `COMMIT`, enforcing:
  - `line_count >= 2`
  - `sum(debit lines) == sum(credit lines) > 0`
  - `entry.total_debit_vnd == sum(debit lines)` and `entry.total_credit_vnd == sum(credit lines)`
  - Every child line's `order_id IS NOT DISTINCT FROM entry.order_id`
- **Additional immutability hardening:** Attached `trg_immutable_financial_manual_receipts` (`BEFORE UPDATE OR DELETE`) to `financial_manual_receipts`.

### Finding 2 (P0 — Fixed): Eliminated Silent Deposit-to-Revenue Assumption via Explicit AR Allocation
- **Audit finding:** P6 `settlement_service.py` previously subtracted held `reservation_deposit` and `rental_prepayment` liabilities from `outstanding_rental_obligation_vnd` implicitly without posting `AR_RENTAL_RECEIVABLE` or explicit allocation journal entries.
- **Fix:**
  - Added explicit operation types `allocate_reservation_deposit` and `apply_rental_prepayment` (with categories `deposit_allocation` and `prepayment_application`) via `POST /api/v1/finance/orders/{orderId}/allocations`.
  - Refundable security deposits (`security_deposit`) are strictly rejected from allocation (`422`).
  - Settlement (`pending_settlement -> settled`) is now explicitly blocked (`409 SETTLEMENT_BLOCKED`) whenever an order has any unallocated reservation deposit, unapplied rental prepayment, pending/unrecorded refund, open incident, pending proposed charge, or remaining refundable security deposit.
  - Reversing a historical entry on a `settled` order atomically reopens `financial_settlement_status` to `pending_settlement`, and reversing a receipt whose liability has already been allocated or refunded is rejected (`409 LEDGER_REVERSAL_REJECTED`).

### Remaining Production Financial Blockers (Retain NO-GO for Real-Money Production)
1. Formal commercial approval of cancellation, forfeiture, late-fee, and damage settlement rules (`RENTAL_CONFIRMATION_POLICY_APPROVED=false`).
2. Verified external payment / bank reconciliation integration (manual entries remain `manually_recorded_unverified`).
3. Solo-owner studio SoD policy decision and Vietnamese tax/e-invoice compliance.

---

## 2. Photo Delivery Lite & Customer Portal (`20261227_0017`)

### RBAC Matrix Additions
| Permission | Owner | Manager | Staff | Cashier |
| --- | :---: | :---: | :---: | :---: |
| `photo.album:read` | YES | YES | YES | YES |
| `photo.album:write` | YES | YES | YES | NO |
| `photo.album:publish` | YES | YES | NO | NO |
| `photo.access:manage` | YES | YES | NO | NO |

### Security Controls
- Tenant-scoped private object keys (`tenants/{tenant_id}/albums/{album_id}/{variant}/{asset_id}.{ext}`), strict regex + root containment.
- Pillow decoding validation (`JPEG`/`PNG`/`WebP` only), `Image.MAX_IMAGE_PIXELS` decompression-bomb limit, `PHOTO_MAX_UPLOAD_BYTES` streaming cap, EXIF-stripped web previews (<= 1600px) and thumbnails (<= 400px).
- Hashed-only customer access grants (`SHA-256`), URL fragment `#grant=` stripped on load, HttpOnly album-scoped `sf_portal_session` JWT cookie, live DB revocation/expiry checks on every request, `Referrer-Policy: no-referrer`, `Cache-Control: private, no-store, max-age=0`, `X-Content-Type-Options: nosniff`, and sliding-window rate limiting (`429`).
