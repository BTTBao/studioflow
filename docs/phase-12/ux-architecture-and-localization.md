# StudioFlow — P12 Workflow-First UX Architecture & Vietnamese Localization Design

**Status:** Approved Design (Pre-Implementation for `feature/p12-ux-mobile-vi-localization`)  
**Date:** 2026-12-27  
**Addresses:** `PILOT0-06`, `PILOT0-07`, `PILOT0-10`, `PILOT0-11` (size inheritance), and the **StudioFlow P12 UX Correction**.

---

## 1. Current Navigation Inventory & Friction Audit

Prior to P12-C, [App.tsx](../../frontend/src/App.tsx) exposed **16 flat horizontal buttons** inside `.sf-header`, mirroring backend modules 1-to-1:

| # | Legacy Tab | Backend Module | Frequency | Observed Pilot 0 Friction |
|---|------------|----------------|-----------|---------------------------|
| 1 | `Catalog & Assets` | `catalog` + `rental` | Medium | Forced default landing page for ALL 4 roles (including Owner & Cashier) |
| 2 | `Draft Orders` | `rental` | Medium | Separated from Custody & Availability |
| 3 | `Custody & Incidents` | `rental` | High (daily) | Separated from Availability Calendar |
| 4 | `Availability Calendar` | `rental` | High (daily) | Separated from Custody & Orders |
| 5 | `Studio Scheduling` | `scheduling` | High (daily) | Separated from Service Bookings & Packages |
| 6 | `Service Packages` | `studio_services` | Low (setup) | Took a top-level slot equal to daily bookings |
| 7 | `Service Bookings` | `studio_services` | High (daily) | Required jumping back and forth to Scheduling & Production |
| 8 | `Photo Production` | `studio_services` | High (daily) | Separated from Photo Delivery (forces multi-tab hops to deliver an album) |
| 9 | `Finance & Settlement` | `finance` | Medium (Cashier high) | Buried in middle of 16-tab bar |
| 10 | `Photo Delivery` | `photo_delivery` | High (daily) | Separated from Photo Production |
| 11 | `Notifications` | `notifications` | High (daily) | Buried at tab #11 with no topbar shortcut |
| 12 | `Operations Dashboard` | `analytics` | High (Owner/Manager) | Buried at tab #12; not the default Owner/Manager landing |
| 13 | `Staff` | `tenancy` | Low (admin) | Cluttered daily navigation |
| 14 | `Rental Policy` | `rental` | Very Low (admin) | Cluttered daily navigation |
| 15 | `Branding Settings` | `tenancy` | Very Low (setup) | Cluttered daily navigation |
| 16 | `Sessions` | `identity` | Very Low (security) | Cluttered daily navigation |

**Measured Mobile/Desktop Failure:** `220px` header height on `1280×800` desktop; **`526px` header height (`62%` of screen)** and `688px–810px` horizontal overflow on `390×844` mobile.

---

## 2. Role × Workflow Matrix

| Role | Default Landing ("Today / My Work") | Primary Navigation (4–5 items max) | Secondary / Footer Utility |
|------|-------------------------------------|------------------------------------|----------------------------|
| **Chủ studio (`owner`)** | **Hôm nay** (Operations Dashboard KPIs + Quick Actions + Attention Alerts) | 1. Hôm nay · 2. Lịch & Đặt dịch vụ · 3. Ảnh & Giao khách · 4. Trang phục DressRent · 5. Quản trị | Thông báo (Topbar), Phiên đăng nhập (in Quản trị), `VI/EN` toggle |
| **Quản lý (`manager`)** | **Hôm nay** (Operations Dashboard KPIs + Quick Actions + Attention Alerts) | 1. Hôm nay · 2. Lịch & Đặt dịch vụ · 3. Ảnh & Giao khách · 4. Trang phục DressRent · 5. Quản trị (Nhân sự chỉ xem + Phiên) | Thông báo (Topbar), `VI/EN` toggle |
| **Nhân viên (`staff`)** | **Công việc của tôi** (Assigned Production Jobs/Tasks + Unread Notifications + Quick Actions) | 1. Công việc của tôi · 2. Ảnh & Giao khách · 3. Lịch & Đặt dịch vụ · 4. Trang phục DressRent | Thông báo (Topbar), Phiên đăng nhập (Sidebar footer), `VI/EN` toggle |
| **Thu ngân (`cashier`)** | **Thu ngân & Tài chính** (Finance Ledger + Draft Orders quick access) | 1. Thu ngân & Tài chính · 2. Trang phục DressRent · 3. Lịch & Đặt dịch vụ · 4. Ảnh & Giao khách | Thông báo (Topbar), Phiên đăng nhập (Sidebar footer), `VI/EN` toggle |

