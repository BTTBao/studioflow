# StudioFlow — MVP v0.1 Product Simplification

## Summary

Transforms StudioFlow from a multi-module internal administration console into a focused, Vietnamese-first MVP v0.1 for a small Vietnamese photography studio, centered on one coherent workflow:

**Khách hàng (Customer) → Lịch chụp (Booking) → Buổi chụp (Photo Session) → Hậu kỳ ảnh (Production) → Giao album khách hàng (Album Delivery)**

No new backend domain modules or database migrations were introduced (Alembic head remains `20261227_0023`), and all existing RBAC, tenant isolation, PostgreSQL exclusion constraints, and financial/sandbox/messaging safety gates remain strictly enforced.

## Key Changes

1. **MVP Scope Freeze & Screen Inventory ([scope-freeze-and-ia.md](docs/mvp-v0.1/scope-freeze-and-ia.md)):**
   - Audited all 20 screens/routes and classified each into **Core MVP**, **Supporting**, **Advanced**, or **Deferred**.
2. **Simplified Role-Based Information Architecture (≤ 5 Primary Destinations):**
   - Added lightweight UI visibility configuration (`frontend/src/config/mvpVisibility.ts`) — strictly a UX layer, never a substitute for server-side authorization.
   - Refactored `frontend/src/App.tsx` primary navigation to ≤ 5 task-oriented hubs per role:
     - **Chủ studio / Quản lý (5 hubs):** `Hôm nay`, `Lịch chụp`, `Khách hàng`, `Hậu kỳ & Giao ảnh`, `Quản lý studio`.
     - **Nhân viên (4 hubs):** `Hôm nay` (*Công việc của tôi*), `Lịch chụp`, `Khách hàng`, `Hậu kỳ & Giao ảnh`.
     - **Thu ngân (4 hubs):** `Thu ngân`, `Lịch chụp`, `Khách hàng`, `Hậu kỳ & Giao ảnh`.
   - Moved DressRent and Owner Finance views out of primary navigation into a collapsible secondary **`Mô-đun nâng cao`** disclosure (collapsed by default) so authorized users keep full access without overwhelming daily studio operations.
   - Added dedicated `CustomersPage.tsx` (`Khách hàng`) decoupled from DressRent physical assets, with instant search and 1-click **`Đặt lịch chụp →`** handoff.
3. **Streamlined 11-Step Studio Journey & Vietnamese UX:**
   - **Customer → Booking:** Inline **`+ Khách mới`** quick-add customer form inside `ServiceBookingsPage`, auto-suggested booking code (`BK-YYYYMMDD-NNN`), automatic end-time calculation from selected package duration, grouped Room/Crew pickers, and optional DressRent linking tucked into a `<details>` disclosure.
   - **Today's Work (Staff):** `MyWorkHomePage` now displays both **Buổi chụp sắp tới** and **Đơn xử lý ảnh đang thực hiện** immediately on login (0 clicks to view, 1 click to open).
   - **Session → Production → Album → Delivery:** Added 1-click contextual handoffs (`Bắt đầu hậu kỳ →`, `+ Tạo album giao ảnh` / `Mở album giao ảnh →`, and `← Quay lại Hậu kỳ`) with pre-filled customer, booking, and album titles so staff never re-enter data across screens.
   - Updated core journey screens to clear Vietnamese copy while preserving all E2E `data-testid` / `data-status` contracts.

## Measurable Acceptance Evidence (Isolated Live Environment)

- **Backend Regression:** Ruff `0` errors, Pyright `0` errors, `import-linter` `12/12` kept, `pytest` **141 / 141 PASSED**.
- **Frontend Build & E2E:** `tsc --noEmit && vite build` PASS (`55` modules); Playwright E2E **16 / 16 PASSED** (including new Scenario #16 covering the full 11-step MVP v0.1 studio journey).
- **Live Isolated Playwright Telemetry (`mvp-v01-benchmark.json`, PostgreSQL + Redis + FastAPI + standalone `python -m app.worker` + Vite):**
  - **Create Customer + Create & Confirm Booking (3 resources):** `8` clicks, `2` navigation transitions, `1,198 ms` automated runtime.
  - **Staff Reach Assigned Work from Login:** `0` clicks to view on landing, `1` click (`1` transition, `59 ms`) to open workflow.
  - **Create Album + Batch Upload 10 Photos + Publish + Generate Shareable Portal Link:** `5` clicks, `1` navigation transition, `830 ms` automated runtime.
  - **Viewport Overflow (`1280×800` Desktop & `390×844` Mobile across 7 screen checks):** `0px` horizontal overflow, `58px` topbar.
  - **Errors:** `0` console errors, `0` uncaught page errors, `0` HTTP 5xx responses.
  - *Note:* Scripted E2E timings confirm UI/API responsiveness and low click counts, not real-user usability with non-technical Vietnamese studio staff (which requires live observational pilot sessions).

## Safety & Remaining Limitations

- `RENTAL_CONFIRMATION_POLICY_APPROVED=false`, `RENTAL_SANDBOX_CONFIRMATION_ENABLED=false`, `FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=false`, and external SMTP/SMS/Zalo messaging remain strictly disabled.
- Remaining minor UX items documented honestly for post-pilot follow-up: backend-generated `deliveryBlockers` strings in Production remain English, the 6-column Production table is dense on narrow laptops, and large-dataset server search/pagination (`PILOT0-11` remainder) remains deferred.
