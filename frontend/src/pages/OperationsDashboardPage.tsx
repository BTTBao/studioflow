import { useCallback, useEffect, useMemo, useState } from "react";
import type {
  OperationsOverviewDTO,
  PhotoProductionJobDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import { SfIcon } from "../components/ui/Icons";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  SkeletonLines,
  StatusBadge,
  statusTone,
} from "../components/ui/Primitives";
import { useI18n } from "../i18n";
import {
  formatTenantFullDate,
  formatTenantShortDate,
  formatTenantTimeRange,
  isSameTenantDate,
} from "../utils/dates";

interface OperationsDashboardPageProps {
  client: StudioFlowClient;
  permissions?: string[];
  userId?: string;
  onNavigateTab: (tab: string) => void;
}

export function OperationsDashboardPage({
  client,
  permissions = [],
  userId,
  onNavigateTab,
}: OperationsDashboardPageProps) {
  const { locale, t, statusLabel, resourceTypeLabel } = useI18n();
  const canReadBookings =
    permissions.length === 0 || permissions.includes("studio.service_booking:read");
  const canReadProduction =
    permissions.length === 0 || permissions.includes("photo.production:read");
  const canReadCustomers =
    permissions.length === 0 || permissions.includes("rental.customer:read");
  const canReadPhotos = permissions.length === 0 || permissions.includes("photo.album:read");

  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [resourceType, setResourceType] = useState("");
  const [overview, setOverview] = useState<OperationsOverviewDTO | null>(null);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [jobs, setJobs] = useState<PhotoProductionJobDTO[]>([]);
  const [analyticsExpanded, setAnalyticsExpanded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTodayData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [overviewData, bookingsRes, jobsRes] = await Promise.all([
        client.getOperationsAnalyticsOverview({
          startDate: startDate || undefined,
          endDate: endDate || undefined,
          resourceType: resourceType || undefined,
        }),
        canReadBookings
          ? client.listServiceBookings({ limit: 30, offset: 0 }).catch(() => ({
              items: [] as ServiceBookingDTO[],
              total: 0,
              limit: 30,
              offset: 0,
            }))
          : Promise.resolve({ items: [] as ServiceBookingDTO[], total: 0, limit: 30, offset: 0 }),
        canReadProduction
          ? client.listProductionJobs({ limit: 20, offset: 0 }).catch(() => ({
              items: [] as PhotoProductionJobDTO[],
              total: 0,
              limit: 20,
              offset: 0,
            }))
          : Promise.resolve({
              items: [] as PhotoProductionJobDTO[],
              total: 0,
              limit: 20,
              offset: 0,
            }),
      ]);
      setOverview(overviewData);
      setBookings(bookingsRes.items);
      setJobs(jobsRes.items.filter((j) => j.status !== "delivered"));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải dữ liệu vận hành hôm nay.",
      );
    } finally {
      setLoading(false);
    }
  }, [canReadBookings, canReadProduction, client, endDate, resourceType, startDate]);

  useEffect(() => {
    void loadTodayData();
  }, [loadTodayData]);

  const { todayBookings, draftBookings, upcomingBookings } = useMemo(() => {
    const active = bookings.filter((b) => b.status !== "cancelled" && b.status !== "completed");
    const today: ServiceBookingDTO[] = [];
    const drafts: ServiceBookingDTO[] = [];
    const upcoming: ServiceBookingDTO[] = [];

    for (const b of active) {
      const currentSession = b.sessions.find((s) => s.isCurrent) ?? b.sessions[0];
      const startsAt = currentSession?.studioBooking.startsAt;
      if (b.status === "draft") {
        drafts.push(b);
      } else if (startsAt && isSameTenantDate(startsAt)) {
        today.push(b);
      } else {
        upcoming.push(b);
      }
    }

    const byStart = (a: ServiceBookingDTO, b: ServiceBookingDTO) => {
      const sa = (a.sessions.find((s) => s.isCurrent) ?? a.sessions[0])?.studioBooking.startsAt ?? "";
      const sb = (b.sessions.find((s) => s.isCurrent) ?? b.sessions[0])?.studioBooking.startsAt ?? "";
      return sa.localeCompare(sb);
    };

    today.sort(byStart);
    drafts.sort(byStart);
    upcoming.sort(byStart);

    return { todayBookings: today, draftBookings: drafts, upcomingBookings: upcoming };
  }, [bookings]);

  const todayDateLabel = useMemo(() => formatTenantFullDate(locale), [locale]);
  const totalVisibleBookings =
    todayBookings.length + draftBookings.length + upcomingBookings.length;

  function severityLabel(severity: string): string {
    const s = severity.toLowerCase();
    if (s === "high" || s === "critical") return t("severityHigh");
    if (s === "medium") return t("severityMedium");
    return t("severityLow");
  }

  function renderBookingRow(b: ServiceBookingDTO, variant: "today" | "draft" | "upcoming") {
    const currentSession = b.sessions.find((s) => s.isCurrent) ?? b.sessions[0];
    const sb = currentSession?.studioBooking;
    const isToday = variant === "today";
    const isDraft = variant === "draft";

    return (
      <li
        key={b.id}
        className={`sf-schedule-item${isToday ? " sf-schedule-item-today" : ""}${isDraft ? " sf-schedule-item-draft" : ""}`}
      >
        <div className="sf-schedule-top">
          <div className="sf-schedule-info">
            <div className="sf-schedule-title-line">
              <span className="sf-schedule-customer">{b.customerName}</span>
              <span className="sf-schedule-code" translate="no">
                {b.bookingCode}
              </span>
              <StatusBadge tone={statusTone(b.status)}>{statusLabel(b.status)}</StatusBadge>
            </div>
            <div className="sf-schedule-meta">
              {sb && (
                <span className="sf-time-chip">
                  <SfIcon name="clock" size={14} />
                  <span>
                    {!isToday && `${formatTenantShortDate(sb.startsAt)} · `}
                    {formatTenantTimeRange(sb.startsAt, sb.endsAt)}
                  </span>
                </span>
              )}
              {b.packageSnapshot.packageName && <span>{b.packageSnapshot.packageName}</span>}
            </div>
            {sb && sb.assignments.length > 0 && (
              <div className="sf-resource-tags">
                {sb.assignments.map((a) => (
                  <span key={a.id} className="sf-resource-tag">
                    {a.resourceName}
                  </span>
                ))}
              </div>
            )}
          </div>
          <Button
            variant={isDraft ? "primary" : "secondary"}
            size="sm"
            onClick={() => onNavigateTab("service_bookings")}
          >
            {isDraft ? t("todayReviewDraft") : t("todayOpenBooking")}
          </Button>
        </div>
      </li>
    );
  }

  return (
    <section className="sf-stack" data-testid="operations-dashboard-page">
      {/* 1. Calm Today Page Header + Primary Action */}
      <header className="sf-page-header">
        <div className="sf-page-header-main">
          <p className="sf-page-date">{todayDateLabel}</p>
          <h2>{t("dashTitle")}</h2>
          <p className="sf-page-subtitle">{t("dashSubtitle")}</p>
        </div>
        <div className="sf-page-header-actions" data-testid="dashboard-quick-actions">
          {canReadBookings && (
            <Button
              variant="primary"
              icon="plus"
              onClick={() => onNavigateTab("service_bookings")}
            >
              {t("qaNewBooking")}
            </Button>
          )}
          {canReadCustomers && (
            <Button
              variant="secondary"
              icon="users"
              onClick={() => onNavigateTab("customers")}
            >
              {t("hubCustomers")}
            </Button>
          )}
          {canReadProduction && (
            <Button
              variant="secondary"
              icon="camera"
              onClick={() => onNavigateTab("production")}
            >
              {t("qaProduction")}
            </Button>
          )}
          {canReadPhotos && (
            <Button variant="secondary" onClick={() => onNavigateTab("photos")}>
              {t("qaPhotoDelivery")}
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadTodayData()}
            disabled={loading}
            aria-label={t("refresh")}
          >
            {t("refresh")}
          </Button>
        </div>
      </header>

      {error && (
        <AlertBanner
          tone="danger"
          message={error}
          action={
            <Button variant="secondary" size="sm" onClick={() => void loadTodayData()}>
              {t("todayRetry")}
            </Button>
          }
        />
      )}

      {/* 2. Compact Daily Pulse Strip */}
      {loading && !overview ? (
        <Card>
          <SkeletonLines rows={2} label={t("loadingMetrics")} />
        </Card>
      ) : overview ? (
        <div className="sf-stat-strip" data-testid="analytics-kpi-grid">
          <div className="sf-stat-tile">
            <span className="sf-stat-label">{t("kpiUpcoming7d")}</span>
            <span className="sf-stat-value" data-testid="kpi-upcoming-sessions">
              {overview.scheduling.upcomingConfirmedNext7d}
            </span>
            <span className="sf-stat-meta">
              {t("kpiDistinctServiceBookings")}: {overview.scheduling.distinctServiceBookingsCount}
            </span>
          </div>

          <div className="sf-stat-tile">
            <span className="sf-stat-label">{t("kpiActiveProd")}</span>
            <span className="sf-stat-value" data-testid="kpi-active-production">
              {overview.production.activeJobsCount}
            </span>
            <span className="sf-stat-meta">
              {t("kpiReadyForDelivery")}: {overview.production.waitingForDeliveryCount}
              {overview.production.averageTurnaroundHours !== null
                ? ` · ${t("kpiAvgTurnaround")}: ${overview.production.averageTurnaroundHours}h`
                : ""}
            </span>
          </div>

          <div
            className={`sf-stat-tile${
              overview.rentalHealth.overdueReturnsCount > 0 ||
              overview.rentalHealth.openBlockingIncidentsCount > 0
                ? " sf-stat-tile-warn"
                : ""
            }`}
          >
            <span className="sf-stat-label">{t("kpiOverdueReturns")}</span>
            <span className="sf-stat-value" data-testid="kpi-overdue-returns">
              {overview.rentalHealth.overdueReturnsCount}
            </span>
            <span className="sf-stat-meta">
              {t("kpiOpenIncidents")}: {overview.rentalHealth.openBlockingIncidentsCount}
            </span>
          </div>

          <div className="sf-stat-tile">
            <span className="sf-stat-label">{t("kpiNotifHealth")}</span>
            <span className="sf-stat-value" data-testid="kpi-unread-notifications">
              {overview.notificationHealth.unreadInAppCount}
            </span>
            <span className="sf-stat-meta">
              {t("kpiUnread")}
              {overview.notificationHealth.deadLetterCount > 0
                ? ` · ${t("kpiDeadLetter")}: ${overview.notificationHealth.deadLetterCount}`
                : ""}
            </span>
          </div>
        </div>
      ) : null}

      {/* 3. Main Actionable Daily Workspace (7:5 desktop split) */}
      <div className="sf-today-grid">
        {/* Left Column: Today's Schedule & Bookings Needing Confirmation */}
        <div className="sf-today-col">
          <Card data-testid="today-shoots-panel">
            <SectionHeader
              title={t("todayShootsSection")}
              count={totalVisibleBookings}
              subtitle={t("todayShootsSubtitle")}
              action={
                canReadBookings && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onNavigateTab("service_bookings")}
                  >
                    {t("todayViewAllBookings")}
                  </Button>
                )
              }
            />

            {loading && bookings.length === 0 ? (
              <SkeletonLines rows={3} label={t("loadingMetrics")} />
            ) : totalVisibleBookings === 0 ? (
              <EmptyState
                icon="calendar"
                title={t("todayNoShootsTitle")}
                description={t("todayNoShootsDesc")}
                action={
                  canReadBookings ? (
                    <Button
                      variant="primary"
                      size="sm"
                      icon="plus"
                      onClick={() => onNavigateTab("service_bookings")}
                    >
                      {t("qaNewBooking")}
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <div>
                {todayBookings.length > 0 && (
                  <>
                    <h4 className="sf-group-heading">
                      <span>{t("todayGroupNow")}</span>{" "}
                      <span className="sf-count-pill">{todayBookings.length}</span>
                    </h4>
                    <ul className="sf-item-list">
                      {todayBookings.slice(0, 6).map((b) => renderBookingRow(b, "today"))}
                    </ul>
                  </>
                )}

                {draftBookings.length > 0 && (
                  <>
                    <h4 className="sf-group-heading">
                      <span>{t("todayGroupDrafts")}</span>{" "}
                      <span className="sf-count-pill">{draftBookings.length}</span>
                    </h4>
                    <ul className="sf-item-list">
                      {draftBookings.slice(0, 4).map((b) => renderBookingRow(b, "draft"))}
                    </ul>
                  </>
                )}

                {upcomingBookings.length > 0 && (
                  <>
                    <h4 className="sf-group-heading">
                      <span>{t("todayGroupUpcoming")}</span>{" "}
                      <span className="sf-count-pill">{upcomingBookings.length}</span>
                    </h4>
                    <ul className="sf-item-list">
                      {upcomingBookings.slice(0, 5).map((b) => renderBookingRow(b, "upcoming"))}
                    </ul>
                  </>
                )}
              </div>
            )}
          </Card>
        </div>

        {/* Right Column: Priority Alerts + Active Post-Production Queue */}
        <div className="sf-today-col">
          <Card data-testid="analytics-attention-panel">
            <SectionHeader
              title={t("attentionItemsTitle")}
              count={overview?.attentionItemsPreview.length ?? 0}
              subtitle={t("attentionItemsSubtitle")}
            />
            {loading && !overview ? (
              <SkeletonLines rows={2} label={t("loadingMetrics")} />
            ) : !overview || overview.attentionItemsPreview.length === 0 ? (
              <EmptyState
                icon="checkCircle"
                title={t("noUrgentAlerts")}
                description={t("noUrgentAlertsDesc")}
              />
            ) : (
              <ul className="sf-item-list">
                {overview.attentionItemsPreview.map((item) => (
                  <li key={`${item.category}-${item.entityId}`} className="sf-attention-item">
                    <div className="sf-attention-body">
                      <div>
                        <StatusBadge tone={statusTone(item.severity)}>
                          {severityLabel(item.severity)}
                        </StatusBadge>
                      </div>
                      <span className="sf-attention-title">{item.title}</span>
                      <span className="sf-attention-detail">{item.detail}</span>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => onNavigateTab(item.targetTab)}
                    >
                      {t("inspectBtn")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {canReadProduction && (
            <Card data-testid="today-production-panel">
              <SectionHeader
                title={t("todayProductionSection")}
                count={jobs.length}
                subtitle={t("todayProductionSubtitle")}
                action={
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onNavigateTab("production")}
                  >
                    {t("todayViewAllProd")}
                  </Button>
                }
              />

              {loading && jobs.length === 0 ? (
                <SkeletonLines rows={2} label={t("loadingMetrics")} />
              ) : jobs.length === 0 ? (
                <EmptyState
                  icon="camera"
                  title={t("todayNoProdTitle")}
                  description={t("todayNoProdDesc")}
                />
              ) : (
                <ul className="sf-item-list">
                  {jobs.slice(0, 5).map((job) => {
                    const pendingTasks = job.tasks.filter((tk) => tk.status !== "done");
                    const isMine =
                      Boolean(userId) &&
                      (job.assignedStaffUserId === userId ||
                        pendingTasks.some((tk) => tk.assignedStaffUserId === userId));
                    const target = Math.max(job.requiredEditedPhotosCount, 1);
                    const pct = Math.min(
                      100,
                      Math.round((job.editedPhotosCompletedCount / target) * 100),
                    );
                    return (
                      <li key={job.id} className="sf-job-item">
                        <div className="sf-job-header">
                          <div className="sf-schedule-info">
                            <div className="sf-schedule-title-line">
                              <span className="sf-schedule-customer">{job.customerName}</span>
                              <span className="sf-schedule-code" translate="no">
                                {job.serviceBookingCode}
                              </span>
                            </div>
                            <div className="sf-schedule-meta">
                              <StatusBadge tone={statusTone(job.status)}>
                                {statusLabel(job.status)}
                              </StatusBadge>
                              {isMine && (
                                <StatusBadge tone="info" dot={false}>
                                  {t("todayAssignedToMe")}
                                </StatusBadge>
                              )}
                              <span className="sf-num">
                                {job.editedPhotosCompletedCount}/{job.requiredEditedPhotosCount}{" "}
                                {t("todayPhotosEdited")}
                              </span>
                              {pendingTasks.length > 0 && (
                                <span className="sf-num">
                                  {pendingTasks.length} {t("todayTasksLeft")}
                                </span>
                              )}
                            </div>
                          </div>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() =>
                              onNavigateTab(
                                job.status === "ready_for_delivery" ? "photos" : "production",
                              )
                            }
                          >
                            {t("openWorkflow")}
                          </Button>
                        </div>

                        <div
                          className="sf-progress-track"
                          role="progressbar"
                          aria-valuenow={pct}
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-label={`${job.serviceBookingCode} ${pct}%`}
                        >
                          <div className="sf-progress-fill" style={{ width: `${pct}%` }} />
                        </div>

                        {pendingTasks.length > 0 && (
                          <div className="sf-job-tasks-preview">
                            {pendingTasks.slice(0, 2).map((task) => (
                              <div key={task.id} className="sf-task-line">
                                <span className="sf-task-bullet" aria-hidden="true" />
                                <span>{task.title}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </Card>
          )}
        </div>
      </div>

      {/* 4. Demoted Operational Analytics & Filters (kept out of default daily flow) */}
      <Card subtle className="sf-analytics-panel">
        <SectionHeader
          title={t("todayAnalyticsTitle")}
          subtitle={
            overview ? `${overview.meta.startDate} – ${overview.meta.endDate}` : undefined
          }
        />

        <div className="sf-filter-grid">
          <label>
            {t("startDate")}
            <input
              type="date"
              name="analyticsStartDate"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </label>
          <label>
            {t("endDate")}
            <input
              type="date"
              name="analyticsEndDate"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </label>
          <label>
            {t("resourceType")}
            <select
              name="analyticsResourceType"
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
          <Button
            variant="secondary"
            data-testid="analytics-refresh-btn"
            onClick={() => {
              setAnalyticsExpanded(true);
              void loadTodayData();
            }}
            disabled={loading}
          >
            {t("applyFilters")}
          </Button>
        </div>

        <AlertBanner
          tone="info"
          message={t("dashDisclaimer")}
          testId="analytics-financial-disclaimer"
        />

        {overview && (
          <details
            className="sf-analytics-disclosure"
            data-testid="analytics-details-disclosure"
            open={analyticsExpanded}
            onToggle={(e) => setAnalyticsExpanded(e.currentTarget.open)}
          >
            <summary className="sf-analytics-summary">
              <SfIcon
                name="chevronDown"
                size={16}
                style={{
                  transform: analyticsExpanded ? "rotate(180deg)" : undefined,
                }}
              />
              <span>
                {analyticsExpanded ? t("todayAnalyticsHide") : t("todayAnalyticsSummary")}
              </span>
            </summary>

            <div className="sf-analytics-body">
              <div>
                <SectionHeader
                  title={t("resourceUtilization")}
                  subtitle={t("todayAnalyticsNote")}
                />
                {overview.scheduling.resources.length === 0 ? (
                  <p className="sf-muted">—</p>
                ) : (
                  <div className="sf-table-wrap">
                    <table className="sf-table">
                      <thead>
                        <tr>
                          <th>{t("colResourceCode")}</th>
                          <th>{t("colResourceName")}</th>
                          <th>{t("resourceType")}</th>
                          <th>{t("colSessionsCount")}</th>
                          <th>{t("colBookedMinutes")}</th>
                          <th>{t("colUtilizationPct")}</th>
                          <th>{t("colConflicts")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {overview.scheduling.resources.map((r) => (
                          <tr key={r.resourceId}>
                            <td>
                              <code translate="no">{r.resourceCode}</code>
                            </td>
                            <td>{r.resourceName}</td>
                            <td>{resourceTypeLabel(r.resourceType)}</td>
                            <td className="sf-num">{r.confirmedSessionCount}</td>
                            <td className="sf-num">
                              {r.bookedMinutes} / {r.availableDenominatorMinutes}
                            </td>
                            <td className="sf-num">{(r.utilizationRate * 100).toFixed(1)}%</td>
                            <td className="sf-num">{r.affectedBookingConflictCount}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div>
                <SectionHeader
                  title={t("prodWorkloadTitle")}
                  subtitle={`${t("prodActiveLinks")}: ${overview.production.activeAccessGrantsCount} · ${t("prodDownloads")}: ${overview.production.portalDownloadsInWindow} · ${t("prodFavorites")}: ${overview.production.customerFavoritesTotal}`}
                />
                {overview.production.staffWorkload.length === 0 ? (
                  <p className="sf-muted">—</p>
                ) : (
                  <div className="sf-table-wrap">
                    <table className="sf-table">
                      <thead>
                        <tr>
                          <th>{t("colStaffName")}</th>
                          <th>{t("colActiveJobs")}</th>
                          <th>{t("colDeliveredJobs")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {overview.production.staffWorkload.map((sw, idx) => (
                          <tr key={sw.staffUserId ?? `unassigned-${idx}`}>
                            <td>
                              {sw.staffName === "Unassigned"
                                ? t("unassignedLabel")
                                : sw.staffName}
                            </td>
                            <td className="sf-num">{sw.activeJobsCount}</td>
                            <td className="sf-num">{sw.deliveredJobsCount}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          </details>
        )}
      </Card>
    </section>
  );
}
