# Tenant Onboarding Runbook (`provision_tenant.py` + `/accept-invite`)

**Audience:** Platform Operators / DevOps  
**Scope:** Staging and Controlled Pilot Environments (Non-Financial Operations)  
**Resolves:** `PILOT0-13` and `PILOT0-03`

## Safety Prerequisites

Before provisioning a new studio tenant:

1. Confirm the target `DATABASE_URL` points to the intended isolated staging or pilot PostgreSQL instance — **never** run `seed_pilot_demo.py` against staging or production.
2. Verify Alembic migrations are at single head (`20261227_0023`):
   ```bash
   cd backend
   uv run alembic heads
   uv run alembic current
   ```
3. Confirm financial safety gates remain closed unless formally approved:
   - `RENTAL_CONFIRMATION_POLICY_APPROVED=false`
   - `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`
   - `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`

## Recommended Mode: Invite-First Onboarding (`--mode invite`)

Invite-first mode avoids handling plaintext passwords on operator workstations. It atomically creates the `Tenant`, default `TenantBranding`, default `TenantNotificationPreference` records, and a hashed one-time Owner `StaffInvite` token.

```bash
cd backend
uv run python scripts/provision_tenant.py \
  --tenant-name "Áo Dài Sài Gòn Studio" \
  --owner-email "owner@studio-example.vn" \
  --owner-name "Nguyễn Minh Châu" \
  --studio-name "Áo Dài Sài Gòn Studio" \
  --primary-color "#1f3a5f" \
  --accent-color "#b45309" \
  --surface-color "#f8fafc" \
  --mode invite \
  --invite-hours 72 \
  --app-base-url "https://staging.studioflow.vn"
```

### What Happens Next

1. The CLI prints a one-time onboarding URL using a URL fragment (`https://staging.studioflow.vn/accept-invite#token=...`).
   - Only the SHA-256 hash is stored in PostgreSQL (`tenant_staff_invites.token_hash`).
   - The raw token is **never** written to structured logs or stored in plaintext.
2. Share the one-time URL privately with the studio Owner (e.g., encrypted channel).
3. The Owner opens `/accept-invite#token=...`:
   - The browser immediately strips `#token=` from the address bar and history via `window.history.replaceState`.
   - The Owner sets a strong password (minimum 12 characters) and submits `POST /api/v1/tenants/invites/accept`.
   - The invite is marked `accepted` atomically; replaying the link fails with HTTP `422 INVALID_INVITE`.
4. The Owner signs in at `/` and lands on **Tổng quan vận hành Studio** (`Hôm nay`).

## Alternative Mode: Environment-Variable Password (`--mode password`)

Use only when an automated staging bootstrap requires immediate Owner password login. **Passwords are never accepted as CLI flags** (to avoid shell history / `ps` exposure).

```bash
export STUDIOFLOW_OWNER_INITIAL_PASSWORD="<strong-12+-char-secret>"
uv run python scripts/provision_tenant.py \
  --tenant-name "Staging Verification Studio" \
  --owner-email "owner@staging-verify.vn" \
  --owner-name "Trần Quốc Bảo" \
  --mode password
unset STUDIOFLOW_OWNER_INITIAL_PASSWORD
```

## Post-Onboarding Verification Checklist

- [ ] Owner signs in and sees studio name + branding colors.
- [ ] Owner invites Manager/Staff/Cashier via **Quản trị → Nhân sự & Lời mời** and verifies `/accept-invite` flow.
- [ ] Standalone Notification Worker (`python -m app.worker`) is running and healthy (`worker_started` JSON log observed).
- [ ] Creating a confirmed studio booking produces an in-app notification automatically without clicking manual processing buttons.
- [ ] `/readyz` returns HTTP `200 OK` (PostgreSQL, Redis, Storage, and Alembic head verified).
