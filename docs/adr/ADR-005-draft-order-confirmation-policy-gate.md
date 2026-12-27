# ADR-005: Draft Rental Orders, Optimistic Concurrency, and Confirmation Policy Gate

- **Status:** Accepted (Phase 2 — Batch P2)
- **Date:** 2026-12-27
- **Scope:** StudioFlow Backend (`app.modules.rental.order_service`, migration `20261227_0006`)

## Context

StudioFlow's rental order lifecycle explicitly excludes `pending_hold` and partial handover, supports planned partial returns, and must not expose unauthorized financial confirmation (deposit/cancellation/late-fee rules remain unapproved). Multiple staff members may also edit the same draft order concurrently.

## Decision

1. **Draft Orders Never Reserve Inventory:**
   - Creating a draft order (`status='draft'`) and adding/editing/cancelling draft items never write to `asset_reservations`.
   - `RentalOrderStatus` contains `draft`, `confirmed`, `checked_out`, `partially_returned`, `returned`, `cancelled` — explicitly omitting `pending_hold` and partial handover.
   - `RentalOrderItemStatus` includes `cancelled` so cancelled draft items remain auditable while releasing the partial unique index `(tenant_id, order_id, asset_id) WHERE status <> 'cancelled'`.
   - Optional `unit_price_snapshot_amount` and `price_snapshot_currency` store explicit snapshots without computing unapproved prices, late fees, or refund rates.
2. **Optimistic Concurrency Control (`version`):**
   - `rental_orders.version` increments atomically via `UPDATE ... WHERE id = :id AND tenant_id = :tid AND status = 'draft' AND version = :expected_version RETURNING version`.
   - Concurrent conflicting updates deterministically fail with `HTTP 409 STALE_VERSION`.
3. **Explicit Business-Policy Gate + Separate Technical Reservation Service:**
   - `POST /api/v1/rental-orders/{id}/confirm` checks `Settings.rental_confirmation_policy_approved` (default `False`) and fails closed with `HTTP 409 CONFIRMATION_POLICY_NOT_APPROVED`.
   - `reserve_order_items_technical` is implemented and integration-tested separately against real PostgreSQL to prove atomic all-or-nothing multi-item reservation and rollback on exclusion violation (`SQLSTATE 23P01`).

## Consequences

- **Positive:** Prevents silent unauthorized financial workflows while proving the underlying atomic reservation mechanics and protecting draft orders against lost updates.
- **Trade-off:** Enabling production order confirmation in a future batch requires formally approving deposit/confirmation rules and wiring them into the confirmation workflow before enabling the policy flag.
