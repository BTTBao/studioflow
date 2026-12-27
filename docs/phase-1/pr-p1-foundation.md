# PR: Batch P1 — Identity, RBAC & Multi-Tenant Foundation

- **Source Branch:** `integration/p1-foundation`
- **Target Branch:** `develop`
- **Status:** Ready for review (not pushed / PR not opened yet — awaiting explicit authorization)

## Summary

Establishes StudioFlow's production authentication, capability-based authorization, and server-side multi-tenant isolation foundation on top of the Phase 0 PostgreSQL concurrency baseline, while isolating the unauthenticated Phase 0 spike endpoint to a test-only router.

## Feature Branches Included

1. `feature/p1-identity` (`9d9cfcd`, merged `f7a6720`): Argon2id password hashing, HS256 JWT access tokens (`iss`/`aud`/`exp`/`nbf`/`iat`/`sub`/`jti`/`typ`), opaque refresh tokens stored as SHA-256 hashes only, atomic rotation with token-family reuse revocation, logout revocation, and disabled user lockout.
2. `feature/p1-rbac` (`a44f06b`, merged `12786f2`): Database-backed `roles`, `permissions`, `role_permissions` with deterministic canonical seed (`owner`, `manager`, `staff`, `cashier` + 8 non-financial Phase 1 capabilities), default-deny capability policies, and `GET /api/v1/rbac/matrix`.
3. `feature/p1-tenant-isolation` (`56c2384`, merged `1b90e17`): `tenant_memberships`, server-side `TenantContext` resolution (`X-Tenant-Id` verified against active memberships), authenticated tenant-scoped Tenancy & Rental APIs forbidding client-supplied `tenantId`, test-only isolation of `/api/v1/spike/reservations` (`404` on production app), and 5/5 `import-linter` module boundary contracts.

## Migration Changes

| Revision | Summary |
| --- | --- |
| `20261226_0001` | Phase 0 baseline (`btree_gist`, `tenants`, `rental_assets`, `asset_reservations`, composite FK, GiST exclusion constraint) |
| `20261226_0002` | `users` and `refresh_sessions` (`token_hash` unique, `family_id`, `revoked_at`, `replaced_by_id`) |
| `20261226_0003` | `roles`, `permissions`, `role_permissions` + deterministic canonical seed |
| `20261226_0004` | `tenant_memberships` (`UNIQUE (tenant_id, user_id)`, FK to `tenants`, `users`, `roles`, `is_active`) |

## Authentication & Security Changes

- `JWT_SECRET_KEY` (minimum 32 UTF-8 bytes) required from environment; fails closed when unset/short; stored via Pydantic `SecretStr` and never logged.
- Refresh tokens are 384-bit opaque strings stored solely as SHA-256 digests; replay of a rotated/revoked token revokes the entire `family_id`.
- Default-deny capability checks enforced at both FastAPI dependency and service boundaries.
- Production payloads forbid `tenantId` (`extra="forbid"`); cross-tenant IDOR read/write attempts return `404`; spoofed `X-Tenant-Id` and missing/disabled memberships return `403`.
- Unauthenticated Phase 0 spike endpoint (`/api/v1/spike/reservations`) is unmounted in production `create_app()`.

## Test Evidence

- `uv run ruff check .` -> `All checks passed!`
- `uv run pyright` -> `0 errors, 0 warnings, 0 informations`
- `uv run lint-imports` -> `Contracts: 5 kept, 0 broken.`
- `uv run pytest -v` (real PostgreSQL 16 via Testcontainers) -> `39 passed` (16 unit + 23 integration/security/concurrency/migration; both Phase 0 spike and authenticated rental endpoint verified at 20 concurrent bookings -> `1 × 201`, `19 × 409`, `1` active row)
- `docker compose config --quiet` -> exit `0`

## Known Limitations

- User registration/invitation and membership management CRUD endpoints are deferred past P1.
- PostgreSQL Row-Level Security (RLS) is not enabled yet (isolation relies on mandatory `TenantContext` + composite FKs).
- Financial/deposit/cancellation/late-fee rules remain intentionally unimplemented pending business approval.
- Pushing `.github/workflows/phase0-ci.yml` requires `workflow` OAuth scope on `gh`.

## Reviewer Checklist

- [ ] Confirm `JWT_SECRET_KEY` secret handling and absence of token/password logging (`ADR-001`).
- [ ] Verify canonical 4-role permission matrix and default-deny semantics (`ADR-002`).
- [ ] Verify server-side `TenantContext` derivation and IDOR/cross-tenant protections (`ADR-003`).
- [ ] Confirm `/api/v1/spike/reservations` is NOT mounted in production `app/main.py`.
- [ ] Review Alembic migrations `0002`–`0004` upgrade and downgrade paths.
- [ ] Confirm no financial policies or out-of-scope features were introduced.
