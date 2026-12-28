# StudioFlow — Design System Specification (Soft Minimal Studio SaaS)

**Status:** Active Visual Direction (`feature/ux-soft-minimal-shell-calendar`)  
**Product:** StudioFlow — Vietnamese Photography Studio Operations Platform  
**Visual Direction:** Soft Minimal Studio SaaS — bright, spacious, calm creative-industry workspace with refined rounded geometry, floating white header, softly tinted lightweight navigation, controlled multi-tenant brand accents, and a calendar-first studio booking experience.

---

## 1. Visual Direction & Design Rationale

### Subject-Matter Grounding
StudioFlow serves Vietnamese photography studio teams (Owner, Manager, Photographers/Retouchers, Cashier) across desktop studio desks (`1280×800`, `1440×900`), studio floor tablets (`768×1024`), and phones between shoots (`360×800`, `390×844`). A creative studio needs software that feels as bright, uncluttered, and refined as a daylight studio — never a heavy enterprise admin console.

### Core Aesthetic Principles
- **Bright & Spacious Workspace:** A calm, cool-tinted neutral canvas (`#F3F6FB`) lifts crisp pure-white elevated surfaces (`#FFFFFF`) without dark header bars or heavy boxed frames.
- **Floating White Header:** A lightweight elevated white header bar (`56px`) with refined rounded corners, subtle ambient shadow, dark-ink studio identity, and minimal icon-driven utility controls.
- **Lightweight Softly Tinted Sidebar:** A quiet `#EDF2F9`-family navigation rail (`color-mix(in srgb, var(--sf-primary) 5%, #f3f6fb)`) with uncluttered vertical rhythm and a clear rounded pill active state filled with the tenant primary brand color.
- **Calendar-First Booking Workspace:** Bookings center on a large, airy, content-focused studio calendar (Weekly grid, Daily timeline, Monthly overview on desktop; compact Daily Agenda on mobile) backed directly by real PostgreSQL scheduling & availability APIs.
- **Restraint Over Ornament:** No excessive neumorphism, no decorative gradients, no glassmorphism/backdrop blur gimmicks, no decorative animations, and no unnecessary UI library dependencies.
- **Original StudioFlow Identity:** Maintains StudioFlow's Vietnamese studio terminology, 5-hub role-based information architecture, and controlled multi-tenant branding contract.

---

## 2. Color Palette & Semantic Tokens

### Soft Minimal Neutral & Surface Tokens
| Token | Value | Role |
|---|---|---|
| `--sf-canvas` | `#f3f6fb` | Outer application canvas — stays bright & neutral regardless of tenant branding |
| `--sf-surface-elevated` | `#ffffff` | Floating header, calendar surface, workspace panels, drawers, and modals |
| `--sf-sidebar-bg` | `color-mix(in srgb, var(--sf-primary) 5%, #f3f6fb)` | Softly tinted navigation rail (`#edf2f9` tone on blue/navy; gentle neutral tint on any tenant hue) |
| `--sf-surface-subtle` | `#f1f5fa` | Quiet inset surfaces, table headers, subtle hover washes |
| `--sf-surface-hover` | `#f7f9fd` | Hover fill for list rows and calendar cells |
| `--sf-text` | `#243247` | Primary heading and body ink (12.6:1 contrast on `#ffffff`) |
| `--sf-text-secondary` | `#43536b` | Secondary copy, navigation labels, form labels (7.5:1 on `#ffffff`) |
| `--sf-muted` | `#5b6b82` | Metadata, helper copy, calendar hours, timestamps (5.3:1 on `#ffffff`, 4.9:1 on `#f3f6fb` — WCAG AA) |
| `--sf-border` | `#e4ebf5` | Thin, low-contrast panel and grid hairlines |
| `--sf-divider` | `#eef3fa` | Subtle inner horizontal/vertical separators |
| `--sf-border-strong` | `#cfd9e8` | Form input borders and secondary outlines |

### Tenant-Brandable Accent System (Controlled & Restraint-First)
Tenant branding preserves the existing runtime CSS variable contract (`--sf-primary`, `--sf-primary-fg`, `--sf-accent`, `--sf-accent-fg`, `--sf-surface`, `--sf-text`), with default `--sf-primary: #1f3a5f` preserved for baseline compatibility and `#486A9F` as the Soft Minimal muted-blue reference accent.

