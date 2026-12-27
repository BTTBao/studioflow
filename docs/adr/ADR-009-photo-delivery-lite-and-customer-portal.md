# ADR-009: Multi-Tenant Photo Delivery Lite & Branded Customer Portal

- **Status:** Accepted (Phase 7)
- **Date:** 2026-12-27
- **Context:** StudioFlow Platform — DressRent + Photo Delivery Lite

## Context & Problem Statement

Studios using StudioFlow need a secure, tenant-branded way to deliver finished photo albums to customers without requiring customers to create studio staff accounts, without storing raw binary images in PostgreSQL, and without exposing private object storage keys or leaking cross-tenant albums.

## Architectural Decisions

### 1. Isolated Feature Module (`app.modules.photo_delivery`)
- Implemented as a dedicated modular-monolith package with an enforced `import-linter` contract preventing `identity`, `rbac`, `tenancy`, `catalog`, `rental`, and `finance` from depending on `photo_delivery`.
- Reuses existing `customers`, `tenants`, `tenant_brandings`, `users`, and RBAC capabilities.

### 2. Separation of Album Publishing and Customer Access Grants
- Publishing an album (`draft -> published`) requires `photo.album:publish` (Owner/Manager only; Staff denied with HTTP `403`) and does **not** automatically issue a public link.
- Granting customer access (`photo.access:manage`, Owner/Manager only) explicitly creates an expiring, revocable `photo_album_access_tokens` row storing only the SHA-256 hash of a 256-bit `secrets.token_urlsafe(32)` token.

### 3. Private Storage Abstraction & Hardened Image Pipeline
- `PhotoStorageAdapter` protocol with `LocalPrivatePhotoStorage` for dev/test (enforcing strict tenant-scoped object key regex + root containment against path traversal) and clean extensibility for S3/R2/GCS in future production deployment.
- Uploads are read with hard byte limits (`PHOTO_MAX_UPLOAD_BYTES`, HTTP `413`), decoded via Pillow with decompression-bomb protection (`PHOTO_MAX_IMAGE_PIXELS`), restricted strictly to verified `JPEG`/`PNG`/`WebP` (ignoring client-supplied MIME types and filenames), and stripped of all EXIF/GPS metadata for customer previews and thumbnails.
- Raw storage keys are never returned to staff or customer APIs.

### 4. Short-Lived Album-Scoped Portal Sessions & Security Headers
- Delivery links pass the raw token in a URL hash fragment (`/portal/albums/{albumId}#grant={token}`), which browsers do not transmit in HTTP `Referer` headers or server query logs.
- The React customer portal immediately strips the fragment via `history.replaceState` and exchanges the token via `POST /api/v1/portal/photo-sessions/exchange` for a short-lived, HttpOnly, album-scoped JWT cookie (`sf_portal_session`, path `/api/v1/portal`).
- Every portal read/preview/download re-validates live PostgreSQL state (grant not revoked, not expired, album still `published`, asset `is_customer_visible=true`, album ID matches session) and enforces `Referrer-Policy: no-referrer`, `Cache-Control: private, no-store, max-age=0`, `X-Content-Type-Options: nosniff`, and sliding-window rate limiting (`429`).

### 5. Single Shared React Frontend with Tenant Branding
- Customer portal routes (`/portal/albums/:albumId`) render inside the shared `TenantBrandingProvider` from P3, hydrating studio name, logo, and controlled colors directly from `GET /api/v1/portal/albums/{albumId}` without creating separate per-tenant frontends.
