# ADR-004: Separation of Reservations, Custody, Cleaning Buffers, and Operational Incidents

- **Status:** Accepted (Phase 2 — Batch P2)
- **Date:** 2026-12-27
- **Scope:** StudioFlow Backend (`app.modules.rental.custody_service`, migrations `20261227_0007`)

## Context

In dress rental studios, commercial booking calendars and physical garment possession routinely diverge: a customer may return a dress early, return it late, return it torn, or lose it while future reservations already exist on that exact physical unit. Coupling cleaning buffers or maintenance blocks directly into the rental reservation exclusion constraint creates two severe failure modes:

1. **Duplicate / Contradictory Cleaning Blocks:** If a reservation pre-schedules a cleaning buffer and returning the asset blindly creates another cleaning block, overlapping cleaning rows collide.
2. **Hidden Physical Unavailability:** If a maintenance exclusion constraint blocks inserting a damage/repair record whenever a future booking exists, staff cannot record the physical truth that a gown is torn or in repair.

## Decision

1. **Four Separate Models & Responsibilities:**
   - `asset_reservations`: Commercial rental commitment `[starts_at, ends_at)` ONLY. Protected by PostgreSQL GiST `excl_asset_reservations_no_overlap` (`WHERE status = 'active'`). Never silently deleted to accommodate maintenance.
   - `asset_custody_events` + `rental_assets.custody_status`: Physical possession ledger (`in_studio`, `with_customer`, `in_laundry`, `in_repair`, `lost`). Reservation expiry never implies physical return; handover requires `custody_status == 'in_studio'` and no open blocking incidents (`HTTP 409 ASSET_IN_CUSTODY` / `ASSET_UNAVAILABLE`).
   - `asset_operational_blocks`: **Single canonical owner** of `cleaning` and `maintenance` windows.
   - `rental_incidents` + `rental_incident_affected_reservations`: Operational evidence (`late_return`, `damage`, `lost_asset`, `maintenance_conflict`) with explicit links to impacted future reservations and audited resolution (`POST /api/v1/rental-incidents/{id}/resolve`, Owner/Manager only, duplicate-resolution guarded with `FOR UPDATE` -> `HTTP 409 INCIDENT_ALREADY_RESOLVED`).
2. **Canonical Cleaning Buffer Ownership Invariant:**
   - Reservations own `[starts_at, ends_at)` only; cleaning buffers live exclusively in `asset_operational_blocks` linked via optional `source_reservation_id`.
   - PostgreSQL enforces `uq_asset_blocks_active_cleaning_source` (at most 1 active cleaning block per `source_reservation_id`) and `excl_asset_blocks_no_overlapping_cleaning` (no overlapping active `cleaning` blocks for the same asset).
   - On physical return (on-time, early, or late), `return_asset` reconciles/updates any pre-scheduled active cleaning block in-place rather than inserting a second overlapping cleaning block.
3. **Never Reject Recording Physical Damage or Maintenance:**
   - `maintenance` blocks and `damage`/`lost_asset` incidents have NO exclusion constraint against `asset_reservations`. They are always recorded, immediately update physical asset state, preserve all future reservations untouched, and surface every affected reservation via `rental_incident_affected_reservations` and `GET /api/v1/rental/assets/{id}/conflicts`.

## Consequences

- **Positive:** Eliminates contradictory cleaning overlaps, guarantees physical truth is never hidden, and gives staff deterministic conflict visibility before upcoming bookings.
- **Trade-off:** Staff/managers must resolve surfaced booking conflicts (reassignment or customer contact) explicitly rather than relying on silent cascading cancellations.
