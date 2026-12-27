import { useEffect, useMemo, useState, type FormEvent } from "react";
import { StudioFlowClient, type TenantContextInfo } from "./api/client";
import { AvailabilityCalendarPage } from "./pages/AvailabilityCalendarPage";
import { CatalogAssetsPage } from "./pages/CatalogAssetsPage";
import { CustodyIncidentsPage } from "./pages/CustodyIncidentsPage";
import { DraftOrdersPage } from "./pages/DraftOrdersPage";
import { applyTenantBrandingVars, DEFAULT_BRANDING } from "./theme/branding";

type ActiveTab = "catalog" | "orders" | "custody" | "calendar";

export function App() {
  const client = useMemo(() => new StudioFlowClient(), []);
  const [tenantCtx, setTenantCtx] = useState<TenantContextInfo | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("catalog");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);

  useEffect(() => {
    applyTenantBrandingVars(DEFAULT_BRANDING);
  }, []);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError(null);
    try {
      const tokens = await client.login(email, password);
      client.setSession(tokens.accessToken);
      const ctx = await client.getTenantContext();
      setTenantCtx(ctx);
      setPassword("");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Authentication failed.");
    }
  }

  function handleSignOut() {
    client.setSession(null);
    setTenantCtx(null);
  }

  return (
    <div className="sf-shell">
      <header className="sf-header">
        <div className="sf-brand">
          <span className="sf-brand-mark">SF</span>
          <div>
            <h1>{DEFAULT_BRANDING.studioName}</h1>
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
              Catalog & Assets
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
              Custody & Incidents
            </button>
            <button
              type="button"
              className={activeTab === "calendar" ? "active" : ""}
              onClick={() => setActiveTab("calendar")}
            >
              Availability Calendar
            </button>
          </nav>
        )}
        {tenantCtx && (
          <div className="sf-session">
            <span className="sf-badge">{tenantCtx.role.toUpperCase()}</span>
            <button type="button" onClick={handleSignOut}>
              Sign out
            </button>
          </div>
        )}
      </header>

      <main className="sf-main">
        {!tenantCtx ? (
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
            <button type="submit">Sign In</button>
          </form>
        ) : activeTab === "catalog" ? (
          <CatalogAssetsPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "orders" ? (
          <DraftOrdersPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "custody" ? (
          <CustodyIncidentsPage client={client} permissions={tenantCtx.permissions} />
        ) : (
          <AvailabilityCalendarPage client={client} permissions={tenantCtx.permissions} />
        )}
      </main>
    </div>
  );
}