| Derived Brand Token | Formula | Usage |
|---|---|---|
| `--sf-primary` | Tenant primary (default `#1f3a5f`; muted blue ref `#486a9f`) | Active sidebar pill, primary CTAs, confirmed calendar events, active focus ring, brand monogram |
| `--sf-primary-fg` | Tenant WCAG-validated foreground (`#ffffff`) | Text & icons on primary-filled elements (≥ 4.5:1) |
| `--sf-primary-hover` | `color-mix(in srgb, var(--sf-primary) 88%, #0f172a)` | Primary button & active event hover |
| `--sf-brand-soft` | `color-mix(in srgb, var(--sf-primary) 13%, #ffffff)` | Soft accent (`#dce8f7`-family) for today column wash, active view pills, role badge, soft focus chips |
| `--sf-primary-soft` | `color-mix(in srgb, var(--sf-primary) 9%, #ffffff)` | Quiet tinted surface for hover states and draft calendar blocks |
| `--sf-primary-border` | `color-mix(in srgb, var(--sf-primary) 26%, #ffffff)` | Subtle brand-tinted outlines on selected states & draft bookings |
| `--sf-focus-ring` | `color-mix(in srgb, var(--sf-primary) 24%, transparent)` | 4px accessible keyboard focus halo |

**Tenant Branding Restraint Rules:**
1. Tenant colors apply **only** to active navigation, primary actions, selected/active states, calendar event fills, and studio identity (logo/monogram).
2. Application canvas (`#F3F6FB`), elevated white panels (`#FFFFFF`), and calendar grids stay bright and neutral — never flood every background with saturated tenant color.
3. Semantic status colors (`success`, `warning`, `danger`, `info`) remain independent of tenant branding so conflicts, cancellations, and overdue alerts are always unmistakable.
4. Verified tenant palettes (all WCAG AA ≥ 4.5:1 with `#ffffff` foreground):
   - **Soft Blue (Reference):** `#486A9F` (5.38:1)
   - **Studio Navy (Default):** `#1F3A5F` (11.4:1)
   - **Sage Green:** `#4F7A65` (4.75:1)
   - **Muted Rose:** `#A85D6E` (4.88:1)
   - **Warm Beige / Taupe:** `#8C6F52` (4.65:1)

### Independent Semantic Status Tokens (WCAG AA ≥ 4.5:1)
| Semantic Role | Surface (`bg`) | Text (`fg`) | Border | Typical Studio Usage |
|---|---|---|---|---|
| **Neutral** | `#eef2f7` | `#3a4a61` | `#d5dfec` | `not_started`, `archived`, `read`, general metadata |
| **Info** | `#ebf3fe` | `#1d4ed8` | `#c5dbfb` | `confirmed`, `in_progress`, `in_production` |
| **Success** | `#eaf7f1` | `#047857` | `#b7e6d1` | `completed`, `delivered`, `ready_for_delivery`, `published` |
| **Warning** | `#fef8eb` | `#a16207` | `#f7dfa6` | `draft`, `ready_for_review`, `pending`, `cleaning`, unavailability notices |
| **Danger** | `#fef2f2` | `#b91c1c` | `#fecaca` | `cancelled`, `overdue`, schedule conflicts, `dead_letter`, errors |

---

## 3. Typography, Spacing, Radii & Elevation

### Typography
- **Primary Sans:** `"Be Vietnam Pro", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif` — crisp Vietnamese diacritics across `12px–24px`.
- **Monospace:** `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` — booking codes and IDs only.
- **Tabular Figures:** `font-variant-numeric: tabular-nums` on all calendar hours, time ranges (`09:00 – 11:00`), counts, dates, and prices.

### Spacing & Soft Minimal Radii
Built on a 4px/8px grid (`--sf-space-1` through `--sf-space-8`):
- `--sf-radius-sm`: `0.5rem` (8px) — compact tags, small icon buttons, calendar event pills
- `--sf-radius-md`: `0.625rem` (10px) — buttons, inputs, segmented controls
- `--sf-radius-lg`: `0.875rem` (14px) — standard cards, panels, active sidebar pill
- `--sf-radius-xl`: `1rem` (16px) — floating topbar, primary calendar canvas, drawers & modals
- `--sf-radius-pill`: `9999px` — status badges, date circles, filter pills

### Restrained Elevation
- `--sf-shadow-xs`: `0 1px 3px rgba(36, 50, 71, 0.04)` — cards & subtle buttons
- `--sf-shadow-sm`: `0 6px 24px rgba(36, 50, 71, 0.06)` — floating white header & main calendar workspace
- `--sf-shadow-md`: `0 8px 24px rgba(36, 50, 71, 0.08)` — hover focus lift / popovers
- `--sf-shadow-lg`: `0 20px 48px rgba(36, 50, 71, 0.16)` — slide-over booking detail drawer & mobile drawer

