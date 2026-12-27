# StudioFlow — Backup/Restore Runbook & Staging Readiness Checklist

---

## 1. PostgreSQL Logical Backup & Restore Runbook (VERIFIED)

**Automated Verification Evidence:** `backend/tests/integration/test_p8c_observability_and_backup.py::test_isolated_postgres_pg_dump_and_pg_restore_preserves_schema_data_and_triggers` executes real `pg_dump -Fc` and `pg_restore` inside an isolated `postgres:16-alpine` container, validating Alembic head (`20261227_0018`), restored row counts, and survival of the PostgreSQL ledger immutability trigger (`prevent_financial_ledger_mutation()`).

### Backup Procedure
```bash
pg_dump \
  --format=custom \
  --no-owner \
  --file="studioflow_$(date -u +%Y%m%dT%H%M%SZ).dump" \
  "$DATABASE_URL"
```

### Restore & Validation Procedure
```bash
# 1. Create clean target database
createdb studioflow_restore_verify

# 2. Restore custom-format archive
pg_restore --no-owner --exit-on-error --dbname="studioflow_restore_verify" studioflow_YYYYMMDDTHHMMSSZ.dump

# 3. Validate Alembic migration head
psql -d studioflow_restore_verify -tAc "SELECT version_num FROM alembic_version;"
# Expected: 20261227_0018

# 4. Validate financial ledger immutability trigger survived restore (MUST fail with append-only error)
psql -d studioflow_restore_verify -c "UPDATE financial_journal_entries SET total_debit_vnd = 1;"
```

### Storage / Database Consistency Policy
- **Upload ordering:** Objects are written to private storage before PostgreSQL commit; failed commits trigger immediate best-effort orphan deletion.
- **Retention & Disaster Recovery:** Enable S3/R2 bucket versioning + lifecycle retention (e.g., 30-day noncurrent version retention) so restoring PostgreSQL to a prior snapshot never leaves dangling `photo_assets` keys whose objects were permanently purged.
- **Periodic reconciliation job (recommended for P9):** Scan object-store prefixes against `photo_assets` keys older than 24h to flag or prune abandoned orphan objects.

---

## 2. Point-in-Time Recovery (PITR) Status: **NOT VERIFIED**

Continuous WAL archiving (`archive_mode = on`, `wal_level = replica`, `archive_command` to encrypted object storage) and replay to a target `recovery_target_time` are **NOT VERIFIED** because managed WAL-archiving infrastructure is not provisioned in local/CI environments.

**PITR Prerequisites before Production Go-Live:**
1. Managed PostgreSQL with continuous WAL archiving (e.g., Cloud SQL PITR, AWS RDS PITR, or self-managed pgBackRest to private S3/R2).
2. Documented RPO/RTO targets and quarterly restore drill verifying replay to a timestamp prior to a simulated accidental deletion.
3. Synchronized bucket versioning retention >= PostgreSQL WAL retention window.

---

## 3. Staging Deployment Checklist (Do Not Deploy Without Authorization)

- [ ] **HTTPS & TLS:** Enforce HTTPS-only ingress (TLS 1.2+), HSTS header, and redirect HTTP -> HTTPS at reverse proxy.
- [ ] **Secure Cookie Flags:** Set `AUTH_COOKIE_SECURE=true`, `AUTH_COOKIE_SAMESITE=lax` (or `strict` if same-origin), and explicit `AUTH_COOKIE_DOMAIN` if using subdomains.
- [ ] **Trusted Origins & CORS:** Restrict `CORS_ORIGINS` strictly to exact staging HTTPS frontend origin(s); never use `*` with `allow_credentials=true`.
- [ ] **Reverse Proxy Header Trust:** Configure uvicorn/proxy `--forwarded-allow-ips` strictly to trusted ingress proxy IPs so `X-Forwarded-For` cannot be spoofed to bypass portal rate limits.
- [ ] **S3 / Cloudflare R2 Private Bucket:**
  - Block all public access (`BlockPublicAcls`, `BlockPublicPolicy`, `IgnorePublicAcls`, `RestrictPublicBuckets`).
  - Enable bucket versioning and lifecycle rule expiring incomplete multipart uploads after 24 hours.
  - Inject `PHOTO_S3_ACCESS_KEY_ID` and `PHOTO_S3_SECRET_ACCESS_KEY` via secret manager only.
- [ ] **Secrets Injection:** Inject `JWT_SECRET_KEY` (>= 32 random bytes) and `DATABASE_URL` via secret manager; never store in `.env` in version control.
- [ ] **Upload & Body Limits:** Align reverse proxy `client_max_body_size` (e.g., `20M`) with `PHOTO_MAX_UPLOAD_BYTES` (`15M`).
- [ ] **Observability & Metrics Protection:** Restrict `/metrics` to internal monitoring network / Prometheus scraper only (do not expose publicly on the internet). Route JSON logs to centralized log aggregation and attach sanitized error tracking.
- [ ] **Shared Rate-Limit Store:** Before scaling beyond 1 uvicorn worker, migrate `SlidingWindowRateLimiter` and `ZipExportLimiter` to a shared Redis backend.
- [ ] **Financial & Confirmation Guardrails:** Keep `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, and `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` in staging/production.
