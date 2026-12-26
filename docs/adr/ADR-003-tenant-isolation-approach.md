# ADR-003: Server-Side Tenant Isolation Approach

- **Status:** Accepted (Phase 1 — Batch P1)
- **Date:** 2026-12-26
- **Scope:** StudioFlow Backend (`app.modules.tenancy`, `app.modules.rental`, PostgreSQL schema)

## Context

StudioFlow is a multi-tenant platform. Trusting client-supplied `tenantId` fields in request bodies (as in the Phase 0 concurrency spike) allows trivial cross-tenant data disclosure, modification, and IDOR attacks.

## Decision

1. **Authenticated Membership as the Single Source of Tenant Truth:**
   - `tenant_memberships` (`20261226_0004`) binds `(tenant_id, user_id)` uniquely to a `role_id` with an `is_active` flag.
   - `resolve_tenant_context` derives `TenantContext` exclusively from PostgreSQL using the authenticated `User.id` (and optional `X-Tenant-Id` selector header for multi-studio users, which is strictly verified against `tenant_memberships`).
   - Missing membership, disabled membership (`is_active=False`), spoofed `X-Tenant-Id`, or ambiguous multi-tenant selection without `X-Tenant-Id` all fail closed with `HTTP 403 FORBIDDEN`.
2. **Forbidden Client `tenantId` in Production Payloads:**
   - Production request schemas (e.g., `CreateTenantReservationRequest`) omit `tenantId` and enforce `extra="forbid"`, rejecting body-smuggled `tenantId` with `HTTP 422`.
3. **Mandatory `TenantContext` + Composite Foreign Keys (Defense in Depth):**
   - Every tenant-scoped service method requires `ctx: TenantContext` and filters queries by `tenant_id == ctx.tenant_id`.
   - Direct object reference (IDOR) reads/writes targeting valid UUIDs belonging to another tenant return `HTTP 404` without modifying or exposing target records.
   - At the PostgreSQL layer, composite foreign keys (`(tenant_id, asset_id) -> rental_assets(tenant_id, id)`) and the partial GiST exclusion constraint (`tenant_id WITH =, asset_id WITH =, tstzrange(...) WITH && WHERE status = 'active'`) enforce tenant isolation even beneath the ORM.
4. **Hardening of Phase 0 Spike Endpoint:**
   - `POST /api/v1/spike/reservations` was moved to `app/modules/rental/spike_router.py` and is **not mounted** by default in `create_app()`.
   - Production deployments return `HTTP 404` for `/api/v1/spike/reservations`, while Phase 0 concurrency tests mount `spike_router` exclusively in a dedicated test-only server fixture.

## Consequences

- **Positive:** Eliminates trust in client-supplied tenant identifiers across all production APIs while preserving 100% of Phase 0 concurrency test coverage and adding authenticated concurrency coverage.
- **Trade-off:** PostgreSQL Row-Level Security (RLS) is not enabled yet; application-level mandatory `TenantContext` + composite foreign keys provide strong Phase 1 isolation and remain compatible with introducing RLS in a later SaaS hardening phase.
