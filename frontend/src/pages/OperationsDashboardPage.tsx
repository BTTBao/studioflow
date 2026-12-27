import { useCallback, useEffect, useState } from "react";
import type { OperationsOverviewDTO, StudioFlowClient } from "../api/client";

interface OperationsDashboardPageProps {
  client: StudioFlowClient;
  onNavigateTab: (tab: string) => void;
}

export function OperationsDashboardPage({
  client,
  onNavigateTab,
}: OperationsDashboardPageProps) {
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
        <h2>Studio Operations Dashboard</h2>
        <p className="sf-subtitle">
          Owner &amp; Manager operational reporting across Studio Scheduling, Photo Production,
          DressRent Custody, and Notifications.
        </p>

        {overview && (
          <div className="sf-notice" data-testid="analytics-financial-disclaimer">
            {overview.meta.financialDisclaimer}
          </div>
        )}
        {error && <div className="sf-alert">{error}</div>}

        <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap", marginTop: "0.75rem" }}>
          <label>
            Start Date
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </label>
          <label>
            End Date
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </label>
          <label>
            Resource Type
            <select
              data-testid="analytics-resource-type-filter"
              value={resourceType}
              onChange={(e) => setResourceType(e.target.value)}
            >
              <option value="">All Resource Types</option>
              <option value="studio_room">Studio Room</option>
              <option value="photographer">Photographer</option>
              <option value="makeup_artist">Makeup Artist</option>
              <option value="equipment">Equipment</option>
            </select>
          </label>
          <button
            type="button"
            data-testid="analytics-refresh-btn"
            onClick={() => void loadOverview()}
            disabled={loading}
          >
            Apply Filters
          </button>
        </div>
      </div>

      {loading && !overview ? (
        <div className="sf-card">Loading operations metrics...</div>
      ) : overview ? (
        <>
          <div
            className="sf-row"
            style={{ gap: "0.75rem", flexWrap: "wrap" }}
            data-testid="analytics-kpi-grid"
          >
            <div className="sf-card" style={{ flex: "1 1 180px" }}>
              <span className="sf-subtitle">Upcoming Sessions (7d)</span>
              <h3 data-testid="kpi-upcoming-sessions">
                {overview.scheduling.upcomingConfirmedNext7d}
              </h3>
              <span className="sf-subtitle">
                Distinct Service Bookings: {overview.scheduling.distinctServiceBookingsCount}
              </span>
            </div>

            <div className="sf-card" style={{ flex: "1 1 180px" }}>
              <span className="sf-subtitle">Active Production Jobs</span>
              <h3 data-testid="kpi-active-production">{overview.production.activeJobsCount}</h3>
              <span className="sf-subtitle">
                Ready for Delivery: {overview.production.waitingForDeliveryCount} | Avg Turnaround:{" "}
                {overview.production.averageTurnaroundHours !== null
                  ? `${overview.production.averageTurnaroundHours}h`
                  : "N/A"}
              </span>
            </div>

            <div className="sf-card" style={{ flex: "1 1 180px" }}>
              <span className="sf-subtitle">Overdue Rental Returns</span>
              <h3 data-testid="kpi-overdue-returns">
                {overview.rentalHealth.overdueReturnsCount}
              </h3>
              <span className="sf-subtitle">
                Open Blocking Incidents: {overview.rentalHealth.openBlockingIncidentsCount}
              </span>
            </div>

            <div className="sf-card" style={{ flex: "1 1 180px" }}>
              <span className="sf-subtitle">Notification Health</span>
              <h3 data-testid="kpi-unread-notifications">
                {overview.notificationHealth.unreadInAppCount} Unread
              </h3>
              <span className="sf-subtitle">
                Dead-letter: {overview.notificationHealth.deadLetterCount}
              </span>
            </div>
          </div>

          <div className="sf-card">
            <h3>Resource Utilization ({overview.meta.startDate} to {overview.meta.endDate})</h3>
            <p className="sf-subtitle">
              Timezone: {overview.meta.timezone} | Formula: {overview.meta.utilizationFormula}
            </p>
            {overview.scheduling.resources.length === 0 ? (
              <p className="sf-subtitle">No studio resources match the selected filter.</p>
            ) : (
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Resource</th>
                    <th>Type</th>
                    <th>Confirmed Sessions</th>
                    <th>Booked / Denominator (min)</th>
                    <th>Utilization</th>
                    <th>Conflicts</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.scheduling.resources.map((r) => (
                    <tr key={r.resourceId}>
                      <td>{r.resourceCode}</td>
                      <td>{r.resourceName}</td>
                      <td>{r.resourceType}</td>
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
            )}
          </div>

          <div className="sf-card">
            <h3>Photo Production Workload &amp; Delivery</h3>
            <p className="sf-subtitle">
              Active Customer Access Links: {overview.production.activeAccessGrantsCount} |
              Downloads (Window): {overview.production.portalDownloadsInWindow} | Favorites:{" "}
              {overview.production.customerFavoritesTotal}
            </p>
            {overview.production.staffWorkload.length === 0 ? (
              <p className="sf-subtitle">No production jobs assigned yet.</p>
            ) : (
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Staff Member</th>
                    <th>Active Jobs</th>
                    <th>Delivered Jobs</th>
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
            )}
          </div>

          <div className="sf-card" data-testid="analytics-attention-panel">
            <h3>Actionable Attention Items</h3>
            {overview.attentionItemsPreview.length === 0 ? (
              <p className="sf-subtitle">No urgent operational alerts right now.</p>
            ) : (
              <div className="sf-stack">
                {overview.attentionItemsPreview.map((item) => (
                  <div
                    key={`${item.category}-${item.entityId}`}
                    className="sf-row"
                    style={{ justifyContent: "space-between", alignItems: "center" }}
                  >
                    <div>
                      <strong>[{item.severity.toUpperCase()}] {item.title}</strong>
                      <div className="sf-subtitle">{item.detail}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => onNavigateTab(item.targetTab)}
                    >
                      Inspect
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
