# Batch P12 — Pilot Usability, Workflow UI Completeness & Notification Worker

## Summary

Batch P12 resolves all confirmed Pilot 0 P1 blockers (`PILOT0-01` – `PILOT0-07`) and P2 usability/operational gaps (`PILOT0-08`, `PILOT0-09`, `PILOT0-10`, `PILOT0-12`, `PILOT0-13`, plus inherited variant size from `PILOT0-11`) while redesigning the StudioFlow frontend into a role-based, Vietnamese-first, mobile-responsive studio operations workspace.

No new backend domain modules were introduced, no database migrations were added (Alembic head remains `20261227_0023`), and all production financial/messaging safety gates remain strictly disabled.

## Feature Branches Integrated (`--no-ff`)

1. **`feature/p12-worker-and-onboarding`** (`5ecaa0d` → merged at `b153ec4`):
   - `PILOT0-01`: Fixed `SchedulingAnalyticsResponse.upcoming_confirmed_next_7d` JSON alias (`upcomingConfirmedNext7d`) so Operations Dashboard KPI renders numerically.
   - `PILOT0-02`: Added standalone synchronous notification & reminder worker daemon (`backend/app/worker.py`, `python -m app.worker`), `scan_all_tenants_operational_reminders`, `FOR UPDATE SKIP LOCKED` lease recovery, structured JSON logging, and Docker Compose `worker` service definitions (`docker-compose.yml` + `deploy/staging/docker-compose.staging.yml`).
   - `PILOT0-08` & `PILOT0-09`: Aligned pilot demo seed `package_snapshot_json` keys; replaced raw UUIDs with human-readable asset/booking codes and `Asia/Ho_Chi_Minh (+07:00)` timestamps in Dashboard attention items, notifications, and Custody/Incidents views.
   - `PILOT0-12`: Added `.gitattributes` and refreshed `README.md` for P0–P12.
   - `PILOT0-13`: Added production/staging-safe tenant onboarding CLI `backend/scripts/provision_tenant.py` (invite-first default or env-only password mode; zero CLI secret flags or log leakage).

2. **`feature/p12-workflow-ui-completeness`** (`6268ac3` → merged at `12bcb1d`):
   - `PILOT0-03`: Implemented `/accept-invite` (`AcceptInvitePage.tsx`) wired to verified `POST /api/v1/tenants/invites/accept` with immediate `#token=` fragment stripping, plus one-time invite link display & Copy button in `StaffManagementPage.tsx`.
   - `PILOT0-04`: Added UI workflows for Service Booking Reschedule, Photo Production task checklist + reopen + audit history, Photo Delivery multi-file batch upload (with local previews & partial-failure resilience) + draft edit + copy portal link, and Draft Editors for Service Packages, Studio Bookings, and Rental Policies. (Verified P5 DressRent UI already complete while keeping confirmation policy-gated.)
   - `PILOT0-05`: Added `frontend/src/utils/dates.ts` (`Asia/Ho_Chi_Minh`) and eliminated all hardcoded `2027-...` date defaults.

3. **`feature/p12-ux-mobile-vi-localization`** (`f192139` → merged at `041e042`):
   - **Role-Based Workflow UX:** Replaced flat 16-tab top navigation with 4–5 task-oriented primary hubs per role, contextual sub-tabs, and role-specific landing pages (Owner/Manager → `Hôm nay` Operations Dashboard, Staff → `Công việc của tôi` `MyWorkHomePage`, Cashier → `Thu ngân & Tài chính`).
   - `PILOT0-06`: Compact `58px` topbar, collapsible desktop sidebar, accessible `<1024px` slide-out mobile drawer (`Escape`-to-close, focus management), horizontal table wrappers (`.sf-table-wrap`), and `0px` page overflow across `390×844`, `768×1024`, and `1280×800`.
   - `PILOT0-07` & `PILOT0-10`: Default Vietnamese (`vi`) localization with `VI/EN` toggle (`frontend/src/i18n/index.tsx`), human-readable role/status badges (API/DB enum values unchanged), and product-wide subtitle (`Nền tảng vận hành Studio`).
   - `PILOT0-11` (Partial): Physical assets now display inherited variant size (`asset.sizeLabel ?? variant.sizeLabel ?? "—"`).
   - **E2E Suite:** Migrated all 14 historical scenarios to stable `data-testid` navigation and added Scenario #15 covering all P12 workflows and multi-viewport responsiveness; disabled Vite HMR during automated Playwright runs (`VITE_DISABLE_HMR=1`) for deterministic execution.

## Documentation Added

- `docs/adr/ADR-016-notification-worker-runtime.md`
- `docs/phase-12/ux-architecture-and-localization.md`
- `docs/phase-12/scope-and-acceptance-criteria.md`
- `docs/phase-12/pilot0-finding-resolution-matrix.md`
- `docs/phase-12/tenant-onboarding-runbook.md`
- `docs/phase-12/browser-acceptance-report.md`

## Local Verification Evidence

- **Ruff:** `uv run ruff check app tests scripts alembic` — **0 errors**
- **Pyright:** `uv run pyright app tests scripts/seed_pilot_demo.py scripts/provision_tenant.py` — **0 errors, 0 warnings**
- **import-linter:** `uv run lint-imports` — **12/12 contracts kept, 0 broken**
- **Backend pytest (PostgreSQL + Redis Testcontainers):** **141 / 141 PASSED** (135.90s)
- **Frontend Build:** `npm run typecheck && npm run build` — **53 modules transformed, 0 errors**
- **Playwright E2E Suite:** `npm run test:e2e` — **15 / 15 PASSED** (44.0s)
- **Live Pilot 12 Re-Run (Isolated PG + Redis + API + real `python -m app.worker` + Vite):**
  - Automatic notification delivery (`Chưa đọc: 3`) with zero manual clicks
  - `390×844`, `768×1024`, `1280×800`: `0px` horizontal overflow, `58px` topbar
  - `0` console errors, `0` uncaught page errors, `0` HTTP 5xx responses

## Safety & Known Limitations

- **Financial & Messaging Gates Unchanged:** `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`; no real SMTP/SMS/Zalo delivery.
- **Explicit Partial Scope (`PILOT0-11`):** Inherited variant size display is resolved; server-side search/filter and pagination UI for large tables (>50 records) remain deferred to a future batch.
- **Out of Scope:** P3 items `PILOT0-14`–`PILOT0-16` and external cloud deployment remain out of scope.