---

## 3. Proposed Information Architecture & Screen Mapping

Every existing authorized capability is preserved — zero screens or permissions removed:

| Primary Hub (`vi` / `en`) | Contextual Sub-Tabs (Authorized Only) | Legacy Screens Mapped |
|---------------------------|---------------------------------------|-----------------------|
| **Hôm nay** (`today`) — Owner/Manager | `Tổng quan vận hành` (`analytics`), `Thông báo` (`notifications`) | Operations Dashboard, Notifications |
| **Công việc của tôi** (`today`) — Staff | `Việc hôm nay` (`my_work`), `Thông báo` (`notifications`) | New Staff My Work hub, Notifications |
| **Thu ngân & Tài chính** (`finance_hub`) — Cashier | `Sổ tài chính` (`finance`), `Đơn thuê nháp` (`orders`), `Thông báo` (`notifications`) | Finance & Settlement, Draft Orders, Notifications |
| **Lịch & Đặt dịch vụ** (`bookings`) | `Đặt gói chụp` (`service_bookings`), `Lịch phòng & nhân sự` (`studio`), `Gói dịch vụ` (`packages`) | Service Bookings, Studio Scheduling, Service Packages |
| **Ảnh & Giao khách** (`photos`) | `Xử lý ảnh` (`production`), `Album & Giao khách` (`photos`) | Photo Production, Photo Delivery |
| **Trang phục DressRent** (`dressrent`) | `Lịch trống` (`calendar`), `Bàn giao & Sự cố` (`custody`), `Đơn thuê nháp` (`orders`), `Kho & Khách hàng` (`catalog`), `Sổ tài chính` (`finance`, Owner/Manager) | Availability Calendar, Custody & Incidents, Draft Orders, Catalog & Assets, Finance & Settlement |
| **Quản trị** (`admin`) — Secondary | `Nhân sự` (`staff`), `Thương hiệu` (`branding`), `Chính sách thuê` (`policy`), `Phiên đăng nhập` (`sessions`) | Staff, Branding Settings, Rental Policy, Sessions |

---

## 4. Wireframes

### Desktop (`1280×800`) — Owner Dashboard
```text
+-----------------------------------------------------------------------------+
| [≡] [Logo] Pilot Atelier Saigon · Nền tảng vận hành Studio   [🔔] [VI/EN] [Chủ studio] [Đăng xuất] |
+--------------------+--------------------------------------------------------+
| VẬN HÀNH           |  [Tổng quan vận hành*] [Thông báo]                     |
|  ● Hôm nay         |  +--------------------------------------------------+  |
|                    |  | Thao tác nhanh: [+ Đặt gói chụp] [Xử lý ảnh] [Sự cố] |
| STUDIO & ẢNH       |  +--------------------------------------------------+  |
|  ○ Lịch & Đặt dv   |  [Lịch sắp tới: 1] [Đang xử lý: 1] [Trả trễ: 1] [TB: 4]|
|  ○ Ảnh & Giao ảnh  |  +--------------------------------------------------+  |
|                    |  | Hiệu suất tài nguyên (scroll wrapper)            |  |
| TRANG PHỤC         |  +--------------------------------------------------+  |
|  ○ DressRent       |  | Mục cần xử lý ngay → [Kiểm tra]                  |  |
|                    |  +--------------------------------------------------+  |
| QUẢN TRỊ           |                                                        |
|  ○ Quản trị        |                                                        |
+--------------------+--------------------------------------------------------+
```

