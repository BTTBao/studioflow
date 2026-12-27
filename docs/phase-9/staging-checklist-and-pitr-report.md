# StudioFlow — Staging Infrastructure Checklist & PostgreSQL PITR Verification Report

**Date:** 2026-12-27  
**Target Environment:** Pre-Production Staging (`deploy/staging/`)  
**Alembic Head:** `20261227_0019`

## 1. Honest Verification Boundary: Local/CI vs Cloud Staging

| Capability | Isolated Local / CI Status | Cloud Staging Infrastructure Status |
|---|---|---|
| PostgreSQL 16 + Alembic `0001`–`0019` | **VERIFIED** (Testcontainers) | **NOT VERIFIED** (pending cloud DB provisioning) |
| Physical WAL Archiving + `pg_basebackup` + `recovery_target_time` PITR | **VERIFIED** (`test_p9c_isolated_postgres_wal_archiving_and_pitr_drill`) | **NOT VERIFIED** (requires managed Postgres / WAL archive bucket in cloud) |
| Redis 7 Distributed Rate Limiting & Crash-Safe ZIP Leases | **VERIFIED** (ephemeral `redis:7-alpine`) | **NOT VERIFIED** (requires cloud TLS Redis provisioning) |
| Private S3/R2 Object Storage + Orphan Reconciliation | **VERIFIED** (Moto S3 emulator) | **NOT VERIFIED** (requires Cloudflare R2 / S3 bucket & IAM credentials) |
| HTTPS Reverse Proxy + Secure Cookies + Restricted `/metrics` | **TEMPLATE VALIDATED** (`docker compose -f deploy/staging/docker-compose.staging.yml config --quiet`, `/metrics` bearer auth unit/integration tested) | **NOT VERIFIED** (requires TLS certs & DNS in staging) |

> **Important:** Logical `pg_dump`/`pg_restore` (verified in P8-C) and isolated container physical WAL PITR (verified in P9-C) prove our database schema, triggers, and PostgreSQL 16 recovery workflow are sound. Cloud staging PITR MUST still be executed once managed PostgreSQL and offsite WAL archiving are provisioned.

## 2. Isolated Physical PITR Drill Summary (`test_p9c_isolated_postgres_wal_archiving_and_pitr_drill`)

1. Started isolated `postgres:16-alpine` primary with `wal_level=replica`, `archive_mode=on`, `archive_command='cp %p /wal_archive/%f'`.
2. Applied migrations `0001`–`0019` and seeded baseline `T0_BASELINE_STUDIO`.
3. Captured physical base backup via `pg_basebackup -Ft -z -X none -c fast`.
4. Committed post-backup row `T1_BEFORE_ACCIDENT` (present only in WAL, not in base backup).
5. Recorded exact UTC recovery target timestamp `recovery_target_time`.
6. Committed accidental row `T2_AFTER_ACCIDENT` and executed `SELECT pg_switch_wal()`.
7. Extracted base backup into an isolated recovery `postgres:16-alpine` container with `recovery.signal`, `restore_command='cp /wal_archive/%f %p'`, `recovery_target_time`, and `recovery_target_action='promote'`.
8. Verified post-promotion state:
   - `alembic_version == '20261227_0019'`
   - `T0_BASELINE_STUDIO` PRESENT
   - `T1_BEFORE_ACCIDENT` PRESENT (replayed from WAL)
   - `T2_AFTER_ACCIDENT` ABSENT (stopped cleanly at target time)
   - Financial journal immutability triggers intact.

## 3. Target RPO / RTO Template (For Cloud Staging Sign-Off)

- **Target RPO:** <= 5 minutes (continuous WAL archiving to encrypted object storage with `archive_timeout=300s`).
- **Target RTO:** <= 30 minutes (base backup restore + WAL replay + `/readyz` verification).
- **Backup Retention:** Daily base backups retained 30 days; WAL segments retained 14 days; encrypted at rest via cloud KMS.

## 4. Staging Deployment Pre-Flight Checklist

- [ ] Provision managed PostgreSQL 16+ with continuous WAL archiving & automated PITR enabled.
- [ ] Provision managed Redis 7+ with TLS (`rediss://`) and auth enabled.
- [ ] Provision private S3 / Cloudflare R2 bucket (public access blocked, no public-read ACLs, scoped IAM key).
- [ ] Inject secrets via secret manager (`STAGING_DATABASE_URL`, `STAGING_JWT_SECRET_KEY`, `STAGING_REDIS_URL`, `STAGING_S3_*`, `STAGING_METRICS_BEARER_TOKEN`).
- [ ] Issue TLS certificate for `staging.studioflow.vn` and configure `deploy/staging/nginx.staging.conf`.
- [ ] Verify `AUTH_COOKIE_SECURE=true`, `CORS_ORIGINS=["https://staging.studioflow.vn"]`, and `TRUSTED_PROXY_IPS`.
- [ ] Verify financial safety gates remain CLOSED: `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`.
- [ ] Run `alembic upgrade head`, verify `GET /readyz` returns `200`, and run automated staging smoke checklist.
- [ ] Execute cloud staging PITR drill and record measured RPO/RTO before promoting to production.
