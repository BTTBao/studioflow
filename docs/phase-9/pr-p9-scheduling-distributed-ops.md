# Batch P9 — Studio Booking, Distributed Coordination & Staging Readiness

## Summary

Integrates three vertical slices into `develop` while preserving all P0–P8 DressRent, Financial Ledger, and Photo Delivery functionality and keeping production rental confirmation and financial settlement gates strictly closed:

1. **P9-A (`feature/p9-studio-scheduling`) — Studio Booking & Resource Scheduling**
   - Migration `20261227_0019_p9_studio_scheduling.py`: adds `studio_locations`, `studio_rooms`, `studio_resources`, `studio_bookings`, `studio_booking_resource_assignments` (with PostgreSQL GiST exclusion constraint `excl_studio_assignments_no_overlap` on active half-open intervals `[start, end)`), `studio_resource_unavailability`, and 5 default-deny RBAC permissions (`studio.resource:read/manage`, `studio.booking:read/manage/confirm`).
   - Full `draft -> confirmed -> completed` + `cancelled` lifecycle, deterministic multi-resource locking, optimistic concurrency (`version`), UTC storage with validated IANA `studio_timezone` (`Asia/Ho_Chi_Minh` default), non-destructive unavailability conflict surfacing, and React `StudioSchedulingPage`.
   - 20-way concurrent booking confirmation test verified: strictly `1 × 200`, `19 × 409`.

2. **P9-B (`feature/p9-distributed-coordination`) — Shared Redis Coordination & Object Storage Reconciliation**
   - Adds `redis>=5.2.0,<6.0.0` and `app/core/coordination.py` (cleanly inside `app.core`, preserving all 9 `import-linter` contracts).
   - Atomic Lua-scripted sliding-window rate limiter across multiple API workers (privacy-preserving hashed keys, zero raw tokens in Redis; fail-closed `503` on sensitive portal token exchange when Redis is unreachable).
   - Crash-safe TTL-backed distributed ZIP export leases (`RedisZipLeaseLimiter`) preventing permit leaks on worker crashes while enforcing global concurrency caps across workers.
   - Owner-only, report-only-by-default Object Storage ↔ PostgreSQL orphan reconciliation (`POST /api/v1/photo-albums/reconcile-storage`) with tenant prefix containment, conservative grace period, stale S3 multipart upload detection, double opt-in deletion, and idempotency.

3. **P9-C (`feature/p9-staging-readiness`) — Staging Readiness, Isolated WAL PITR Drill & E2E**
   - Adds `redis:7-alpine` to `docker-compose.yml`, updates `.env.example` (placeholders only), and adds `deploy/staging/docker-compose.staging.yml` + `deploy/staging/nginx.staging.conf` with restricted `/metrics` (`METRICS_BEARER_TOKEN` + CIDR allowlist), TLS, secure cookies, and multi-worker Uvicorn proxy headers.
   - Adds real isolated PostgreSQL 16 physical WAL archiving + `pg_basebackup` + `recovery_target_time` PITR drill (`test_p9c_isolated_postgres_wal_archiving_and_pitr_drill`) and automated staging smoke suite against PostgreSQL 16 + Redis 7 + Moto S3.
   - Extends Playwright E2E suite (Scenario #12) for Studio Booking lifecycle and Staff RBAC enforcement.
   - Adds ADR-011, ADR-012, P9 specification, Object Storage reconciliation runbook, and Staging Checklist & PITR report.

## Safety Guardrails Verified

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (default & staging template)
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (default & staging template)
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (default & staging template)
- Destructive object storage reconciliation disabled by default (`dryRun=true`).
- No real secrets committed; no external cloud deployment performed.
