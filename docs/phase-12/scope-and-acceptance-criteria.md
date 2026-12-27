# Batch P12 — Scope & Acceptance Criteria

**Batch Name:** P12 — Pilot Usability, Workflow UI Completeness & Notification Worker  
**Integration Branch:** `integration/p12-pilot-usability`  
**Base Branch:** `develop` (`dc63eca`, Alembic head `20261227_0023`)

## Primary Objective

Resolve all confirmed Pilot 0 blockers (`PILOT0-01` through `PILOT0-13`, with inherited asset size resolved for `PILOT0-11` and remaining catalog search/pagination limitations documented transparently) so a Vietnamese studio can perform daily non-financial operations directly through the StudioFlow UI without developer intervention.

## In-Scope Deliverables

1. **P12-A (`feature/p12-worker-and-onboarding`):**
   - `PILOT0-01`: Align `upcomingConfirmedNext7d` API JSON serialization with TypeScript DTO and UI KPI card.
   - `PILOT0-02`: Standalone `python -m app.worker` notification & reminder daemon with Compose integration and ADR-016.
   - `PILOT0-08`: Align pilot demo seed `package_snapshot_json` keys with service booking expectations.
   - `PILOT0-09`: Replace raw UUIDs in Operations Dashboard attention items, notification bodies, and Custody/Incidents tables with human-readable asset/booking codes and `Asia/Ho_Chi_Minh (+07:00)` timestamps.
   - `PILOT0-12`: Add `.gitattributes`, refresh `README.md` for P0–P12, and extend Compose templates cleanly.
   - `PILOT0-13`: Production/staging-safe `backend/scripts/provision_tenant.py` CLI supporting invite-first onboarding and env-only password provisioning (zero CLI secret flags or log leakage).
2. **P12-B (`feature/p12-workflow-ui-completeness`):**
   - `PILOT0-03`: Browser staff invite acceptance route `/accept-invite` wired to verified `POST /api/v1/tenants/invites/accept`, with immediate URL fragment stripping (`#token=`) and one-time Copy Invite Link UX in Staff Management.
   - `PILOT0-04`: Complete workflow UI actions for Service Booking Reschedule, Photo Production task checklist + reopen + audit history, Photo Delivery batch multi-file upload + draft edit + copy portal link, and Draft Editors for Service Packages, Studio Bookings, and Rental Policies. (DressRent P5 UI audited and verified complete while keeping confirmation policy-gated.)
   - `PILOT0-05`: Replace all hardcoded `2027-...` form date defaults with dynamic `Asia/Ho_Chi_Minh (+07:00)` date utilities (`frontend/src/utils/dates.ts`).
3. **P12-C (`feature/p12-ux-mobile-vi-localization`):**
   - UX Architecture redesign: role-oriented 4–5 hub navigation, role-specific landing pages (`Hôm nay` for Owner/Manager, `Công việc của tôi` for Staff, `Thu ngân & Tài chính` for Cashier), contextual workflow sub-tabs, and secondary Administration hub.
   - `PILOT0-06`: Responsive layout (`390×844` mobile drawer + `58px` topbar, `768×1024` tablet, `1280×800` collapsible desktop sidebar) with zero horizontal page overflow.
   - `PILOT0-07`: Vietnamese-first UI (`vi` default + `en` toggle) with human-readable status/role labels and updated product-wide subtitle (`Nền tảng vận hành Studio`).
   - `PILOT0-11` (Partial): Display inherited variant size on physical assets (`asset.sizeLabel ?? variant.sizeLabel ?? "—"`).

## Explicitly Out of Scope (Preserved Safety Boundaries)

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (remains disabled)
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (remains disabled outside test fixtures)
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (remains disabled outside test fixtures)
- No real SMTP, SMS, or Zalo messaging integrations
- No new backend domain modules or cloud deployments
- Optional P3 enhancements `PILOT0-14`–`PILOT0-16` and full catalog search/pagination (`PILOT0-11` remainder) deferred to a future batch.
