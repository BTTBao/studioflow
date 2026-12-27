# ADR-011: Multi-Tenant Studio Resource Scheduling & Concurrency Control

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P9-A (`feature/p9-studio-scheduling`)

## Context

StudioFlow expands beyond DressRent gown inventory into Studio Booking & Resource Scheduling (studio rooms, photographers, makeup artists, and reservable equipment). Scheduling must prevent double-booking across concurrent HTTP requests while preserving draft planning workflows, multi-resource atomicity, staff-vs-resource separation, and operational visibility when leave or maintenance overlaps already-confirmed sessions.

## Decision

1. **Canonical Resource Reservation Table with PostgreSQL GiST Exclusion Constraint**
   - `studio_booking_resource_assignments` stores both draft and confirmed assignments with `starts_at`/`ends_at` (UTC `timestamptz`) and `status IN ('draft', 'active', 'released', 'completed')`.
   - A PostgreSQL GiST exclusion constraint (`excl_studio_assignments_no_overlap`) enforces:
     `EXCLUDE USING gist (tenant_id WITH =, resource_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status = 'active')`.
   - Half-open intervals `[start, end)` allow back-to-back adjacent bookings (e.g., `09:00–11:00` and `11:00–13:00`).
   - Draft assignments (`status = 'draft'`) do not hold availability; cancelled (`released`) and completed (`completed`) rows preserve full audit history without blocking future slots.
   - PostgreSQL `23P01` (`exclusion_violation`) is mapped deterministically to HTTP `409 STUDIO_RESOURCE_CONFLICT`.

2. **Atomic Multi-Resource Confirmation & Deterministic Lock Ordering**
   - During confirmation, assigned `studio_resources` rows are locked with `SELECT ... FOR UPDATE` in ascending UUID order to eliminate lock-order deadlocks.
   - All assignments on a booking transition to `active` within a single PostgreSQL transaction; if any resource is unavailable or collides with another active booking, the entire transaction rolls back cleanly with zero partial reservations.

3. **Non-Destructive Unavailability & Conflict Surfacing**
   - `studio_resource_unavailability` (leave, maintenance, studio closure) blocks **new** confirmations (`409 STUDIO_RESOURCE_UNAVAILABLE`) while **never** silently deleting or mutating existing confirmed bookings.
   - Recording unavailability over existing confirmed bookings returns `affectedBookings` immediately and flags `hasConflicts: true` on `GET /api/v1/studio/availability`.

4. **Staff User != Schedulable Resource**
   - `studio_resources.staff_user_id` is an optional tenant-scoped foreign reference. Assigning a `Staff` user to a `photographer` resource does NOT elevate their RBAC permissions.

5. **Timezone Handling & Optimistic Concurrency**
   - All timestamps are validated as timezone-aware and normalized to UTC in PostgreSQL; `studio_timezone` (validated IANA zone, default `Asia/Ho_Chi_Minh`) is stored for tenant-local UI display.
   - `studio_bookings.version` enforces optimistic concurrency (`409 STALE_VERSION`) on updates and lifecycle transitions.

## Consequences

- Database-level guarantees survive multi-worker deployments and concurrent bursts (verified via 20-way race: strictly `1 × 200`, `19 × 409`).
- Zero impact on existing DressRent `asset_reservations` exclusion constraints or financial confirmation gates (`RENTAL_CONFIRMATION_POLICY_APPROVED=false`).
