import { useEffect, useState, type FormEvent } from "react";
import type { StudioFlowClient } from "../api/client";
import { useTenantBranding } from "../theme/BrandingProvider";

interface BrandingSettingsPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function BrandingSettingsPage({ client, permissions }: BrandingSettingsPageProps) {
  const { branding, setBranding } = useTenantBranding();
  const canManageBranding = permissions.includes("tenant.branding:manage");

  const [studioName, setStudioName] = useState(branding.studioName);
  const [logoUrl, setLogoUrl] = useState(branding.logoUrl ?? "");
  const [primaryColor, setPrimaryColor] = useState(branding.primaryColor);
  const [accentColor, setAccentColor] = useState(branding.accentColor);
  const [surfaceColor, setSurfaceColor] = useState(branding.surfaceColor);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  useEffect(() => {
    setStudioName(branding.studioName);
    setLogoUrl(branding.logoUrl ?? "");
    setPrimaryColor(branding.primaryColor);
    setAccentColor(branding.accentColor);
    setSurfaceColor(branding.surfaceColor);
  }, [branding]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canManageBranding) return;
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await client.updateCurrentBranding({
        studioName: studioName.trim(),
        logoUrl: logoUrl.trim() ? logoUrl.trim() : null,
        primaryColor: primaryColor.trim(),
        accentColor: accentColor.trim(),
        surfaceColor: surfaceColor.trim(),
      });
      setBranding({
        studioName: updated.studioName,
        logoUrl: updated.logoUrl,
        primaryColor: updated.primaryColor,
        accentColor: updated.accentColor,
        surfaceColor: updated.surfaceColor,
        primaryForegroundColor: updated.primaryForegroundColor,
        accentForegroundColor: updated.accentForegroundColor,
        surfaceForegroundColor: updated.surfaceForegroundColor,
      });
      setSavedNotice("Branding settings saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save branding settings.");
    } finally {
      setSaving(false);
    }
  }

  if (!canManageBranding) {
    return (
      <section className="sf-card" data-testid="branding-forbidden">
        <h2>Branding Settings</h2>
        <div className="sf-alert">
          Only Studio Owners can modify tenant branding settings.
        </div>
      </section>
    );
  }

  return (
    <section className="sf-grid" data-testid="branding-settings-page">
      {error && (
        <div className="sf-alert" role="alert">
          {error}
        </div>
      )}
      {savedNotice && (
        <div className="sf-notice" role="status" data-testid="branding-saved-notice">
          {savedNotice}
        </div>
      )}

      <div className="sf-card">
        <h2>Studio Branding Settings (Owner Only)</h2>
        <p className="sf-muted">
          Configure controlled studio identity and accessible hex colors (#RRGGBB). Arbitrary CSS,
          HTML, or JavaScript is never accepted.
        </p>

        <form className="sf-branding-form" onSubmit={handleSubmit}>
          <label>
            Studio Name
            <input
              type="text"
              aria-label="Studio Name"
              value={studioName}
              onChange={(e) => setStudioName(e.target.value)}
              maxLength={120}
              required
            />
          </label>

          <label>
            Logo URL (optional: /assets/... or trusted HTTPS storage)
            <input
              type="text"
              aria-label="Logo URL"
              placeholder="/assets/studio-logo.png"
              value={logoUrl}
              onChange={(e) => setLogoUrl(e.target.value)}
              maxLength={512}
            />
          </label>

          <div className="sf-color-row">
            <label>
              Primary Color (#RRGGBB)
              <div className="sf-color-inputs">
                <input
                  type="color"
                  aria-label="Primary Color Picker"
                  value={/^#[0-9a-fA-F]{6}$/.test(primaryColor) ? primaryColor : "#1f3a5f"}
                  onChange={(e) => setPrimaryColor(e.target.value)}
                />
                <input
                  type="text"
                  aria-label="Primary Color"
                  value={primaryColor}
                  onChange={(e) => setPrimaryColor(e.target.value)}
                  pattern="^#[0-9a-fA-F]{6}$"
                  required
                />
              </div>
            </label>

            <label>
              Accent Color (#RRGGBB)
              <div className="sf-color-inputs">
                <input
                  type="color"
                  aria-label="Accent Color Picker"
                  value={/^#[0-9a-fA-F]{6}$/.test(accentColor) ? accentColor : "#b45309"}
                  onChange={(e) => setAccentColor(e.target.value)}
                />
                <input
                  type="text"
                  aria-label="Accent Color"
                  value={accentColor}
                  onChange={(e) => setAccentColor(e.target.value)}
                  pattern="^#[0-9a-fA-F]{6}$"
                  required
                />
              </div>
            </label>

            <label>
              Surface Color (#RRGGBB)
              <div className="sf-color-inputs">
                <input
                  type="color"
                  aria-label="Surface Color Picker"
                  value={/^#[0-9a-fA-F]{6}$/.test(surfaceColor) ? surfaceColor : "#f8fafc"}
                  onChange={(e) => setSurfaceColor(e.target.value)}
                />
                <input
                  type="text"
                  aria-label="Surface Color"
                  value={surfaceColor}
                  onChange={(e) => setSurfaceColor(e.target.value)}
                  pattern="^#[0-9a-fA-F]{6}$"
                  required
                />
              </div>
            </label>
          </div>

          <div>
            <button type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save Branding"}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
