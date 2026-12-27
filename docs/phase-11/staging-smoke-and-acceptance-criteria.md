# StudioFlow Pilot — Staging Smoke Test, Acceptance Criteria & Feedback

## 1. Local Staging-Like Verification vs. Cloud Staging Boundary

| Verification Area | Status | Evidence |
|-------------------|--------|----------|
| PostgreSQL 16 + Alembic Head `20261227_0023` | **VERIFIED (Local & CI)** | Full upgrade/downgrade round-trip & 138+ integration tests |
| Redis 7 Distributed Coordination | **VERIFIED (Local & CI)** | Testcontainers Redis 7 rate-limiter & ZIP lease tests |
| S3/R2 Private Object Storage Adapter | **VERIFIED (Local Moto Emulator)** | Contract, presigned TTL, revocation & reconciliation tests |
| Isolated PostgreSQL WAL PITR Drill | **VERIFIED (Local Container)** | `test_p9c_staging_and_pitr.py` |
| Notification Outbox Worker + `/readyz` Backlog | **VERIFIED (Local & CI)** | `test_p11a_notifications.py` & `test_p11c_pilot_readiness.py` |
| Restricted `/metrics` Bearer Token + HTTPS Cookie Flags | **VERIFIED (Local & CI)** | `test_p11c_pilot_readiness.py` |
| External Cloud Staging Deployment (Managed PG/Redis/R2/TLS) | **NOT YET PROVISIONED** | Requires cloud credentials, DNS/TLS, and managed bucket provisioning |

## 2. Repeatable Staging Smoke Test Checklist

1. Validate compose templates:
   - `docker compose -f docker-compose.yml config`
   - `docker compose -f deploy/staging/docker-compose.staging.yml config`
2. Verify `/livez` returns HTTP `200 {"status": "ok"}`.
3. Verify `/readyz` returns HTTP `200` with:
   - `dependencies.postgres.ok == true` and `migrationRevision == "20261227_0023"`
   - `dependencies.photoStorage.ok == true`
   - `dependencies.redis.ok == true` (when `REDIS_ENABLED=true`)
   - `dependencies.notifications.ok == true`
4. Verify `/metrics` returns HTTP `401` without `Authorization: Bearer <METRICS_BEARER_TOKEN>` and HTTP `200` with the valid token.
5. Verify staging safety gates reject `RENTAL_SANDBOX_CONFIRMATION_ENABLED=true` and `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=true`.
6. Execute the 14-step pilot operational workflow (`tests/integration/test_p11c_pilot_readiness.py`) and 14 Playwright E2E browser scenarios (`npm run test:e2e`).

## 3. Pilot Acceptance Criteria (GO / NO-GO)

- **Operational Pilot Readiness (Non-Financial): GO** when:
  - All backend unit/integration tests pass on PostgreSQL 16.
  - All 14 Playwright E2E scenarios pass.
  - All 12 `import-linter` contracts, Ruff, Pyright, and Vite production build pass.
  - Hosted GitHub Actions CI passes all required jobs.
  - `RENTAL_CONFIRMATION_POLICY_APPROVED=false` and sandbox finance flags remain disabled by default.
- **Production Financial Settlement & External Customer Messaging: NO-GO** until:
  - Deposit, cancellation, damage, and late-fee policies are formally signed off.
  - Cloud PostgreSQL, Redis, Cloudflare R2 / S3, TLS ingress, and approved email/Zalo provider credentials are provisioned.

## 4. Known Limitations

1. External customer email (SMTP/API), SMS, and Zalo messaging are intentionally disabled (`SmtpEmailAdapterContract` stub only); in-app notifications and simulated mock email operate safely for pilot walkthroughs.
2. DressRent rental order financial confirmation and real payment settlement remain policy-gated (`CONFIRMATION_POLICY_NOT_APPROVED`).
3. Presigned S3/R2 download URLs remain valid until short TTL expiry; proxy streaming is preferred when immediate revocation is mandatory.
4. Cloud staging infrastructure (managed DB, managed Redis, private R2 bucket, HTTPS reverse proxy) has not been provisioned externally yet.
5. Notification worker currently supports both scheduled/external worker loop invocation and authorized API batch trigger (`POST /api/v1/notifications/worker/process`).

## 5. Pilot Studio Feedback Capture Template

```markdown
### Pilot Session Feedback
- **Date:** YYYY-MM-DD
- **Studio Name (Pilot):**
- **Role Tested:** Owner / Manager / Staff / Cashier / Customer Portal
- **Workflow Area:** Branding / Staff / Packages / Service Bookings / Production / Photo Portal / Notifications / Dashboard / DressRent Custody
- **What Worked Well:**
- **Friction / Confusion Points:**
- **Missing Operational Capability (Non-Financial):**
- **Financial Policy Clarification Needed:**
- **Severity:** Blocker / Major / Minor / Suggestion
```
