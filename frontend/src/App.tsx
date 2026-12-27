import { useCallback, useEffect, useState, type FormEvent } from "react";
import { studioFlowClient, type TenantContextInfo } from "./api/client";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { AvailabilityCalendarPage } from "./pages/AvailabilityCalendarPage";
import { BrandingSettingsPage } from "./pages/BrandingSettingsPage";
import { CatalogAssetsPage } from "./pages/CatalogAssetsPage";
import { CustodyIncidentsPage } from "./pages/CustodyIncidentsPage";
import { CustomerPortalPage } from "./pages/CustomerPortalPage";
import { DraftOrdersPage } from "./pages/DraftOrdersPage";
import { FinanceSettlementPage } from "./pages/FinanceSettlementPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { OperationsDashboardPage } from "./pages/OperationsDashboardPage";
import { PhotoDeliveryPage } from "./pages/PhotoDeliveryPage";
import { PhotoProductionBoardPage } from "./pages/PhotoProductionBoardPage";
import { RentalPolicyPage } from "./pages/RentalPolicyPage";
import { ServiceBookingsPage } from "./pages/ServiceBookingsPage";
import { ServicePackagesPage } from "./pages/ServicePackagesPage";
import { SessionsPage } from "./pages/SessionsPage";
import { StaffManagementPage } from "./pages/StaffManagementPage";
import { StudioSchedulingPage } from "./pages/StudioSchedulingPage";
import { TenantBrandingProvider, useTenantBranding } from "./theme/BrandingProvider";

type ActiveTab =
  | "catalog"
  | "orders"
  | "custody"
  | "calendar"
  | "studio"
  | "packages"
  | "service_bookings"
  | "production"
  | "finance"
  | "photos"
  | "notifications"
  | "analytics"
  | "staff"
  | "policy"
  | "branding"
  | "sessions";

const TENANT_PREF_KEY = "sf_active_tenant_id";

function readSelectedTenantId(): string | null {
  try {
    const val = window.sessionStorage.getItem(TENANT_PREF_KEY);
    return val && val.trim() ? val.trim() : null;
  } catch {
    return null;
  }
}

function saveSelectedTenantId(tenantId: string | null): void {
  try {
    if (!tenantId) {
      window.sessionStorage.removeItem(TENANT_PREF_KEY);
    } else {
      window.sessionStorage.setItem(TENANT_PREF_KEY, tenantId);
    }
  } catch {
    // Ignore storage errors
  }
}

