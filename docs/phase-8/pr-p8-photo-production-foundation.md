# Batch P8 — Object Storage, Customer Photo Selection & Production Readiness

## Summary

Adds production-capable S3/R2-compatible private object storage, per-grant customer photo favorites with bounded disk-backed streaming ZIP downloads, and operational observability (structured JSON logging, separated liveness/readiness probes, low-cardinality Prometheus metrics, and verified PostgreSQL backup/restore procedures).

## Feature Branches Included

1. **`feature/p8-object-storage`**:
   - Implemented `S3CompatiblePhotoStorage` (`boto3`) supporting AWS S3 and Cloudflare R2 (`endpoint_url`, `region="auto"`, `path` addressing, SigV4, private bucket only, zero public-read ACLs, bounded timeouts/retries, multipart upload > 5 MiB with abort cleanup, and short-lived presigned URLs with explicit revocation caveat).
   - Added interrupted upload orphan cleanup in `upload_photo_asset` and `replace_unpublished_photo_asset`.
   - Updated `.env.example` with safe placeholder S3/R2 configuration (defaulting to `PHOTO_STORAGE_BACKEND=local`).
   - Added local & Moto S3 HTTP emulator integration tests (`test_p8a_object_storage.py`).

2. **`feature/p8-photo-selection`** (`20261227_0018_p8_photo_selections.py`):
   - Added `photo_asset_selections` scoped per `(tenant_id, album_id, access_token_id, asset_id, selection_type)` so independent customer access grants never merge or overwrite each other's favorites.
   - Added idempotent favorites APIs (`GET /favorites`, `PUT/DELETE /assets/{id}/favorite`).
   - Added bounded disk-backed streaming ZIP export (`POST /download-zip`, `zip_exporter.py`) enforcing `max_files`, `max_source_bytes`, `max_archive_bytes`, `max_duration_seconds`, and `max_concurrent_jobs`, safe flat deduplicated filenames, and automatic temp-file cleanup.
   - Extended `CustomerPortalPage.tsx` with favorite toggle, favorite count, favorites-only filter, Download Favorites ZIP, Download All ZIP, and error states.

3. **`feature/p8-observability-readiness`**:
   - Added `StructuredLoggingMiddleware` emitting JSON logs with `request_id`, `correlation_id`, verified `tenant_id`, route path without query strings, and secret redaction.
   - Separated `/livez` (lightweight liveness) from `/readyz` (bounded PostgreSQL + Alembic head + storage readiness) and added low-cardinality Prometheus `/metrics`.
   - Verified real PostgreSQL 16 `pg_dump -Fc` / `pg_restore` in an isolated Testcontainer (explicitly classifying continuous WAL PITR as `NOT VERIFIED`).
   - Extended Playwright E2E Scenario #14 for favorites persistence across reload, favorites-only filtering, favorites ZIP export, and oversized ZIP `422` rejection.
   - Added [ADR-010](../adr/ADR-010-s3-compatible-object-storage-and-observability.md), [p8-specification-and-readiness.md](./p8-specification-and-readiness.md), and [backup-restore-and-staging-runbook.md](./backup-restore-and-staging-runbook.md).

## Safety Guardrails Preserved

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false`
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`
- No production deployment, no real-money transactions, no real cloud credentials committed.
