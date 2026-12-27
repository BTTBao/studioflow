# StudioFlow — Batch P8 Specification & Production Readiness Assessment

**Migrations:** `20261227_0018_p8_photo_selections.py` (Alembic head `20261227_0018`)  
**Related ADR:** [ADR-010](../adr/ADR-010-s3-compatible-object-storage-and-observability.md)  
**Runbook & Staging Checklist:** [backup-restore-and-staging-runbook.md](./backup-restore-and-staging-runbook.md)

---

## 1. Photo Selection Domain Rules (`photo_asset_selections`)
- **Ownership boundary:** Selections are scoped per `(tenant_id, album_id, access_token_id, asset_id, selection_type)`. Multiple customer grants issued for the same album maintain completely independent favorite lists — selections from distinct recipients are never merged silently.
- **Eligibility:** Only `is_customer_visible = true` assets inside the authorized `published` album may be favorited. Hidden/private photos or cross-tenant/cross-album asset IDs return `404`.
- **Idempotency:** `PUT /favorite` uses PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`; `DELETE /favorite` is idempotent.
- **Revocation:** Revoking an access grant immediately blocks adding/removing favorites and exporting ZIPs (`403`).

## 2. Bounded ZIP Resource Limit Policy
Default limits (configurable via environment variables):
| Setting | Default | Purpose |
| --- | --- | --- |
| `PHOTO_ZIP_MAX_FILES` | `50` | Maximum photos per ZIP export |
| `PHOTO_ZIP_MAX_SOURCE_BYTES` | `104857600` (100 MiB) | Maximum aggregate original bytes streamed |
| `PHOTO_ZIP_MAX_ARCHIVE_BYTES` | `104857600` (100 MiB) | Maximum generated archive size on disk |
| `PHOTO_ZIP_MAX_DURATION_SECONDS` | `30.0` | Maximum export wall-clock processing time |
| `PHOTO_ZIP_MAX_CONCURRENT_JOBS` | `4` | Maximum concurrent ZIP exports per worker (`429` when busy) |

- Oversized requests fail fast with HTTP `422 ZIP_EXPORT_LIMIT_EXCEEDED` and instruct the customer to select fewer photos.
- Every temporary ZIP file is streamed in 64 KiB chunks and unlinked immediately after streaming or on any exception.

## 3. Observability Design
- **Structured JSON logs (`studioflow.http`):** Emit `timestamp`, `severity`, `request_id`, `correlation_id`, verified `tenant_id` (when authenticated), `method`, `path` (query strings stripped), `status_code`, `latency_ms`, `outcome`, and sanitized `error_code`. Never logs tokens, cookies, grant URLs, presigned URLs, or passwords.
- **Endpoints:**
  - `GET /livez` & `GET /health`: liveness only (no DB or storage calls).
  - `GET /readyz`: bounded PostgreSQL `SELECT 1` (`statement_timeout=2000ms`), Alembic revision check (`20261227_0018`), and configured `PhotoStorageAdapter.health_check()`.
  - `GET /metrics`: Prometheus text exposition with strictly low-cardinality labels (`photo_upload_total`, `photo_preview_failure_total`, `photo_download_total`, `photo_zip_error_total`, `auth_denial_total`, `portal_rate_limited_total`, `storage_operation_latency_ms_*`, `postgres_up`, `migrations_up_to_date`, `photo_storage_up`).

## 4. Unresolved Production Infrastructure Dependencies
1. Provisioned Cloudflare R2 / AWS S3 private bucket with IAM credentials injected via secret manager (no real cloud bucket tested in CI; Moto S3 HTTP emulator verified locally and in CI).
2. Managed PostgreSQL WAL archiving / PITR infrastructure (Barman, pgBackRest, RDS/Cloud SQL automated PITR) — **PITR is NOT VERIFIED** in local/CI environments.
3. Shared Redis / distributed rate-limit store for multi-worker production deployments (current `SlidingWindowRateLimiter` and `ZipExportLimiter` are per-process).
4. TLS termination, reverse proxy header trust (`X-Forwarded-For`, `X-Forwarded-Proto`), and external error-reporting sink (e.g., Sentry).
5. Formal stakeholder approval of commercial rental deposit/cancellation/damage policies and verified external payment reconciliation (all financial/confirmation gates remain `false` by default).
