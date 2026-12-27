import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { studioFlowClient, type TenantContextInfo } from "./api/client";
import {
  isAdvancedNavPinnedByDefault,
  isAdvancedView,
  type StudioViewId,
} from "./config/mvpVisibility";
import { I18nProvider, useI18n, type TranslationKey } from "./i18n";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { AvailabilityCalendarPage } from "./pages/AvailabilityCalendarPage";
import { BrandingSettingsPage } from "./pages/BrandingSettingsPage";
import { CatalogAssetsPage } from "./pages/CatalogAssetsPage";
import { CustodyIncidentsPage } from "./pages/CustodyIncidentsPage";
import { CustomerPortalPage } from "./pages/CustomerPortalPage";
import { CustomersPage } from "./pages/CustomersPage";
import { DraftOrdersPage } from "./pages/DraftOrdersPage";
import { FinanceSettlementPage } from "./pages/FinanceSettlementPage";
import { MyWorkHomePage } from "./pages/MyWorkHomePage";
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

export type ActiveView = StudioViewId;

type PrimaryHubId = "today" | "cashier" | "bookings" | "customers" | "photos" | "admin";

interface HubDefinition {
  id: PrimaryHubId;
  section: "operations" | "studio_photo" | "admin";
  icon: string;
  labelKey: TranslationKey;
  views: Array<{ id: ActiveView; labelKey: TranslationKey }>;
}

interface AdvancedNavItem {
  id: ActiveView;
  icon: string;
  labelKey: TranslationKey;
}

export interface AlbumPrefillContext {
  customerId: string;
  suggestedTitle: string;
  albumId?: string | null;
  sourceBookingCode?: string;
}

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

/**
 * MVP v0.1 Simplified Role-Based Primary Navigation (<= 5 destinations per role).
 * Centered on: Customer -> Booking -> Photo Session -> Production -> Album Delivery.
 */
function buildPrimaryHubs(ctx: TenantContextInfo): HubDefinition[] {
  const perms = new Set(ctx.permissions);
  const has = (p: string) => perms.has(p);
  const role = ctx.role.toLowerCase();

  const hubs: HubDefinition[] = [];

  // 1. Role-specific Today / My Work / Cashier landing
  if (role === "cashier" && has("finance.ledger:read")) {
    const cashierViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [
      { id: "finance", labelKey: "tabFinance" },
      { id: "orders", labelKey: "tabOrders" },
    ];
    if (has("notification:read")) {
      cashierViews.push({ id: "notifications", labelKey: "tabNotifications" });
    }
    hubs.push({
      id: "cashier",
      section: "operations",
      icon: "₫",
      labelKey: "hubCashier",
      views: cashierViews,
    });
  } else if (has("analytics:read")) {
    const opsViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [
      { id: "analytics", labelKey: "tabAnalytics" },
    ];
    if (has("notification:read")) {
      opsViews.push({ id: "notifications", labelKey: "tabNotifications" });
    }
    hubs.push({
      id: "today",
      section: "operations",
      icon: "◉",
      labelKey: "hubToday",
      views: opsViews,
    });
  } else {
    const staffViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [
      { id: "my_work", labelKey: "tabMyWork" },
    ];
    if (has("notification:read")) {
      staffViews.push({ id: "notifications", labelKey: "tabNotifications" });
    }
    hubs.push({
      id: "today",
      section: "operations",
      icon: "✓",
      labelKey: "hubMyWork",
      views: staffViews,
    });
  }

  // 2. Lịch chụp (Bookings & Photo Sessions + Rooms & Crew)
  const bookingViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [];
  if (has("studio.service_booking:read")) {
    bookingViews.push({ id: "service_bookings", labelKey: "tabServiceBookings" });
  }
  if (has("studio.booking:read") && role !== "cashier") {
    bookingViews.push({ id: "studio", labelKey: "tabStudio" });
  }
  if (bookingViews.length > 0) {
    hubs.push({
      id: "bookings",
      section: "studio_photo",
      icon: "◷",
      labelKey: "hubBookings",
      views: bookingViews,
    });
  }

  // 3. Khách hàng (Dedicated Customer Directory)
  if (has("rental.customer:read")) {
    hubs.push({
      id: "customers",
      section: "studio_photo",
      icon: "☺",
      labelKey: "hubCustomers",
      views: [{ id: "customers", labelKey: "tabCustomers" }],
    });
  }

  // 4. Hậu kỳ & Giao ảnh (Photo Production & Album Delivery)
  const photoViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [];
  if (has("photo.production:read")) {
    photoViews.push({ id: "production", labelKey: "tabProduction" });
  }
  if (has("photo.album:read")) {
    photoViews.push({ id: "photos", labelKey: "tabPhotos" });
  }
  if (photoViews.length > 0) {
    hubs.push({
      id: "photos",
      section: "studio_photo",
      icon: "▣",
      labelKey: "hubPhotos",
      views: photoViews,
    });
  }

  // 5. Quản lý studio (Owner / Manager secondary hub: Staff, Packages, Branding, Sessions)
  const adminViews: Array<{ id: ActiveView; labelKey: TranslationKey }> = [];
  if (has("tenant.member:read")) adminViews.push({ id: "staff", labelKey: "tabStaff" });
  if (has("studio.package:read") && (role === "owner" || role === "manager")) {
    adminViews.push({ id: "packages", labelKey: "tabPackages" });
  }
  if (has("tenant.branding:manage")) adminViews.push({ id: "branding", labelKey: "tabBranding" });
  if (adminViews.length > 0) {
    adminViews.push({ id: "sessions", labelKey: "tabSessions" });
    hubs.push({
      id: "admin",
      section: "admin",
      icon: "⚙",
      labelKey: "hubAdmin",
      views: adminViews,
    });
  }

  return hubs;
}

