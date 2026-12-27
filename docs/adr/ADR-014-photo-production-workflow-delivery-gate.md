# ADR-014: Photo Production Workflow & Verified Delivery Completion Gate

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P10-C (`feature/p10-photo-production-workflow`)

## Context

Confirmed and completed studio photo sessions enter post-production (culling, retouching, color grading, QA review) before final delivery via the existing P7/P8 Photo Delivery system. StudioFlow must track deliverables against the booked package targets, surface customer favorites, prevent premature "delivered" claims, and separate operational completion from unapproved financial settlement.

## Decision

1. **Reuse Existing Photo Delivery Engine**
   - `photo_production_jobs` references existing tenant-scoped `photo_albums` (`fk_photo_prod_jobs_tenant_album`) and enforces customer consistency (`album.customer_id == job.customer_id`).
   - Zero duplicate album, asset, token, or storage tables are introduced.
   - Creating a job NEVER auto-publishes an album; publishing an album NEVER auto-grants customer access; cancelling a service booking NEVER deletes customer photo assets.

2. **Controlled Lifecycle with Append-Only Audit History**
   - Forward state machine: `not_started -> in_progress -> ready_for_review -> ready_for_delivery -> delivered`.
   - Documented revision path: `POST /api/v1/studio/production-jobs/{id}/reopen` transitions `ready_for_review`, `ready_for_delivery`, or `delivered` back to `in_progress` with a mandatory `reason`, appending a `job_reopened` row in `photo_production_events` and resetting `operational_completion_status` to `pending` if reopened after delivery.

3. **Hard Delivery Readiness Gate (`POST /api/v1/studio/production-jobs/{id}/deliver`)**
   - Restricted to `photo.production:deliver` (Owner/Manager only; Staff/Cashier receive `403`).
   - Rejects (`409 PRODUCTION_DELIVERY_NOT_READY`) unless ALL hold:
     1. Job status is `ready_for_delivery`.
     2. A `photo_album` is linked AND `album.status == 'published'`.
     3. At least one active, non-revoked, unexpired `photo_album_access_tokens` grant exists for the album.
     4. `edited_photos_completed_count >= required_edited_photos_count`.
     5. Customer-visible `photo_assets` count in the linked album `>= required_delivered_photos_count`.

4. **Operational Completion vs Financial Settlement Separation**
   - Finalizing delivery marks `studio_service_bookings.operational_completion_status = 'completed'` and `status = 'completed'` ONLY when all current studio sessions are `completed`.
   - `financial_settlement_status` strictly remains `'unbilled_reference_only'` with zero automatic ledger postings.

5. **Customer Portal Delivery Status**
   - `GET /api/v1/portal/albums/{album_id}/delivery-status` reuses existing HttpOnly `sf_portal_session` JWT validation (`decode_portal_jwt`) and live grant/album checks to display delivery progress in `CustomerPortalPage` without introducing a new public authentication system.

## Consequences

- Eliminates false "delivered" states when links are revoked, albums are still draft, or deliverable counts fall short.
- Keeps `app.modules.photo_delivery` completely independent of `app.modules.studio_services`.
