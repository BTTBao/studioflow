# StudioFlow — Design System Specification (Phase 1)

**Status:** Approved for Phase 1 Implementation (`feature/ux-design-foundation-today`)  
**Product:** StudioFlow — Vietnamese Photography Studio Operations Platform  
**Visual Direction:** Calm, modern, editorial B2B SaaS — professional, restrained, high-clarity, tenant-brandable.

---

## 1. Visual Direction & Design Critique

### Subject-Matter Grounding
StudioFlow is used daily by Vietnamese photography studio staff (Owner, Manager, Photographers/Retouchers, Cashier) at reception desks (`1280×800+`), studio floor tablets (`768×1024`), and phones between shoots (`390×844`). A photography studio's environment is visually rich; its operations software should behave like a calm studio desk — quiet neutral paper/stone surfaces, crisp typography with clean Vietnamese diacritics, clear status signaling, and unmistakable next actions.

### Two-Pass Anti-Cliché Review (Frontend Design)
- **Avoided generic defaults:** No warm-cream/terracotta templates, no dark-mode-by-default dashboards, no decorative gradient cards, no tracked-out ALL-CAPS eyebrow labels above every heading, no staggered fade-in animations, and no third-party UI kits.
- **Restraint:** One clear visual anchor per screen (the primary action + today's live work queue); everything else stays quiet, structured, and scannable.
- **Tenant Branding Compatibility:** Every studio configures `--sf-primary`, `--sf-accent`, `--sf-surface`, and WCAG-validated foreground colors via `BrandingSettingsPage`. All design tokens derive subtle brand tints cleanly via `color-mix()` with safe fallbacks so tenant themes (e.g., Studio Alpha navy `#1f3a5f`, Studio Beta emerald `#065f46`) stay cohesive and AA-accessible.

---

## 2. Color Palette & Semantic Tokens

### Core Base & Brand Tokens
| Token | Default Value | Role |
|---|---|---|
| `--sf-primary` | `#1f3a5f` *(tenant-overridable)* | Brand primary (header, primary CTA, active nav, focus ring) |
| `--sf-primary-fg` | `#ffffff` *(tenant-overridable)* | Text/icons on primary fill (WCAG AA ≥ 4.5:1) |
| `--sf-accent` | `#b45309` *(tenant-overridable)* | Brand accent (brand mark, subtle highlights) |
| `--sf-accent-fg` | `#ffffff` *(tenant-overridable)* | Text/icons on accent fill |
| `--sf-surface` | `#f8fafc` *(tenant-overridable)* | App canvas background |
| `--sf-surface-elevated` | `#ffffff` | Primary card, sidebar, table, and modal surface |
| `--sf-surface-subtle` | `#f1f5f9` | Secondary inset surface, table header, hover wash |
| `--sf-text` | `#0f172a` *(tenant-overridable)* | Primary body & heading ink |
| `--sf-text-secondary` | `#334155` | Supporting copy, table labels |
| `--sf-muted` | `#475569` | Secondary metadata, helper copy (≥ 4.5:1 on white & `#f8fafc`) |
| `--sf-border` | `#e2e8f0` | Default hairline card & section borders |
| `--sf-border-strong` | `#cbd5e1` | Input borders, interactive outlines |

### Derived Brand Tints (Tenant-Safe)
- `--sf-primary-soft`: `color-mix(in srgb, var(--sf-primary) 9%, #ffffff)` — active nav item tint, subtle callout fill
- `--sf-primary-hover`: `color-mix(in srgb, var(--sf-primary) 88%, #000000)` — primary button hover
- `--sf-focus-ring`: `color-mix(in srgb, var(--sf-primary) 28%, transparent)` — accessible 3px focus halo

### Semantic Status Palette (Text ≥ 4.5:1 against soft background)
| Semantic Role | Surface (`bg`) | Text (`fg`) | Border | Typical Studio Usage |
|---|---|---|---|---|
| **Neutral** | `#f1f5f9` | `#334155` | `#cbd5e1` | `not_started`, `archived`, `read`, general metadata |
| **Info** | `#eff6ff` | `#1d4ed8` | `#bfdbfe` | `confirmed`, `in_progress`, `in_production`, informational notes |
| **Success** | `#ecfdf5` | `#047857` | `#a7f3d0` | `completed`, `delivered`, `ready_for_delivery`, `published`, `active` |
| **Warning** | `#fffbeb` | `#b45309` | `#fde68a` | `draft` (needs confirmation), `ready_for_review`, `pending`, `cleaning`, medium alerts |
| **Danger** | `#fef2f2` | `#b91c1c` | `#fecaca` | `cancelled`, `overdue`, `dead_letter`, `high`/`critical` alerts, errors |

---

## 3. Typography Hierarchy

### Font Family
- **Primary Sans:** `"Be Vietnam Pro", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`
  - Designed specifically for crisp Vietnamese diacritics (stacked marks like `ế`, `ộ`, `ử`, `ẵ`) at small UI sizes (`12px–14px`). Loaded with `display=swap` and `<link rel="preconnect">`.
- **Monospace (codes & IDs only):** `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`

### Type Scale
| Token | Size | Weight | Line Height | Usage |
|---|---|---|---|---|
| `--sf-text-2xl` | `1.5rem` (24px) | `600` | `1.25` | Page title (`h2` in main workspace), `text-wrap: balance` |
| `--sf-text-xl` | `1.25rem` (20px) | `600` | `1.3` | KPI values (with `font-variant-numeric: tabular-nums`) |
| `--sf-text-lg` | `1.0625rem` (17px) | `600` | `1.35` | Section / Card headings (`h3`) |
| `--sf-text-base` | `0.9375rem` (15px) | `400` | `1.5` | Body copy, primary list titles |
| `--sf-text-sm` | `0.875rem` (14px) | `500` | `1.45` | Buttons, inputs, table cells, navigation links |
| `--sf-text-xs` | `0.75rem` (12px) | `500` | `1.4` | Badges, helper text, timestamps, metadata |

### Rules
- Use `font-variant-numeric: tabular-nums` on all KPI counts, times (`14:00 – 16:00`), progress counters (`12/25`), and table numeric columns.
- Use sentence case in Vietnamese headings, labels, and buttons (never all-caps labels except short currency/language codes like `VI`/`EN` or `VND`).
- Keep body paragraphs under `72ch` measure for readability.

---

## 4. Spacing Scale & Radii

Built on a strict 4px/8px grid:
- `--sf-space-1`: `0.25rem` (4px)
- `--sf-space-2`: `0.5rem` (8px)
- `--sf-space-3`: `0.75rem` (12px)
- `--sf-space-4`: `1rem` (16px)
- `--sf-space-5`: `1.25rem` (20px)
- `--sf-space-6`: `1.5rem` (24px)
- `--sf-space-8`: `2rem` (32px)

Radii (tiered by hierarchy — not one flat value everywhere):
- `--sf-radius-sm`: `0.375rem` (6px) — inputs, compact tags, small icon buttons
- `--sf-radius-md`: `0.5rem` (8px) — buttons, nav items, alert banners
- `--sf-radius-lg`: `0.75rem` (12px) — cards, panels, dialogs
- `--sf-radius-pill`: `9999px` — status badges only

Elevation (restrained — hairline borders first, minimal shadow):
- `--sf-shadow-xs`: `0 1px 2px rgba(15, 23, 42, 0.04)` — cards & buttons
- `--sf-shadow-sm`: `0 2px 6px rgba(15, 23, 42, 0.06)` — sticky topbar
- `--sf-shadow-lg`: `0 12px 32px rgba(15, 23, 42, 0.16)` — mobile drawer & modals

---

## 5. Buttons & Form Controls

### Button Variants
1. **Primary (`variant="primary"`):** Filled `--sf-primary` with `--sf-primary-fg`. Reserved for the **single most important action** in a view or panel (e.g., `Đặt lịch chụp mới`, `Xác nhận lịch`).
2. **Secondary (`variant="secondary"`):** White surface (`#ffffff`), `--sf-border-strong` outline, `--sf-text` ink, subtle `#f8fafc` hover. Used for standard actions (`Mở xử lý`, `Kiểm tra`, `Khách hàng`, `Làm mới`).
3. **Ghost (`variant="ghost"`):** Transparent fill, `--sf-text-secondary` ink, `#f1f5f9` hover. Used for low-emphasis actions (`Đã đọc`, `Xem tất cả`, collapse toggles).
4. **Danger (`variant="danger"`):** Soft red outline or solid `#b91c1c` for destructive confirmations.

### Sizing & Accessibility
- Default height: `38px` (`min-height: 38px`; `40px` on coarse touch devices). Small compact table actions: `34px`.
- Always `white-space: nowrap` on compact action buttons (preventing 4-line vertical text stacking on mobile!).
- `touch-action: manipulation` on all interactive controls.
- Explicit `:focus-visible` indicator: `outline: 2px solid var(--sf-primary); outline-offset: 2px; box-shadow: 0 0 0 4px var(--sf-focus-ring);` (never removed without replacement).
- Motion: transitions explicitly limited to `background-color`, `border-color`, `color`, `box-shadow` at `150ms ease` (never `transition: all`); disabled under `prefers-reduced-motion: reduce`.

### Forms
- Every form control has an explicit `<label>` stacked above the control (`display: flex; flex-direction: column; gap: 0.375rem; min-width: 0;`).
- All inputs and selects carry `min-width: 0; max-width: 100%;` so long Vietnamese option strings never overflow narrow mobile cards (`390px`).

---

## 6. Cards, Status Badges, Tables & Layout Containers

### Cards (`Card`, `SectionHeader`) & Anti-Double-Boxing Rule
- White surface (`--sf-surface-elevated`), `1px solid var(--sf-border)`, `--sf-radius-lg`, `--sf-shadow-xs`, padding `1.25rem` (`1rem` on mobile `< 640px`).
- **Editorial List Discipline (No Card-Inside-Card):** Items inside a card (bookings, alerts, production jobs, notifications) use quiet `1px solid var(--sf-divider)` horizontal dividers and soft hover washes rather than nested bordered rectangles. Use a restrained `3px` semantic left accent bar only when differentiating urgency (`today`, `draft`, `unread`).
- **Unified Metric Bar (`.sf-metric-bar`):** Daily summary counts live inside a single cohesive segmented container separated by vertical hairlines rather than 4 disconnected mini-cards, with interactive click-through to the underlying workflow.
- **Single Primary CTA Rule:** Every screen surfaces at most ONE solid `--sf-primary` primary button (`Đặt lịch chụp mới` or `Hậu kỳ ảnh`); contextual high-signal secondary actions (e.g., `Xem & xác nhận` on a draft booking) use the soft tinted `accent-soft` variant.
- Distinct quiet footer surface (`sf-analytics-footer`) for demoted operational reporting.

### Checkbox & Inline Form Controls
- Column label stacking applies strictly to text/select/date controls (`label:not(:has(input[type="checkbox"], input[type="radio"]))`), preserving inline horizontal alignment for all checkbox and radio labels across every page including Customer Portal and Photo Delivery.

### Status Badges (`StatusBadge`)
- Single-line (`white-space: nowrap`), `0.75rem`, `font-weight: 600`, semantic color pair + small `6px` status dot (never relying on color alone — always paired with explicit Vietnamese status text).

### Tables
- Wrapped in `.sf-table-wrap` (`overflow-x: auto; max-width: 100%;`) with subtle border and `--sf-surface-subtle` header row, `font-variant-numeric: tabular-nums` on numbers, comfortable `0.65rem 0.75rem` cell padding, and hover row highlight (`#f8fafc`).

### Layout Containers
- Workspace centered inside `.sf-workspace-inner` (`max-width: 1200px; width: 100%; margin: 0 auto;`) so ultrawide monitors stay legible.
- Desktop (`≥ 1024px`): Sticky topbar (`58px`) + persistent collapsible sidebar (`248px` expanded / `68px` rail) + workspace.
- Tablet (`768px – 1023px`): Sticky topbar + slide-out navigation drawer (`280px`) + two-column responsive grids.
- Mobile (`390px – 767px`): Single-column stacked workspace, `16px` horizontal padding, zero horizontal scroll (`scrollWidth <= innerWidth`), comfortable touch targets (`≥ 38px–40px`).

---

## 7. Empty, Loading & Error States

- **Loading (`SkeletonBlock` / `LoadingState`):** Calm neutral placeholder bars with `aria-busy="true"` and subtle pulse (static when `prefers-reduced-motion: reduce`).
- **Empty (`EmptyState`):** Clean icon + clear plain-Vietnamese message explaining what goes here + optional direct CTA button (e.g., *"Chưa có buổi chụp nào hôm nay."* + *"Đặt lịch chụp mới"*).
- **Error (`AlertBanner`):** `role="alert"` with semantic danger border, clear explanation of what failed, and a `Thử lại` action button whenever recoverable.

---

## 8. Today Dashboard Blueprint (Phase C)

### Design Goal
Answer the 4 core operational questions immediately above the fold without cluttering daily work with advanced analytics:
1. **Hôm nay có gì?** (Today's schedule + compact operational pulse strip)
2. **Lịch nào cần chú ý?** (Draft bookings awaiting confirmation + urgent attention items)
3. **Tôi / Studio đang có việc gì?** (Active photo production jobs & pending checklist tasks)
4. **Bước tiếp theo nên làm gì?** (Clear primary CTA + per-item 1-click workflow handoffs)

### Desktop Wireframe (`1280×800`)
```text
+-------------------------------------------------------------------------+
| [≡/«] [Logo] Studio Name                         [VI] [🔔] [Role] [Out] |
+------------+------------------------------------------------------------+
| Hôm nay    |  Tổng quan hôm nay | Thông báo                             |
| Lịch chụp  |                                                            |
| Khách hàng |  Hôm nay — Thứ Hai, 28/12/2026      [+ Đặt lịch chụp mới]  |
| Hậu kỳ...  |  [Khách hàng] [Hậu kỳ ảnh] [Giao ảnh] [Làm mới]            |
| Quản lý    |                                                            |
|            |  [ 2 Lịch 7 ngày ] [ 1 Đang hậu kỳ ] [ 1 Quá hạn ] [ 3 TB ] |
|            |                                                            |
|            |  +--- Lịch chụp hôm nay & sắp tới ---+ +-- Cần xử lý ---+  |
|            |  | 14:00–16:00  BK-TODAY-01          | | • Quá hạn trả  |  |
|            |  | Nguyen Minh Anh · PHONG-01, NAG-01| |   [Kiểm tra]   |  |
|            |  | [Đã xác nhận]         [Mở lịch]   | | • Xung đột...  |  |
|            |  |                                   | +----------------+  |
|            |  | Cần xác nhận (Nháp)               | +-- Hậu kỳ ảnh --+  |
|            |  | 29/12 09:00  BK-DRAFT-02          | | BK-PROD-03     |  |
|            |  | Phạm Ngọc Mai  [Nháp] [Xác nhận]  | | 0/25 · 2 việc  |  |
|            |  +-----------------------------------+ | [Mở hậu kỳ]    |  |
|            |                                        +----------------+  |
|            |  --- Báo cáo & Bộ lọc vận hành (collapsible details) ---   |
+------------+------------------------------------------------------------+
```

### Role Preservation
- **Owner & Manager (`analytics`):** Full Today Operations Hub (schedule, drafts needing confirmation, urgent attention items, active production queue, plus demoted operational analytics & filter section).
- **Staff (`my_work`):** Personal Today Hub (today & upcoming shoots, open production jobs with task checklist summary, unread notifications with single-line `Đã đọc` action, zero analytics/admin leakage).
- **Cashier (`finance`):** Preserves existing Cashier landing (`Thu ngân`), benefitting automatically from the improved shell, typography, and form/button foundation.
