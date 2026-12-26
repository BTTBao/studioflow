# StudioFlow — Agent Engineering Rules (`AGENTS.md`)

These rules govern all AI agents and engineers contributing to **StudioFlow (DressRent-first)**.

## 1. Scope & Governance Boundaries

- **Do not expand business scope unilaterally.** Only implement features explicitly authorized in the active phase/batch.
- **Do not design or implement unapproved financial policies.** Deposit rules, cancellation penalties, late fees, and damage compensation require formal business approval.
- **Do not alter the locked technology stack** without an approved Architecture Decision Record (ADR):
  - Backend: Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x synchronous (`>=2.0.36,<2.2.0`; locked at `2.1.10`), PostgreSQL 16+, psycopg 3, Alembic.
  - Testing: `pytest`, `httpx`, `testcontainers` (real PostgreSQL — never SQLite for integration/concurrency tests).
  - Tooling: `uv`, `ruff`, `pyright`, `import-linter`, Docker Compose.
- **Do not access or migrate production databases.** Always use isolated local or Testcontainers PostgreSQL instances.
- **Do not commit secrets, `.env` files, private keys, or database dumps.** All runtime secrets must come from environment variables or a secret manager.
- **Do not push, merge to remote branches, create PRs, or deploy** without explicit user authorization.
- **Do not install external/untrusted Agent Skills** or unapproved third-party packages/scripts.
- **Do not overwrite uncommitted changes** and never touch sibling repositories outside `studioflow/`.
- **Do not automatically continue into the next phase** once the authorized batch is complete.

## 2. Architecture & Code Quality Standards

- **Layered Modular Monolith:**
  - `app.core` must not import from `app.db` or `app.modules`.
  - `app.db` must not import from `app.modules`.
  - Feature modules (`app.modules.*`) keep business logic inside application/domain services (`service.py`), not inside FastAPI route handlers (`router.py`).
- **Session & Transaction Discipline:**
  - Every HTTP request receives its own isolated synchronous SQLAlchemy `Session` via `get_db`.
  - Never share a `Session` across concurrent requests or threads.
  - Always roll back immediately on `IntegrityError` before mapping database errors to safe domain exceptions.
  - Never swallow unexpected errors with broad `except Exception` blocks that hide failures or leak DB internals/stack traces to clients.
- **Database & Migrations:**
  - Every schema change requires a reviewed Alembic migration (never rely blindly on autogenerate for PostgreSQL extensions, composite FKs, or exclusion constraints).
  - PostgreSQL exclusion constraints must be verified by integration tests against real PostgreSQL.

## 3. Security & Multi-Tenancy Rules

- **Authentication:**
  - Hash passwords exclusively with Argon2 (`argon2-cffi`).
  - Issue short-lived JWT access tokens validating signature, explicit algorithm, `iss`, `aud`, `exp`, and `sub`. Never put passwords, refresh tokens, or sensitive claims into JWT payloads.
  - Issue high-entropy opaque refresh tokens; store **only** cryptographic hashes (SHA-256) in PostgreSQL. Enforce token rotation, revocation, and token-family reuse detection.
  - Never log JWTs, refresh tokens, passwords, or signing secrets.
- **Authorization (Default Deny):**
  - Canonical roles: `owner`, `manager`, `staff`, `cashier`.
  - Enforce capability-based authorization at both the API dependency layer and business services where appropriate.
  - Missing role/permission always denies (`HTTP 403`).
- **Server-Side Tenant Isolation:**
  - Derive tenant context exclusively from authenticated user membership in PostgreSQL (`tenant_memberships`).
  - Never trust a client-supplied `tenantId` in request payloads as proof of tenant authority.
  - Every tenant-scoped database query must require a verified `TenantContext` and enforce ownership + composite foreign keys.
  - Never return cross-tenant data or leak cross-tenant object existence on direct object reference attempts.
  - Unauthenticated spike endpoints (such as Phase 0's `/api/v1/spike/reservations`) must **never** be mounted on the production FastAPI app.
