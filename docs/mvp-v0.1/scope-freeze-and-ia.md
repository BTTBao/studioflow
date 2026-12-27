# StudioFlow — MVP v0.1 Scope Freeze & Simplified Information Architecture

**Date:** 2026-12-27  
**Baseline:** `develop` @ `5a60573` (Batch P12 merged; Alembic head `20261227_0023`)  
**Branch:** `integration/mvp-v0.1-product-simplification`  
**Target Pilot Persona:** Small Vietnamese photography studio (1 Owner, 1 Manager/Coordinator, 2–5 Photographers/Editors, optional Cashier)

---

## 1. Core MVP Value Loop (Scope Freeze)

MVP v0.1 optimizes StudioFlow around **one end-to-end photography studio workflow**:

> **Khách hàng (Customer) → Đặt lịch chụp (Booking) → Buổi chụp (Photo Session) → Hậu kỳ ảnh (Production) → Giao album khách hàng (Album Delivery)**

### Hard Scope & Safety Freeze Rules
1. **No new backend domain modules** and **no new database migrations** (Alembic head remains `20261227_0023`).
2. **No subscription/entitlement engine** — use a lightweight UI visibility config (`frontend/src/config/mvpVisibility.ts`) that strictly controls navigation visibility and **never** replaces server-side RBAC or tenant isolation.
3. **All safety gates remain closed:**
   - `RENTAL_CONFIRMATION_POLICY_APPROVED=false`
   - `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`
   - `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`
   - External SMTP / SMS / Zalo messaging remains disabled.
4. **Zero regressions:** All P0–P12 backend invariants, RBAC boundaries, PostgreSQL exclusion constraints, and Playwright E2E scenarios remain intact.

---

## 2. Screen & Feature Classification Inventory (20 Views)

| # | Screen / View (`ActiveView` / Route) | Classification | MVP v0.1 Navigation Location | Visible by Default? | Notes |
|---|---|---|---|---|---|
| 1 | `OperationsDashboardPage` (`analytics`) | **Core MVP** | `Hôm nay` (Owner/Manager landing) | Yes | Focuses on upcoming shoots, active production, urgent alerts & 4 studio quick actions |
| 2 | `MyWorkHomePage` (`my_work`) | **Core MVP** | `Hôm nay` (Staff landing — *Công việc của tôi*) | Yes | Shows active photo production jobs, upcoming confirmed sessions, unread notifications |
| 3 | `ServiceBookingsPage` (`service_bookings`) | **Core MVP** | `Lịch chụp` (Primary) | Yes | Core booking creation (with inline quick-add customer, package auto-duration, smart code default), confirmation, reschedule, session completion & 1-click jump to Production |
| 4 | `CustomersPage` (`customers`) *(new lightweight view over existing APIs)* | **Core MVP** | `Khách hàng` (Primary) | Yes | Clean customer directory decoupled from DressRent physical assets; 1-click **"Đặt lịch chụp"** pre-selects customer in `Lịch chụp` |
| 5 | `PhotoProductionBoardPage` (`production`) | **Core MVP** | `Hậu kỳ & Giao ảnh` (Primary) | Yes | Production tracking, task checklist, reopen, audit history, 1-click jump to linked/new Album, and Finalize Delivery |
| 6 | `PhotoDeliveryPage` (`photos`) | **Core MVP** | `Hậu kỳ & Giao ảnh` → `Album & Giao khách` | Yes | Multi-file batch photo upload, draft edit, publish, generate & copy private customer link |
| 7 | `CustomerPortalPage` (`/portal/albums/:id`) | **Core MVP** | Public branded customer link | Yes | Anonymous customer view, favorite selection, lightbox preview, single & bounded ZIP download |
| 8 | `AcceptInvitePage` (`/accept-invite`) | **Core MVP** | One-time invite URL | Yes | Self-service staff activation with immediate `#token=` URL stripping |
| 9 | `NotificationsPage` (`notifications`) | **Supporting** | Topbar 🔔 shortcut & `Hôm nay` sub-tab | Contextual | Operational notifications delivered automatically by `python -m app.worker` |
| 10 | `StudioSchedulingPage` (`studio`) | **Supporting** | `Lịch chụp` → `Phòng & Nhân sự` | Contextual | Manage studio rooms, photographers, makeup artists, unavailability blocks, and schedule grid |
| 11 | `ServicePackagesPage` (`packages`) | **Supporting** | `Quản lý studio` → `Gói chụp` | Contextual | Create, edit, and publish photography packages; linked contextually from `Lịch chụp` |
| 12 | `StaffManagementPage` (`staff`) | **Supporting** | `Quản lý studio` → `Nhân sự & Lời mời` | Contextual | Owner/Manager staff roster, role updates, one-time invite links |
| 13 | `BrandingSettingsPage` (`branding`) | **Supporting** | `Quản lý studio` → `Thương hiệu` | Contextual | Owner studio name, logo URL, WCAG-checked colors |
| 14 | `SessionsPage` (`sessions`) | **Supporting** | `Quản lý studio` → `Phiên đăng nhập` (Owner/Manager) / sidebar footer (Staff/Cashier) | Contextual | Active cookie-session management & revocation |
| 15 | `CatalogAssetsPage` (`catalog`) | **Advanced** | Secondary *Nâng cao (DressRent)* drawer/panel | Hidden from primary nav | DressRent physical costume inventory; backend RBAC preserved |
| 16 | `AvailabilityCalendarPage` (`calendar`) | **Advanced** | Secondary *Nâng cao (DressRent)* panel | Hidden from primary nav | DressRent costume availability timeline |
| 17 | `CustodyIncidentsPage` (`custody`) | **Advanced** | Secondary *Nâng cao (DressRent)* panel | Hidden from primary nav | DressRent handover, cleaning, maintenance, and incidents |
| 18 | `DraftOrdersPage` (`orders`) | **Advanced** | Secondary *Nâng cao (DressRent)* panel (and Cashier workspace) | Hidden from primary nav | DressRent draft rental orders (confirmation policy-gated) |
| 19 | `RentalPolicyPage` (`policy`) | **Advanced** | Secondary *Nâng cao (DressRent)* panel (Owner only) | Hidden from primary nav | DressRent deposit/cancellation policy drafts & quote preview |
| 20 | `FinanceSettlementPage` (`finance`) | **Advanced / Role-Specific** | Cashier landing (`Thu ngân`) / Owner secondary *Nâng cao* panel | Cashier only in primary nav | Controlled manual settlement ledger; sandbox-gated |

