# ADR-016: Standalone Notification Outbox & Operational Reminder Worker Runtime

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P12 (`feature/p12-worker-and-onboarding`)  
**Resolves:** `PILOT0-02`

## Context

Batch P11 introduced the transactional notification outbox (`notification_outbox_events`, `notification_deliveries`, `tenant_notification_preferences`) and the reminder scanner (`scan_operational_reminders`), but outbox claiming and reminder scanning were only invoked on demand through Owner/Manager API endpoints (`POST /api/v1/notifications/outbox/process` and `POST /api/v1/notifications/reminders/scan`). During Pilot 0 validation, creating a booking or triggering an overdue return produced zero automatic in-app notifications until an operator manually clicked the processing buttons.

## Decision

Introduce a standalone, synchronous Python background worker runtime at `backend/app/worker.py`, executed as:

```bash
python -m app.worker
```

### Runtime Architecture

1. **Module Boundary Compliance:** Placed at top-level `app/worker.py` (alongside `app/main.py`) so it orchestrates both `app.modules.notifications.worker` and `app.modules.studio_services.production_service` without breaking any of the 12 `import-linter` module layering contracts.
2. **Polling & Reminder Loop (`NotificationWorkerRunner`):**
   - Polls `notification_outbox_events` every `NOTIFICATION_WORKER_POLL_INTERVAL_SECONDS` (default `5.0s`, configurable `0.2–300s`).
   - Runs cross-tenant operational reminder scan (`scan_all_tenants_operational_reminders`) every `NOTIFICATION_REMINDER_SCAN_INTERVAL_SECONDS` (default `300.0s`, configurable `5–86400s`), iterating active tenants and reusing idempotency keys (`expiring-link:<token_id>`, `overdue-rental:<asset_id>:<date>`) so duplicate reminder rows are never created.
3. **Concurrency Safety & Crash Recovery:**
   - Reuses PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` with explicit processing leases (`NOTIFICATION_WORKER_LEASE_SECONDS`, default `30s`) and unique `worker_id`.
   - Multiple worker replicas can run concurrently without processing the same outbox row simultaneously.
   - If a worker crashes mid-lease, expired leases are safely reclaimed on a subsequent cycle and retried with exponential backoff until `max_attempts`, after which rows transition to `dead_letter`.
4. **Graceful Shutdown & Dependency Resilience:**
   - Handles `SIGTERM` and `SIGINT` by setting a stop event, completing the active cycle cleanly, and disposing the SQLAlchemy engine.
   - Transient PostgreSQL connectivity errors are logged as structured JSON without leaking credentials or crashing the loop permanently.
5. **Channel & Safety Boundaries:**
   - Only executes in-app notifications and simulated mock-email adapters (`email_provider="mock"`).
   - No real SMTP, SMS, or Zalo messaging is enabled or invoked.
   - No real financial state transitions are triggered by reminders.

### Compose & Deployment Integration

- Development (`docker-compose.yml`): Added optional `api` and `worker` services under `--profile full` while preserving the default `postgres` + `redis` services and `studioflow_pgdata` volume.
- Staging (`deploy/staging/docker-compose.staging.yml`): Added `worker` service using the same backend image, `python -m app.worker` entrypoint, `read_only` rootfs, `no-new-privileges`, health/dependency ordering, and restart policy.

## Delivery Semantics & Trade-Offs

- **Guaranteed Semantics:** **At-least-once delivery** for internal outbox processing, with database-level deduplication for in-app notifications and reminder enqueue idempotency keys.
- **Explicit Limitation:** Exactly-once delivery is NOT claimed for future external email/SMS providers that lack provider-side idempotency keys; operators must preserve idempotency when future external adapters are authorized.

## Verification

- `backend/tests/integration/test_p12a_worker_and_onboarding.py`:
  - Concurrent dual-worker race proves two workers never deliver the same outbox row twice.
  - Worker crash/restart recovery reclaims expired leases without losing events.
  - Multi-tenant reminder scan enqueues overdue rental and expiring album reminders without duplicate inflation.
- Live Pilot 12 runtime verification: `python -m app.worker` automatically scanned 2 tenants, enqueued 2 reminders, and delivered in-app notifications (`Chưa đọc: 3`) with zero manual UI button clicks.
