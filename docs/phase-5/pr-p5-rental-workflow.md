# Batch P5 — Complete Rental Operations (Controlled Non-Production Workflow)

## Summary

Integrates three sequential Batch P5 feature branches into `develop`:

1. **`feature/p5-quote-acceptance`**
   - Adds immutable `rental_order_quotes` and `rental_quote_acceptances` (`20261227_0012_p5_quote_acceptance.py`) with DB `CHECK (payment_received_claimed = false)`.
   - Adds `GET /api/v1/rental-orders/{id}/quotes`, `POST /api/v1/rental-orders/{id}/quotes`, and `POST /api/v1/rental-orders/{id}/quotes/{quoteId}/accept`.
   - Enforces quote snapshot immutability, canonical SHA-256 order drift detection (`409 STALE_QUOTE`), expiry checks (`409 QUOTE_EXPIRED`), policy/hash mismatch rejection (`409 QUOTE_MISMATCH`), and strict cross-tenant isolation.

2. **`feature/p5-confirmation-reservations`**
   - Adds `rental_command_idempotency`, `rental_orders.confirmed_quote_id`, and `rental_orders.financial_settlement_status` (`20261227_0013_p5_confirmation_idempotency.py`).
   - Implements atomic multi-asset confirmation (`confirm_order_sandbox_atomic`) with deterministic asset row locking, operational eligibility checks (custody/cleaning/maintenance/incidents), PostgreSQL `excl_asset_reservations_no_overlap` rollback on conflict, and `Idempotency-Key` replay/conflict (`409 IDEMPOTENCY_KEY_CONFLICT`).
   - Preserves `RENTAL_CONFIRMATION_POLICY_APPROVED=false` in production and restricts `/confirm-sandbox` strictly to `APP_ENV in ("development", "test")` AND `RENTAL_SANDBOX_CONFIRMATION_ENABLED=true` (fails closed in `staging`/`production`).
   - Adds `GET /api/v1/rental-orders/{id}/confirmation-eligibility`.

3. **`feature/p5-handover-returns`**
   - Implements whole-order atomic handover (`POST /api/v1/rental-orders/{id}/handover`, no partial handover) and partial/final returns with mandatory inspection evidence (`POST /api/v1/rental-orders/{id}/returns`).
   - Enforces idempotency, unconfirmed/double handover rejection, duplicate return rejection, late-return & damage/lost incident creation linking affected future reservations (never deleting future bookings), canonical cleaning-buffer reconciliation, and operational `returned` status separated from financial `pending_settlement`.
   - Extends shared React `DraftOrdersPage` with Quote & Terms Acceptance, Confirmation Eligibility, Controlled Sandbox Confirmation, Whole-Order Handover, and Partial-Return Checklist UI + Playwright controlled sandbox E2E coverage.

## Safety Guardrails
- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` remains enforced on `/api/v1/rental-orders/{id}/confirm`.
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` by default; fail-closed in `staging`/`production`.
- Zero real financial movements, payment collection, refunds, or automatic fee/deposit deductions.