### Deferred (Not Offered in MVP v0.1 Pilot)
- Production DressRent confirmation (`RENTAL_CONFIRMATION_POLICY_APPROVED=false`)
- Online payment gateways, bank reconciliation, and verified revenue reporting
- Real external email (SMTP), SMS, or Zalo OA customer messaging
- Large-dataset server search/filter & pagination UI (`PILOT0-11` remainder)
- Native staff mobile app and multi-studio SaaS billing/subscriptions

---

## 3. Simplified Role-Based Navigation Map (≤ 5 Primary Destinations)

| Role | Default Landing | Primary Sidebar Destinations | Secondary / Advanced Access |
|---|---|---|---|
| **Chủ studio (`owner`)** | `Hôm nay` (`analytics`) | 1. **Hôm nay** (`analytics`, `notifications`)<br>2. **Lịch chụp** (`service_bookings`, `studio`)<br>3. **Khách hàng** (`customers`)<br>4. **Hậu kỳ & Giao ảnh** (`production`, `photos`)<br>5. **Quản lý studio** (`staff`, `packages`, `branding`, `sessions`) | Collapsible **Nâng cao (DressRent & Tài chính)** section inside `Quản lý studio` (or when `VITE_MVP_SHOW_ADVANCED_MODULES=true`) |
| **Quản lý (`manager`)** | `Hôm nay` (`analytics`) | 1. **Hôm nay** (`analytics`, `notifications`)<br>2. **Lịch chụp** (`service_bookings`, `studio`)<br>3. **Khách hàng** (`customers`)<br>4. **Hậu kỳ & Giao ảnh** (`production`, `photos`)<br>5. **Quản lý studio** (`staff`, `packages`, `sessions`) | Collapsible **Nâng cao (DressRent)** section inside `Quản lý studio` |
| **Nhân viên (`staff`)** | `Hôm nay` (`my_work`) | 1. **Hôm nay** (`my_work`, `notifications`)<br>2. **Lịch chụp** (`service_bookings`, `studio`)<br>3. **Khách hàng** (`customers`)<br>4. **Hậu kỳ & Giao ảnh** (`production`, `photos`) | Compact footer `Phiên đăng nhập` (`sessions`) + collapsible `Nâng cao (DressRent)` disclosure for floor tasks |
| **Thu ngân (`cashier`)** | `Thu ngân` (`finance`) | 1. **Thu ngân** (`finance`, `orders`, `notifications`)<br>2. **Khách hàng** (`customers`)<br>3. **Lịch chụp** (`service_bookings`) | Compact footer `Phiên đăng nhập` (`sessions`) + collapsible `Nâng cao` disclosure if needed |

---

## 4. Planned End-to-End Flow Simplifications (11-Step Studio Journey)

| Journey Step | P12 Friction Observed | MVP v0.1 Improvement |
|---|---|---|
| 1. Create customer | Buried at bottom of DressRent *Kho & Khách hàng* page alongside physical gowns | Dedicated **Khách hàng** screen + **inline "+ Thêm khách hàng nhanh"** form directly inside `Lịch chụp` |
| 2. Select package | Package duration ignored; staff manually calculated end time & typed booking code | Selecting a package auto-fills end time from `plannedDurationMinutes` and pre-fills a clean booking code (`BK-YYYYMMDD-...`) |
| 3–4. Create, confirm & assign resources | English labels, flat checkbox list, separate screen hops | Clear Vietnamese form, resources grouped by type (*Phòng chụp / Nhiếp ảnh gia / Trang điểm*), 1-click **Xác nhận lịch** |
| 5. View today's work | Staff `MyWorkHomePage` lacked upcoming confirmed photo sessions | `MyWorkHomePage` displays both **Buổi chụp sắp tới** and **Đơn hậu kỳ đang chạy** (≤ 2 actions to reach work) |
| 6. Complete photo session | After completing session, staff had to switch tabs, find booking in dropdown, and manually create production job | 1-click **Hoàn thành buổi chụp** followed by contextual 1-click **Bắt đầu hậu kỳ** button directly on the booking row |
| 7–8. Track tasks & upload photos | Staff had to navigate manually to `Photo Delivery`, pick the same customer again, create album, then return to `Production` to link it | Contextual **Mở / Tạo album giao ảnh** jump from Production job pre-fills customer & booking title in `PhotoDeliveryPage`, plus 1-click return link to Production |
| 9–11. Publish, share link, customer view & mark complete | Mixed Vietnamese/English copy across Delivery & Production screens | Consistent Vietnamese copy, guided Publish → Tạo & Sao chép link khách hàng, and clear readiness checklist + 1-click **Hoàn tất giao ảnh** |
