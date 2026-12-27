# Batch P3 — Availability Calendar, Controlled Tenant Branding & Playwright E2E

## Summary

Integrates the three sequential Batch P3 feature branches into `develop` on top of the merged Batch P1 + Batch P2 baseline (`d410487`):

1. **`feature/p3-availability-calendar`**
   - Adds `GET /api/v1/rental/availability/calendar` protected by `RENTAL_RESERVATION_READ` and strictly scoped to authenticated `TenantContext`.
   - Explicitly separates **`booked`**, **`custody_unavailable`**, **`cleaning`**, and **`maintenance`** states without collapsing them.
   - Enforces half-open `[startsAt, endsAt)` interval semantics, date range validation (max 93 days), pagination, and informational-only disclosure.
   - Surfaces overdue physical custody (open-ended with `knownEndAt: null`), open damage/lost incidents, and explicit `conflicts[]` linking affected future reservation IDs without deleting or hiding reservations.
   - Adds read-only React `AvailabilityCalendarPage` timeline view.

2. **`feature/p3-tenant-branding`**
   - Adds Alembic migration `20261227_0008_p3_tenant_branding.py` (`tenant_brandings` table with PostgreSQL regex `CHECK` constraints for `#RRGGBB` colors + Owner-only `tenant.branding:manage` RBAC permission).
   - Adds `GET /api/v1/tenants/current/branding` (all active tenant members, safe default fallback when unconfigured) and `PATCH /api/v1/tenants/current/branding` (Owner-only; Manager/Staff/Cashier receive `403`).
   - Enforces strict security & accessibility controls: no arbitrary CSS/HTML/JS (`extra="forbid"`), strict `#RRGGBB` hex validation, trusted storage origin / safe `/assets/` image URL allowlist (rejects `javascript:`, `data:`, untrusted HTTPS origins, SVGs, traversal), and WCAG 2.1 contrast validation with accessible foreground fallbacks.
   - Adds shared `TenantBrandingProvider`, Owner-only `BrandingSettingsPage`, session re-hydration on reload, and immediate branding reset on logout or tenant switch.

3. **`feature/p3-frontend-e2e`**
   - Adds Playwright headless Chromium E2E suite (`frontend/e2e/studioflow.spec.ts`) running against a real FastAPI backend (`backend/scripts/e2e_server.py`), isolated PostgreSQL 16 database, real Alembic migrations `0001`–`0008`, and live Vite React frontend.
   - Covers all 10 required scenarios: staff login & session reload, catalog/customer/asset CRUD smoke, draft order creation & add/remove items, confirmation policy gate (`409 CONFIRMATION_POLICY_NOT_APPROVED`), Staff/Cashier restricted UI & backend `403`, Owner branding persistence across reload, Availability Calendar 4-state rendering & conflict surfacing, strict multi-tenant isolation, and logout/session cleanup with refresh-token revocation.
   - Extends `.github/workflows/phase0-ci.yml` with a parallel `e2e-verify` job backed by an isolated `postgres:16-alpine` service container.

## Migrations
- `20261227_0008_p3_tenant_branding.py` (`20261227_0007` → `20261227_0008 (head)`): creates `tenant_brandings` and seeds Owner-only `tenant.branding:manage` permission. Verified from empty PostgreSQL 16 DB (upgrade → downgrade → re-upgrade).

## Non-Financial Guardrails
- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` remains strictly enforced (verified in both backend integration tests and Playwright E2E).
- No unapproved financial workflows (deposit settlement, cancellation refund, late fees, damage compensation, payment gateway, SaaS billing) introduced.

## Verification
- `uv run ruff check .` — PASS
- `uv run pyright` — PASS (0 errors)
- `uv run lint-imports` — PASS (6 contracts kept, 0 broken)
- `uv run pytest -v` — PASS (full unit + PostgreSQL 16 integration + concurrency + security + empty-DB migration suite)
- `docker compose config --quiet` — PASS
- `frontend`: `npm run build` (`tsc --noEmit && vite build`) — PASS
- `frontend`: `npm run test:e2e` (Playwright headless Chromium, 6 test blocks / 10 required scenarios) — PASS
