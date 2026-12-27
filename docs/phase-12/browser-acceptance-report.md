# Batch P12 — Live Browser & Multi-Viewport Acceptance Report

**Execution Date:** 2026-12-27T14:15:19Z  
**Branch:** `integration/p12-pilot-usability` (`041e042`)  
**Alembic Head:** `20261227_0023 (head)`  
**Stack:** Isolated PostgreSQL 16 + Redis 7 + FastAPI (`:8110`) + Standalone `python -m app.worker` daemon (poll `2s`, reminder scan `5s`) + Vite (`:5174`) + Headless Chromium (Playwright)  
**Safety Flags Verified:** `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`, external SMTP/SMS/Zalo disabled.

## Executive Result: **PASS**

- **Browser Console Errors:** `0`
- **Uncaught Page Errors:** `0`
- **HTTP 5xx Responses:** `0`
- **Playwright Full E2E Regression Suite (`frontend/e2e/studioflow.spec.ts`):** **15 / 15 PASSED (44.0s)**

## Live Pilot 0 Re-Run Acceptance Measurements

| Acceptance Check | Finding | Observed Result | Verdict |
|---|---|---|---|
| Operations Dashboard Upcoming Confirmed KPI | `PILOT0-01` | `upcomingConfirmedNext7d` rendered numeric `1` (previously blank) | **PASS** |
| Standalone Background Notification Worker | `PILOT0-02` | `python -m app.worker` automatically scanned 2 tenants, enqueued expiring-link + overdue-rental reminders, and delivered in-app notifications (`Chưa đọc: 3`) with **0** manual clicks | **PASS** |
| Browser Staff Invite Onboarding (`/accept-invite`) | `PILOT0-03` | Owner created invite link, invitee opened `/accept-invite#token=...` on `390×844` mobile, `#token=` stripped immediately from URL, password set, signed in to `Công việc của tôi` | **PASS** |
| Service Booking Reschedule & Costume Snapshot | `PILOT0-04`, `PILOT0-08` | `PILOT-SVCB-001` displayed accurate costume rental notice and rescheduled atomically via UI panel | **PASS** |
| Photo Production Tasks & Audit History | `PILOT0-04` | Added task `"Chỉnh màu hậu kỳ Pilot 12"`, toggled completed (`1/1 done`), toggled Audit History panel | **PASS** |
| Photo Delivery Batch Upload, Draft Edit & Portal | `PILOT0-04` | Edited draft album title, selected 2 PNGs in one batch (thumbnail preview visible), uploaded both, published, generated link with Copy button, opened Customer Portal on `390×844` (`#grant=` stripped) | **PASS** |
| Dynamic `Asia/Ho_Chi_Minh` Date Defaults | `PILOT0-05` | `svcbk-starts-input` defaulted to `2026-12-28T09:00` (no hardcoded `2027-02-01`) | **PASS** |
| Human-Readable Codes & `+07:00` Timestamps | `PILOT0-09` | Attention panel displayed `[HIGH] Overdue Return: PILOT-DRESS-002 ... (27/12/2026 09:15 (+07:00))`; zero raw UUIDs in Dashboard, Notifications, or Custody/Incidents | **PASS** |
| Inherited Variant Size on Physical Assets | `PILOT0-11` (Partial) | `PILOT-DRESS-001` displayed inherited variant size `M` (previously `—`); search/pagination remains deferred | **PASS (Partial)** |
| Tenant Provisioning CLI (Invite-First) | `PILOT0-13` | `provision_tenant.py --mode invite` provisioned `Pilot 12 CLI Studio` and emitted one-time `/accept-invite#token=...` URL cleanly | **PASS** |
| Role-Aware Landing & Hub Count | UX Correction | Owner → `Tổng quan vận hành` (`5` hubs), Staff → `Công việc của tôi`, Cashier → `Sổ tài chính` (`5` hubs including compact footer) | **PASS** |

## Multi-Viewport Responsive Metrics (`PILOT0-06`, `PILOT0-07`)

| Viewport | Screen | `innerWidth` | `scrollWidth` | Horizontal Overflow | Topbar Height | Pilot 0 Baseline | Status |
|---|---|---|---|---|---|---|---|
| Desktop (`1280×800`) | Owner Operations Dashboard | `1280px` | `1280px` | `0px` | `58px` | 16-tab flat header | **PASS** |
| Tablet (`768×1024`) | Owner Operations Dashboard | `768px` | `768px` | `0px` | `58px` | Wrapped multi-row nav | **PASS** |
| Mobile (`390×844`) | Owner Operations Dashboard + Slide-out Drawer | `390px` | `390px` | `0px` | `58px` | `151px` header, `485px` overflow | **PASS** |
| Mobile (`390×844`) | Staff `Công việc của tôi` (post-invite login) | `390px` | `390px` | `0px` | `58px` | No staff landing | **PASS** |
| Mobile (`390×844`) | Branded Customer Photo Portal | `390px` | `390px` | `0px` | `58px` | Verified clean | **PASS** |

## Visual Inspection Summary

- Confirmed Vietnamese default locale (`vi`) across topbar, sidebar, contextual sub-tabs, KPI cards, Quick Actions bar, and Customer Portal, with working `VI/EN` toggle.
- Confirmed accessible mobile slide-out drawer (`role="dialog"`, `aria-modal="true"`, `Escape`-to-close, focus management) and collapsible desktop sidebar (`248px` ↔ `72px`).
- Confirmed all temporary containers (`studioflow-pilot12-pg`, `studioflow-pilot12-redis`) and local dev processes were stopped and removed cleanly after verification.