---

## 4. Shared Application Shell Architecture

### Desktop (`≥ 1024px`)
- **Floating White Topbar (`height: 56px`):** Sits at top of viewport inside a subtle sticky frame (`padding: 10px 16px 0`), rounded `16px`, white surface, thin `#E4EBF5` border, soft ambient shadow. Left: sidebar toggle + studio monogram/logo + studio name & quiet subtitle. Right: `VI/EN` toggle, icon-first notifications button, tinted role pill, and clean sign-out button.
- **Softly Tinted Sidebar (`236px` expanded / `68px` collapsed):** Background `--sf-sidebar-bg`, no heavy dividers, clear rounded filled pill for the active hub (`--sf-primary` + `--sf-primary-fg`), collapsible advanced modules disclosure preserved at footer.
- **Workspace Container:** `max-width: 1320px` centered inside `.sf-main-workspace` (`padding: 1rem 1.35rem 1.75rem`) so wide weekly calendars stay spacious without sacrificing usable area to excessive margins.

### Tablet (`768px – 1023px`) & Mobile (`360px – 767px`)
- Topbar stays `56px` (`≤ 80px`), clean full-bleed or minimal `8px` margin with zero horizontal overflow.
- Slide-over navigation drawer (`role="dialog"`, `aria-modal="true"`, Escape closes & restores focus).
- Mobile touch targets `≥ 36px–40px`, `touch-action: manipulation`, single-column workspace.

---

## 5. Calendar-First Studio Booking Pattern

### Views & Responsive Adaptation
1. **Desktop Default — Weekly Calendar (`Tuần`):**
   - 7-column Mon–Sun time grid (`07:00 – 21:00`, auto-expanding if sessions fall outside standard hours).
   - Today's column receives a soft `--sf-brand-soft` wash and highlighted day pill.
   - Real backend sessions (`ServiceBookingDTO.sessions`) render as clean rounded event blocks displaying time range, customer name, room/crew summary, status, and conflict indicator if flagged by `/api/v1/studio/availability`.
   - Real backend resource unavailability blocks (`leave`, `maintenance`, `studio_closure`) render as restrained neutral/amber striped blocks so conflicts are visible at a glance.
2. **Daily Calendar (`Ngày`):** Full-width single-day schedule timeline for high-volume shoot days.
3. **Monthly Overview (`Tháng`):** Crisp 7-column monthly grid showing day badges and session chips; clicking a day jumps to Day view, clicking an event opens the detail drawer.
4. **Mobile Compact Daily Agenda (`< 768px`):**
   - Horizontal 7-day selector strip (Mon–Sun) with activity indicator dots.
   - Clean chronological vertical cards for the selected day's sessions and unavailability notices — zero horizontal grid scrolling.

### Backend Safety & Non-Goals
- Uses `listServiceBookings` and `getStudioAvailability` read-only — **no duplicated frontend availability engine**.
- All booking creation, confirmation, rescheduling, completion, and cancellation actions invoke the existing backend endpoints preserving PostgreSQL exclusion constraints, optimistic concurrency (`version`), RBAC permissions, and tenant isolation.
- Drag-and-drop rescheduling is intentionally omitted until separately scoped.

### Booking Detail Slide-Over Drawer
- Clicking any calendar session opens a white `16px`-rounded right-side detail sheet (`role="dialog"`, Escape to close) displaying customer name, booking code, human-readable Vietnamese status, conflict warnings, package & reference price, crew assignments, and direct authorized workflow actions (`Xác nhận lịch`, `Đổi giờ`, `Hoàn thành buổi chụp`, `Bắt đầu hậu kỳ`, `Hủy lịch` with confirmation).

---

## 6. Accessibility & Quality Baseline

- **Contrast:** WCAG AA (`≥ 4.5:1`) for all body, muted, badge, button, and calendar event text across default and alternate tenant palettes.
- **Keyboard:** Skip-to-main link (`Tab`), visible `:focus-visible` outlines on every interactive control, `Escape` closes drawers and dialogs with focus restoration.
- **Reduced Motion:** All transitions explicitly scoped (`background-color`, `border-color`, `color`, `box-shadow`, `transform`) and disabled under `@media (prefers-reduced-motion: reduce)`.
- **Customer Portal Separation:** Customer-facing photo delivery galleries retain their dedicated image-first editorial presentation independent of the staff operations shell.
