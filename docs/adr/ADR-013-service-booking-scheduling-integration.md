# ADR-013: Studio Service Booking & Scheduling Integration Architecture

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P10-B (`feature/p10-service-booking-integration`)

## Context

StudioFlow P9 introduced canonical Studio Booking & Resource Scheduling (`studio_bookings`, `studio_booking_resource_assignments` with GiST exclusion constraint `excl_studio_assignments_no_overlap`, and `studio_resource_unavailability`). Batch P10 introduces reusable versioned `studio_service_packages` and needs a booking workflow connecting packages, customers, sessions, optional DressRent orders, and downstream photo production without creating a competing availability engine.

## Decision

1. **Aggregate & Transaction Ownership**
   - `StudioServiceBooking` (`studio_service_bookings`) is the **Transaction Owner** for package-based service bookings.
   - It stores a frozen JSONB `package_snapshot_json` captured from an immutable `published` `StudioServicePackageVersion` at creation time. Modifying or publishing newer package versions never alters historical bookings.

2. **Explicit Multi-Session 1-to-Many Join (`studio_service_booking_sessions`)**
   - Rather than forcing a 1-to-1 FK between service bookings and `studio_bookings`, `studio_service_booking_sessions` maps one service booking to 1..N P9 `studio_bookings` (`session_sequence`, `is_current`, `rescheduled_from_session_id`).
   - This natively supports multi-session packages (e.g., studio portrait + outdoor session) AND non-destructive rescheduling history.

3. **Zero Duplicate Availability Engine**
   - Every scheduled session IS a real P9 `studio_bookings` row with `studio_booking_resource_assignments`.
   - `confirm_service_booking` locks assigned `studio_resources` in ascending UUID order, validates package resource requirements and `studio_resource_unavailability`, flips all sessions' assignments to `active`, and flushes inside a single PostgreSQL transaction so P9's `excl_studio_assignments_no_overlap` enforces atomicity (`23P01 -> HTTP 409 STUDIO_RESOURCE_CONFLICT` with full rollback).
   - `reschedule_service_booking_session` marks the prior `studio_booking` `cancelled` with audit reason and inserts + confirms the replacement `studio_booking` in one atomic transaction; if the new slot conflicts, the entire transaction rolls back so the prior confirmed booking is never lost.

4. **DressRent Decoupling & Financial Guardrail**
   - Optional `linked_rental_order_id` references a tenant- and customer-matched `rental_orders` record solely for operational status visibility (`costumeSecured: false` while draft).
   - Confirming a service booking NEVER confirms a DressRent order, NEVER reserves physical gown assets, and NEVER bypasses `RENTAL_CONFIRMATION_POLICY_APPROVED=false`.

5. **Idempotency & Optimistic Concurrency**
   - `studio_service_idempotency_records` scopes `Idempotency-Key` to `(tenant_id, operation, idempotency_key)` with SHA-256 payload fingerprinting (`409 IDEMPOTENCY_KEY_CONFLICT` on mismatched payload).
   - `studio_service_bookings.version` enforces optimistic concurrency (`409 STALE_VERSION`).

## Consequences

- Single source of truth for resource scheduling across standalone P9 studio bookings and P10 service bookings (verified via 15-way race: strictly `1 × 200`, `14 × 409`).
- Clean dependency layering preserved: `app.modules.studio_services` orchestrates `scheduling`, `catalog`, `rental`, and `photo_delivery` with zero reverse imports (10/10 `import-linter` contracts).
