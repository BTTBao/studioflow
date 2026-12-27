# ADR-010: S3/R2-Compatible Private Object Storage, Per-Grant Selections & Production Readiness

- **Status:** Accepted (Phase 8)
- **Date:** 2026-12-27
- **Context:** StudioFlow Platform — Photo Delivery Production Readiness

## Architectural Decisions

### 1. S3/R2-Compatible Private Object Storage (`S3CompatiblePhotoStorage`)
- Implements `PhotoStorageAdapter` alongside `LocalPrivatePhotoStorage` (which remains the zero-credential default for local development and CI).
- Targets private S3-compatible buckets (including Cloudflare R2 via custom `PHOTO_S3_ENDPOINT_URL`, `region="auto"`, `addressing_style="path"`, SigV4 signing).
- Enforces private objects only (no `public-read` ACLs, `CacheControl: private, no-store, max-age=0`), explicit connect/read timeouts, bounded retries (`max_attempts <= 5`), and multipart upload with automatic `abort_multipart_upload` cleanup on failure.
- Interrupted uploads clean up every partially uploaded object key if storage writes or PostgreSQL commits fail.

### 2. Proxy Streaming vs Short-Lived Presigned Downloads
- Default download mode (`PHOTO_PORTAL_DOWNLOAD_MODE="proxy"`) streams private objects through the FastAPI portal endpoint so grant revocation takes effect **immediately** on every request.
- Optional presigned mode (`PHOTO_PORTAL_DOWNLOAD_MODE="presigned"`) issues short-lived SigV4 URLs (`30–300s`, default `120s`), never logs signed URLs, and explicitly reports `immediateRevocationGuaranteed: false` because an already-issued signed URL remains valid at the object store until TTL expiry.

### 3. Per-Grant Photo Selections (`photo_asset_selections`)
- Customer favorites are keyed to `(tenant_id, album_id, access_token_id, asset_id, selection_type)` rather than shared blindly across the whole album.
- Independent recipients with distinct access grants for the same album never silently overwrite or merge each other's favorites.

### 4. Bounded Disk-Backed ZIP Export (`zip_exporter.py`)
- Uses `ZIP_STORED` (photos are already compressed), chunked streaming from `storage.open_stream()`, a disk-backed temporary archive cleaned up after streaming, strict limits on file count, aggregate source bytes, generated archive bytes, processing duration, and concurrent jobs (`BoundedSemaphore`).
- Sanitizes and deduplicates flat archive member names to prevent path traversal, collisions, and credential/storage-key leakage.

### 5. Structured Observability & Probe Separation
- `GET /livez` / `GET /health` are strictly lightweight liveness checks with zero DB/storage calls.
- `GET /readyz` verifies PostgreSQL (`statement_timeout=2000ms`), Alembic revision head, and configured storage reachability, distinguishing required dependencies from optional cloud services.
- `StructuredLoggingMiddleware` emits single-line JSON logs with `request_id`, `correlation_id`, server-verified `tenant_id`, route path without query strings, and sanitized error codes; `StudioFlowMetricsRegistry` exposes low-cardinality Prometheus metrics at `GET /metrics`.