### Desktop — Staff "Công việc của tôi" (`My Work`)
```text
+--------------------+--------------------------------------------------------+
|  ● Công việc       |  Xin chào! Công việc hôm nay của bạn                   |
|  ○ Ảnh & Giao ảnh  |  [Mở Xử lý ảnh] [Tải ảnh lên Album] [Xem lịch chụp]    |
|  ○ Lịch & Đặt dv   |  +------------------------+ +------------------------+ |
|  ○ DressRent       |  | Công việc ảnh đang mở  | | Thông báo chưa đọc     | |
| ------------------ |  | PILOT-SVCB-001         | | • Đặt lịch đã xác nhận | |
|  ○ Phiên đăng nhập |  | Sẵn sàng giao · 2/2    | | • Link album sắp hết   | |
+--------------------+--------------------------------------------------------+
```

### Desktop — Cashier Workspace
```text
+--------------------+--------------------------------------------------------+
|  ● Thu ngân        |  [Sổ tài chính*] [Đơn thuê nháp] [Thông báo]           |
|  ○ DressRent       |  Banner: Thanh toán thật & xác nhận đơn đang TẮT       |
|  ○ Lịch & Đặt dv   |  [Tổng hợp đơn thuê] [Bút toán sổ cái kép]             |
|  ○ Ảnh & Giao ảnh  |  (Scrollable bounded table wrapper)                    |
+--------------------+--------------------------------------------------------+
```

### Mobile (`390×844`) — Compact Header (`<= 60px`) + Accessible Drawer
```text
+----------------------------------+
| [☰] Pilot Atelier  [🔔] [VI] [⎋] |  <-- ~56px (NOT 526px!)
+----------------------------------+
| [Tổng quan*] [Thông báo]         |  <-- scrollable sub-tab strip
| +------------------------------+ |
| | KPI Cards (1-col stack)      | |
| +------------------------------+ |
| | Table inside .sf-table-wrap  | |  <-- horizontal scroll INSIDE card,
| | (document scrollWidth == 390)| |      ZERO document-level overflow!
| +------------------------------+ |
+----------------------------------+
```

---

## 5. Vietnamese Localization System (`frontend/src/i18n/index.tsx`)

- Default locale: **`vi`** (`localStorage`/`sessionStorage` override `sf_locale`, toggleable to **`en`** in topbar).
- Strict separation: API enums (`READY_FOR_DELIVERY`, `in_production`, `with_customer`, `makeup_artist`, `owner`, `unbilled_reference_only`) remain unchanged in PostgreSQL/FastAPI; UI renders human Vietnamese labels via `formatStatusLabel(code, locale)` and `formatRoleLabel(role, locale)`.
- Covers Navigation, Login, Customer Portal, Operations Dashboard, Notifications, Staff Invite Acceptance, and common status/role/empty/error labels.

---

## 6. Mandatory UX Acceptance Criteria

1. Primary sidebar/drawer has `<= 5` task destinations per role (zero 16-tab flat header).
2. Role-specific default landing: Owner/Manager → `Hôm nay` (`Operations Dashboard`), Staff → `Công việc của tôi`, Cashier → `Thu ngân & Tài chính`.
3. Every single authorized feature (all 16 views) remains reachable via contextual sub-tabs without breaking RBAC or backend guards.
4. Zero document-level horizontal overflow (`scrollWidth <= innerWidth`) at `390×844` (mobile), `768×1024` (tablet), and `1280×800` (desktop); mobile header height `<= 80px`.
5. Mobile drawer supports button open/close, backdrop click, `Escape`-to-close, and keyboard focus management.
6. Default language is Vietnamese (`vi`) with human-readable status/role badges (zero raw snake_case enum badges on core screens) and Customer Portal localized cleanly in `vi`.
7. Inherited asset size displays `variant.sizeLabel` when `asset.sizeLabel` is unset, without overriding explicit asset-level size.
