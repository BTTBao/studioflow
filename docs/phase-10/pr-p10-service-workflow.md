# Batch P10 — Studio Service Packages & Integrated Production Workflow

## Summary

Connects StudioFlow's core modules into one cohesive operational service workflow (`Service Package -> Service Booking -> Resource Scheduling -> Photo Session -> Photo Production -> Customer Delivery -> Operational Service Completion`) across three sequential feature branches while keeping all financial/confirmation safety gates strictly closed:

1. **P10-A (`feature/p10-service-packages`, migration `20261227_0020`)**
   - Tenant-scoped `studio_service_packages`, immutable `studio_service_package_versions` (protected by both API guards and PostgreSQL trigger `trg_studio_pkg_version_immutable`), and `studio_service_package_items`.
   - Seeds 8 default-deny P10 RBAC capabilities synchronized with `ROLE_PERMISSION_MATRIX`.
   - Adds `ServicePackagesPage` React UI and 10th `import-linter` contract (`Other modules do not depend on Studio Services`).

2. **P10-B (`feature/p10-service-booking-integration`, migration `20261227_0021`)**
   - `studio_service_bookings` (transaction owner with frozen JSONB package snapshot), explicit 1-to-many `studio_service_booking_sessions` linking to P9 canonical `studio_bookings`, and `studio_service_idempotency_records`.
   - Atomic multi-session/multi-resource confirmation reusing P9 deterministic resource locking, unavailability checks, and PostgreSQL GiST exclusion constraint (`excl_studio_assignments_no_overlap`) — 15-way race verified (`1 × 200`, `14 × 409`).
   - Safe atomic rescheduling preserving prior session history, optimistic concurrency (`409 STALE_VERSION`), optional DressRent order status visibility (`costumeSecured: false` while draft; never auto-confirms), and `ServiceBookingsPage` React UI.

3. **P10-C (`feature/p10-photo-production-workflow`, migration `20261227_0022`)**
   - `photo_production_jobs` (unique per service booking), `photo_production_tasks`, and append-only `photo_production_events`.
   - Workflow `not_started -> in_progress -> ready_for_review -> ready_for_delivery -> delivered` plus auditable `reopen` transitions.
   - Owner/Manager-only `/deliver` readiness gate requiring published linked album, active non-revoked customer access link, edited count >= target, and customer-visible album photos >= target before marking operational service completion (`financial_settlement_status` stays `unbilled_reference_only`).
   - Customer portal delivery status endpoint (`GET /api/v1/portal/albums/{id}/delivery-status`), `PhotoProductionBoardPage` UI, extended `CustomerPortalPage`, Playwright Scenario #13, ADR-013, ADR-014, and P10 specification.

## Safety Guardrails Preserved

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false`
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`
- Zero automatic financial journal postings, zero real-money transactions, zero cloud deployments.
