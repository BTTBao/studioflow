# StudioFlow — Batch P3 Safe Implementation Plan

- **Status:** Planned (DO NOT START until authorized & P1/P2 PRs are reviewed)
- **Integration Branch (when authorized):** `integration/p3-ops-branding-e2e` (branched from `develop` once P1 + P2 merge, or stacked on `integration/p2-rental-core`)
- **Non-Financial Guardrail:** Order confirmation & financial settlement remain gated behind `RENTAL_CONFIRMATION_POLICY_APPROVED=false` until formal business policy sign-off.

---

## Branch 1: `feature/p3-availability-calendar`

### Scope
- **Tenant-Scoped Availability Calendar API:**
  - `GET /api/v1/rental/availability/calendar?startsAt=...&endsAt=...&assetId=...&variantId=...`
  - Protected by `require_tenant_permission(PermissionCode.RENTAL_RESERVATION_READ)` and strictly scoped to `ctx.tenant_id`.
- **Explicit Distinction of 4 States (Never Collapsed):**
  1. `booked`: active `asset_reservations` intervals overlapping `[startsAt, endsAt)`.
  2. `custody_unavailable`: physical asset currently `with_customer`, `in_repair`, or `lost` (plus open `damage`/`lost_asset` incidents).
  3. `cleaning`: active `asset_operational_blocks` with `block_type='cleaning'`.
  4. `maintenance`: active `asset_operational_blocks` with `block_type='maintenance'`.
- **Accurate Conflict Surfacing:**
  - Computes and returns explicit `conflicts[]` entries linking each overlapping active reservation against active maintenance/cleaning blocks, open incidents (`late_return`, `damage`, `lost_asset`, `maintenance_conflict`), and overdue custody states.
- **UI Slice:** Read-only timeline/calendar view in `frontend/src/pages/AvailabilityCalendarPage.tsx`.
- **Verification:** Unit tests for interval overlap classification + PostgreSQL integration tests verifying booked vs. custody vs. cleaning vs. maintenance separation, conflict surfacing, and cross-tenant isolation.

---

## Branch 2: `feature/p3-tenant-branding`

### Scope
- **Controlled Tenant Branding Persistence (`20261227_0008_p3_tenant_branding.py`):**
  - Table `tenant_brandings`: `tenant_id` (PK & FK -> `tenants.id`), `studio_name` (`VARCHAR(120)`), `logo_url` (`VARCHAR(512)` nullable, validated `https://` or relative `/assets/` only — NO `javascript:`/`data:` URLs), `primary_color` (`CHAR(7)` strict `#RRGGBB` regex), `accent_color` (`CHAR(7)` strict `#RRGGBB`), `surface_color` (`CHAR(7)` strict `#RRGGBB`), `updated_by_user_id`, `updated_at`.
  - **Strict Security Constraints:**
    - NO arbitrary CSS, HTML, or JavaScript inputs accepted or stored.
    - Single shared React frontend codebase — NO per-tenant fork or custom domain/page builder.
- **RBAC Protection:**
  - `GET /api/v1/tenants/current/branding` (any active tenant member).
  - `PATCH /api/v1/tenants/current/branding` (new permission `tenant.branding:manage` granted to **`owner`** ONLY; Manager/Staff/Cashier -> `403`).
- **Shared React Theme Provider:**
  - Hydrate `TenantBrandingTheme` on sign-in from `GET /api/v1/tenants/current/branding` via `applyTenantBrandingVars(...)` + Owner-only Branding Settings panel.
- **Verification:** Pydantic hex/URL validation unit tests + PostgreSQL integration tests (Owner updates succeed, Staff/Manager/Cashier get `403`, cross-tenant isolation, malicious CSS/JS/URL payload rejected with `422`).

---

## Branch 3: `feature/p3-frontend-e2e`

### Scope
- **Playwright E2E Suite (`frontend/e2e/`):**
  1. Staff login & session bootstrapping against live FastAPI + ephemeral PostgreSQL backend.
  2. Catalog & Physical Asset CRUD smoke (product/variant/asset creation & listing).
  3. Rental Draft Order workflow (create draft, add/remove item, verify confirmation policy gate message).
  4. Tenant authorization checks (verify Cashier/Staff cannot access restricted actions; verify backend `403` enforcement).
  5. Branding persistence smoke (Owner updates studio name & hex color -> reload -> CSS variables and header reflect persisted branding).
- **CI Integration:** Extend GitHub Actions workflow with frontend `npm run build` + headless Playwright smoke job.
