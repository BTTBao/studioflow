# StudioFlow — Multi-Tenant Studio Operations & DressRent Platform

> **Current Baseline:** Batches P0–P11 merged into `develop` (Alembic head `20261227_0023`); Batch P12 pilot usability, workflow UI completeness, Vietnamese localization, and standalone notification worker daemon.
> **Safety Gates (Always Off by Default):** `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`. Real external customer messaging (SMTP/SMS/Zalo) and external payment gateways remain disabled until formally approved.

## Platform Capabilities

1. **Identity, Session Security & Multi-Tenant RBAC (`P1`, `P4`):** Argon2id passwords, short-lived JWT access tokens, HttpOnly refresh cookie rotation + reuse family revocation, CSRF double-submit protection, server-side `TenantContext`, 4 canonical roles (`owner`, `manager`, `staff`, `cashier`), controlled staff provisioning & one-time invite onboarding (`/accept-invite`), controlled Tenant Branding.
2. **DressRent Inventory, Custody & Operational Availability (`P0`, `P2`–`P5`):** Products, variants, physical assets, PostgreSQL GiST exclusion constraints, draft orders with optimistic concurrency, immutable quotes & terms acceptance, whole-order handover & partial return engine, custody/cleaning/maintenance separation, incident impact tracking, read-only availability calendar.
3. **Append-Only Double-Entry Financial Ledger (`P6`–`P7`):** PostgreSQL constraint-trigger enforced balanced journal entries, explicit separation of rental charge / reservation deposit / prepayment / security deposit / damage / late charge / refund / reversal (real-money settlement remains policy-gated).
4. **Private Photo Delivery & Mobile Customer Portal (`P7`–`P8`):** Local & S3/R2-compatible private storage adapter, image validation + EXIF stripping, hashed `#grant=` customer access links, HttpOnly portal sessions, per-grant photo favorites, bounded ZIP download, Redis distributed rate limiting & ZIP lease coordination.
5. **Studio Booking, Service Packages & Photo Production (`P9`–`P10`):** Multi-resource scheduling with PostgreSQL GiST exclusion constraints, immutable versioned Service Packages, multi-session Service Bookings with atomic rescheduling, Photo Production job/task workflow with delivery readiness gates.
6. **Transactional Outbox Notifications & Operations Analytics (`P11`–`P12`):** PostgreSQL outbox + standalone `python -m app.worker` polling/reminder daemon (`FOR UPDATE SKIP LOCKED`, leases, exponential backoff, dead-letter), read-only tenant-scoped Operations Dashboard (utilization, production workload, overdue rental health, attention items), Vietnamese (`vi`) default UI with `en` toggle.

## Technology Stack

- **Backend:** Python `3.13`, FastAPI, Pydantic v2, SQLAlchemy 2.x synchronous (`>=2.0.36,<2.2.0`; locked at `2.1.10`), PostgreSQL 16 (`btree_gist`), psycopg 3, Alembic (`0001`–`0023`), Redis 7.
- **Frontend:** React 19, TypeScript 5.8, Vite 6 (single multi-tenant SPA + standalone Customer Portal & Staff Invite Acceptance).
- **QA & Architecture Enforcement:** `uv`, `ruff`, `pyright`, `import-linter` (**12/12** layered contracts), `pytest`, `testcontainers`, Playwright E2E, GitHub Actions CI.

## Local Pilot Quick Start

### 1. Start PostgreSQL 16 & Redis 7
```powershell
docker compose up -d postgres redis
```

### 2. Migrate & Seed Synthetic Pilot Studio (Development/Test Only)
```powershell
cd backend
uv sync --python 3.13
$env:APP_ENV = "development"
$env:DATABASE_URL = "postgresql+psycopg://studioflow:studioflow_dev@127.0.0.1:5432/studioflow_dev"
$env:JWT_SECRET_KEY = "studioflow-local-dev-jwt-secret-key-at-least-32-bytes"
uv run alembic upgrade head
uv run python scripts/seed_pilot_demo.py
```

### 3. Run Backend API, Notification Worker & Frontend
```powershell
# Terminal 1 — FastAPI API
cd backend
$env:REDIS_ENABLED = "true"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Standalone Notification Outbox & Reminder Worker
cd backend
$env:REDIS_ENABLED = "true"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
uv run python -m app.worker

# Terminal 3 — React Frontend (http://localhost:5173)
cd frontend
npm ci
npm run dev
```

Or validate the full Docker Compose stack (including `api` + `worker` services):
```powershell
docker compose --profile full config -q
docker compose -f deploy/staging/docker-compose.staging.yml config -q
```

### 4. Production / Staging Tenant Provisioning CLI (Non-Demo)
```powershell
cd backend
# Invite-first (recommended — outputs one-time /accept-invite#token=... link once)
uv run python scripts/provision_tenant.py `
  --tenant-name "Atelier Saigon" `
  --owner-email "owner@atelier.vn" `
  --owner-name "Nguyen Lan Anh" `
  --mode invite
```

## Verification Commands

```powershell
# Backend static checks & full integration suite (requires Docker for PostgreSQL/Redis Testcontainers)
cd backend
uv run ruff check app tests scripts alembic
uv run pyright app tests scripts/seed_pilot_demo.py scripts/provision_tenant.py
uv run lint-imports
uv run pytest -v

# Frontend typecheck, build & Playwright E2E
cd frontend
npm run typecheck
npm run build
npm run test:e2e
```

## Governance & Key Documentation

- [AGENTS.md](AGENTS.md) | [BRANCHING_AND_CI.md](BRANCHING_AND_CI.md)
- [ADR-015: Notifications & Analytics](docs/adr/ADR-015-transactional-outbox-notifications-and-analytics.md)
- [Pilot Setup & Demo Seed Guide](docs/phase-11/pilot-setup-and-demo-seed-guide.md)
- [Studio Owner & Staff Workflow Guide](docs/phase-11/studio-owner-and-staff-workflow-guide.md)
- [Staging Smoke & Acceptance Criteria](docs/phase-11/staging-smoke-and-acceptance-criteria.md)
