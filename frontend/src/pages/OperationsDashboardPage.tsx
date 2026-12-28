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
  const { locale, t, statusLabel, resourceTypeLabel, attentionCategoryLabel } = useI18n();
  const canReadBookings =
    permissions.length === 0 || permissions.includes("studio.service_booking:read");
  const canReadProduction =
    permissions.length === 0 || permissions.includes("photo.production:read");
  const canReadCustomers =
    permissions.length === 0 || permissions.includes("rental.customer:read");
  const canReadPhotos = permissions.length === 0 || permissions.includes("photo.album:read");
  const canReadNotifs = permissions.length === 0 || permissions.includes("notification:read");
  const canReadCustody =
    permissions.length === 0 ||
    permissions.includes("rental.asset:read") ||
    permissions.includes("rental.custody:manage") ||
    permissions.includes("rental.incident:read");

  function canInspectTargetTab(targetTab: string): boolean {
    if (targetTab === "production") return canReadProduction;
    if (targetTab === "notifications") return canReadNotifs;
    if (targetTab === "custody") return canReadCustody;
    if (targetTab === "service_bookings") return canReadBookings;
    return true;
  }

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
    const crewNames = sb?.assignments.map((a) => a.resourceName) ?? [];

    return (
      <li
        key={b.id}
        className={`sf-ed-row${isToday ? " sf-ed-row-today" : ""}${isDraft ? " sf-ed-row-draft" : ""}`}
      >
        <div className="sf-ed-row-main">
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
          {crewNames.length > 0 && <div className="sf-crew-line">{crewNames.join(" · ")}</div>}
        </div>
        <div className="sf-ed-row-action">
          <Button
            variant={isDraft ? "accent" : "secondary"}
            size="sm"
            onClick={() => onNavigateTab("service_bookings")}
          >
            {isDraft ? t("todayReviewDraft") : t("todayOpenBooking")}
          </Button>
        </div>
      </li>
    );
  }

  const hasRentalAttention =
    Boolean(overview) &&
    (overview!.rentalHealth.overdueReturnsCount > 0 ||
      overview!.rentalHealth.openBlockingIncidentsCount > 0);

  // Total operational attention across all 4 categories so preview cap (10) never hides true count
  const totalOperationalAttentionCount = overview
    ? Math.max(
        overview.attentionItemsPreview.length,
        overview.rentalHealth.overdueReturnsCount +
          overview.rentalHealth.openBlockingIncidentsCount +
          overview.production.waitingForDeliveryCount +
          overview.notificationHealth.deadLetterCount,
      )
    : 0;

  return (
    <section className="sf-stack" data-testid="operations-dashboard-page">
      {/* 1. Single-Focus Editorial Page Header */}
      <header className="sf-page-header">
        <div className="sf-page-header-main">
          <p className="sf-page-date">{todayDateLabel}</p>
          <h2>{t("dashTitle")}</h2>
          <p className="sf-page-subtitle">{t("dashSubtitle")}</p>
        </div>
        <div className="sf-page-header-actions">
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
          {canReadBookings && (
            <Button
              variant="primary"
              icon="plus"
              onClick={() => onNavigateTab("service_bookings")}
            >
              {t("qaNewBooking")}
            </Button>
          )}
        </div>
      </header>

      {/* Quiet secondary shortcuts (low visual weight, zero button competition) */}
      <div className="sf-shortcut-row" data-testid="dashboard-quick-actions">
        {canReadCustomers && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateTab("customers")}
          >
            <SfIcon name="users" size={15} />
            <span>{t("hubCustomers")}</span>
          </button>
        )}
        {canReadProduction && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateTab("production")}
          >
            <SfIcon name="camera" size={15} />
            <span>{t("qaProduction")}</span>
          </button>
        )}
        {canReadPhotos && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateTab("photos")}
          >
            <SfIcon name="arrowRight" size={15} />
            <span>{t("qaPhotoDelivery")}</span>
          </button>
        )}
      </div>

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

      {/* 2. Unified Interactive Metric Bar (permission & MVP-visibility safe) */}
      {loading && !overview ? (
        <Card>
          <SkeletonLines rows={2} label={t("loadingMetrics")} />
        </Card>
      ) : overview ? (
        <div className="sf-metric-bar" data-testid="analytics-kpi-grid">
          {canReadBookings ? (
            <button
              type="button"
              className="sf-metric-cell"
              onClick={() => onNavigateTab("service_bookings")}
            >
              <span className="sf-metric-label">{t("kpiUpcoming7d")}</span>
              <span className="sf-metric-value" data-testid="kpi-upcoming-sessions">
                {overview.scheduling.upcomingConfirmedNext7d}
              </span>
              <span className="sf-metric-meta">
                {t("kpiDistinctServiceBookings")}: {overview.scheduling.distinctServiceBookingsCount}
              </span>
            </button>
          ) : (
            <div className="sf-metric-cell">
              <span className="sf-metric-label">{t("kpiUpcoming7d")}</span>
              <span className="sf-metric-value" data-testid="kpi-upcoming-sessions">
                {overview.scheduling.upcomingConfirmedNext7d}
              </span>
              <span className="sf-metric-meta">
                {t("kpiDistinctServiceBookings")}: {overview.scheduling.distinctServiceBookingsCount}
              </span>
            </div>
          )}

          {canReadProduction ? (
            <button
              type="button"
              className="sf-metric-cell"
              onClick={() => onNavigateTab("production")}
            >
              <span className="sf-metric-label">{t("kpiActiveProd")}</span>
              <span className="sf-metric-value" data-testid="kpi-active-production">
                {overview.production.activeJobsCount}
              </span>
              <span className="sf-metric-meta">
                {t("kpiReadyForDelivery")}: {overview.production.waitingForDeliveryCount}
                {overview.production.averageTurnaroundHours !== null
                  ? ` · ${t("kpiAvgTurnaround")}: ${overview.production.averageTurnaroundHours}h`
                  : ""}
              </span>
            </button>
          ) : (
            <div className="sf-metric-cell">
              <span className="sf-metric-label">{t("kpiActiveProd")}</span>
              <span className="sf-metric-value" data-testid="kpi-active-production">
                {overview.production.activeJobsCount}
              </span>
              <span className="sf-metric-meta">
                {t("kpiReadyForDelivery")}: {overview.production.waitingForDeliveryCount}
              </span>
            </div>
          )}

          <button
            type="button"
            className={`sf-metric-cell${hasRentalAttention ? " sf-metric-cell-warn" : ""}`}
            onClick={() => {
              document
                .querySelector('[data-testid="analytics-attention-panel"]')
                ?.scrollIntoView({ behavior: "smooth", block: "start" });
            }}
          >
            <span className="sf-metric-label">
              {hasRentalAttention && <span className="sf-metric-warn-dot" aria-hidden="true" />}
              <span>{t("kpiOverdueReturns")}</span>
            </span>
            <span className="sf-metric-value" data-testid="kpi-overdue-returns">
              {overview.rentalHealth.overdueReturnsCount}
            </span>
            <span className="sf-metric-meta">
              {t("kpiOpenIncidents")}: {overview.rentalHealth.openBlockingIncidentsCount}
            </span>
          </button>

          {canReadNotifs ? (
            <button
              type="button"
              className="sf-metric-cell"
              onClick={() => onNavigateTab("notifications")}
            >
              <span className="sf-metric-label">{t("kpiNotifHealth")}</span>
              <span className="sf-metric-value" data-testid="kpi-unread-notifications">
                {overview.notificationHealth.unreadInAppCount}
              </span>
              <span className="sf-metric-meta">
                {t("kpiUnread")}
                {overview.notificationHealth.deadLetterCount > 0
                  ? ` · ${t("kpiDeadLetter")}: ${overview.notificationHealth.deadLetterCount}`
                  : ""}
              </span>
            </button>
          ) : (
            <div className="sf-metric-cell">
              <span className="sf-metric-label">{t("kpiNotifHealth")}</span>
              <span className="sf-metric-value" data-testid="kpi-unread-notifications">
                {overview.notificationHealth.unreadInAppCount}
              </span>
              <span className="sf-metric-meta">{t("kpiUnread")}</span>
            </div>
          )}
        </div>
      ) : null}

      {/* 3. Main Actionable Daily Workspace (7:5 desktop split, hairline-divided rows) */}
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
                      variant="secondary"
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
                    <ul className="sf-ed-list">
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
                    <ul className="sf-ed-list">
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
                    <ul className="sf-ed-list">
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
              count={totalOperationalAttentionCount}
              subtitle={
                overview && totalOperationalAttentionCount > overview.attentionItemsPreview.length
                  ? locale === "vi"
                    ? `Đang hiển thị ${overview.attentionItemsPreview.length} / ${totalOperationalAttentionCount} mục ưu tiên.`
                    : `Showing ${overview.attentionItemsPreview.length} of ${totalOperationalAttentionCount} urgent items.`
                  : t("attentionItemsSubtitle")
              }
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
              <ul className="sf-ed-list">
                {overview.attentionItemsPreview.map((item) => {
                  const canInspect = canInspectTargetTab(item.targetTab);
                  return (
                    <li key={`${item.category}-${item.entityId}`} className="sf-ed-row">
                      <div className="sf-ed-row-main">
                        <div className="sf-attention-header">
                          <StatusBadge tone={statusTone(item.severity)}>
                            {severityLabel(item.severity)}
                          </StatusBadge>
                          <span className="sf-attention-category">
                            {attentionCategoryLabel(item.category)}
                          </span>
                        </div>
                        <span className="sf-attention-detail">
                          {item.title} — {item.detail}
                        </span>
                      </div>
                      {canInspect && (
                        <div className="sf-ed-row-action">
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => onNavigateTab(item.targetTab)}
                          >
                            {t("inspectBtn")}
                          </Button>
                        </div>
                      )}
                    </li>
                  );
                })}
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
                <ul className="sf-ed-list">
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
                      <li key={job.id} className="sf-ed-row sf-job-row">
                        <div className="sf-job-top">
                          <div className="sf-ed-row-main">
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
                          <div className="sf-ed-row-action">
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

      {/* 4. Whisper-Quiet Operational Analytics Footer (kept out of daily flow) */}
      <section className="sf-analytics-footer" aria-label={t("todayAnalyticsTitle")}>
        <div className="sf-analytics-footer-head">
          <h3 className="sf-analytics-footer-title">{t("todayAnalyticsTitle")}</h3>
          {overview && (
            <span className="sf-analytics-footer-range">
              {overview.meta.startDate} – {overview.meta.endDate}
            </span>
          )}
        </div>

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

        <p className="sf-footnote" data-testid="analytics-financial-disclaimer">
          {t("dashDisclaimer")}
        </p>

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
      </section>
    </section>
  );
}
