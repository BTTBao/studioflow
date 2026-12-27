import { useCallback, useEffect, useState } from "react";
import type { OperationsOverviewDTO, StudioFlowClient } from "../api/client";
import { useI18n } from "../i18n";

interface OperationsDashboardPageProps {
  client: StudioFlowClient;
  onNavigateTab: (tab: string) => void;
}

export function OperationsDashboardPage({
  client,
  onNavigateTab,
}: OperationsDashboardPageProps) {
  const { t, resourceTypeLabel } = useI18n();
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [resourceType, setResourceType] = useState("");
  const [overview, setOverview] = useState<OperationsOverviewDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.getOperationsAnalyticsOverview({
        startDate: startDate || undefined,
        endDate: endDate || undefined,
        resourceType: resourceType || undefined,
      });
      setOverview(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load operations analytics.");
    } finally {
      setLoading(false);
    }
  }, [client, startDate, endDate, resourceType]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  return (
    <section className="sf-stack" data-testid="operations-dashboard-page">
      <div className="sf-card">
        <h2>{t("dashTitle")}</h2>
        <p className="sf-muted">{t("dashSubtitle")}</p>

        <div className="sf-notice" data-testid="analytics-financial-disclaimer">
          {t("dashDisclaimer")}
        </div>
        {error && <div className="sf-alert">{error}</div>}

        <div className="sf-quick-actions" data-testid="dashboard-quick-actions">
          <button type="button" onClick={() => onNavigateTab("service_bookings")}>
            {t("qaNewBooking")}
          </button>
          <button type="button" onClick={() => onNavigateTab("customers")}>
            {t("hubCustomers")}
          </button>
          <button type="button" onClick={() => onNavigateTab("production")}>
            {t("qaProduction")}
          </button>
          <button type="button" onClick={() => onNavigateTab("photos")}>
            {t("qaPhotoDelivery")}
          </button>
        </div>

        <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap", marginTop: "0.85rem" }}>
          <label>
            {t("startDate")}
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </label>
          <label>
            {t("endDate")}
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </label>
          <label>
            {t("resourceType")}
            <select
              data-testid="analytics-resource-type-filter"
              value={resourceType}
              onChange={(e) => setResourceType(e.target.value)}
            >
              <option value="">{t("allResourceTypes")}</option>
              <option value="studio_room">{resourceTypeLabel("studio_room")}</option>
              <option value="photographer">{resourceTypeLabel("photographer")}</option>
              <option value="makeup_artist">{resourceTypeLabel("makeup_artist")}</option>
              <option value="equipment">{resourceTypeLabel("equipment")}</option>
            </select>
          </label>
          <button
            type="button"
            data-testid="analytics-refresh-btn"
            onClick={() => void loadOverview()}
            disabled={loading}
          >
            {t("applyFilters")}
          </button>
        </div>
      </div>

      {loading && !overview ? (
        <div className="sf-card">{t("loadingMetrics")}</div>
      ) : overview ? (
        <>
          <div className="sf-kpi-grid" data-testid="analytics-kpi-grid">
            <div className="sf-card">
              <span className="sf-muted">{t("kpiUpcoming7d")}</span>
              <h3 data-testid="kpi-upcoming-sessions">
                {overview.scheduling.upcomingConfirmedNext7d}
              </h3>
              <span className="sf-muted">
                {t("kpiDistinctServiceBookings")}:{" "}
                {overview.scheduling.distinctServiceBookingsCount}
              </span>
            </div>

            <div className="sf-card">
              <span className="sf-muted">{t("kpiActiveProd")}</span>
              <h3 data-testid="kpi-active-production">{overview.production.activeJobsCount}</h3>
              <span className="sf-muted">
                {t("kpiReadyForDelivery")}: {overview.production.waitingForDeliveryCount} ·{" "}
                {t("kpiAvgTurnaround")}:{" "}
                {overview.production.averageTurnaroundHours !== null
                  ? `${overview.production.averageTurnaroundHours}h`
                  : "N/A"}
              </span>
            </div>

            <div className="sf-card">
              <span className="sf-muted">{t("kpiOverdueReturns")}</span>
              <h3 data-testid="kpi-overdue-returns">
                {overview.rentalHealth.overdueReturnsCount}
              </h3>
              <span className="sf-muted">
                {t("kpiOpenIncidents")}: {overview.rentalHealth.openBlockingIncidentsCount}
              </span>
            </div>

            <div className="sf-card">
              <span className="sf-muted">{t("kpiNotifHealth")}</span>
              <h3 data-testid="kpi-unread-notifications">
                {overview.notificationHealth.unreadInAppCount} {t("kpiUnread")}
              </h3>
              <span className="sf-muted">
                {t("kpiDeadLetter")}: {overview.notificationHealth.deadLetterCount}
              </span>
            </div>
          </div>

          <div className="sf-card">
            <h3>
              {t("resourceUtilization")} ({overview.meta.startDate} → {overview.meta.endDate})
            </h3>
            <p className="sf-muted">
              {overview.meta.timezone} · {overview.meta.utilizationFormula}
            </p>
            {overview.scheduling.resources.length === 0 ? (
              <p className="sf-muted">—</p>
            ) : (
              <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Resource</th>
                      <th>{t("resourceType")}</th>
                      <th>Sessions</th>
                      <th>Booked / Max (min)</th>
                      <th>%</th>
                      <th>Conflicts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.scheduling.resources.map((r) => (
                      <tr key={r.resourceId}>
                        <td><code>{r.resourceCode}</code></td>
                        <td>{r.resourceName}</td>
                        <td>{resourceTypeLabel(r.resourceType)}</td>
                        <td>{r.confirmedSessionCount}</td>
                        <td>
                          {r.bookedMinutes} / {r.availableDenominatorMinutes}
                        </td>
                        <td>{(r.utilizationRate * 100).toFixed(1)}%</td>
                        <td>{r.affectedBookingConflictCount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="sf-card">
            <h3>{t("prodWorkloadTitle")}</h3>
            <p className="sf-muted">
              Active Links: {overview.production.activeAccessGrantsCount} · Downloads:{" "}
              {overview.production.portalDownloadsInWindow} · Favorites:{" "}
              {overview.production.customerFavoritesTotal}
            </p>
            {overview.production.staffWorkload.length === 0 ? (
              <p className="sf-muted">—</p>
            ) : (
              <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>Staff</th>
                      <th>Active</th>
                      <th>Delivered</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.production.staffWorkload.map((sw, idx) => (
                      <tr key={sw.staffUserId ?? `unassigned-${idx}`}>
                        <td>{sw.staffName}</td>
                        <td>{sw.activeJobsCount}</td>
                        <td>{sw.deliveredJobsCount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="sf-card" data-testid="analytics-attention-panel">
            <h3>{t("attentionItemsTitle")}</h3>
            {overview.attentionItemsPreview.length === 0 ? (
              <p className="sf-muted">{t("noUrgentAlerts")}</p>
            ) : (
              <div className="sf-stack">
                {overview.attentionItemsPreview.map((item) => (
                  <div
                    key={`${item.category}-${item.entityId}`}
                    className="sf-row"
                    style={{ justifyContent: "space-between", alignItems: "center" }}
                  >
                    <div>
                      <strong>
                        [{item.severity.toUpperCase()}] {item.title}
                      </strong>
                      <div className="sf-muted">{item.detail}</div>
                    </div>
                    <button type="button" onClick={() => onNavigateTab(item.targetTab)}>
                      {t("inspectBtn")}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
