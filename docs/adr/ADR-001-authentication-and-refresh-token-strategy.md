# ADR-001: Authentication and Refresh Token Strategy

- **Status:** Accepted (Phase 1 — Batch P1)
- **Date:** 2026-12-26
- **Scope:** StudioFlow Backend (`app.core.security`, `app.modules.identity`)

## Context

StudioFlow requires production-grade authentication for studio staff across multiple tenants without leaking credentials, storing plaintext session secrets, or enabling silent session hijacking.

## Decision

1. **Password Hashing — Argon2id (`argon2-cffi`):**
   - Passwords are hashed using Argon2id with `argon2.PasswordHasher()` defaults.
   - Unknown emails run a dummy Argon2 verification (`verify_dummy_password`) to reduce timing discrepancies between missing users and wrong passwords.
2. **Access Tokens — Short-Lived Signed JWT (`PyJWT`):**
   - Default TTL: `900s` (15 minutes), configurable via `ACCESS_TOKEN_TTL_SECONDS`.
   - Signed with HS256 using `JWT_SECRET_KEY` (required from environment/secret manager; minimum 32 bytes; fails closed if absent).
   - Claims are strictly non-sensitive: `sub` (user UUID), `iss`, `aud`, `iat`, `nbf`, `exp`, `jti`, `typ="access"`. No passwords, refresh tokens, or PII are placed inside JWT payloads.
   - Verification enforces signature, explicit algorithm list, `iss`, `aud`, `exp`, `nbf`, and `typ`.
   - Every authenticated request still verifies the user record is active (`users.is_active == True`) so disabling an account immediately blocks further API calls.
3. **Refresh Tokens — Opaque Tokens with Rotation & Family Reuse Detection:**
   - Refresh tokens are generated with `secrets.token_urlsafe(48)` (384 bits of entropy).
   - PostgreSQL (`refresh_sessions`) stores **only** the SHA-256 hex digest (`token_hash`), never the plaintext token.
   - Each login creates a `family_id`. Rotating a refresh token locks the row (`SELECT ... FOR UPDATE`), inserts a new session in the same `family_id`, and marks the old row `revoked_at` + `replaced_by_id`.
   - Presenting an already-rotated or revoked refresh token triggers **token family revocation** (all sessions in `family_id` are immediately revoked) and returns `HTTP 401 (TOKEN_REVOKED)`.
   - Logout (`POST /api/v1/auth/logout`) revokes the session family idempotently (`HTTP 204`).
4. **Secret & Logging Hygiene:**
   - Secrets use Pydantic `SecretStr` and are never logged. Tokens and passwords are never written to logs or error payloads.

## Consequences

- **Positive:** Compromise of database read access does not reveal usable refresh tokens; replay of a stolen rotated refresh token invalidates the entire session chain immediately; disabled accounts are locked out even before JWT expiration.
- **Trade-off:** Checking `users.is_active` on every authenticated request adds one fast primary-key lookup per request, which is acceptable at MVP scale and guarantees immediate disablement enforcement.
