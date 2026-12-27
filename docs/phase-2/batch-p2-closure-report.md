# StudioFlow — Batch P2 Closure Report

**STATUS:** PASS

---

## Git

- **Starting branch and HEAD:** `integration/p1-foundation` (`9f0582d`, closed with P1 PR doc at `eea6cf5`)
- **Final integration branch and HEAD:** `integration/p2-rental-core` (explicitly branched from `integration/p1-foundation` because P1 has not yet merged into `develop`)
- **Feature branches:**
  - `feature/p2-catalog-inventory` (`a2edaeb`)
  - `feature/p2-rental-orders` (`afd2e71`)
  - `feature/p2-asset-custody-blocks` (`8a71b65`)
- **Local commits:** `eea6cf5` (P1 PR doc on `integration/p1-foundation`), `a2edaeb` (P2-A), `afd2e71` (P2-B), `8a71b65` (P2-C), plus Phase 2 ADRs/docs commit on `integration/p2-rental-core`
- **Local merge commits:** `aac16df` (P2-A), `69566ec` (P2-B), `6cbdf95` (P2-C) — all `--no-ff` into `integration/p2-rental-core`
- **Conflicts:** `0`
- **Working tree:** Clean (`nothing to commit, working tree clean`)
- **Remote push:** NO
- **PR created:** NO

---

## Backend

- **Models added/modified:**
  - Added (`app/modules/catalog/models.py`): `Customer`, `ProductCategory`, `RentalProduct`, `ProductVariant`
  - Extended (`app/modules/rental/models.py`): `RentalAsset` (`variant_id`, `size_label`, `condition_grade`, `lifecycle_status`, `custody_status`, `notes`, timestamps), `AssetReservation` (`uq_asset_reservations_tenant_id_id`, `order_item_id`)
  - Added (`app/modules/rental/models.py`): `RentalOrder` (optimistic `version`, no `pending_hold`), `RentalOrderItem` (includes `cancelled` status & optional price snapshot fields), `AssetCustodyEvent`, `AssetOperationalBlock`, `RentalIncident`, `RentalIncidentAffectedReservation`
- **Migrations:**
  - `20261227_0005_p2_catalog_inventory.py`
  - `20261227_0006_p2_rental_orders.py`
  - `20261227_0007_p2_custody_blocks_incidents.py`
- **Endpoints added:**
  - Customers: `GET|POST /api/v1/customers`, `GET|PATCH /api/v1/customers/{customer_id}`
  - Catalog: `GET|POST /api/v1/catalog/categories`, `GET|POST /api/v1/catalog/products`, `GET|PATCH /api/v1/catalog/products/{product_id}`, `GET|POST /api/v1/catalog/variants`, `PATCH /api/v1/catalog/variants/{variant_id}`
  - Inventory Assets (paginated): `GET|POST /api/v1/inventory/assets`, `GET|PATCH|DELETE /api/v1/inventory/assets/{asset_id}`
  - Rental Orders: `GET|POST /api/v1/rental-orders`, `GET|PATCH /api/v1/rental-orders/{order_id}`, `POST /api/v1/rental-orders/{order_id}/items`, `PATCH|DELETE /api/v1/rental-orders/{order_id}/items/{item_id}`, `POST /api/v1/rental-orders/{order_id}/confirm` (policy-gated)
  - Custody, Blocks & Incidents: `POST /api/v1/rental/assets/{asset_id}/{handover,cleaning-buffer,return,maintenance,cleaning-complete,mark-available}`, `GET /api/v1/rental/assets/{asset_id}/conflicts`, `GET /api/v1/rental/operational-blocks`, `GET|POST /api/v1/rental-incidents`, `POST /api/v1/rental-incidents/{incident_id}/resolve`
