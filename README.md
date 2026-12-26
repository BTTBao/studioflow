# StudioFlow — DressRent-First Modular Backend

> **Current Status:** Phase 0 PASS & Phase 1 (Batch P1 — Foundation) implemented on `integration/p1-foundation`.
> Financial policies (deposits, cancellations, late fees), Photo Delivery, Mobile App, and React UI are intentionally out of scope for Phase 1.

## Technology Stack & Dependency Baseline

- **Runtime:** Python `3.13` (`3.13.18` verified)
- **Web / Validation:** FastAPI, Pydantic v2 (`email-validator`), Uvicorn
- **Persistence:** SQLAlchemy 2.x synchronous (`>=2.0.36,<2.2.0`; locked at `2.1.10` in `backend/uv.lock`), psycopg 3 (`3.3.11`), Alembic (`1.20.1`), PostgreSQL 16+ (`btree_gist`)
- **Security:** `argon2-cffi` (Argon2id password hashing), `pyjwt` (HS256 signed JWT access tokens), SHA-256 hashed opaque refresh tokens
- **Testing & QA:** `pytest`, `httpx`, `testcontainers` (real PostgreSQL 16 — never SQLite), `ruff`, `pyright`, `import-linter`, Docker Compose

## Architecture Overview

StudioFlow follows a layered modular monolith enforced by `import-linter` (5/5 contracts):

```text
app.main
  └── app.modules.rental   (tenant-scoped assets, reservations, GiST exclusion guard)
        └── app.modules.tenancy  (tenant_memberships, TenantContext, capability dependencies)
              └── app.modules.rbac     (roles, permissions, default-deny capability policies)
                    └── app.modules.identity (users, Argon2id, JWT, refresh token rotation)
                          └── app.db   (SQLAlchemy 2.x synchronous engine & per-request Session)
                                └── app.core (config, security primitives, sanitized errors)
```

- **Agent governance:** [AGENTS.md](AGENTS.md)
- **Branching & CI:** [BRANCHING_AND_CI.md](BRANCHING_AND_CI.md)
- **Architecture Decision Records:**
  - [ADR-001: Authentication and Refresh Token Strategy](docs/adr/ADR-001-authentication-and-refresh-token-strategy.md)
  - [ADR-002: Capability-Based Authorization](docs/adr/ADR-002-capability-based-authorization.md)
  - [ADR-003: Tenant Isolation Approach](docs/adr/ADR-003-tenant-isolation-approach.md)

## Authentication Design

- `POST /api/v1/auth/login` — verifies email/password with Argon2id, rejects disabled users (`403`), issues short-lived JWT access token (`iss`, `aud`, `exp`, `nbf`, `iat`, `sub`, `jti`, `typ="access"`) and a 384-bit opaque refresh token (stored in `refresh_sessions` as SHA-256 hex digest only).
- `POST /api/v1/auth/refresh` — locks session row (`FOR UPDATE`), rotates refresh token within the same `family_id`. Presenting a revoked or previously rotated refresh token triggers **full token family revocation** (`401 TOKEN_REVOKED`).
- `POST /api/v1/auth/logout` — idempotently revokes the refresh session family (`204`).
- `GET /api/v1/auth/me` — validates Bearer JWT and active user status (`200`).

> **Required Environment Variable:** `JWT_SECRET_KEY` (minimum 32 UTF-8 bytes) must be supplied via environment variables or a secret manager. The app fails closed if `JWT_SECRET_KEY` is missing or too short.

## Permission Matrix (Default Deny)

| Permission Code | Owner | Manager | Staff | Cashier |
| --- | :---: | :---: | :---: | :---: |
| `tenant.member:read` | Yes | Yes | No | No |
| `tenant.member:manage` | Yes | No | No | No |
| `rbac.role:read` | Yes | Yes | Yes | Yes |
| `rental.asset:read` | Yes | Yes | Yes | Yes |
| `rental.asset:write` | Yes | Yes | No | No |
| `rental.reservation:read` | Yes | Yes | Yes | Yes |
| `rental.reservation:write` | Yes | Yes | Yes | No |
| `rental.reservation:release` | Yes | Yes | No | No |

## Tenant Isolation Strategy

- `TenantContext` is resolved server-side from `tenant_memberships` for the authenticated user (optionally disambiguated via `X-Tenant-Id`, which is strictly verified against active memberships).
- Production endpoints (`/api/v1/tenants/*`, `/api/v1/rental/*`) **never** accept `tenantId` in request bodies (`extra="forbid"` rejects body-smuggled tenant IDs with `422`).
- Cross-tenant reads/writes and IDOR attempts with valid foreign UUIDs return `404`; missing/disabled memberships and spoofed `X-Tenant-Id` headers return `403`.
- **Phase 0 Spike Endpoint Hardening:** `POST /api/v1/spike/reservations` has been moved to `app/modules/rental/spike_router.py` and is **not mounted** in the default production `create_app()` (returns `404`). It is mounted exclusively inside the Phase 0 concurrency test server fixture.

## Migration Notes

Apply all migrations from an empty PostgreSQL 16 database:

```bash
cd backend
uv run alembic upgrade head
```

| Revision | Description |
| --- | --- |
| `20261226_0001` | `btree_gist` extension, `tenants`, `rental_assets`, `asset_reservations`, composite FK, availability index, partial GiST exclusion constraint |
| `20261226_0002` | `users` (Argon2id hash, `is_active`), `refresh_sessions` (SHA-256 `token_hash`, `family_id`, rotation/revocation pointers) |
| `20261226_0003` | `roles`, `permissions`, `role_permissions` + deterministic seed of canonical roles and Phase 1 matrix |
| `20261226_0004` | `tenant_memberships` (`UNIQUE (tenant_id, user_id)`, role FK, `is_active`) |

## Quick Start & Verification

```bash
# 1. Install dependencies (Python 3.13)
cd backend
uv sync --python 3.13

# 2. Static & architectural gates
uv run ruff check .
uv run pyright
uv run lint-imports

# 3. Full unit + real PostgreSQL 16 Testcontainers suite (requires Docker Engine running)
uv run pytest -v

# 4. Validate Docker Compose
cd ..
docker compose config --quiet
```

## Batch P1 Verification Evidence

See [docs/phase-0/technical-closure-report.md](docs/phase-0/technical-closure-report.md) and [docs/phase-1/batch-p1-closure-report.md](docs/phase-1/batch-p1-closure-report.md) for exact command transcripts, security test matrices, concurrency distributions, and PostgreSQL catalog verification.
