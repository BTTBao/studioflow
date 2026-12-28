/**
 * StudioFlow MVP v0.1 lightweight UI visibility configuration.
 *
 * IMPORTANT SECURITY RULE:
 * Navigation visibility is strictly a UX simplification mechanism to keep primary
 * navigation focused on the core photography studio loop:
 *   Customer -> Booking -> Photo Session -> Production -> Album Delivery
 *
 * Hidden navigation is NEVER authorization. All tenant isolation, RBAC permissions,
 * confirmation gates, and financial/sandbox restrictions remain strictly enforced
 * server-side by FastAPI + PostgreSQL.
 */

export type ScreenTier = "core_mvp" | "supporting" | "advanced";

export type StudioViewId =
  | "analytics"
  | "my_work"
  | "notifications"
  | "service_bookings"
  | "inquiries"
  | "rental_inquiries"
  | "studio"
  | "customers"
  | "production"
  | "photos"
  | "packages"
  | "staff"
  | "branding"
  | "website"
  | "sessions"
  | "catalog"
  | "calendar"
  | "custody"
  | "orders"
  | "policy"
  | "finance";

export const MVP_SCREEN_TIER: Record<StudioViewId, ScreenTier> = {
  // Core MVP — visible by default in primary photography studio hubs
  analytics: "core_mvp",
  my_work: "core_mvp",
  service_bookings: "core_mvp",
  inquiries: "core_mvp",
  customers: "core_mvp",
  production: "core_mvp",
  photos: "core_mvp",

  // Supporting — contextually accessible inside core hubs / Quản lý studio
  rental_inquiries: "supporting",
  notifications: "supporting",
  studio: "supporting",
  packages: "supporting",
  staff: "supporting",
  branding: "supporting",
  website: "supporting",
  sessions: "supporting",

  // Advanced — hidden from primary studio navigation by default (DressRent & Owner Finance)
  catalog: "advanced",
  calendar: "advanced",
  custody: "advanced",
  orders: "advanced",
  policy: "advanced",
  finance: "advanced",
};

/**
 * Optional build/env override to surface advanced modules directly in sidebar.
 * Defaults to false so small photography studios only see <= 5 task destinations.
 */
export function isAdvancedNavPinnedByDefault(): boolean {
  return import.meta.env.VITE_MVP_SHOW_ADVANCED_MODULES === "true";
}

export function isAdvancedView(view: StudioViewId): boolean {
  return MVP_SCREEN_TIER[view] === "advanced";
}
