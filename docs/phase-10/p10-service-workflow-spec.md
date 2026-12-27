# StudioFlow — Batch P10 Integrated Service Workflow Specification

**Version:** 1.0  
**Date:** 2026-12-27  
**Migrations:** `20261227_0020`, `20261227_0021`, `20261227_0022` (Head: `20261227_0022`)

## 1. End-to-End Service Flow

`Service Package (Published vN)` → `Service Booking (Draft → Confirmed)` → `P9 Resource Scheduling (GiST Exclusion)` → `Session Completed` → `Photo Production Job (not_started → delivered)` → `Photo Delivery Album + Active Customer Link + Favorites` → `Operational Service Completion`

## 2. Package & Versioning Rules

- Packages are reusable tenant-scoped templates (`studio_service_packages`), never reservations.
- Every package has versioned definitions (`studio_service_package_versions`) and structured items (`studio_service_package_items`: `resource_requirement`, `deliverable`, `makeup_service`, `costume_component`, `addon`).
- Publishing a draft version locks the parent package row `FOR UPDATE`, supersedes any previously published version, and marks the target version `published`.
- **Immutability:** Both service logic (`409 PACKAGE_VERSION_IMMUTABLE`) and PostgreSQL trigger `trg_studio_pkg_version_immutable` block mutating snapshot fields on published/superseded/archived versions.
- Reference prices (`reference_price_vnd`, integer VND >= 0) are strictly informational until financial policy approval.

## 3. Service Completion Invariants

1. Operational completion (`operational_completion_status = 'completed'`) requires:
   - All current `studio_bookings` sessions are `completed`, AND
   - The linked `photo_production_job` passed the `/deliver` readiness gate (published album, active non-revoked access link, edited count >= target, customer-visible album photos >= target).
2. Reopening a delivered production job reverts `operational_completion_status` to `pending` while preserving all historical audit events.
3. Financial settlement (`financial_settlement_status = 'unbilled_reference_only'`) remains strictly separate; zero automatic journal entries or real-money charges occur.
4. Cancelling a service booking releases active P9 scheduling slots and NEVER deletes customer photo albums or uploaded assets.

## 4. P10 RBAC Matrix (Default-Deny)

| Capability | Owner | Manager | Staff | Cashier |
|---|:---:|:---:|:---:|:---:|
| `studio.package:read` | Allow | Allow | Allow | Allow |
| `studio.package:manage` | Allow | Allow | Deny | Deny |
| `studio.service_booking:read` | Allow | Allow | Allow | Allow |
| `studio.service_booking:manage` | Allow | Allow | Allow | Deny |
| `studio.service_booking:confirm` | Allow | Allow | Deny | Deny |
| `photo.production:read` | Allow | Allow | Allow | Allow |
| `photo.production:manage` | Allow | Allow | Allow | Deny |
| `photo.production:deliver` | Allow | Allow | Deny | Deny |

## 5. Unresolved Business / Workflow Decisions (Tracked for Later Batches)

1. **Combined Package Pricing & Deposit Policy:** How package reference prices map to binding quotes, deposits, cancellation penalties, and DressRent costume bundle discounts awaits stakeholder policy approval (`RENTAL_CONFIRMATION_POLICY_APPROVED=false`).
2. **Customer Revision Limits & Extra-Photo Upsells:** Whether customers get a fixed number of free retouching rounds or pay per additional selected favorite is intentionally deferred until billing rules are approved.
3. **Automated Staff Notifications:** Email/Zalo/push notifications when a production job moves to `ready_for_review` or `delivered` are deferred to a dedicated notification batch.
4. **Multi-Session Partial Completion Policies:** Whether a multi-session package can deliver per-session albums vs one consolidated album is currently supported via single album per job; per-session albums can be added later if studios require it.
