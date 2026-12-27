# PR: Batch P2 — DressRent Core Domain (Non-Financial Foundation) + Vertical-Slice React UI

- **Source Branch:** `integration/p2-rental-core`
- **Target Branch:** `develop` *(explicitly stacked on `integration/p1-foundation` because P1 has not yet merged into `develop`)*
- **Status:** Ready for review (not pushed / PR not opened yet — awaiting explicit authorization)

## Summary

Delivers the non-financial DressRent operational core across three sequential feature branches plus vertical-slice React + TypeScript operational screens compatible with future Tenant Branding and Photo Delivery modules.

## Feature Branches Included

1. **`feature/p2-catalog-inventory`** (`a2edaeb`, merged `aac16df`): Customers, product categories, rental products, product variants, extended physical asset lifecycle/custody metadata (`Product != Physical Asset`), paginated tenant-scoped APIs, historical asset delete protection (`409 ASSET_IN_USE`), migration `20261227_0005`, and initial React + TypeScript Vite app with Tenant Branding CSS theme layer and Catalog/Assets UI slice.
2. **`feature/p2-rental-orders`** (`afd2e71`, merged `69566ec`): Draft rental orders & items (including `cancelled` item status and explicit price snapshot fields without unapproved pricing calculations), optimistic concurrency control (`version` -> `409 STALE_VERSION`), explicit confirmation policy gate (`409 CONFIRMATION_POLICY_NOT_APPROVED`), separate atomic technical reservation service, migration `20261227_0006`, and Draft Orders UI slice.
3. **`feature/p2-asset-custody-blocks`** (merged into `integration/p2-rental-core`): Separate physical custody ledger (`asset_custody_events`), canonical operational cleaning/maintenance blocks (`asset_operational_blocks` with partial GiST non-overlap for active cleaning blocks), operational incidents (`late_return`, `damage`, `lost_asset`, `maintenance_conflict`) with affected future reservation tracking, `POST /api/v1/rental-incidents/{id}/resolve`, conflict query endpoint, migration `20261227_0007`, and Custody & Incidents UI slice.

## Migration Changes

| Revision | Summary |
| --- | --- |
| `20261227_0005` | `customers`, `product_categories`, `rental_products`, `product_variants`, `rental_assets` metadata/lifecycle/custody columns + composite FK + P2-A RBAC capabilities |
| `20261227_0006` | `rental_orders` (optimistic `version`, no `pending_hold`), `rental_order_items` (includes `cancelled`), `asset_reservations.order_item_id` FK + P2-B RBAC capabilities |
| `20261227_0007` | `asset_custody_events`, `asset_operational_blocks` (canonical cleaning GiST exclusion), `rental_incidents`, `rental_incident_affected_reservations` + P2-C RBAC capabilities |

## Out-of-Scope Safeguards Verified

- No deposit refund policy, late-fee calculation, damage charge calculation, online payments, SaaS billing, Photo Delivery, AI image processing, custom domain, or page builder implemented.
- Order confirmation remains locked behind `RENTAL_CONFIRMATION_POLICY_APPROVED=false` by default.

## Reviewer Checklist

- [ ] Confirm P1 (`integration/p1-foundation`) is merged into `develop` prior to merging P2.
- [ ] Review migrations `0005`–`0007` upgrade/downgrade paths and composite foreign keys.
- [ ] Verify canonical cleaning buffer ownership (`ADR-004`) and absence of maintenance exclusion blocking future bookings.
- [ ] Verify confirmation policy gate (`ADR-005`) and optimistic concurrency handling.
- [ ] Confirm all Level 3 backend tests, static checks, and frontend TypeScript/Vite build pass.
