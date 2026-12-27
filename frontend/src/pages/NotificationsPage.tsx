import { useCallback, useEffect, useState } from "react";
import type {
  NotificationDeliveryDTO,
  NotificationOutboxEventDTO,
  NotificationPreferenceDTO,
  StudioFlowClient,
} from "../api/client";
import { useI18n } from "../i18n";
import { formatTenantDisplayDateTime } from "../utils/dates";

interface NotificationsPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

const EVENT_LABELS: Record<string, string> = {
  studio_booking_confirmed: "Studio Booking Confirmed",
  studio_booking_rescheduled: "Studio Booking Rescheduled",
  studio_booking_cancelled: "Studio Booking Cancelled",
  photo_production_ready_for_delivery: "Photo Production Ready for Delivery",
  photo_album_access_link_issued: "Album Access Link Issued",
  photo_album_access_expiring: "Album Access Approaching Expiry",
  photo_delivery_completed: "Photo Delivery Completed",
  rental_return_overdue: "Overdue Rental Return (Operational Reminder)",
};

export function NotificationsPage({ client, permissions }: NotificationsPageProps) {
  const { t, statusLabel } = useI18n();
  const canManage = permissions.includes("notification:manage");

  const [inAppItems, setInAppItems] = useState<NotificationDeliveryDTO[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);

  const [preferences, setPreferences] = useState<NotificationPreferenceDTO[]>([]);
  const [outboxItems, setOutboxItems] = useState<NotificationOutboxEventDTO[]>([]);
  const [deliveryHistory, setDeliveryHistory] = useState<NotificationDeliveryDTO[]>([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const feed = await client.listInAppNotifications({ unreadOnly, limit: 50 });
      setInAppItems(feed.items);
      setUnreadCount(feed.unreadCount);

      if (canManage) {
        const [prefs, outbox, deliveries] = await Promise.all([
          client.getNotificationPreferences(),
          client.listNotificationOutbox({ limit: 50 }),
          client.listNotificationDeliveries({ limit: 50 }),
        ]);
        setPreferences(prefs);
        setOutboxItems(outbox.items);
        setDeliveryHistory(deliveries.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load notifications.");
    } finally {
      setLoading(false);
    }
  }, [client, canManage, unreadOnly]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleMarkRead(deliveryId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await client.markNotificationRead(deliveryId);
      await loadData();
      setNotice("Notification marked as read.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to mark notification read.");
    } finally {
      setBusy(false);
    }
  }

  async function handleProcessOutbox() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await client.processNotificationOutbox(50);
      await loadData();
      setNotice(
        `Processed outbox batch: claimed=${res.claimed}, processed=${res.processed}, retried=${res.retried}, deadLettered=${res.deadLettered}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to process notification outbox.");
    } finally {
      setBusy(false);
    }
  }

  async function handleScanReminders() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await client.scanOperationalReminders(48);
      await loadData();
      setNotice(
        `Operational reminder scan complete: ${res.enqueuedExpiringAlbumLinks} expiring album link(s), ${res.enqueuedOverdueRentals} overdue rental return(s).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to scan operational reminders.");
    } finally {
      setBusy(false);
    }
  }

  async function handleTogglePreference(
    eventType: NotificationPreferenceDTO["eventType"],
    field: "inAppEnabled" | "emailEnabled",
  ) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = preferences.map((p) =>
        p.eventType === eventType ? { ...p, [field]: !p[field] } : p,
      );
      const saved = await client.updateNotificationPreferences(
        updated.map((p) => ({
          eventType: p.eventType,
          inAppEnabled: p.inAppEnabled,
          emailEnabled: p.emailEnabled,
        })),
      );
      setPreferences(saved);
      setNotice(`Notification preference updated for ${EVENT_LABELS[eventType] ?? eventType}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update notification preferences.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResend(eventId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await client.resendNotificationOutboxEvent(eventId);
      await loadData();
      setNotice("Outbox event queued for resend.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to requeue notification event.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="sf-stack" data-testid="notifications-page">
      <div className="sf-card">
        <h2>{t("notifTitle")}</h2>
        <p className="sf-muted">{t("notifSubtitle")}</p>

        {error && <div className="sf-alert">{error}</div>}
        {notice && (
          <div className="sf-notice" data-testid="notifications-notice">
            {notice}
          </div>
        )}

        <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap", marginTop: "0.75rem" }}>
          <span className="sf-badge" data-testid="notifications-unread-badge">
            {t("unreadCountLabel")}: {unreadCount}
          </span>
          <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => setUnreadOnly(e.target.checked)}
            />
            {t("unreadOnly")}
          </label>
          <button type="button" onClick={() => void loadData()} disabled={loading || busy}>
            {t("refresh")}
          </button>
          {canManage && (
            <>
              <button
                type="button"
                data-testid="process-outbox-btn"
                onClick={() => void handleProcessOutbox()}
                disabled={busy}
              >
                {t("processOutboxNow")}
              </button>
              <button
                type="button"
                data-testid="scan-reminders-btn"
                onClick={() => void handleScanReminders()}
                disabled={busy}
              >
                {t("scanReminders")}
              </button>
            </>
          )}
        </div>
      </div>

      <div className="sf-card">
        <h3>{t("inAppFeedTitle")}</h3>
        {loading ? (
          <p>{t("loadingMetrics")}</p>
        ) : inAppItems.length === 0 ? (
          <p className="sf-muted">{t("noNotifsYet")}</p>
        ) : (
          <div className="sf-stack">
            {inAppItems.map((item) => (
              <div
                key={item.id}
                className="sf-card"
                data-testid={`notification-item-${item.id}`}
                style={{
                  borderLeft: item.isRead ? "4px solid #cbd5e1" : "4px solid var(--sf-primary)",
                }}
              >
                <div
                  className="sf-row"
                  style={{ justifyContent: "space-between", alignItems: "center" }}
                >
                  <strong>{item.subject}</strong>
                  <span className="sf-badge">
                    {statusLabel(item.isRead ? "read" : "unread")}
                  </span>
                </div>
                <p style={{ margin: "0.4rem 0" }}>{item.body}</p>
                <div
                  className="sf-row"
                  style={{ justifyContent: "space-between", fontSize: "0.85rem" }}
                >
                  <span className="sf-muted">
                    {EVENT_LABELS[item.eventType] ?? item.eventType} ·{" "}
                    {formatTenantDisplayDateTime(item.createdAt)}
                  </span>
                  {!item.isRead && (
                    <button
                      type="button"
                      data-testid={`mark-read-btn-${item.id}`}
                      onClick={() => void handleMarkRead(item.id)}
                      disabled={busy}
                    >
                      {t("markRead")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {canManage && (
        <>
          <div className="sf-card" data-testid="notification-preferences-panel">
            <h3>{t("notifPrefsTitle")}</h3>
            <div className="sf-table-wrap">
            <table className="sf-table">
              <thead>
                <tr>
                  <th>Operational Event</th>
                  <th>In-App</th>
                  <th>Mock Email (Simulated)</th>
                </tr>
              </thead>
              <tbody>
                {preferences.map((pref) => (
                  <tr key={pref.eventType}>
                    <td>{EVENT_LABELS[pref.eventType] ?? pref.eventType}</td>
                    <td>
                      <input
                        type="checkbox"
                        checked={pref.inAppEnabled}
                        data-testid={`pref-inapp-${pref.eventType}`}
                        onChange={() => void handleTogglePreference(pref.eventType, "inAppEnabled")}
                        disabled={busy}
                      />
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={pref.emailEnabled}
                        data-testid={`pref-email-${pref.eventType}`}
                        onChange={() => void handleTogglePreference(pref.eventType, "emailEnabled")}
                        disabled={busy}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </div>

          <div className="sf-card" data-testid="notification-outbox-panel">
            <h3>{t("notifOutboxTitle")}</h3>
            {outboxItems.length === 0 ? (
              <p className="sf-muted">—</p>
            ) : (
              <div className="sf-table-wrap">
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Status</th>
                    <th>Attempts</th>
                    <th>Last Error</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {outboxItems.map((ev) => (
                    <tr key={ev.id}>
                      <td>{EVENT_LABELS[ev.eventType] ?? ev.eventType}</td>
                      <td>
                        <span className="sf-badge">{statusLabel(ev.status)}</span>
                      </td>
                      <td>
                        {ev.attemptCount}/{ev.maxAttempts}
                      </td>
                      <td>{ev.lastError ?? "-"}</td>
                      <td>
                        {(ev.status === "dead_letter" || ev.status === "failed_retryable") && (
                          <button
                            type="button"
                            onClick={() => void handleResend(ev.id)}
                            disabled={busy}
                          >
                            Retry / Resend
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            )}

            {deliveryHistory.length > 0 && (
              <div style={{ marginTop: "1rem" }}>
                <h4>Recent Channel Deliveries ({deliveryHistory.length})</h4>
                <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>Channel</th>
                      <th>Provider</th>
                      <th>Status</th>
                      <th>Subject</th>
                    </tr>
                  </thead>
                  <tbody>
                    {deliveryHistory.slice(0, 15).map((d) => (
                      <tr key={d.id}>
                        <td>{d.channel}</td>
                        <td>{d.providerName}</td>
                        <td>{statusLabel(d.status)}</td>
                        <td>{d.subject}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
