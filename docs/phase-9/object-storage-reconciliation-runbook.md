# StudioFlow — Object Storage Orphan Reconciliation Runbook

**Owner:** Platform Engineering / Studio Owner  
**Endpoint:** `POST /api/v1/photo-albums/reconcile-storage`  
**Authorization:** Authenticated `Owner` role only (403 for Manager/Staff/Cashier)

## 1. Purpose & Safety Principles

Photo uploads store private originals, previews, and thumbnails in S3/R2 (or local private storage) and record metadata in PostgreSQL `photo_assets`. Interrupted uploads, network drops, or crashes can leave unreferenced objects or incomplete S3 multipart uploads.

Safety invariants enforced in code (`backend/app/modules/photo_delivery/reconciliation.py`):
1. **Report-only by default (`dryRun: true`)** — zero objects are deleted unless the operator explicitly opts in.
2. **Double opt-in for deletion** — requires BOTH `"dryRun": false` AND `"confirmDeleteOrphans": true`.
3. **Conservative grace period** — default `PHOTO_RECONCILE_GRACE_PERIOD_SECONDS=86400` (24 hours). Any object newer than the grace period is skipped (`gracePeriodSkippedObjects`) to prevent racing active uploads.
4. **Strict tenant prefix containment** — scans ONLY `tenants/{tenant_id}/`; cannot list, report, or delete any other tenant's objects.
5. **Active DB records protected** — re-verifies every candidate key is absent from `photo_assets` before deletion; customer originals referenced in PostgreSQL are never deleted.

## 2. Standard Operating Procedure

### Step 1: Run Report-Only Audit (Dry Run)
```bash
curl -sS -X POST https://staging.studioflow.vn/api/v1/photo-albums/reconcile-storage \
  -H "Authorization: Bearer <OWNER_ACCESS_TOKEN>" \
  -H "X-Tenant-Id: <TENANT_UUID>" \
  -H "Content-Type: application/json" \
  -d '{"dryRun": true, "gracePeriodSeconds": 86400}'
```

Inspect the JSON report:
- `orphanStorageObjects`: Unreferenced objects older than the grace period (candidates for cleanup).
- `gracePeriodSkippedObjects`: Recent unreferenced objects protected by grace period.
- `missingDbObjects`: **Alert immediately** — PostgreSQL references an object missing from storage! Investigate backup/restore before taking any destructive action.
- `staleMultipartUploadKeys`: Incomplete S3/R2 multipart uploads older than the grace period.
- `interruptedTmpObjects`: Leftover `.tmp` files (local storage).

### Step 2: Execute Controlled Cleanup (Only After Reviewing Report)
If `missingDbObjects` is empty and `orphanStorageObjects` / `staleMultipartUploadKeys` are confirmed safe to reclaim:
```bash
curl -sS -X POST https://staging.studioflow.vn/api/v1/photo-albums/reconcile-storage \
  -H "Authorization: Bearer <OWNER_ACCESS_TOKEN>" \
  -H "X-Tenant-Id: <TENANT_UUID>" \
  -H "Content-Type: application/json" \
  -d '{"dryRun": false, "confirmDeleteOrphans": true, "gracePeriodSeconds": 86400}'
```

### Step 3: Verify Idempotency
Re-run Step 1 (`dryRun: true`) and confirm `orphanStorageObjects: []` and `staleMultipartUploadKeys: []`.
