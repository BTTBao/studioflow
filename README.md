# StudioFlow — DressRent-First Modular Platform

> **Current Status:** Phase 0 PASS, Batch P1 (Foundation) ready for PR, Batch P2 (DressRent Core Domain — Non-Financial + Vertical-Slice React UI) implemented on `integration/p2-rental-core`.
> Financial policies (deposits, cancellations, late fees, damage charges), online payments, Photo Delivery, Mobile App, and custom white-label domains remain intentionally out of scope.

## Technology Stack & Dependency Baseline

- **Backend:** Python `3.13`, FastAPI, Pydantic v2, SQLAlchemy 2.x synchronous (`>=2.0.36,<2.2.0`; locked at `2.1.10`), psycopg 3, Alembic, PostgreSQL 16+ (`btree_gist`)
- **Security:** `argon2-cffi` (Argon2id), `pyjwt` (HS256 signed JWT), SHA-256 hashed opaque refresh tokens
- **Frontend:** React 19, TypeScript 5.8, Vite 6 (single shared multi-tenant app with controlled CSS-variable Tenant Branding layer)
- **QA & Tooling:** `uv`, `ruff`, `pyright`, `import-linter`, `pytest`, `httpx`, `testcontainers` (real PostgreSQL — never SQLite), Docker Compose

## Architecture Overview

Layered modular monolith enforced by `import-linter` (6/6 contracts):

```text
app.main
  └── app.modules.rental   (inventory assets, reservations, draft orders, custody, blocks, incidents)
        └── app.modules.catalog  (customers, product categories, rental products, product variants)
              └── app.modules.tenancy  (tenant_memberships, TenantContext, capability dependencies)
                    └── app.modules.rbac     (roles, permissions, default-deny capability policies)
                          └── app.modules.identity (users, Argon2id, JWT, refresh token rotation)
                                └── app.db   (SQLAlchemy 2.x sync engine & per-request Session)
                                      └── app.core (config, security primitives, sanitized errors)
```

- **Governance:** [AGENTS.md](AGENTS.md) | [BRANCHING_AND_CI.md](BRANCHING_AND_CI.md)
- **ADRs:**
  - [ADR-001: Authentication and Refresh Token Strategy](docs/adr/ADR-001-authentication-and-refresh-token-strategy.md)
  - [ADR-002: Capability-Based Authorization](docs/adr/ADR-002-capability-based-authorization.md)
  - [ADR-003: Tenant Isolation Approach](docs/adr/ADR-003-tenant-isolation-approach.md)
  - [ADR-004: Custody, Cleaning Buffer, and Incident Separation](docs/adr/ADR-004-custody-cleaning-buffer-and-incident-separation.md)
  - [ADR-005: Draft Order Confirmation Policy Gate](docs/adr/ADR-005-draft-order-confirmation-policy-gate.md)
- **PR Descriptions & Reports:**
  - [Phase 0 Report](docs/phase-0/technical-closure-report.md)
  - [Batch P1 Closure Report](docs/phase-1/batch-p1-closure-report.md) | [P1 PR Description](docs/phase-1/pr-p1-foundation.md)
  - [Batch P2 Closure Report](docs/phase-2/batch-p2-closure-report.md) | [P2 PR Description](docs/phase-2/pr-p2-rental-core.md)

## Migrations (`0001` – `0007`)

| Revision | Scope |
| --- | --- |
| `20261226_0001` | `btree_gist`, `tenants`, `rental_assets`, `asset_reservations`, GiST no-overlap exclusion constraint |
| `20261226_0002` | `users`, `refresh_sessions` (Argon2id + SHA-256 refresh rotation/family revocation) |
| `20261226_0003` | `roles`, `permissions`, `role_permissions` + canonical 4-role seed |
| `20261226_0004` | `tenant_memberships` (server-side tenant isolation) |
| `20261227_0005` | `customers`, `product_categories`, `rental_products`, `product_variants`, extended `rental_assets` + P2-A permissions |
| `20261227_0006` | `rental_orders` (optimistic `version`, no `pending_hold`), `rental_order_items`, order-item reservation link + P2-B permissions |
| `20261227_0007` | `asset_custody_events`, `asset_operational_blocks` (canonical cleaning GiST exclusion), `rental_incidents`, `rental_incident_affected_reservations` + P2-C permissions |

## Quick Start & Verification

### Backend
```bash
cd backend
uv sync --python 3.13
uv run ruff check .
uv run pyright
uv run lint-imports
uv run pytest -v   # requires Docker Engine running for real PostgreSQL 16 Testcontainers
```

### Frontend (React + TypeScript)
```bash
cd frontend
npm install
npm run build      # tsc --noEmit && vite build
npm run dev        # http://localhost:5173
```

### Docker Compose Validation
```bash
docker compose config --quiet
```
