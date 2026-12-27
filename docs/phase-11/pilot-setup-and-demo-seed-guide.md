# StudioFlow Pilot Setup & Synthetic Demo Seed Guide

**Audience:** Engineering / Pilot Operations Setup  
**Batch:** P11 — Pilot Readiness

## 1. Prerequisites

- Docker Desktop / Docker Engine + Docker Compose v2
- Python 3.13 + `uv`
- Node.js 22+ + `npm`
- Local PostgreSQL 16 (via `docker-compose.yml`) and optional Redis 7 (`deploy/staging/docker-compose.staging.yml`)

## 2. Local Pilot Environment Bootstrap

```powershell
# 1. Start local PostgreSQL & Redis
docker compose up -d

# 2. Apply migrations up to Alembic head (20261227_0023)
cd backend
uv run alembic upgrade head

# 3. Seed deterministic synthetic pilot studio data (development/test ONLY)
$env:APP_ENV = "development"
uv run python scripts/seed_pilot_demo.py
```

## 3. Synthetic Demo Accounts (100% Fake — Never Use in Production)

Default password (override via `PILOT_DEMO_PASSWORD`): `PilotDemo#2026!`

| Role | Email | Capabilities |
|------|-------|--------------|
| Owner | `pilot-owner@demo.studioflow.vn` | Full branding, staff invites, packages, scheduling, production, delivery, notifications, analytics |
| Manager | `pilot-manager@demo.studioflow.vn` | Packages, bookings, production, delivery, notification management, operations analytics |
| Staff | `pilot-staff@demo.studioflow.vn` | Assigned operations, photo delivery uploads, in-app notifications (no analytics or notification prefs) |
| Cashier | `pilot-cashier@demo.studioflow.vn` | Read-only operational support & finance ledger views (no analytics or notification management) |

## 4. Seed Idempotency & Safety Guard

- Re-running `uv run python scripts/seed_pilot_demo.py` is safe and idempotent: if `PILOT_TENANT_ID` (`aaaaaaaa-1111-4111-8111-111111111111`) already exists, it prints `already_seeded=True` and inserts zero duplicate rows.
- The seed script **refuses to run** if `APP_ENV` is `staging` or `production`.
- Never load real customer names, phone numbers, emails, or real photographs into local demo seeds.

## 5. Pilot Safety Configuration Verification

Verify the following flags remain `false` in `.env` and staging configs:

```env
RENTAL_CONFIRMATION_POLICY_APPROVED=false
RENTAL_SANDBOX_CONFIRMATION_ENABLED=false
FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false
```
