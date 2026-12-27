import { useCallback, useEffect, useState } from "react";
import type {
  NotificationDeliveryDTO,
  PhotoProductionJobDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import { useI18n } from "../i18n";
import { formatTenantDisplayDateTime } from "../utils/dates";

interface MyWorkHomePageProps {
  client: StudioFlowClient;
  permissions: string[];
  onNavigateView: (view: string) => void;
}

export function MyWorkHomePage({
  client,
  permissions,
  onNavigateView,
}: MyWorkHomePageProps) {
  const { t, statusLabel } = useI18n();
  const canReadProduction = permissions.includes("photo.production:read");
  const canReadBookings = permissions.includes("studio.service_booking:read");
  const canReadNotifications = permissions.includes("notification:read");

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
        bookingsRes.items.filter((b) => b.status === "confirmed" || b.status === "in_production"),
      );
      setUnreadNotifs(notifRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách công việc hôm nay.");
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

  return (
    <section className="sf-stack" data-testid="my-work-home-page">
      <div className="sf-card">
        <div className="sf-card-header">
          <div>
            <h2>{t("myWorkTitle")}</h2>
            <p className="sf-muted">{t("myWorkSubtitle")}</p>
          </div>
          <button type="button" onClick={() => void loadWork()} disabled={loading}>
            {t("refresh")}
          </button>
        </div>

        {error && <div className="sf-alert">{error}</div>}

        <div className="sf-quick-actions" data-testid="my-work-quick-actions">
          {canReadBookings && (
            <button type="button" onClick={() => onNavigateView("service_bookings")}>
              {t("hubBookings")}
            </button>
          )}
          {canReadProduction && (
            <button type="button" onClick={() => onNavigateView("production")}>
              {t("qaProduction")}
            </button>
          )}
          {permissions.includes("photo.album:read") && (
            <button type="button" onClick={() => onNavigateView("photos")}>
              {t("qaPhotoDelivery")}
            </button>
          )}
          {permissions.includes("rental.customer:read") && (
            <button type="button" onClick={() => onNavigateView("customers")}>
              {t("hubCustomers")}
            </button>
          )}
        </div>
      </div>

      <div className="sf-two-col">
        <div className="sf-card" data-testid="my-work-shoots-card">
          <h3>
            {t("myWorkUpcomingShoots")} ({upcomingBookings.length})
          </h3>
          {loading ? (
            <p className="sf-muted">{t("loadingMetrics")}</p>
          ) : upcomingBookings.length === 0 ? (
            <p className="sf-muted">{t("myWorkNoShoots")}</p>
          ) : (
            <ul className="sf-list">
              {upcomingBookings.slice(0, 6).map((b) => {
                const currentSession = b.sessions.find((s) => s.isCurrent);
                return (
                  <li key={b.id} className="sf-work-row">
                    <div>
                      <strong>{b.bookingCode}</strong> — {b.customerName}
                      <div className="sf-muted">
                        <span className="sf-badge">{statusLabel(b.status)}</span>
                        {currentSession && (
                          <> · {formatTenantDisplayDateTime(currentSession.studioBooking.startsAt)}</>
                        )}
                      </div>
                    </div>
                    <button type="button" onClick={() => onNavigateView("service_bookings")}>
                      {t("openWorkflow")}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="sf-card" data-testid="my-work-jobs-card">
          <h3>
            {t("myWorkOpenJobs")} ({jobs.length})
          </h3>
          {loading ? (
            <p className="sf-muted">{t("loadingMetrics")}</p>
          ) : jobs.length === 0 ? (
            <p className="sf-muted">{t("myWorkNoJobs")}</p>
          ) : (
            <ul className="sf-list">
              {jobs.map((job) => {
                const pendingTasks = job.tasks.filter((tk) => tk.status !== "done").length;
                return (
                  <li key={job.id} className="sf-work-row">
                    <div>
                      <strong>{job.serviceBookingCode}</strong> — {job.customerName}
                      <div className="sf-muted">
                        <span className="sf-badge">{statusLabel(job.status)}</span> ·{" "}
                        {job.editedPhotosCompletedCount}/{job.requiredEditedPhotosCount} ·{" "}
                        {pendingTasks} việc còn lại
                      </div>
                    </div>
                    <button type="button" onClick={() => onNavigateView("production")}>
                      {t("openWorkflow")}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      <div className="sf-card">
        <h3>
          {t("myWorkUnreadNotifs")} ({unreadNotifs.length})
        </h3>
        {loading ? (
          <p className="sf-muted">{t("loadingMetrics")}</p>
        ) : unreadNotifs.length === 0 ? (
          <p className="sf-muted">{t("myWorkNoUnread")}</p>
        ) : (
          <ul className="sf-list">
            {unreadNotifs.map((n) => (
              <li key={n.id} className="sf-work-row">
                <div>
                  <strong>{n.subject}</strong>
                  <div className="sf-muted">{n.body}</div>
                </div>
                <button type="button" onClick={() => void handleQuickMarkRead(n.id)}>
                  {t("markRead")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
