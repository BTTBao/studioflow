/**
 * Controlled Tenant Branding contract.
 * Keeps StudioFlow compatible with future multi-tenant studio branding
 * (studio name, logo, controlled brand palette) in a single shared React app.
 */
export interface TenantBrandingTheme {
  studioName: string;
  logoUrl: string | null;
  primaryColor: string;
  accentColor: string;
  surfaceColor: string;
}

export const DEFAULT_BRANDING: TenantBrandingTheme = {
  studioName: "StudioFlow DressRent",
  logoUrl: null,
  primaryColor: "#1f3a5f",
  accentColor: "#b45309",
  surfaceColor: "#f8fafc",
};

export function applyTenantBrandingVars(branding: TenantBrandingTheme): void {
  const root = document.documentElement;
  root.style.setProperty("--sf-primary", branding.primaryColor);
  root.style.setProperty("--sf-accent", branding.accentColor);
  root.style.setProperty("--sf-surface", branding.surfaceColor);
}