/**
 * Authorized secondary/advanced views (DressRent & Owner Finance).
 * Hidden behind a collapsed disclosure by default so primary nav stays clean (<= 5 hubs).
 */
function buildAdvancedViews(ctx: TenantContextInfo): AdvancedNavItem[] {
  const perms = new Set(ctx.permissions);
  const has = (p: string) => perms.has(p);
  const role = ctx.role.toLowerCase();

  const items: AdvancedNavItem[] = [];
  items.push({ id: "calendar", icon: "◫", labelKey: "tabCalendar" });
  items.push({ id: "custody", icon: "⇄", labelKey: "tabCustody" });
  if (role !== "cashier") {
    items.push({ id: "orders", icon: "▤", labelKey: "tabOrders" });
  }
  items.push({ id: "catalog", icon: "❖", labelKey: "tabCatalog" });
  if (has("rental.policy:manage")) {
    items.push({ id: "policy", icon: "§", labelKey: "tabPolicy" });
  }
  if (role !== "cashier" && has("finance.ledger:read")) {
    items.push({ id: "finance", icon: "₫", labelKey: "tabFinance" });
  }
  return items;
}

function resolveDefaultView(ctx: TenantContextInfo, hubs: HubDefinition[]): ActiveView {
  const role = ctx.role.toLowerCase();
  const perms = new Set(ctx.permissions);
  if ((role === "owner" || role === "manager") && perms.has("analytics:read")) {
    return "analytics";
  }
  if (role === "cashier" && perms.has("finance.ledger:read")) {
    return "finance";
  }
  if (role === "staff") {
    return "my_work";
  }
  return hubs[0]?.views[0]?.id ?? "customers";
}