function StudioFlowShell() {
  const client = studioFlowClient;
  const { branding, setBranding, resetBranding } = useTenantBranding();

  const [tenantCtx, setTenantCtx] = useState<TenantContextInfo | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("catalog");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantIdInput, setTenantIdInput] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [hydrating, setHydrating] = useState(true);

  const hydrateTenantAndBranding = useCallback(
    async (tenantIdHeader: string | null) => {
      resetBranding();
      client.setTenantHeader(tenantIdHeader);
      const ctx = await client.getTenantContext();
      const brandingRes = await client.getCurrentBranding();
      setTenantCtx(ctx);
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
      saveSelectedTenantId(tenantIdHeader);
    },
    [client, resetBranding, setBranding],
  );

  // Restore session after browser reload using HttpOnly refresh cookie + CSRF double-submit
  useEffect(() => {
    let active = true;
    const storedTenant = readSelectedTenantId();
    void client
      .bootstrapSession()
      .then((ok) => {
        if (!active) return;
        if (!ok) {
          saveSelectedTenantId(null);
          setTenantCtx(null);
          resetBranding();
          return;
        }
        return hydrateTenantAndBranding(storedTenant);
      })
      .catch(() => {
        if (!active) return;
        saveSelectedTenantId(null);
        client.setSession(null);
        setTenantCtx(null);
        resetBranding();
      })
      .finally(() => {
        if (active) {
          setHydrating(false);
        }
      });
    return () => {
      active = false;
    };
  }, [client, hydrateTenantAndBranding, resetBranding]);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError(null);
    try {
      await client.login(email, password);
      const requestedTenant = tenantIdInput.trim() || null;
      await hydrateTenantAndBranding(requestedTenant);
      setActiveTab("catalog");
      setPassword("");
    } catch (err) {
      saveSelectedTenantId(null);
      client.setSession(null);
      setTenantCtx(null);
      resetBranding();
      setLoginError(err instanceof Error ? err.message : "Authentication failed.");
    }
  }

  async function handleSignOut() {
    saveSelectedTenantId(null);
    setTenantCtx(null);
    setActiveTab("catalog");
    resetBranding();
    try {
      await client.logout();
    } catch {
      client.setSession(null);
    }
  }

  const canManageBranding = tenantCtx?.permissions.includes("tenant.branding:manage") ?? false;
  const canReadStaff = tenantCtx?.permissions.includes("tenant.member:read") ?? false;
  const canManagePolicy = tenantCtx?.permissions.includes("rental.policy:manage") ?? false;
  const canReadFinance = tenantCtx?.permissions.includes("finance.ledger:read") ?? false;
  const canReadPhotos = tenantCtx?.permissions.includes("photo.album:read") ?? false;
  const canReadStudio = tenantCtx?.permissions.includes("studio.booking:read") ?? false;
  const canReadPackages = tenantCtx?.permissions.includes("studio.package:read") ?? false;
  const canReadServiceBookings =
    tenantCtx?.permissions.includes("studio.service_booking:read") ?? false;
  const canReadProduction =
    tenantCtx?.permissions.includes("photo.production:read") ?? false;
  const canReadNotifications =
    tenantCtx?.permissions.includes("notification:read") ?? false;
  const canReadAnalytics =
    tenantCtx?.permissions.includes("analytics:read") ?? false;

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
            {canReadStudio && (
              <button
                type="button"
                className={activeTab === "studio" ? "active" : ""}
                onClick={() => setActiveTab("studio")}
              >
                Studio Scheduling
              </button>
            )}
            {canReadPackages && (
              <button
                type="button"
                className={activeTab === "packages" ? "active" : ""}
                onClick={() => setActiveTab("packages")}
              >
                Service Packages
              </button>
            )}
            {canReadServiceBookings && (
              <button
                type="button"
                className={activeTab === "service_bookings" ? "active" : ""}
                onClick={() => setActiveTab("service_bookings")}
              >
                Service Bookings
              </button>
            )}
            {canReadProduction && (
              <button
                type="button"
                className={activeTab === "production" ? "active" : ""}
                onClick={() => setActiveTab("production")}
              >
                Photo Production
              </button>
            )}
            {canReadFinance && (
              <button
                type="button"
                className={activeTab === "finance" ? "active" : ""}
                onClick={() => setActiveTab("finance")}
              >
                Finance &amp; Settlement
              </button>
            )}
            {canReadPhotos && (
              <button
                type="button"
                className={activeTab === "photos" ? "active" : ""}
                onClick={() => setActiveTab("photos")}
              >
                Photo Delivery
              </button>
            )}
            {canReadNotifications && (
              <button
                type="button"
                className={activeTab === "notifications" ? "active" : ""}
                onClick={() => setActiveTab("notifications")}
              >
                Notifications
              </button>
            )}
            {canReadAnalytics && (
              <button
                type="button"
                className={activeTab === "analytics" ? "active" : ""}
                onClick={() => setActiveTab("analytics")}
              >
                Operations Dashboard
              </button>
            )}
            {canReadStaff && (
              <button
                type="button"
                className={activeTab === "staff" ? "active" : ""}
                onClick={() => setActiveTab("staff")}
              >
                Staff
              </button>
            )}
            {canManagePolicy && (
              <button
                type="button"
                className={activeTab === "policy" ? "active" : ""}
                onClick={() => setActiveTab("policy")}
              >
                Rental Policy
              </button>
            )}
            {canManageBranding && (
              <button
                type="button"
                className={activeTab === "branding" ? "active" : ""}
                onClick={() => setActiveTab("branding")}
              >
                Branding Settings
              </button>
            )}
            <button
              type="button"
              className={activeTab === "sessions" ? "active" : ""}
              onClick={() => setActiveTab("sessions")}
            >
              Sessions
            </button>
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
        ) : activeTab === "studio" ? (
          <StudioSchedulingPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "packages" ? (
          <ServicePackagesPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "service_bookings" ? (
          <ServiceBookingsPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "production" ? (
          <PhotoProductionBoardPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "finance" ? (
          <FinanceSettlementPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "photos" ? (
          <PhotoDeliveryPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "notifications" ? (
          <NotificationsPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "analytics" ? (
          <OperationsDashboardPage
            client={client}
            onNavigateTab={(tab) => setActiveTab(tab as ActiveTab)}
          />
        ) : activeTab === "staff" ? (
          <StaffManagementPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "policy" ? (
          <RentalPolicyPage client={client} permissions={tenantCtx.permissions} />
        ) : activeTab === "branding" ? (
          <BrandingSettingsPage client={client} permissions={tenantCtx.permissions} />
        ) : (
          <SessionsPage
            client={client}
            onCurrentSessionRevoked={() => void handleSignOut()}
          />
        )}
      </main>
    </div>
  );
}

const PORTAL_ALBUM_PATH_RE = /^\/portal\/albums\/([0-9a-fA-F-]+)\/?$/;
const ACCEPT_INVITE_PATH_RE = /^\/accept-invite\/?$/;

export function App() {
  const portalMatch = PORTAL_ALBUM_PATH_RE.exec(window.location.pathname);
  const isAcceptInvite = ACCEPT_INVITE_PATH_RE.test(window.location.pathname);

  return (
    <TenantBrandingProvider>
      {portalMatch ? (
        <CustomerPortalPage albumId={portalMatch[1]} />
      ) : isAcceptInvite ? (
        <AcceptInvitePage />
      ) : (
        <StudioFlowShell />
      )}
    </TenantBrandingProvider>
  );
}
