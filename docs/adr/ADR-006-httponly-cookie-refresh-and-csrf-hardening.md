# ADR-006: HttpOnly Cookie Refresh Transport, Double-Submit CSRF & Session Management

- **Status:** Accepted (Batch P4-A)
- **Date:** 2026-12-27

## Context
In Phases 1–3, the React operations console persisted the refresh token in browser `sessionStorage`. While isolated to the tab, any XSS vulnerability could exfiltrate a refresh token from `sessionStorage`. Moving toward multi-tenant B2B SaaS operations requires eliminating browser-storage token persistence and enabling users to audit and revoke active sessions.

## Decision
1. **HttpOnly Refresh Cookie (`sf_refresh_token`):**
   - Issued on `POST /api/v1/auth/login` and rotated on `POST /api/v1/auth/refresh` with `HttpOnly=true`, `Path=/api/v1/auth`, `SameSite=Lax` (configurable via `AUTH_COOKIE_SAMESITE`), and `Secure=true` in HTTPS production (`AUTH_COOKIE_SECURE=true`).
   - Browser SPA requests send `X-Auth-Transport: cookie`, causing the backend to return `refreshToken: null` in JSON so JavaScript never sees the refresh token.
   - Short-lived JWT access tokens live strictly in application memory (`StudioFlowClient`) and are never written to `sessionStorage` or `localStorage`.
2. **CSRF & Origin Hardening:**
   - Companion non-HttpOnly cookie `sf_csrf_token` (`Path=/`) is rotated alongside the refresh token.
   - Cookie-authenticated state-changing auth requests (`POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`) validate BOTH:
     1. Explicit `Origin` / `Referer` against `CORS_ORIGINS` (`allow_credentials=True`, never wildcard `*`).
     2. Constant-time double-submit equality between `sf_csrf_token` cookie and `X-CSRF-Token` request header (`HTTP 403 CSRF_VALIDATION_FAILED` on mismatch/absence).
3. **Session Binding & Revocation:**
   - Access tokens carry an optional non-sensitive `sid` claim referencing `RefreshSession.family_id`.
   - `get_current_principal` checks `user.is_active` first, then verifies that the `sid` family still has an unrevoked, unexpired session — so logging out, revoking a session, or detecting refresh-token reuse immediately invalidates active JWTs for that family.
   - Added `GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{sessionId}`, and `POST /api/v1/auth/sessions/revoke-others`.

## Production HTTPS & Origin Requirements
- Production deployments **MUST** set `AUTH_COOKIE_SECURE=true` and terminate TLS/HTTPS end-to-end.
- `CORS_ORIGINS` **MUST** list exact HTTPS frontend origins only (wildcards are forbidden when `allow_credentials=True`).
- If frontend and API reside on different apex domains, `AUTH_COOKIE_SAMESITE=none` with `AUTH_COOKIE_SECURE=true` is required; same-site subdomains (e.g., `app.studioflow.vn` + `api.studioflow.vn`) work with `SameSite=Lax`.
