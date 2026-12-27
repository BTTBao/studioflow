# ADR-007: Tenant-Specific Versioned Rental Policies & Non-Financial Quote Previews

- **Status:** Accepted (Batch P4-C)
- **Date:** 2026-12-27

## Context
Independent Vietnamese dress-rental studios operate with different pricing units (per-day vs. per-session vs. per-hour), duration rounding rules, reservation deposit policies, and refundable security deposit rules. Hardcoding one global financial policy fails real studio workflows, while mutating policy rules in place corrupts historical orders.

## Decision
1. **Strict Separation of Three Financial Concepts:**
   - **Reservation Deposit (`đặt cọc giữ lịch`):** `none | fixed | percentage` of rental price.
   - **Rental Prepayment (`tiền thuê trả trước`):** `none | full_at_handover | percentage` of rental price (capped by remaining rental balance).
   - **Refundable Security Deposit (`ký cược / thế chân`):** `none | fixed | percentage_asset_value`, tracked strictly separate from rental revenue.
2. **Immutable Published Policy Versions:**
   - Tables `rental_policies` and `rental_policy_versions` (`draft | published | retired`).
   - Database partial unique index `uq_rental_policy_versions_one_published_per_tenant` (`WHERE status = 'published'`) + tenant-row `FOR UPDATE` serialization guarantees at most one published default policy per tenant even under concurrent publish requests.
   - Published and retired versions cannot be edited in place (`HTTP 409`); changes require creating and publishing a new draft version.
   - `rental_orders` binds `policy_version_id` (composite tenant-scoped FK) + immutable `policy_snapshot_json` upon draft creation so later policy publications never alter historical orders.
3. **Exact Arithmetic & Non-Financial Guardrails:**
   - All quote math uses `Decimal` + integer VND (`ROUND_HALF_UP`), zero floats, and explicit rounding rules (`ceiling_24h_block`, `calendar_date_span`, `session_block`, `ceiling_hour`).
   - MVP cancellation (`manual_review`), late return (`manual_decision`), and damage (`manual_inspection_charge`) prohibit automatic deposit forfeiture, penalties, or deductions.
   - Publishing a policy NEVER unlocks `RENTAL_CONFIRMATION_POLICY_APPROVED=false` and NEVER creates financial movements or inventory reservations.
