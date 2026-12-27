# Batch P11 — Notifications, Studio Operations Analytics & Pilot Readiness

## Summary

Prepares StudioFlow for realistic operational use by a pilot studio across three sequential feature branches merged (`--no-ff`) into `integration/p11-notifications-analytics-pilot`:

1. **`feature/p11-notifications` — Transactional Outbox Notification Foundation:**
   - Alembic migration `20261227_0023_p11_notifications.py` adding `notification_templates`, `tenant_notification_preferences`, `notification_outbox_events`, `notification_deliveries`, and seeding `notification:read`, `notification:manage`, and `analytics:read` RBAC permissions.
   - Transactional outbox hooks coupled directly inside domain transactions for booking confirm/reschedule/cancel, production ready-for-delivery, delivery completion (strictly gated), album access link issued (zero raw token stored), plus an idempotent operational reminder scanner for expiring album grants and overdue rental returns.
   - Crash-safe lease worker (`FOR UPDATE SKIP LOCKED`), exponential backoff, dead-letter state, manual resend, pluggable `InAppNotificationAdapter`, `MockEmailNotificationAdapter`, and disabled `SmtpEmailAdapterContract`.
   - Strict payload sanitization & idempotent HTML escaping (never leaks tokens, grants, secrets, or unauthorized PII).
   - React **Notification Center** + Owner/Manager preferences & outbox/delivery history UI.

2. **`feature/p11-operations-analytics` — Tenant-Scoped Studio Operations Analytics:**
   - Read-only `app.modules.analytics` module (12th `import-linter` contract) protected by `analytics:read` (Owner/Manager only; Staff/Cashier 403).
   - Bounded windows (`<= 90 days`), validated IANA timezone (`Asia/Ho_Chi_Minh` default), clipped utilization `bookedMinutes / (windowDays * workingHoursPerDay * 60)` excluding `draft`/`cancelled` bookings, distinct multi-session service booking counting, honest `null` turnaround when zero jobs are delivered, overdue custody & incident health, paginated attention items, and explicit non-revenue disclaimer.
   - React **Operations Dashboard** with KPI cards, date/resource filters, staff workload, and drill-down links.

3. **`feature/p11-pilot-readiness` — Pilot Seed, 14-Step Operational Verification & Documentation:**
   - Deterministic, idempotent `backend/scripts/seed_pilot_demo.py` strictly restricted to `APP_ENV in ('development', 'test')`.
   - 14-step Pilot Operational Workflow integration test & extended staging readiness test (`/readyz` notification backlog, restricted `/metrics`, staging safety validators, closed DressRent confirmation gate).
   - Playwright E2E Scenario #14 verifying Notification Center, Preferences, Operations Dashboard, and Staff RBAC.
   - ADR-015, Pilot Setup & Demo Seed Guide, Studio Owner & Staff Workflow Guide, Staging Smoke & Acceptance Criteria, Known Limitations, and Pilot Feedback Template.

## Safety Boundaries Preserved

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (default)
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (default; refused in `staging`/`production`)
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (default; refused in `staging`/`production`)
- No real external email/SMS/Zalo sending; no external cloud deployment.

## Verification Checklist

- [x] `ruff check app tests scripts alembic` PASS
- [x] `pyright app tests` PASS (0 errors)
- [x] `lint-imports` PASS (12/12 contracts kept)
- [x] Alembic head `20261227_0023` upgrade/downgrade round-trip PASS
- [x] Full PostgreSQL + Redis + Moto pytest suite PASS
- [x] Frontend `npm run typecheck` + `npm run build` PASS
- [x] Full Playwright E2E suite (14/14 scenarios) PASS
- [x] Docker Compose config validation (dev + staging) PASS
