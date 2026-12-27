# StudioFlow — Batch P9 Domain & Operations Specification

**Version:** 1.0  
**Date:** 2026-12-27  
**Migration Head:** `20261227_0019`

## 1. Studio Booking & Resource Scheduling Domain

### Entities (`20261227_0019_p9_studio_scheduling.py`)
- `studio_locations`: Tenant-scoped studio sites with validated IANA `timezone` (default `Asia/Ho_Chi_Minh`).
- `studio_rooms`: Tenant-scoped physical rooms belonging to optional `studio_locations`.
- `studio_resources`: Unified reservable resources (`studio_room`, `photographer`, `makeup_artist`, `equipment`, `other`) with unique `(tenant_id, code)` and optional tenant-scoped `staff_user_id`.
- `studio_bookings`: Tenant-scoped bookings (`draft`, `confirmed`, `completed`, `cancelled`), customer reference, session type, UTC `[starts_at, ends_at)`, `studio_timezone`, optimistic `version`, actor attribution, and mandatory `cancellation_reason` when cancelled.
- `studio_booking_resource_assignments`: Canonical reservation ledger with PostgreSQL GiST exclusion constraint `excl_studio_assignments_no_overlap` on `(tenant_id =, resource_id =, tstzrange(starts_at, ends_at, '[)') &&) WHERE (status = 'active')`.
- `studio_resource_unavailability`: Leave, maintenance, or studio closure intervals that block new confirmations while surfacing overlapping existing confirmed bookings.

### RBAC Matrix (Default-Deny)

| Capability | Owner | Manager | Staff | Cashier |
|---|:---:|:---:|:---:|:---:|
| `studio.resource:read` | Allow | Allow | Allow | Allow |
| `studio.resource:manage` | Allow | Allow | Deny | Deny |
| `studio.booking:read` | Allow | Allow | Allow | Allow |
| `studio.booking:manage` | Allow | Allow | Allow | Deny |
| `studio.booking:confirm` | Allow | Allow | Deny | Deny |

*Note: Being linked as `studio_resources.staff_user_id` grants zero additional RBAC capabilities.*

## 2. API Endpoints

### Studio Scheduling (`/api/v1/studio`)
- `GET /api/v1/studio/resources`
- `POST /api/v1/studio/resources`
- `PATCH /api/v1/studio/resources/{resource_id}`
- `POST /api/v1/studio/resources/{resource_id}/unavailability`
- `GET /api/v1/studio/bookings`
- `POST /api/v1/studio/bookings`
- `PATCH /api/v1/studio/bookings/{booking_id}`
- `POST /api/v1/studio/bookings/{booking_id}/confirm`
- `POST /api/v1/studio/bookings/{booking_id}/cancel`
- `POST /api/v1/studio/bookings/{booking_id}/complete`
- `GET /api/v1/studio/availability`

### Storage Reconciliation (`/api/v1/photo-albums`)
- `POST /api/v1/photo-albums/reconcile-storage` (Owner-only; default `dryRun=true`, explicit opt-in `dryRun=false` + `confirmDeleteOrphans=true`).

## 3. Observability Metrics (`/metrics`)

All metrics remain low-cardinality (zero tenant IDs, customer IDs, access tokens, or storage keys in labels). When `METRICS_BEARER_TOKEN` is configured, `/metrics` requires `Authorization: Bearer <token>`.

- `studioflow_postgres_up`
- `studioflow_migrations_up_to_date`
- `studioflow_photo_storage_up{backend="local|s3"}`
- `studioflow_redis_enabled`
- `studioflow_redis_up`
- `studioflow_zip_lease_active`
- `studio_scheduling_conflict_total`
- `portal_rate_limit_denied_total{bucket="..."}`
- `coordination_redis_error_total`
- `storage_reconciliation_runs_total{mode="dry_run|cleanup"}`
- `storage_reconciliation_orphans_found_total`
- `storage_reconciliation_orphans_deleted_total`

## 4. Guardrails Retained

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false`
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`
- No real payment gateways, no production financial settlement, no external cloud deployment.
