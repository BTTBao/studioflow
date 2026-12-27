# Batch P4 — Auth Session Hardening, Studio Staff Management & Rental Policy Foundation

## Summary

Integrates three sequential Batch P4 feature branches into `develop`:

1. **`feature/p4-auth-session-hardening`**
   - Migrates browser refresh token transport to `HttpOnly` `sf_refresh_token` cookies (`Path=/api/v1/auth`, `SameSite=Lax`, production `AUTH_COOKIE_SECURE=true`) with double-submit `sf_csrf_token` + `X-CSRF-Token` and strict `Origin`/`Referer` validation (`403 CSRF_VALIDATION_FAILED`).
   - Removes all token persistence from browser `sessionStorage`/`localStorage`; holds short-lived access tokens strictly in memory with automatic 401 refresh recovery.
   - Adds session metadata (`20261227_0009_p4_auth_sessions.py`), active session listing/revocation APIs (`GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{id}`, `POST /api/v1/auth/sessions/revoke-others`), immediate JWT revocation via `sid` family checks, and `SessionsPage` UI.

2. **`feature/p4-staff-management`**
   - Adds tenant-scoped staff provisioning, SHA-256 hashed one-time invite creation/acceptance/revocation (explicit `manual_share_required` status — no fake email delivery), role updates, membership disable/reactivate, and immutable audit logs (`20261227_0010_p4_staff_management.py`).
   - Enforces Owner-only management (`TENANT_MEMBER_MANAGE`) and concurrent last-active-Owner protection serialized under PostgreSQL tenant-row `FOR UPDATE` locks (`409 LAST_OWNER_PROTECTED`).
   - Adds `StaffManagementPage` UI with confirmation prompts and audit trail view.

3. **`feature/p4-rental-policy`**
   - Adds tenant-specific versioned `rental_policies` and `rental_policy_versions` (`draft | published | retired`) with partial unique single-published-per-tenant index, Owner-only `rental.policy:manage` RBAC permission, and immutable historical order snapshots (`rental_orders.policy_version_id` + `policy_snapshot_json`, `20261227_0011_p4_rental_policy.py`).
   - Explicitly separates Reservation Deposit (`đặt cọc giữ lịch`), Rental Prepayment (`tiền thuê trả trước`), and Refundable Security Deposit (`ký cược / thế chân`), with exact `Decimal`/int VND quote preview (`POST /api/v1/rental-policies/quotes/preview`), explicit duration rounding rules, and MVP manual-only cancellation/late-return/damage safeguards.
   - Adds Owner-only `RentalPolicyPage` UI with draft editor, quote preview, publish workflow, and version history.

## Financial Safety Guardrails
- `RENTAL_CONFIRMATION_POLICY_APPROVED=false` remains strictly enforced.
- Publishing a policy version NEVER unlocks order confirmation, NEVER reserves inventory, and NEVER creates financial movements.

## Documentation & ADRs
- `docs/adr/ADR-006-httponly-cookie-refresh-and-csrf-hardening.md`
- `docs/adr/ADR-007-versioned-tenant-rental-policies-and-non-financial-quotes.md`
- `docs/phase-4/p4-specification-and-migration-notes.md`