function StudioFlowShell() {
  const client = studioFlowClient;
  const { branding, setBranding, resetBranding } = useTenantBranding();
  const { locale, toggleLocale, t, roleLabel } = useI18n();

  const [tenantCtx, setTenantCtx] = useState<TenantContextInfo | null>(null);
  const [activeView, setActiveView] = useState<ActiveView>("analytics");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState<boolean>(isAdvancedNavPinnedByDefault);

  // Lightweight cross-screen workflow handoffs (Customer -> Booking -> Production -> Album)
  const [prefillBookingCustomerId, setPrefillBookingCustomerId] = useState<string | null>(null);
  const [prefillProductionBookingId, setPrefillProductionBookingId] = useState<string | null>(null);
  const [prefillAlbumCtx, setPrefillAlbumCtx] = useState<AlbumPrefillContext | null>(null);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantIdInput, setTenantIdInput] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [hydrating, setHydrating] = useState(true);

  const drawerCloseBtnRef = useRef<HTMLButtonElement | null>(null);

  const hubs = useMemo(() => (tenantCtx ? buildPrimaryHubs(tenantCtx) : []), [tenantCtx]);
  const advancedViews = useMemo(
    () => (tenantCtx ? buildAdvancedViews(tenantCtx) : []),
    [tenantCtx],
  );

  const activeHub = useMemo<HubDefinition | null>(() => {
    for (const h of hubs) {
      if (h.views.some((v) => v.id === activeView)) {
        return h;
      }
    }
    return null;
  }, [hubs, activeView]);

  // Accessible Escape-to-close and focus management for mobile drawer
  useEffect(() => {
    if (!mobileDrawerOpen) return;
    drawerCloseBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileDrawerOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileDrawerOpen]);

  const hydrateTenantAndBranding = useCallback(
    async (tenantIdHeader: string | null) => {
      resetBranding();
      client.setTenantHeader(tenantIdHeader);
      const ctx = await client.getTenantContext();
      const brandingRes = await client.getCurrentBranding();
      setTenantCtx(ctx);
      const nextHubs = buildPrimaryHubs(ctx);
      setActiveView(resolveDefaultView(ctx, nextHubs));
      setAdvancedOpen(isAdvancedNavPinnedByDefault());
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
    setMobileDrawerOpen(false);
    setPrefillBookingCustomerId(null);
    setPrefillProductionBookingId(null);
    setPrefillAlbumCtx(null);
    resetBranding();
    try {
      await client.logout();
    } catch {
      client.setSession(null);
    }
  }

  function navigateToView(view: ActiveView) {
    setActiveView(view);
    setMobileDrawerOpen(false);
  }

  function handleStartBookingForCustomer(customerId: string) {
    setPrefillBookingCustomerId(customerId);
    navigateToView("service_bookings");
  }

  function handleStartProductionForBooking(bookingId: string) {
    setPrefillProductionBookingId(bookingId);
    navigateToView("production");
  }

  function handleOpenAlbumForJob(ctx: AlbumPrefillContext) {
    setPrefillAlbumCtx(ctx);
    navigateToView("photos");
  }

  function renderNavItems(inDrawer: boolean) {
    const sections: Array<{
      key: HubDefinition["section"];
      labelKey: TranslationKey;
    }> = [
      { key: "operations", labelKey: "secOperations" },
      { key: "studio_photo", labelKey: "secStudioPhoto" },
      { key: "admin", labelKey: "secAdmin" },
    ];
    const hasAdminHub = hubs.some((h) => h.id === "admin");

    return (
      <>
        <div>
          {sections.map((sec) => {
            const groupHubs = hubs.filter((h) => h.section === sec.key);
            if (groupHubs.length === 0) return null;
            return (
              <div className="sf-nav-group" key={sec.key}>
                <div className="sf-nav-group-label">{t(sec.labelKey)}</div>
                {groupHubs.map((hub) => {
                  const isActive = activeHub?.id === hub.id;
                  return (
                    <button
                      key={hub.id}
                      type="button"
                      data-testid={inDrawer ? `drawer-hub-${hub.id}` : `nav-hub-${hub.id}`}
                      className={`sf-hub-btn${isActive ? " active" : ""}`}
                      aria-current={isActive ? "page" : undefined}
                      onClick={() => navigateToView(hub.views[0].id)}
                      title={t(hub.labelKey)}
                    >
                      <span aria-hidden="true">{hub.icon}</span>
                      <span className="sf-hub-label">{t(hub.labelKey)}</span>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>

        <div className="sf-sidebar-footer">
          {!hasAdminHub && (
            <button
              type="button"
              data-testid={inDrawer ? "drawer-hub-sessions" : "nav-hub-sessions"}
              className={`sf-hub-btn${activeView === "sessions" ? " active" : ""}`}
              onClick={() => navigateToView("sessions")}
              title={t("tabSessions")}
            >
              <span aria-hidden="true">⚿</span>
              <span className="sf-hub-label">{t("tabSessions")}</span>
            </button>
          )}

          {advancedViews.length > 0 && (
            <div>
              <button
                type="button"
                className="sf-advanced-toggle"
                data-testid={
                  inDrawer ? "drawer-toggle-advanced-btn" : "toggle-advanced-modules-btn"
                }
                aria-expanded={advancedOpen}
                onClick={() => setAdvancedOpen((prev) => !prev)}
                title={t("advancedToggleShow")}
              >
                <span className="sf-hub-label">
                  {advancedOpen ? t("advancedToggleHide") : t("advancedToggleShow")}
                </span>
                <span aria-hidden="true">{advancedOpen ? "▴" : "▾"}</span>
              </button>

              {advancedOpen && (
                <div
                  className="sf-advanced-list"
                  data-testid={inDrawer ? "drawer-advanced-list" : "advanced-modules-list"}
                >
                  {advancedViews.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      data-testid={inDrawer ? `drawer-adv-${item.id}` : `adv-nav-${item.id}`}
                      className={`sf-hub-btn${activeView === item.id ? " active" : ""}`}
                      aria-current={activeView === item.id ? "page" : undefined}
                      onClick={() => navigateToView(item.id)}
                      title={t(item.labelKey)}
                    >
                      <span aria-hidden="true">{item.icon}</span>
                      <span className="sf-hub-label">{t(item.labelKey)}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </>
    );
  }

  return (
    <div className="sf-shell">
      <header className="sf-topbar" data-testid="app-topbar">
        <div className="sf-topbar-left">
          {tenantCtx && (
            <>
              <button
                type="button"
                className="sf-icon-btn sf-mobile-only"
                data-testid="mobile-menu-btn"
                aria-label={t("openMenu")}
                aria-expanded={mobileDrawerOpen}
                onClick={() => setMobileDrawerOpen(true)}
              >
                ☰
              </button>
              <button
                type="button"
                className="sf-icon-btn sf-desktop-only"
                data-testid="sidebar-collapse-btn"
                aria-label={sidebarCollapsed ? t("expandSidebar") : t("collapseSidebar")}
                onClick={() => setSidebarCollapsed((v) => !v)}
              >
                {sidebarCollapsed ? "»" : "«"}
              </button>
            </>
          )}
          <div className="sf-topbar-brand">
            {branding.logoUrl ? (
              <img
                src={branding.logoUrl}
                alt={`${branding.studioName} logo`}
                className="sf-brand-logo"
              />
            ) : (
              <span className="sf-brand-mark">SF</span>
            )}
            <div style={{ minWidth: 0 }}>
              <h1 data-testid="studio-brand-name">{branding.studioName}</h1>
              <p className="sf-topbar-subtitle" data-testid="app-product-subtitle">
                {t("appSubtitle")}
              </p>
            </div>
          </div>
        </div>

        <div className="sf-topbar-actions">
          <button
            type="button"
            className="sf-icon-btn"
            data-testid="lang-toggle-btn"
            onClick={toggleLocale}
            title="Switch Vietnamese / English"
          >
            {locale.toUpperCase()}
          </button>
          {tenantCtx && tenantCtx.permissions.includes("notification:read") && (
            <button
              type="button"
              className="sf-icon-btn"
              data-testid="topbar-notifications-btn"
              aria-label={t("notificationsShortcut")}
              onClick={() => navigateToView("notifications")}
            >
              🔔 <span className="sf-hide-xs">{t("notificationsShortcut")}</span>
            </button>
          )}
          {tenantCtx && (
            <>
              <span
                className="sf-badge sf-hide-xs"
                data-testid="session-role-badge"
                data-role={tenantCtx.role.toLowerCase()}
              >
                {roleLabel(tenantCtx.role)}
              </span>
              <button
                type="button"
                className="sf-icon-btn"
                data-testid="sign-out-btn"
                onClick={() => void handleSignOut()}
              >
                {t("signOutBtn")}
              </button>
            </>
          )}
        </div>
      </header>

      {mobileDrawerOpen && tenantCtx && (
        <div
          className="sf-drawer-backdrop"
          data-testid="mobile-drawer-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMobileDrawerOpen(false);
          }}
        >
          <aside
            className="sf-drawer"
            role="dialog"
            aria-modal="true"
            aria-label={t("openMenu")}
            data-testid="mobile-drawer"
          >
            <div>
              <div className="sf-drawer-header">
                <div>
                  <strong>{branding.studioName}</strong>
                  <div className="sf-muted" style={{ fontSize: "0.8rem" }}>
                    {roleLabel(tenantCtx.role)}
                  </div>
                </div>
                <button
                  ref={drawerCloseBtnRef}
                  type="button"
                  data-testid="mobile-drawer-close"
                  aria-label={t("closeMenu")}
                  onClick={() => setMobileDrawerOpen(false)}
                >
                  ✕
                </button>
              </div>
              {renderNavItems(true)}
            </div>
          </aside>
        </div>
      )}

      <div className="sf-body-layout">
        {tenantCtx && (
          <aside
            className={`sf-sidebar${sidebarCollapsed ? " collapsed" : ""}`}
            aria-label="Primary navigation"
            data-testid="desktop-sidebar"
          >
            {renderNavItems(false)}
          </aside>
        )}

        <main className={tenantCtx ? "sf-main-workspace" : "sf-main"}>
          {hydrating ? (
            <div className="sf-card">{t("restoringSession")}</div>
          ) : !tenantCtx ? (
            <form
              className="sf-card sf-login"
              onSubmit={handleLogin}
              data-testid="login-form"
            >
              <h2 data-testid="login-heading">{t("signInTitle")}</h2>
              {loginError && <div className="sf-alert">{loginError}</div>}
              <label>
                {t("email")}
                <input
                  type="email"
                  data-testid="login-email-input"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </label>
              <label>
                {t("password")}
                <input
                  type="password"
                  data-testid="login-password-input"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </label>
              <label>
                {t("tenantIdOptional")}
                <input
                  type="text"
                  data-testid="login-tenant-input"
                  placeholder={t("tenantIdPlaceholder")}
                  value={tenantIdInput}
                  onChange={(e) => setTenantIdInput(e.target.value)}
                />
              </label>
              <button type="submit" data-testid="login-submit-btn">
                {t("signInBtn")}
              </button>
            </form>
          ) : (
            <>
              {activeHub &&
                activeHub.views.length > 1 &&
                activeHub.views.some((v) => v.id === activeView) && (
                  <nav
                    className="sf-subtabs"
                    aria-label={t(activeHub.labelKey)}
                    data-testid="contextual-subtabs"
                  >
                    {activeHub.views.map((v) => (
                      <button
                        key={v.id}
                        type="button"
                        data-testid={`subtab-${v.id}`}
                        className={`sf-subtab-btn${activeView === v.id ? " active" : ""}`}
                        aria-current={activeView === v.id ? "page" : undefined}
                        onClick={() => navigateToView(v.id)}
                      >
                        {t(v.labelKey)}
                      </button>
                    ))}
                  </nav>
                )}

              {isAdvancedView(activeView) &&
                !(tenantCtx.role.toLowerCase() === "cashier" && (activeView === "finance" || activeView === "orders")) && (
                  <div className="sf-workflow-banner" style={{ marginBottom: "0.75rem" }} data-testid="advanced-view-banner">
                    <span className="sf-muted">{t("advancedBannerNotice")}</span>
                    <button
                      type="button"
                      onClick={() => navigateToView(resolveDefaultView(tenantCtx, hubs))}
                    >
                      ← {t("hubToday")}
                    </button>
                  </div>
                )}

              {activeView === "analytics" ? (
                <OperationsDashboardPage
                  client={client}
                  onNavigateTab={(tab) => navigateToView(tab as ActiveView)}
                />
              ) : activeView === "my_work" ? (
                <MyWorkHomePage
                  client={client}
                  permissions={tenantCtx.permissions}
                  onNavigateView={(v) => navigateToView(v as ActiveView)}
                />
              ) : activeView === "customers" ? (
                <CustomersPage
                  client={client}
                  permissions={tenantCtx.permissions}
                  onStartBookingForCustomer={handleStartBookingForCustomer}
                />
              ) : activeView === "notifications" ? (
                <NotificationsPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "service_bookings" ? (
                <ServiceBookingsPage
                  client={client}
                  permissions={tenantCtx.permissions}
                  prefillCustomerId={prefillBookingCustomerId}
                  onPrefillConsumed={() => setPrefillBookingCustomerId(null)}
                  onStartProduction={handleStartProductionForBooking}
                  onOpenPackages={() => navigateToView("packages")}
                />
              ) : activeView === "studio" ? (
                <StudioSchedulingPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "packages" ? (
                <ServicePackagesPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "production" ? (
                <PhotoProductionBoardPage
                  client={client}
                  permissions={tenantCtx.permissions}
                  prefillBookingId={prefillProductionBookingId}
                  onPrefillConsumed={() => setPrefillProductionBookingId(null)}
                  onOpenAlbumDelivery={handleOpenAlbumForJob}
                />
              ) : activeView === "photos" ? (
                <PhotoDeliveryPage
                  client={client}
                  permissions={tenantCtx.permissions}
                  prefillAlbumContext={prefillAlbumCtx}
                  onPrefillConsumed={() => setPrefillAlbumCtx(null)}
                  onBackToProduction={
                    tenantCtx.permissions.includes("photo.production:read")
                      ? () => navigateToView("production")
                      : undefined
                  }
                />
              ) : activeView === "calendar" ? (
                <AvailabilityCalendarPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "custody" ? (
                <CustodyIncidentsPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "orders" ? (
                <DraftOrdersPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "catalog" ? (
                <CatalogAssetsPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "finance" ? (
                <FinanceSettlementPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "staff" ? (
                <StaffManagementPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "branding" ? (
                <BrandingSettingsPage client={client} permissions={tenantCtx.permissions} />
              ) : activeView === "policy" ? (
                <RentalPolicyPage client={client} permissions={tenantCtx.permissions} />
              ) : (
                <SessionsPage
                  client={client}
                  onCurrentSessionRevoked={() => void handleSignOut()}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

const PORTAL_ALBUM_PATH_RE = /^\/portal\/albums\/([0-9a-fA-F-]+)\/?$/;
const ACCEPT_INVITE_PATH_RE = /^\/accept-invite\/?$/;

export function App() {
  const portalMatch = PORTAL_ALBUM_PATH_RE.exec(window.location.pathname);
  const isAcceptInvite = ACCEPT_INVITE_PATH_RE.test(window.location.pathname);

  return (
    <I18nProvider>
      <TenantBrandingProvider>
        {portalMatch ? (
          <CustomerPortalPage albumId={portalMatch[1]} />
        ) : isAcceptInvite ? (
          <AcceptInvitePage />
        ) : (
          <StudioFlowShell />
        )}
      </TenantBrandingProvider>
    </I18nProvider>
  );
}
