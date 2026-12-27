# ADR-015 — Transactional Outbox Notifications, Operations Analytics & Pilot Readiness

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P11 (`integration/p11-notifications-analytics-pilot`)

## 1. Context

StudioFlow has completed DressRent core inventory/custody (P2–P5), append-only financial ledger foundations (P6–P7), private Photo Delivery + Customer Portal (P7–P8), Studio Booking & Resource Scheduling + Redis coordination (P9), and integrated Service Packages / Service Bookings / Photo Production (P10).

To prepare StudioFlow for realistic operational use by a pilot studio without prematurely enabling real-money transactions or unapproved external messaging providers, we need:
1. Reliable, tenant-scoped operational notifications coupled to domain state transitions.
2. Accurate, read-only studio operations analytics without introducing a separate analytics database.
3. Repeatable synthetic pilot seeding and staging readiness verification.

## 2. Architectural Decisions

### 2.1 Transactional PostgreSQL Outbox (`app.modules.notifications`)

- **Schema (Alembic `20261227_0023_p11_notifications.py`):**
  - `notification_outbox_events`: tenant-scoped outbox with unique `(tenant_id, dedupe_key)`, lease ownership (`lease_owner`, `lease_expires_at`), exponential backoff (`attempt_count`, `max_attempts`, `next_attempt_at`), and terminal `dead_letter` state.
  - `notification_deliveries`: per-channel delivery history with unique `(tenant_id, idempotency_key)` and `is_read` tracking for In-App notifications.
  - `notification_templates` and `tenant_notification_preferences`: tenant-scoped template and channel configuration.
- **Module Layering:** `app.modules.notifications` sits *below* `scheduling`, `studio_services`, `photo_delivery`, `rental`, and `analytics` (enforced by `import-linter` contract #11). Domain services invoke `enqueue_notification_event(...)` inside the **same PostgreSQL transaction** as the business mutation (`INSERT ... ON CONFLICT DO NOTHING RETURNING id`), eliminating dual-write gaps.
- **Delivery Semantics:** Explicitly **at-least-once**.
  - Worker claims eligible pending, retryable, or lease-expired (`lease_expires_at <= now`) rows via `SELECT ... FOR UPDATE SKIP LOCKED`.
  - Per-channel idempotency keys (`{outbox_event_id}:{channel}`) ensure already-sent channels are not re-dispatched when a sibling channel fails transiently.
  - `InAppNotificationAdapter` and `MockEmailNotificationAdapter` support idempotent replay; `SmtpEmailAdapterContract` remains disabled (`PermanentDeliveryError`) until an external provider is formally approved, and documents that raw SMTP cannot guarantee exactly-once delivery after ambiguous network timeouts.
- **Security & Privacy:**
  - `sanitize_notification_payload` strips sensitive key fragments (`token`, `grant`, `secret`, `password`, `cookie`, `jwt`, `authorization`, `signature`, `presigned`, `email`, `phone`, `x-amz-`), redacts `#grant=` / `Bearer ...` strings, and HTML-escapes all interpolated values idempotently.
  - Raw album access grant tokens are **never** stored in outbox payloads, delivery rows, or logs.

### 2.2 Read-Only Studio Operations Analytics (`app.modules.analytics`)

- **No separate analytics DB:** Queries run directly against existing indexed tenant-scoped PostgreSQL tables.
- **Module Layering:** `app.modules.analytics` sits at the top of the module graph (enforced by `import-linter` contract #12).
- **Metric Correctness Invariants:**
  - Bounded reporting window: maximum 90 days per request; validated IANA timezone (default `Asia/Ho_Chi_Minh`) converted to UTC half-open `[window_start_utc, window_end_utc)`.
  - Resource utilization formula: `clipped_active_or_completed_booked_minutes / (window_days * working_hours_per_day * 60)` with defensive interval merging. `draft` and `cancelled` bookings are strictly excluded from occupancy.
  - Multi-session `StudioServiceBooking` records are counted distinctly (`distinctServiceBookingsCount`) separately from individual `StudioBooking` sessions.
  - `averageTurnaroundHours` returns `null` when zero delivered jobs exist in the window (never fabricated).
  - Every analytics response carries an explicit `financialDisclaimer` clarifying that operational metrics do not represent verified revenue or profit.
- **RBAC:** Protected by `analytics:read`, granted to `owner` and `manager` only (`staff` and `cashier` receive HTTP 403).

### 2.3 Pilot Safety Gates Retained

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (default)
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (default; refused in `staging`/`production`)
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (default; refused in `staging`/`production`)
- `backend/scripts/seed_pilot_demo.py` refuses execution unless `APP_ENV in ('development', 'test')`.

## 3. Consequences

- Pilot studios can run the entire non-financial operational workflow end-to-end (branding, staff, packages, bookings, scheduling, photo production, customer portal delivery, notifications, and operations dashboard) with clear operational observability.
- Production financial settlement and real external customer messaging (SMTP/Zalo/SMS) remain intentionally gated behind stakeholder business-policy approval and cloud credential provisioning.
