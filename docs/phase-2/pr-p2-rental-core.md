# PR: Batch P2 — DressRent Core Domain (Non-Financial Foundation) + Vertical-Slice React UI

- **Source Branch:** `integration/p2-rental-core`
- **Target Branch:** `develop` *(reconciled with merged PR #1 `45131b6` and hygiene commit `67ade76`)*
- **Status:** Ready for hosted CI & merge review

## Summary

Delivers the non-financial DressRent operational core across three sequential feature branches plus vertical-slice React + TypeScript operational screens compatible with future Tenant Branding and Photo Delivery modules.

## Feature Branches Included

1. **`feature/p2-catalog-inventory`** (`a2edaeb`, merged `aac16df`): Customers, product categories, rental products, product variants, extended physical asset lifecycle/custody metadata (`Product != Physical Asset`), paginated tenant-scoped APIs, historical asset delete protection (`409 ASSET_IN_USE`), migration `20261227_0005`, and initial React + TypeScript Vite app with Tenant Branding CSS theme layer and Catalog/Assets UI slice.
2. **`feature/p2-rental-orders`** (`afd2e71`, merged `69566ec`): Draft rental orders & items (including `cancelled` item status and explicit price snapshot fields without unapproved pricing calculations), optimistic concurrency control (`version` -> `409 STALE_VERSION`), explicit confirmation policy gate (`409 CONFIRMATION_POLICY_NOT_APPROVED`), separate atomic technical reservation service, migration `20261227_0006`, and Draft Orders UI slice.
3. **`feature/p2-asset-custody-blocks`** (merged into `integration/p2-rental-core`): Separate physical custody ledger (`asset_custody_events`), canonical operational cleaning/maintenance blocks (`asset_operational_blocks` with partial GiST non-overlap for active cleaning blocks), operational incidents (`late_return`, `damage`, `lost_asset`, `maintenance_conflict`) with affected future reservation tracking, `POST /api/v1/rental-incidents/{id}/resolve`, conflict query endpoint, migration `20261227_0007`, and Custody & Incidents UI slice.
4. **Repository Hygiene & Parallel CI (`chore/repository-hygiene` `67ade76` + CI extension):** Hardened monorepo `.gitignore`, added `.dockerignore` and `.env.example` (with `RENTAL_CONFIRMATION_POLICY_APPROVED=false`), and extended `.github/workflows/phase0-ci.yml` with a concurrent `frontend-verify` job (`npm ci`, `tsc --noEmit`, `vite build`).

## Migration Changes

| Revision | Summary |
| --- | --- |
| `20261227_0005` | `customers`, `product_categories`, `rental_products`, `product_variants`, `rental_assets` metadata/lifecycle/custody columns + composite FK + P2-A RBAC capabilities |
| `20261227_0006` | `rental_orders` (optimistic `version`, no `pending_hold`), `rental_order_items` (includes `cancelled`), `asset_reservations.order_item_id` FK + P2-B RBAC capabilities |
| `20261227_0007` | `asset_custody_events`, `asset_operational_blocks` (canonical cleaning GiST exclusion), `rental_incidents`, `rental_incident_affected_reservations` + P2-C RBAC capabilities |

## Out-of-Scope Safeguards Verified

- No deposit refund policy, late-fee calculation, damage charge calculation, online payments, SaaS billing, Photo Delivery, AI image processing, custom domain, or page builder implemented.
- Order confirmation remains locked behind `RENTAL_CONFIRMATION_POLICY_APPROVED=false` by default.
- Pre-PR domain/security review fixes applied:
  - `POST /api/v1/rental/assets/{id}/handover` now strictly requires a tenant-owned `CONFIRMED` `RentalOrder` with a matching reserved item & active reservation (cannot bypass the confirmation policy gate).
  - `complete_cleaning`, `complete_maintenance` (`POST /maintenance-complete`), `mark_asset_available`, and `PATCH /api/v1/inventory/assets/{id}` prevent prematurely unlocking assets still `with_customer`, `in_repair`, `condition_grade='damaged'`, or with active blocks/open blocking incidents.
  - `return_asset` merges/reconciles overlapping unlinked active cleaning blocks cleanly without violating `excl_asset_blocks_no_overlapping_cleaning`.
  - Optional `orderId`/`reservationId` inputs on `return_asset` and `create_incident` validate tenant ownership (clean `404` instead of FK `500`), and `get_asset_conflicts` dynamically includes active future bookings while an asset is damaged/lost.

## Test Evidence (Post-Review Full Suite)

- `uv run ruff check .` -> `All checks passed!`
- `uv run pyright` -> `0 errors, 0 warnings, 0 informations`
- `uv run lint-imports` -> `Contracts: 6 kept, 0 broken.`
- `uv run pytest -v` (real PostgreSQL 16 Testcontainers) -> **`52 passed in 20.29s`** (21 unit + 31 integration/security/concurrency/migration across `0001`–`0007`)
- `docker compose config --quiet` -> exit `0`
- `frontend`: `npm run build` (`tsc --noEmit && vite build`) -> `✓ built in 629ms` (exit `0`)

## Reviewer Checklist

- [ ] Confirm P1 (`integration/p1-foundation`) is merged into `develop` prior to merging P2.
- [ ] Review migrations `0005`–`0007` upgrade/downgrade paths and composite foreign keys.
- [ ] Verify canonical cleaning buffer ownership (`ADR-004`) and absence of maintenance exclusion blocking future bookings.
- [ ] Verify confirmation policy gate (`ADR-005`) and optimistic concurrency handling.
- [ ] Confirm all Level 3 backend tests, static checks, and frontend TypeScript/Vite build pass.
