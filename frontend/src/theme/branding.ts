/**
 * Controlled Tenant Branding contract.
 * Keeps StudioFlow compatible with multi-tenant studio branding
 * (studio name, trusted logo URL, controlled WCAG-validated palette)
 * in a single shared React application — NO arbitrary CSS/HTML/JS.
 */
export interface TenantBrandingTheme {
  studioName: string;
  logoUrl: string | null;
  primaryColor: string;
  accentColor: string;
  surfaceColor: string;
  primaryForegroundColor: string;
  accentForegroundColor: string;
  surfaceForegroundColor: string;
}

export const DEFAULT_BRANDING: TenantBrandingTheme = {
  studioName: "StudioFlow DressRent",
  logoUrl: null,
  primaryColor: "#1f3a5f",
  accentColor: "#b45309",
  surfaceColor: "#f8fafc",
  primaryForegroundColor: "#ffffff",
  accentForegroundColor: "#ffffff",
  surfaceForegroundColor: "#0f172a",
};

const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

function safeHex(candidate: string | undefined, fallback: string): string {
  return candidate && HEX_COLOR_RE.test(candidate) ? candidate.toLowerCase() : fallback;
}

export function applyTenantBrandingVars(branding: TenantBrandingTheme): void {
  const root = document.documentElement;
  root.style.setProperty("--sf-primary", safeHex(branding.primaryColor, DEFAULT_BRANDING.primaryColor));
  root.style.setProperty("--sf-accent", safeHex(branding.accentColor, DEFAULT_BRANDING.accentColor));
  root.style.setProperty("--sf-surface", safeHex(branding.surfaceColor, DEFAULT_BRANDING.surfaceColor));
  root.style.setProperty(
    "--sf-primary-fg",
    safeHex(branding.primaryForegroundColor, DEFAULT_BRANDING.primaryForegroundColor),
  );
  root.style.setProperty(
    "--sf-accent-fg",
    safeHex(branding.accentForegroundColor, DEFAULT_BRANDING.accentForegroundColor),
  );
  root.style.setProperty(
    "--sf-text",
    safeHex(branding.surfaceForegroundColor, DEFAULT_BRANDING.surfaceForegroundColor),
  );
}
