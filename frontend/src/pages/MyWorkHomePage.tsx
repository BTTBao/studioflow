import { useCallback, useEffect, useMemo, useState } from "react";
import type {
  NotificationDeliveryDTO,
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
  formatTenantDisplayDateTime,
  formatTenantFullDate,
  formatTenantShortDate,
  formatTenantTimeRange,
  isSameTenantDate,
} from "../utils/dates";

interface MyWorkHomePageProps {
  client: StudioFlowClient;
  permissions: string[];
  userId?: string;
  onNavigateView: (view: string) => void;
}

export function MyWorkHomePage({
  client,
  permissions,
  userId,
  onNavigateView,
}: MyWorkHomePageProps) {
  const { locale, t, statusLabel, notificationEventLabel } = useI18n();
  const canReadProduction = permissions.includes("photo.production:read");
  const canReadBookings = permissions.includes("studio.service_booking:read");
  const canReadNotifications = permissions.includes("notification:read");
  const canReadPhotos = permissions.includes("photo.album:read");
  const canReadCustomers = permissions.includes("rental.customer:read");

  const [jobs, setJobs] = useState<PhotoProductionJobDTO[]>([]);
  const [upcomingBookings, setUpcomingBookings] = useState<ServiceBookingDTO[]>([]);
  const [unreadNotifs, setUnreadNotifs] = useState<NotificationDeliveryDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadWork = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [jobsRes, bookingsRes, notifRes] = await Promise.all([
        canReadProduction
          ? client.listProductionJobs({ limit: 20, offset: 0 })
          : Promise.resolve({ items: [], total: 0, limit: 20, offset: 0 }),
        canReadBookings
          ? client.listServiceBookings({ limit: 20, offset: 0 })
          : Promise.resolve({ items: [], total: 0, limit: 20, offset: 0 }),
        canReadNotifications
          ? client.listInAppNotifications({ unreadOnly: true, limit: 10 })
          : Promise.resolve({ items: [], total: 0, unreadCount: 0 }),
      ]);
      setJobs(jobsRes.items.filter((j) => j.status !== "delivered"));
      setUpcomingBookings(
        bookingsRes.items.filter(
          (b) => b.status === "confirmed" || b.status === "in_production",
        ),
      );
      setUnreadNotifs(notifRes.items);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải danh sách công việc hôm nay.",
      );
    } finally {
      setLoading(false);
    }
  }, [canReadBookings, canReadNotifications, canReadProduction, client]);

  useEffect(() => {
    void loadWork();
  }, [loadWork]);

  async function handleQuickMarkRead(deliveryId: string) {
    try {
      await client.markNotificationRead(deliveryId);
      await loadWork();
    } catch {
      // Non-blocking
    }
  }

  const { todayShoots, laterShoots } = useMemo(() => {
    const today: ServiceBookingDTO[] = [];
    const later: ServiceBookingDTO[] = [];
    for (const b of upcomingBookings) {
      const currentSession = b.sessions.find((s) => s.isCurrent) ?? b.sessions[0];
      const startsAt = currentSession?.studioBooking.startsAt;
      if (startsAt && isSameTenantDate(startsAt)) {
        today.push(b);
      } else {
        later.push(b);
      }
    }
    const byStart = (a: ServiceBookingDTO, b: ServiceBookingDTO) => {
      const sa = (a.sessions.find((s) => s.isCurrent) ?? a.sessions[0])?.studioBooking.startsAt ?? "";
      const sb = (b.sessions.find((s) => s.isCurrent) ?? b.sessions[0])?.studioBooking.startsAt ?? "";
      return sa.localeCompare(sb);
    };
    today.sort(byStart);
    later.sort(byStart);
    return { todayShoots: today, laterShoots: later };
  }, [upcomingBookings]);

  const totalPendingTasks = useMemo(
    () =>
      jobs.reduce(
        (acc, job) => acc + job.tasks.filter((tk) => tk.status !== "done").length,
        0,
      ),
    [jobs],
  );

  const todayDateLabel = useMemo(() => formatTenantFullDate(locale), [locale]);

  function renderShootRow(b: ServiceBookingDTO, isToday: boolean) {
    const currentSession = b.sessions.find((s) => s.isCurrent) ?? b.sessions[0];
    const sb = currentSession?.studioBooking;
    const crewNames = sb?.assignments.map((a) => a.resourceName) ?? [];

    return (
      <li key={b.id} className={`sf-ed-row${isToday ? " sf-ed-row-today" : ""}`}>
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
            variant="secondary"
            size="sm"
            onClick={() => onNavigateView("service_bookings")}
          >
            {t("openWorkflow")}
          </Button>
        </div>
      </li>
    );
  }

  return (
    <section className="sf-stack" data-testid="my-work-home-page">
      {/* 1. Single-Focus Staff Today Header */}
      <header className="sf-page-header">
        <div className="sf-page-header-main">
          <p className="sf-page-date">{todayDateLabel}</p>
          <h2>{t("myWorkTitle")}</h2>
          <p className="sf-page-subtitle">{t("myWorkSubtitle")}</p>
        </div>
        <div className="sf-page-header-actions">
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadWork()}
            disabled={loading}
          >
            {t("refresh")}
          </Button>
          {canReadProduction ? (
            <Button
              variant="primary"
              icon="camera"
              onClick={() => onNavigateView("production")}
            >
              {t("qaProduction")}
            </Button>
          ) : canReadBookings ? (
            <Button
              variant="primary"
              icon="calendar"
              onClick={() => onNavigateView("service_bookings")}
            >
              {t("hubBookings")}
            </Button>
          ) : null}
        </div>
      </header>

      {/* Whisper-quiet quick workflow shortcuts */}
      <div className="sf-shortcut-row" data-testid="my-work-quick-actions">
        {canReadBookings && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateView("service_bookings")}
          >
            <SfIcon name="calendar" size={15} />
            <span>{t("hubBookings")}</span>
          </button>
        )}
        {canReadPhotos && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateView("photos")}
          >
            <SfIcon name="arrowRight" size={15} />
            <span>{t("qaPhotoDelivery")}</span>
          </button>
        )}
        {canReadCustomers && (
          <button
            type="button"
            className="sf-shortcut-btn"
            onClick={() => onNavigateView("customers")}
          >
            <SfIcon name="users" size={15} />
            <span>{t("hubCustomers")}</span>
          </button>
        )}
      </div>

      {error && (
        <AlertBanner
          tone="danger"
          message={error}
          action={
            <Button variant="secondary" size="sm" onClick={() => void loadWork()}>
              {t("todayRetry")}
            </Button>
          }
        />
      )}

      {/* 2. Unified 3-Segment Personal Summary Bar (permission-safe interactive cells) */}
      <div className="sf-metric-bar sf-metric-bar-3">
        {canReadBookings ? (
          <button
            type="button"
            className="sf-metric-cell"
            onClick={() => onNavigateView("service_bookings")}
          >
            <span className="sf-metric-label">{t("myWorkUpcomingShoots")}</span>
            <span className="sf-metric-value">{upcomingBookings.length}</span>
            <span className="sf-metric-meta">
              {t("todayGroupNow")}: {todayShoots.length}
            </span>
          </button>
        ) : (
          <div className="sf-metric-cell">
            <span className="sf-metric-label">{t("myWorkUpcomingShoots")}</span>
            <span className="sf-metric-value">{upcomingBookings.length}</span>
            <span className="sf-metric-meta">
              {t("todayGroupNow")}: {todayShoots.length}
            </span>
          </div>
        )}

        {canReadProduction ? (
          <button
            type="button"
            className="sf-metric-cell"
            onClick={() => onNavigateView("production")}
          >
            <span className="sf-metric-label">{t("myWorkOpenJobs")}</span>
            <span className="sf-metric-value">{jobs.length}</span>
            <span className="sf-metric-meta">
              {totalPendingTasks} {t("todayTasksLeft")}
            </span>
          </button>
        ) : (
          <div className="sf-metric-cell">
            <span className="sf-metric-label">{t("myWorkOpenJobs")}</span>
            <span className="sf-metric-value">{jobs.length}</span>
            <span className="sf-metric-meta">
              {totalPendingTasks} {t("todayTasksLeft")}
            </span>
          </div>
        )}

        {canReadNotifications ? (
          <button
            type="button"
            className="sf-metric-cell"
            onClick={() => onNavigateView("notifications")}
          >
            <span className="sf-metric-label">{t("myWorkUnreadNotifs")}</span>
            <span className="sf-metric-value">{unreadNotifs.length}</span>
            <span className="sf-metric-meta">{t("kpiUnread")}</span>
          </button>
        ) : (
          <div className="sf-metric-cell">
            <span className="sf-metric-label">{t("myWorkUnreadNotifs")}</span>
            <span className="sf-metric-value">{unreadNotifs.length}</span>
            <span className="sf-metric-meta">{t("kpiUnread")}</span>
          </div>
        )}
      </div>

      {/* 3. Main Actionable Two-Column Workspace */}
      <div className="sf-today-grid">
        <div className="sf-today-col">
          <Card data-testid="my-work-shoots-card">
            <SectionHeader
              title={t("myWorkUpcomingShoots")}
              count={upcomingBookings.length}
              action={
                canReadBookings && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onNavigateView("service_bookings")}
                  >
                    {t("todayViewAllBookings")}
                  </Button>
                )
              }
            />
            {loading ? (
              <SkeletonLines rows={2} label={t("loadingMetrics")} />
            ) : upcomingBookings.length === 0 ? (
              <EmptyState icon="calendar" title={t("myWorkNoShoots")} />
            ) : (
              <div>
                {todayShoots.length > 0 && (
                  <>
                    <h4 className="sf-group-heading">
                      <span>{t("todayGroupNow")}</span>{" "}
                      <span className="sf-count-pill">{todayShoots.length}</span>
                    </h4>
                    <ul className="sf-ed-list">
                      {todayShoots.slice(0, 4).map((b) => renderShootRow(b, true))}
                    </ul>
                  </>
                )}
                {laterShoots.length > 0 && (
                  <>
                    <h4 className="sf-group-heading">
                      <span>{t("todayGroupUpcoming")}</span>{" "}
                      <span className="sf-count-pill">{laterShoots.length}</span>
                    </h4>
                    <ul className="sf-ed-list">
                      {laterShoots.slice(0, 5).map((b) => renderShootRow(b, false))}
                    </ul>
                  </>
                )}
              </div>
            )}
          </Card>
        </div>

        <div className="sf-today-col">
          <Card data-testid="my-work-jobs-card">
            <SectionHeader
              title={t("todayProductionSection")}
              count={jobs.length}
              action={
                canReadProduction && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onNavigateView("production")}
                  >
                    {t("todayViewAllProd")}
                  </Button>
                )
              }
            />
            {loading ? (
              <SkeletonLines rows={2} label={t("loadingMetrics")} />
            ) : jobs.length === 0 ? (
              <EmptyState
                icon="camera"
                title={t("myWorkNoJobs")}
                description={t("myWorkNoJobsDesc")}
              />
            ) : (
              <ul className="sf-ed-list">
                {jobs.map((job) => {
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
                            <span className="sf-num">
                              {pendingTasks.length} {t("todayTasksLeft")}
                            </span>
                          </div>
                        </div>
                        <div className="sf-ed-row-action">
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => onNavigateView("production")}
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
                          {pendingTasks.slice(0, 3).map((task) => (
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
        </div>
      </div>

      {/* 4. Unread Notifications Feed */}
      <Card data-testid="my-work-notifications-card">
        <SectionHeader
          title={t("myWorkUnreadNotifs")}
          count={unreadNotifs.length}
          action={
            canReadNotifications && (
              <Button variant="ghost" size="sm" onClick={() => onNavigateView("notifications")}>
                {t("notificationsShortcut")}
              </Button>
            )
          }
        />
        {loading ? (
          <SkeletonLines rows={2} label={t("loadingMetrics")} />
        ) : unreadNotifs.length === 0 ? (
          <EmptyState
            icon="checkCircle"
            title={t("myWorkNoUnread")}
            description={t("myWorkNoUnreadDesc")}
          />
        ) : (
          <ul className="sf-ed-list">
            {unreadNotifs.map((n) => (
              <li key={n.id} className="sf-ed-row sf-ed-row-unread">
                <div className="sf-ed-row-main">
                  <div className="sf-attention-header">
                    <StatusBadge tone="info" dot={false}>
                      {notificationEventLabel(n.eventType)}
                    </StatusBadge>
                    <span className="sf-attention-category">{n.subject}</span>
                  </div>
                  <div className="sf-attention-detail">{n.body}</div>
                  {n.createdAt && (
                    <div className="sf-attention-detail sf-num">
                      {formatTenantDisplayDateTime(n.createdAt)}
                    </div>
                  )}
                </div>
                <div className="sf-ed-row-action">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void handleQuickMarkRead(n.id)}
                  >
                    {t("markReadShort")}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </section>
  );
}
