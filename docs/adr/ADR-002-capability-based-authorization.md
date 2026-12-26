# ADR-002: Capability-Based Authorization

- **Status:** Accepted (Phase 1 — Batch P1)
- **Date:** 2026-12-26
- **Scope:** StudioFlow Backend (`app.modules.rbac`, `app.modules.tenancy`, `app.modules.rental`)

## Context

StudioFlow serves studios with distinct operational staff responsibilities (Owner, Manager, Staff, Cashier). Role checks scattered in frontend code or ad-hoc `if role == "owner"` branches become brittle as new capabilities are added across future phases (Studio Scheduling, Photo Production, Photo Delivery).

## Decision

1. **Database-Backed Roles and Capabilities:**
   - Tables: `roles`, `permissions`, `role_permissions` (created and seeded reproducibly in migration `20261226_0003`).
   - Canonical roles: `owner`, `manager`, `staff`, `cashier`.
   - Capability codes follow `<domain>.<resource>:<action>` (e.g., `rental.reservation:write`).
2. **Default-Deny Enforcement at Both API and Service Layers:**
   - `app.modules.rbac.policy.enforce_permission` denies by default (`HTTP 403 FORBIDDEN`) whenever a required capability is not explicitly present in the caller's granted permission set.
   - FastAPI routes enforce capabilities declaratively via `Depends(require_tenant_permission(PermissionCode.X))`.
   - Domain/application services additionally call `ctx.require(PermissionCode.X)` so authorization cannot be bypassed by internal callers.
3. **Phase 1 Permission Matrix (Non-Financial Scope Only):**
   - `owner`: all 8 Phase 1 capabilities including `tenant.member:manage`.
   - `manager`: operational capabilities (`tenant.member:read`, `rbac.role:read`, `rental.asset:read/write`, `rental.reservation:read/write/release`).
   - `staff`: `rbac.role:read`, `rental.asset:read`, `rental.reservation:read/write`.
   - `cashier`: read-only in Phase 1 (`rbac.role:read`, `rental.asset:read`, `rental.reservation:read`). Financial/deposit settlement capabilities are intentionally omitted until business policies are approved.

## Consequences

- **Positive:** Adding new roles or adjusting role capabilities requires updating mappings rather than rewriting route/service logic; default-deny prevents accidental open endpoints.
- **Trade-off:** Fine-grained per-resource ACLs (outside tenant boundaries) are not needed in MVP and are deferred.
