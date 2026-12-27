import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { StudioFlowClient, type TenantContextInfo } from "./api/client";
import { AvailabilityCalendarPage } from "./pages/AvailabilityCalendarPage";
import { BrandingSettingsPage } from "./pages/BrandingSettingsPage";
import { CatalogAssetsPage } from "./pages/CatalogAssetsPage";
import { CustodyIncidentsPage } from "./pages/CustodyIncidentsPage";
import { DraftOrdersPage } from "./pages/DraftOrdersPage";
import { TenantBrandingProvider, useTenantBranding } from "./theme/BrandingProvider";

type ActiveTab = "catalog" | "orders" | "custody" | "calendar" | "branding";

const SESSION_STORAGE_KEY = "sf_session_v1";

interface StoredSession {
  accessToken: string;
  refreshToken: string;
  tenantId: string | null;
}

function readStoredSession(): StoredSession | null {
  try {
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (typeof parsed.accessToken !== "string" || typeof parsed.refreshToken !== "string") {
      return null;
    }
    return {
      accessToken: parsed.accessToken,
      refreshToken: parsed.refreshToken,
      tenantId: typeof parsed.tenantId === "string" ? parsed.tenantId : null,
    };
  } catch {
    return null;
  }
}

function saveStoredSession(session: StoredSession | null): void {
  try {
    if (!session) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    }
  } catch {
    // Ignore storage unavailability
  }
}

function StudioFlowShell() {
  const client = useMemo(() => new StudioFlowClient(), []);
  const { branding, setBranding, resetBranding } = useTenantBranding();

  const [tenantCtx, setTenantCtx] = useState<TenantContextInfo | null>(null);
  const [refreshToken, setRefreshToken] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("catalog");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantIdInput, setTenantIdInput] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [hydrating, setHydrating] = useState(true);

  const hydrateAuthenticatedSession = useCallback(
    async (accessToken: string, nextRefreshToken: string, tenantIdHeader: string | null) => {
      // Always clear previous tenant branding before applying a new tenant context
      resetBranding();
      client.setSession(accessToken, tenantIdHeader);
      const ctx = await client.getTenantContext();
      const brandingRes = await client.getCurrentBranding();
      setTenantCtx(ctx);
      setRefreshToken(nextRefreshToken);
      setBranding({
        studioName: brandingRes.studioName,
        logoUrl: brandingRes.logoUrl,
        primaryColor: brandingRes.primaryColor,
        accentColor: brandingRes.accentColor,
        surfaceColor: brandingRes.surfaceColor,
        primaryForegroundColor: brandingRes.primaryForegroundColor,
        accentForegroundColor: brandingRes.accentForegroundColor,
        surfaceForegroundColor: brandingRes.surfaceForegroundColor,
      });
      saveStoredSession({
        accessToken,
        refreshToken: nextRefreshToken,
        tenantId: tenantIdHeader,
      });
    },
    [client, resetBranding, setBranding],
  );

  useEffect(() => {
    const existing = readStoredSession();
    if (!existing) {
      setHydrating(false);
      return;
    }
    void hydrateAuthenticatedSession(
      existing.accessToken,
      existing.refreshToken,
      existing.tenantId,
    )
      .catch(() => {
        saveStoredSession(null);
        client.setSession(null);
        setTenantCtx(null);
        setRefreshToken(null);
        resetBranding();
      })
      .finally(() => {
        setHydrating(false);
      });
  }, [client, hydrateAuthenticatedSession, resetBranding]);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError(null);
    try {
      const tokens = await client.login(email, password);
      const requestedTenant = tenantIdInput.trim() || null;
      await hydrateAuthenticatedSession(tokens.accessToken, tokens.refreshToken, requestedTenant);
      setActiveTab("catalog");
      setPassword("");
    } catch (err) {
      saveStoredSession(null);
      client.setSession(null);
      setTenantCtx(null);
      setRefreshToken(null);
      resetBranding();
      setLoginError(err instanceof Error ? err.message : "Authentication failed.");
    }
  }

  async function handleSignOut() {
    const tokenToRevoke = refreshToken;
    saveStoredSession(null);
    setTenantCtx(null);
    setRefreshToken(null);
    setActiveTab("catalog");
    resetBranding();
    if (tokenToRevoke) {
      try {
        await client.logout(tokenToRevoke);
      } catch {
        // Best-effort server-side revocation even if token already expired
      }
    }
    client.setSession(null);
  }

  const canManageBranding = tenantCtx?.permissions.includes("tenant.branding:manage") ?? false;

  return (
    <div className="sf-shell">
      <header className="sf-header">
        <div className="sf-brand">
          {branding.logoUrl ? (
            <img
              src={branding.logoUrl}
              alt={`${branding.studioName} logo`}
              className="sf-brand-logo"
            />
          ) : (
            <span className="sf-brand-mark">SF</span>
          )}
          <div>
            <h1 data-testid="studio-brand-name">{branding.studioName}</h1>
            <p className="sf-subtitle">DressRent Operations Console</p>
          </div>
        </div>
        {tenantCtx && (
          <nav className="sf-nav">
            <button
              type="button"
              className={activeTab === "catalog" ? "active" : ""}
              onClick={() => setActiveTab("catalog")}
            >
              Catalog &amp; Assets
            </button>
            <button
              type="button"
              className={activeTab === "orders" ? "active" : ""}
              onClick={() => setActiveTab("orders")}
            >
              Draft Orders
            </button>
            <button
              type="button"
              className={activeTab === "custody" ? "active" : ""}
              onClick={() => setActiveTab("custody")}
            >
              Custody &amp; Incidents
            </button>
            <button
              type="button"
              className={activeTab === "calendar" ? "active" : ""}
              onClick={() => setActiveTab("calendar")}
            >
              Availability Calendar
            </button>
            {canManageBranding && (
              <button
                type="button"
                className={activeTab === "branding" ? "active" : ""}
                onClick={() => setActiveTab("branding")}
              >
                Branding Settings
              </button>
            )}
          </nav>
        )}
        {tenantCtx && (
          <div className="sf-session">
            <span className="sf-badge" data-testid="session-role-badge">
              {tenantCtx.role.toUpperCase()}
            </span>
            <button type="button" onClick={() => void handleSignOut()}>
              Sign out
            </button>
          </div>
        )}
      </header>

      <main className="sf-main">
        {hydrating ? (
          <div className="sf-card">Restoring session...</div>
        ) : !tenantCtx ? (
          <form className="sf-card sf-login" onSubmit={handleLogin}>
            <h2>Studio Staff Sign In</h2>
            {loginError && <div className="sf-alert">{loginError}</div>}
            <label>
              Email
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>
            <label>
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </label>
            <label>
              Tenant ID (optional, for multi-tenant accounts)
              <input
                type="text"
                placeholder="Auto-detected for single-studio users"
                value={tenantIdInput}
                onChange={(e) => setTenantIdInput(e.target.value)}
              />
            </label>
            <button type="submit">Sign In</button>
          </form>
        ) : activeTab === "catalog" ? (
          <CatalogAssetsPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "orders" ? (
          <DraftOrdersPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "custody" ? (
          <CustodyIncidentsPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "calendar" ? (
          <AvailabilityCalendarPage client={client} permissions={tenantCtx.permissions} />
        ) : (
          <BrandingSettingsPage client={client} permissions={tenantCtx.permissions} />
        )}
      </main>
    </div>
  );
}

export function App() {
  return (
    <TenantBrandingProvider>
      <StudioFlowShell />
    </TenantBrandingProvider>
  );
}
