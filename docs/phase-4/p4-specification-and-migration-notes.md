# StudioFlow — Batch P4 Canonical Specification & Migration Notes

- **Baseline:** Merged Batch P3 (`develop` `d1b48b2`, Alembic head `20261227_0008`)
- **Integration Branch:** `integration/p4-saas-operations-policy`
- **Alembic Head After P4:** `20261227_0011 (head)`
- **Financial Safety Gate:** `RENTAL_CONFIRMATION_POLICY_APPROVED=false` (unchanged; zero real financial movements)

## 1. Scope & Acceptance Criteria

1. **P4-A — Auth & Session Hardening (`feature/p4-auth-session-hardening`):**
   - HttpOnly `sf_refresh_token` cookie + double-submit `sf_csrf_token` + Origin/Referer validation.
   - Zero tokens in browser `sessionStorage`/`localStorage`; access token kept strictly in memory with automatic 401 refresh retry.
   - Session management APIs (`GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{id}`, `POST /api/v1/auth/sessions/revoke-others`) and immediate JWT invalidation via `sid` family revocation check.
2. **P4-B — Studio Staff Management (`feature/p4-staff-management`):**
   - Owner-only tenant-scoped staff provisioning, SHA-256 hashed one-time invites (`manual_share_required` — no fake email delivery), role updates, membership disable/reactivate, and immutable membership audit logs.
   - Concurrent last-active-Owner protection serialized via PostgreSQL tenant row `FOR UPDATE` lock (`HTTP 409 LAST_OWNER_PROTECTED`).
3. **P4-C — Tenant Rental Policy Management (`feature/p4-rental-policy`):**
   - Versioned `rental_policies` & `rental_policy_versions` (`draft | published | retired`) with one-published-per-tenant partial unique index.
   - Separate Reservation Deposit, Rental Prepayment, and Refundable Security Deposit rules; explicit duration rounding; MVP manual-only cancellation/late/damage safeguards; immutable published versions; historical order snapshot retention (`rental_orders.policy_version_id` + `policy_snapshot_json`).
   - Exact VND `Decimal`/int non-financial quote preview (`POST /api/v1/rental-policies/quotes/preview`).

## 2. Permission Matrix Delta (P4)

| Capability | Owner | Manager | Staff | Cashier |
| --- | :---: | :---: | :---: | :---: |
| `tenant.member:read` | Allow | Allow | Deny (403) | Deny (403) |
| `tenant.member:manage` (provision, invite, role change, disable/reactivate, audit) | Allow | Deny (403) | Deny (403) | Deny (403) |
| `rental.policy:manage` (create/edit draft, publish version) | Allow | Deny (403) | Deny (403) | Deny (403) |
| Read current published policy & run non-financial quote preview | Allow | Allow | Allow | Allow |

## 3. Migration Notes (`0009`–`0011`)

- `20261227_0009_p4_auth_sessions.py`: adds `user_agent`, `ip_address`, `last_used_at` to `refresh_sessions`.
- `20261227_0010_p4_staff_management.py`: creates `tenant_membership_invites` (partial unique pending email per tenant + unique `token_hash`) and `tenant_membership_audit_logs`.
- `20261227_0011_p4_rental_policy.py`: creates `rental_policies`, `rental_policy_versions` (partial unique index enforcing one `published` version per tenant + numeric/enum `CHECK` constraints), adds `policy_version_id` composite FK + `policy_snapshot_json` to `rental_orders`, and seeds Owner-only `rental.policy:manage` permission.

All migrations (`0001`–`0011`) are verified from an empty PostgreSQL 16 database (`upgrade head` → `downgrade base` → `upgrade head`).

## 4. Deviations & Notes
- Non-browser API tests passing explicit JSON `{"refreshToken": "..."}` remain supported alongside cookie mode so P1–P3 integration tests stay intact without weakening browser cookie CSRF enforcement (cookie-based requests without explicit JSON token strictly enforce `Origin` + `X-CSRF-Token` == `sf_csrf_token`).