- **Domain invariants enforced:**
  - `Product != Physical Asset`; stable asset UUIDs; unique `(tenant_id, asset_code)`; composite FKs preventing cross-tenant references; historical asset deletion blocked (`409 ASSET_IN_USE`).
  - No `pending_hold`; no partial handover; partial return supported; draft orders NEVER reserve inventory; simultaneous draft updates guarded by optimistic `version` (`409 STALE_VERSION`); confirmation locked behind `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (`409 CONFIRMATION_POLICY_NOT_APPROVED`) while atomic multi-item technical reservation service is verified separately.
  - Physical custody separated from reservation expiry (`409 ASSET_IN_CUSTODY` prevents double handover); canonical cleaning buffer ownership in `asset_operational_blocks` with partial GiST non-overlap (`excl_asset_blocks_no_overlapping_cleaning`) and in-place reconciliation on on-time/early/late returns; maintenance & damage NEVER rejected by future bookings and never silently delete reservations; impacted future reservations recorded & surfaced; incident resolution requires Owner/Manager and blocks duplicate resolution (`409 INCIDENT_ALREADY_RESOLVED`).
- **Authorization rules:**
  - Extended canonical 4-role DB-seeded capability matrix across 19 non-financial capabilities (default deny): `rental.customer:*`, `rental.catalog:*`, `rental.order:*`, `rental.custody:manage`, `rental.incident:{read,write,resolve}` (incident resolution & order confirmation restricted to Owner/Manager; Staff operational; Cashier read-only in P2).

---

## Frontend

- **Screens implemented (`studioflow/frontend/` — React 19 + TypeScript + Vite 6):**
  - Staff Sign In (`App.tsx`) wired to `/api/v1/auth/login` + `/api/v1/tenants/current`
  - P2-A Vertical Slice: `CatalogAssetsPage.tsx` (physical assets table + add asset, catalog products/variants list, customers list + add customer)
  - P2-B Vertical Slice: `DraftOrdersPage.tsx` (draft order list, create draft order, detail view with add/remove items using optimistic `expectedVersion`, policy-gate notice)
  - P2-C Vertical Slice: `CustodyIncidentsPage.tsx` (physical custody & lifecycle status with Finish Cleaning / Mark Available controls, active cleaning/maintenance blocks, report incident & Owner/Manager resolve incident with impacted future booking count)
- **State management:** React hooks (`useState`, `useEffect`, `useCallback`, `useMemo`) with permission-aware UI controls and controlled CSS-variable Tenant Branding layer (`src/theme/branding.ts`: `studioName`, `logoUrl`, `primaryColor`, `accentColor`, `surfaceColor`) in a single shared codebase.
- **API integration:** Typed `StudioFlowClient` (`src/api/client.ts`) sending JWT Bearer + optional `X-Tenant-Id` against FastAPI with CORS configured.
- **Build results:** `npm run build` (`tsc --noEmit && vite build`) -> PASS (`34 modules transformed`, `✓ built in 553ms`, exit `0`).

---

## Tests (Full Level 3 Verification on `integration/p2-rental-core`)

- **Unit:** PASS — 21/21 passed (`test_schemas_and_errors.py`, `test_security.py`, `test_rbac_policy.py`, `test_catalog_inventory_schemas.py`, `test_rental_orders_rules.py`)
- **Integration:** PASS — 30/30 passed on real PostgreSQL 16 via Testcontainers (**51 passed in 17.36s**, 0 warnings)
- **Concurrency:** PASS — Phase 0 20-way spike (`1 × 201`, `19 × 409`), P1 20-way authenticated reservation (`1 × 201`, `19 × 409`), P2-B simultaneous draft order updates (`1 × 200`, `1 × 409 STALE_VERSION`), P2-B atomic multi-item reservation rollback on `23P01`
- **Security:** PASS — All P1 auth/RBAC/IDOR/cross-tenant/membership/disabled-user checks + P2 cross-tenant catalog/order/incident isolation + unauthorized incident resolution (`403` for Staff/Cashier, `404` cross-tenant) + duplicate resolution (`409`)
- **Migration:** PASS — Empty PostgreSQL 16 database upgraded through all 7 migrations (`0001`–`0007`), PostgreSQL catalog constraints/extensions verified, plus clean `downgrade base` -> `upgrade head`
- **Ruff:** PASS — `All checks passed!` (exit `0`)
- **Pyright:** PASS — `0 errors, 0 warnings, 0 informations` (exit `0`)
- **import-linter:** PASS — `Contracts: 6 kept, 0 broken.` (47 files, 128 dependencies, exit `0`)
- **Docker:** PASS — Docker Desktop `29.8.2` (Linux engine), `docker compose config --quiet` (exit `0`)
- **Frontend tests/build:** PASS — `tsc --noEmit && vite build` succeeded cleanly in `553ms` (no separate frontend unit test runner added in P2)

---

## Architecture

- **Decisions added:**
  - `ADR-004`: Separation of reservations, custody, canonical cleaning buffer ownership, and incidents (`docs/adr/ADR-004-custody-cleaning-buffer-and-incident-separation.md`)
  - `ADR-005`: Draft orders, optimistic concurrency, and explicit confirmation policy gate (`docs/adr/ADR-005-draft-order-confirmation-policy-gate.md`)
- **Known risks:**
  - `StudioFlow_Engineering_Spec_v1.2.md` / `v1.3.md` remain absent from the workspace.
  - Frontend currently focuses on functional staff operations with `tsc --noEmit && vite build` verification (Playwright/Vitest suites deferred to later batch).
  - Order-level whole-order handover & partial-return endpoints are intentionally prepared at the status/schema level and paired with asset-level custody APIs until confirmation policy unlocks `confirmed` orders in production.
- **Remaining business policy decisions:**
  - Deposit amount/percentage, cancellation refund schedule, late-fee policy, and damage compensation rules.
  - Approval to flip `RENTAL_CONFIRMATION_POLICY_APPROVED` after financial rules are finalized.
- **Compatibility with future Tenant Branding & Photo Delivery:**
  - Tenant Branding: Single shared React codebase already reads controlled CSS variables (`--sf-primary`, `--sf-accent`, `--sf-surface`) via `TenantBrandingTheme` (`studioName`, `logoUrl`, colors), ready for a future `tenant_branding` API without per-studio forks.
  - Photo Delivery: Clean `import-linter` modular DAG (`core` <- `db` <- `identity` <- `rbac` <- `tenancy` <- `catalog` <- `rental`) lets future `studio_booking` and `photo_delivery` modules attach beside `rental` reusing `TenantContext`, `Customer`, and RBAC capabilities without circular dependencies.

---

## PR Readiness

- **P1 PR readiness:** READY (`docs/phase-1/pr-p1-foundation.md`) — `integration/p1-foundation` (`eea6cf5`) -> `develop`
- **P2 PR readiness:** READY (`docs/phase-2/pr-p2-rental-core.md`) — `integration/p2-rental-core` -> `develop` (stacked on `integration/p1-foundation`; merge P1 into `develop` first, or open stacked PR)
- **Exact source and target branches:**
  - PR #1: `integration/p1-foundation` -> `develop`
  - PR #2: `integration/p2-rental-core` -> `develop` (after PR #1 merges)
- **Pending user approvals:**
  1. Grant `workflow` OAuth scope on `gh` (if pushing `.github/workflows/phase0-ci.yml`) and authorize pushing `main`, `develop`, `integration/p1-foundation`, and `integration/p2-rental-core`.
  2. Authorize opening PR #1 and PR #2.
  3. Approve deposit/cancellation/late-fee/damage business policies before unlocking order confirmation.

---

## Next Step

- **Decision:** **GO for P1 PR and P2 PR** (pending user authorization to push and open PRs).
- **Proposed P3 scope:**
  1. Approved confirmation, deposit/cancellation/late-fee policy module (only once formally signed off).
  2. Whole-order handover and partial-return operational workflows tying `rental_orders` directly to `asset_custody_events`.
  3. Availability calendar query API + frontend availability timeline & Playwright E2E smoke tests.
  4. Tenant Branding settings persistence (`tenants` branding config API) hydrated into the existing React theme provider.
