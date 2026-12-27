# Batch P7 — Financial Correctness Audit + Photo Delivery Lite + Customer Portal

## Summary

Completes the P6 financial correctness audit & hardening and delivers multi-tenant Photo Delivery Lite with a branded, customer-facing portal on top of StudioFlow's shared React + FastAPI + PostgreSQL 16 platform.

## Feature Branches Included

1. **`feature/p7-finance-correctness-audit`** (`20261227_0016_p7_finance_audit_hardening.py`):
   - Added PostgreSQL `DEFERRABLE INITIALLY DEFERRED` constraint triggers enforcing `line_count >= 2`, `sum(debits) == sum(credits) > 0`, exact header-to-line total agreement, and consistent `order_id` at `COMMIT` (preventing partial or unbalanced postings even via direct SQL).
   - Added `BEFORE UPDATE OR DELETE` immutability trigger on `financial_manual_receipts`.
   - Eliminated silent deposit-to-revenue netting: introduced explicit `POST /api/v1/finance/orders/{orderId}/allocations` (`allocate_reservation_deposit`, `apply_rental_prepayment`) while keeping `security_deposit` strictly non-allocatable.
   - Updated settlement blockers so unresolved reservation deposits, unapplied rental prepayments, and pending/unrecorded refunds block `pending_settlement -> settled`.
   - Historical reversal on a `settled` order atomically reopens settlement status to `pending_settlement`.

2. **`feature/p7-photo-delivery-core`** (`20261227_0017_p7_photo_delivery.py`):
   - Added `photo_albums`, `photo_assets`, `photo_album_access_tokens`, and `photo_delivery_events` with tenant-scoped composite FKs and indexes.
   - Seeded 4 granular `photo.*` RBAC permissions (`photo.album:read/write/publish`, `photo.access:manage`).
   - Added `PhotoStorageAdapter` + `LocalPrivatePhotoStorage` (strict key validation, path-traversal defense, private tenant-scoped storage).
   - Added Pillow image verification (`JPEG`/`PNG`/`WebP` only, bounded size/pixels, decompression-bomb protection, EXIF-stripped previews & thumbnails).
   - Added album-scoped customer portal API (`/api/v1/portal/*`) with SHA-256 hashed access tokens, HttpOnly JWT cookie session exchange, live DB revocation/expiry validation, `Referrer-Policy: no-referrer`, `Cache-Control: private, no-store`, and rate limiting (`429`).

3. **`feature/p7-customer-portal`**:
   - Added Staff `"Photo Delivery"` management UI (`PhotoDeliveryPage.tsx`) for album creation, photo uploads (visible/private), publishing, customer link generation/revocation, and delivery history.
   - Added mobile-friendly branded Customer Portal (`/portal/albums/:albumId`, `CustomerPortalPage.tsx`) reusing the P3 `TenantBrandingProvider`, stripping `#grant=` immediately, rendering responsive gallery/lightbox/downloads, and cleanly showing revoked/expired error states.
   - Added Playwright E2E Scenario #14 covering the full Photo Delivery & Customer Portal journey + security checks while preserving all existing P0–P6 DressRent workflows.
   - Added [ADR-009](../adr/ADR-009-photo-delivery-lite-and-customer-portal.md) and [p7-finance-audit-and-photo-delivery-spec.md](./p7-finance-audit-and-photo-delivery-spec.md).

## Safety Constraints Verified

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (unchanged default)
- `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false` (unchanged default; fail-closed in staging/production)
- `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false` (unchanged default; fail-closed in staging/production)
- Real-money financial settlement remains **NO-GO** until commercial policies and verified external payment reconciliation are approved.
