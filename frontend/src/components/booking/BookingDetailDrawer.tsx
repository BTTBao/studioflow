import { useCallback, useEffect, useRef, useState } from "react";
import type {
  BookingJourneyAccessOverviewDTO,
  CreatedJourneyAccessGrantDTO,
  ServiceBookingDTO,
  ServiceBookingSessionDTO,
  StudioFlowClient,
} from "../../api/client";
import { useI18n } from "../../i18n";
import {
  formatTenantDisplayDateTime,
  formatTenantShortDate,
  formatTenantTimeRange,
} from "../../utils/dates";
import { SfIcon } from "../ui/Icons";
import { AlertBanner, Button, StatusBadge, statusTone } from "../ui/Primitives";

interface BookingDetailDrawerProps {
  client?: StudioFlowClient;
  booking: ServiceBookingDTO;
  conflicts: string[];
  rentalNotice: string | null;
  canManage: boolean;
  canConfirm: boolean;
  canManageProduction: boolean;
  canReadJourney?: boolean;
  canManageJourney?: boolean;
  busyId: string | null;
  onClose: () => void;
  onConfirm: (booking: ServiceBookingDTO) => void;
  onReschedule: (booking: ServiceBookingDTO, session: ServiceBookingSessionDTO) => void;
  onCompleteSession: (booking: ServiceBookingDTO, studioBookingId: string) => void;
  onStartProduction?: (bookingId: string) => void;
  onCancel: (booking: ServiceBookingDTO) => void;
  returnFocusTo?: HTMLElement | null;
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function BookingDetailDrawer({
  client,
  booking,
  conflicts,
  rentalNotice,
  canManage,
  canConfirm,
  canManageProduction,
  canReadJourney = false,
  canManageJourney = false,
  busyId,
  onClose,
  onConfirm,
  onReschedule,
  onCompleteSession,
  onStartProduction,
  onCancel,
  returnFocusTo,
}: BookingDetailDrawerProps) {
  const { locale, t, statusLabel, resourceTypeLabel } = useI18n();
  const panelRef = useRef<HTMLElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);

  const [journeyOverview, setJourneyOverview] =
    useState<BookingJourneyAccessOverviewDTO | null>(null);
  const [journeyLoading, setJourneyLoading] = useState(false);
  const [journeyBusy, setJourneyBusy] = useState<string | null>(null);
  const [journeyError, setJourneyError] = useState<string | null>(null);
  const [latestIssuedLink, setLatestIssuedLink] =
    useState<CreatedJourneyAccessGrantDTO | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [expiresInDays, setExpiresInDays] = useState(30);
  const [prepDraft, setPrepDraft] = useState("");
  const [prepSavedNotice, setPrepSavedNotice] = useState(false);

  const loadJourneyAccess = useCallback(async () => {
    if (!client || !canReadJourney) return;
    setJourneyLoading(true);
    setJourneyError(null);
    try {
      const data = await client.getBookingJourneyAccess(booking.id);
      setJourneyOverview(data);
      setPrepDraft(data.customerPreparationNotes ?? "");
    } catch (err) {
      setJourneyError(
        err instanceof Error
          ? err.message
          : "Không thể tải thông tin liên kết Cổng khách hàng.",
      );
    } finally {
      setJourneyLoading(false);
    }
  }, [booking.id, canReadJourney, client]);

  useEffect(() => {
    setLatestIssuedLink(null);
    setCopiedLink(false);
    setPrepSavedNotice(false);
    void loadJourneyAccess();
  }, [loadJourneyAccess]);

  async function handleIssueJourneyLink() {
    if (!client || !canManageJourney) return;
    setJourneyBusy("create");
    setJourneyError(null);
    try {
      const created = await client.createBookingJourneyAccess(booking.id, {
        expiresInDays,
        replaceActive: false,
      });
      setLatestIssuedLink(created);
      setCopiedLink(false);
      await loadJourneyAccess();
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể tạo liên kết Cổng khách hàng.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleReplaceJourneyLink(grantId: string) {
    if (!client || !canManageJourney) return;
    setJourneyBusy(`replace-${grantId}`);
    setJourneyError(null);
    try {
      const created = await client.replaceBookingJourneyAccess(booking.id, grantId, {
        expiresInDays,
      });
      setLatestIssuedLink(created);
      setCopiedLink(false);
      await loadJourneyAccess();
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể cấp lại liên kết thay thế.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleRevokeJourneyLink(grantId: string) {
    if (!client || !canManageJourney) return;
    setJourneyBusy(`revoke-${grantId}`);
    setJourneyError(null);
    try {
      await client.revokeBookingJourneyAccess(booking.id, grantId);
      if (latestIssuedLink?.grant.id === grantId) {
        setLatestIssuedLink(null);
      }
      await loadJourneyAccess();
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể thu hồi liên kết truy cập.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleAuthorizeJourneyAlbum(grantId: string) {
    if (!client || !canManageJourney) return;
    setJourneyBusy(`auth-alb-${grantId}`);
    setJourneyError(null);
    try {
      await client.authorizeJourneyAlbumAccess(booking.id, grantId, { allowDownload: true });
      await loadJourneyAccess();
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể cấp quyền xem bộ ảnh cho liên kết này.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleRevokeJourneyAlbum(grantId: string) {
    if (!client || !canManageJourney) return;
    setJourneyBusy(`rev-alb-${grantId}`);
    setJourneyError(null);
    try {
      await client.revokeJourneyAlbumAccess(booking.id, grantId);
      await loadJourneyAccess();
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể thu hồi quyền xem bộ ảnh.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleSavePrepNotes() {
    if (!client || !canManage) return;
    setJourneyBusy("prep");
    setJourneyError(null);
    setPrepSavedNotice(false);
    try {
      const updated = await client.updateBookingCustomerPreparation(
        booking.id,
        prepDraft.trim() || null,
      );
      setJourneyOverview(updated);
      setPrepDraft(updated.customerPreparationNotes ?? "");
      setPrepSavedNotice(true);
      window.setTimeout(() => setPrepSavedNotice(false), 2500);
    } catch (err) {
      setJourneyError(
        err instanceof Error ? err.message : "Không thể lưu hướng dẫn chuẩn bị cho khách.",
      );
    } finally {
      setJourneyBusy(null);
    }
  }

  async function handleCopyPortalUrl(portalPath: string) {
    const fullUrl = `${window.location.origin}${portalPath}`;
    try {
      await navigator.clipboard.writeText(fullUrl);
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2500);
    } catch {
      setCopiedLink(false);
    }
  }

  // Focus management, Tab focus-trap, Escape-to-close, body scroll lock, and return focus
  useEffect(() => {
    const previousFocused = returnFocusTo ?? (document.activeElement as HTMLElement | null);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    closeBtnRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key === "Tab" && panelRef.current) {
        const focusables = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
        ).filter((el) => el.offsetParent !== null);
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = prevOverflow;
      if (previousFocused && typeof previousFocused.focus === "function" && previousFocused.isConnected) {
        previousFocused.focus();
      }
    };
  }, [onClose, returnFocusTo]);

  const currentSessions = booking.sessions.filter((s) => s.isCurrent);
  const hasCompletedSession = currentSessions.some(
    (s) => s.studioBooking.status === "completed",
  );
  const isConfirming = busyId === `confirm-${booking.id}`;

  return (
    <div
      className="sf-sheet-backdrop"
      data-testid="booking-detail-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        ref={panelRef}
        className="sf-sheet-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="booking-drawer-title"
        data-testid="booking-detail-drawer"
      >
        <div className="sf-sheet-header">
          <div className="sf-sheet-title-group">
            <div className="sf-schedule-title-line">
              <h3 id="booking-drawer-title">{booking.customerName}</h3>
              <StatusBadge tone={statusTone(booking.status)}>
                {statusLabel(booking.status)}
              </StatusBadge>
            </div>
            <span className="sf-schedule-code" translate="no">
              {booking.bookingCode}
            </span>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="sf-drawer-close-btn"
            data-testid="booking-drawer-close"
            aria-label={locale === "vi" ? "Đóng chi tiết lịch chụp" : "Close booking details"}
            onClick={onClose}
          >
            <SfIcon name="close" size={18} />
          </button>
        </div>

        <div className="sf-sheet-body">
          {/* Real Backend Conflict Alert */}
          {conflicts.length > 0 && (
            <AlertBanner
              tone="danger"
              testId="drawer-conflict-alert"
              message={
                locale === "vi"
                  ? `Cảnh báo xung đột tài nguyên: ${conflicts.join(" · ")}. Nên đổi giờ hoặc phân công lại phòng/ekip.`
                  : `Resource conflict warning: ${conflicts.join(" · ")}. Consider rescheduling or reassigning.`
              }
            />
          )}

          {/* Sessions, Date/Time & Assigned Resources/Staff */}
          <div className="sf-sheet-section">
            <h4 className="sf-sheet-section-title">
              {locale === "vi" ? "Lịch chụp & phân công phòng / ekip" : "Sessions, Rooms & Staff"}
            </h4>
            <div className="sf-stack" style={{ gap: "0.65rem" }}>
              {currentSessions.map((s) => {
                const sb = s.studioBooking;
                const isCompleting = busyId === `complete-${sb.id}`;
                return (
                  <div key={s.id} className="sf-sheet-session-card">
                    <div
                      className="sf-row"
                      style={{ justifyContent: "space-between", alignItems: "center" }}
                    >
                      <span className="sf-time-chip">
                        <SfIcon name="clock" size={14} />
                        <span>
                          S{s.sessionSequence} · {formatTenantShortDate(sb.startsAt)}{" "}
                          {formatTenantTimeRange(sb.startsAt, sb.endsAt)}
                        </span>
                      </span>
                      <StatusBadge tone={statusTone(sb.status)} dot={false}>
                        {statusLabel(sb.status)}
                      </StatusBadge>
                    </div>

                    {sb.assignments.length > 0 ? (
                      <div className="sf-sheet-crew-chips">
                        {sb.assignments.map((a) => (
                          <span key={a.id} className="sf-sheet-crew-pill">
                            <span className="sf-sheet-crew-type">
                              {resourceTypeLabel(a.resourceType)}
                            </span>
                            <span>{a.resourceName}</span>
                            <span className="sf-muted" translate="no">
                              ({a.resourceCode})
                            </span>
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                        {locale === "vi"
                          ? "Chưa phân công phòng chụp hoặc ekip."
                          : "No studio room or crew assigned yet."}
                      </span>
                    )}

                    {sb.notes && (
                      <p className="sf-sheet-note">
                        <span className="sf-muted">
                          {locale === "vi" ? "Ghi chú buổi chụp:" : "Session note:"}
                        </span>{" "}
                        {sb.notes}
                      </p>
                    )}

                    {(sb.status === "confirmed" && (canConfirm || canManage)) && (
                      <div className="sf-row" style={{ gap: "0.45rem", marginTop: "0.2rem" }}>
                        {canConfirm && (
                          <Button
                            variant="secondary"
                            size="sm"
                            data-testid={`drawer-reschedule-${booking.bookingCode}`}
                            disabled={busyId !== null}
                            onClick={() => onReschedule(booking, s)}
                          >
                            {locale === "vi" ? "Đổi giờ" : "Reschedule"}
                          </Button>
                        )}
                        {canManage && (
                          <Button
                            variant="secondary"
                            size="sm"
                            icon="checkCircle"
                            data-testid={`drawer-complete-${booking.bookingCode}`}
                            disabled={isCompleting || busyId !== null}
                            onClick={() => onCompleteSession(booking, sb.id)}
                          >
                            {isCompleting
                              ? locale === "vi"
                                ? "Đang hoàn thành…"
                                : "Completing…"
                              : locale === "vi"
                                ? "Hoàn thành buổi chụp"
                                : "Complete Session"}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Service Package & Operational Metadata */}
          <div className="sf-sheet-section">
            <h4 className="sf-sheet-section-title">
              {locale === "vi" ? "Gói dịch vụ & trạng thái" : "Service Package & Status"}
            </h4>
            <dl className="sf-sheet-dl">
              <div>
                <dt>{locale === "vi" ? "Gói dịch vụ" : "Package"}</dt>
                <dd>
                  {booking.packageSnapshot.packageName} (v{booking.packageSnapshot.versionNumber})
                </dd>
              </div>
              <div>
                <dt>{locale === "vi" ? "Giá tham khảo" : "Reference Price"}</dt>
                <dd className="sf-num">
                  {(booking.packageSnapshot.referencePriceVnd ?? 0).toLocaleString("vi-VN")} VND
                </dd>
              </div>
              <div>
                <dt>{locale === "vi" ? "Vận hành" : "Operational"}</dt>
                <dd>{statusLabel(booking.operationalCompletionStatus)}</dd>
              </div>
              <div>
                <dt>{locale === "vi" ? "Thanh toán" : "Settlement"}</dt>
                <dd>{statusLabel(booking.financialSettlementStatus)}</dd>
              </div>
              <div>
                <dt>{locale === "vi" ? "Tạo lúc" : "Created"}</dt>
                <dd className="sf-num">{formatTenantDisplayDateTime(booking.createdAt)}</dd>
              </div>
            </dl>
            {rentalNotice && (
              <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                {rentalNotice}
              </p>
            )}
          </div>

          {/* Notes & Cancellation Reason */}
          {(booking.notes || booking.cancellationReason) && (
            <div className="sf-sheet-section">
              <h4 className="sf-sheet-section-title">
                {locale === "vi" ? "Ghi chú nội bộ (chỉ nhân sự thấy)" : "Internal Notes"}
              </h4>
              {booking.notes && <p className="sf-sheet-note">{booking.notes}</p>}
              {booking.cancellationReason && (
                <p className="sf-sheet-note sf-sheet-note-danger">
                  <strong>{locale === "vi" ? "Lý do hủy:" : "Cancellation reason:"}</strong>{" "}
                  {booking.cancellationReason}
                </p>
              )}
            </div>
          )}

          {/* Customer Journey Portal Access & Customer Preparation (Batch C3) */}
          {client && canReadJourney && (
            <div className="sf-sheet-section" data-testid="drawer-journey-access-section">
              <h4 className="sf-sheet-section-title">
                {locale === "vi"
                  ? "Cổng hành trình khách hàng"
                  : "Customer Journey Portal Access"}
              </h4>

              {journeyError && <AlertBanner tone="danger" message={journeyError} />}

              {canManageJourney && (
                <div className="sf-row" style={{ gap: "0.5rem", alignItems: "center" }}>
                  <label
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "0.4rem",
                      fontSize: "var(--sf-text-xs)",
                    }}
                  >
                    <span>{locale === "vi" ? "Hiệu lực:" : "Expiry:"}</span>
                    <select
                      aria-label={locale === "vi" ? "Thời hạn liên kết" : "Link expiry"}
                      value={expiresInDays}
                      onChange={(e) => setExpiresInDays(Number(e.target.value))}
                      style={{ minHeight: "34px", padding: "0.25rem 0.5rem" }}
                    >
                      <option value={7}>7 ngày</option>
                      <option value={14}>14 ngày</option>
                      <option value={30}>30 ngày</option>
                      <option value={60}>60 ngày</option>
                      <option value={90}>90 ngày</option>
                    </select>
                  </label>
                  <Button
                    variant="primary"
                    size="sm"
                    data-testid="journey-issue-link-btn"
                    disabled={journeyBusy !== null}
                    onClick={() => void handleIssueJourneyLink()}
                  >
                    {journeyBusy === "create"
                      ? locale === "vi"
                        ? "Đang tạo…"
                        : "Creating…"
                      : locale === "vi"
                        ? "Tạo liên kết khách hàng"
                        : "Create Customer Link"}
                  </Button>
                </div>
              )}

              {latestIssuedLink && (
                <div
                  className="sf-sheet-session-card"
                  data-testid="journey-issued-link-box"
                  style={{ borderColor: "var(--sf-primary)" }}
                >
                  <span style={{ fontSize: "var(--sf-text-xs)", fontWeight: 600 }}>
                    {locale === "vi"
                      ? "Liên kết mới tạo (chỉ hiển thị một lần — hãy sao chép gửi khách):"
                      : "Newly issued link (shown once — copy to share):"}
                  </span>
                  <code
                    data-testid="journey-issued-portal-path"
                    style={{
                      fontSize: "0.76rem",
                      wordBreak: "break-all",
                      padding: "0.45rem 0.55rem",
                      background: "var(--sf-surface-elevated)",
                      borderRadius: "6px",
                      border: "1px solid var(--sf-border)",
                    }}
                  >
                    {`${window.location.origin}${latestIssuedLink.portalPath}`}
                  </code>
                  <div className="sf-row" style={{ gap: "0.45rem" }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      data-testid="journey-copy-link-btn"
                      onClick={() => void handleCopyPortalUrl(latestIssuedLink.portalPath)}
                    >
                      {copiedLink
                        ? locale === "vi"
                          ? "Đã sao chép liên kết"
                          : "Copied"
                        : locale === "vi"
                          ? "Sao chép liên kết"
                          : "Copy Link"}
                    </Button>
                    <a
                      className="sf-btn sf-btn-ghost sf-btn-sm"
                      href={latestIssuedLink.portalPath}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {locale === "vi" ? "Mở thử" : "Open"}
                    </a>
                  </div>
                </div>
              )}

              {journeyLoading ? (
                <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                  {locale === "vi" ? "Đang tải trạng thái liên kết…" : "Loading access links…"}
                </p>
              ) : journeyOverview && journeyOverview.grants.length > 0 ? (
                <div className="sf-stack" style={{ gap: "0.45rem" }}>
                  {journeyOverview.grants.map((g) => (
                    <div
                      key={g.id}
                      className="sf-sheet-session-card"
                      data-testid={`journey-grant-row-${g.id}`}
                    >
                      <div
                        className="sf-row"
                        style={{ justifyContent: "space-between", alignItems: "center" }}
                      >
                        <StatusBadge
                          tone={
                            g.status === "active"
                              ? "success"
                              : g.status === "revoked"
                                ? "danger"
                                : "warning"
                          }
                          data-status={g.status}
                        >
                          {g.status === "active"
                            ? "Đang hoạt động"
                            : g.status === "revoked"
                              ? "Đã thu hồi"
                              : "Đã hết hạn"}
                        </StatusBadge>
                        <span className="sf-muted sf-num" style={{ fontSize: "0.75rem" }}>
                          Hết hạn: {formatTenantDisplayDateTime(g.expiresAt)}
                        </span>
                      </div>
                      <div className="sf-muted sf-num" style={{ fontSize: "0.75rem" }}>
                        {g.lastAccessedAt
                          ? `Khách truy cập gần nhất: ${formatTenantDisplayDateTime(g.lastAccessedAt)}`
                          : "Khách chưa mở liên kết này"}
                        {" · "}
                        {g.albumAccessAuthorized
                          ? "Đã cấp quyền xem bộ ảnh"
                          : "Chưa cấp quyền xem bộ ảnh"}
                      </div>
                      {canManageJourney && g.status === "active" && (
                        <div
                          className="sf-row"
                          style={{ gap: "0.45rem", marginTop: "0.15rem", flexWrap: "wrap" }}
                        >
                          {journeyOverview?.linkedAlbumReadyToAuthorize &&
                            (g.albumAccessAuthorized ? (
                              <Button
                                variant="secondary"
                                size="sm"
                                data-testid={`journey-revoke-album-btn-${g.id}`}
                                disabled={journeyBusy !== null}
                                onClick={() => void handleRevokeJourneyAlbum(g.id)}
                              >
                                {locale === "vi" ? "Đóng quyền bộ ảnh" : "Revoke Album Access"}
                              </Button>
                            ) : (
                              <Button
                                variant="primary"
                                size="sm"
                                data-testid={`journey-authorize-album-btn-${g.id}`}
                                disabled={journeyBusy !== null}
                                onClick={() => void handleAuthorizeJourneyAlbum(g.id)}
                              >
                                {locale === "vi" ? "Mở quyền bộ ảnh" : "Authorize Album"}
                              </Button>
                            ))}
                          <Button
                            variant="secondary"
                            size="sm"
                            data-testid={`journey-replace-btn-${g.id}`}
                            disabled={journeyBusy !== null}
                            onClick={() => void handleReplaceJourneyLink(g.id)}
                          >
                            {locale === "vi" ? "Cấp liên kết thay thế" : "Replace Link"}
                          </Button>
                          <Button
                            variant="danger"
                            size="sm"
                            data-testid={`journey-revoke-btn-${g.id}`}
                            disabled={journeyBusy !== null}
                            onClick={() => void handleRevokeJourneyLink(g.id)}
                          >
                            {locale === "vi" ? "Thu hồi quyền" : "Revoke"}
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)", margin: 0 }}>
                  {locale === "vi"
                    ? "Chưa có liên kết Cổng khách hàng nào cho lịch chụp này."
                    : "No customer journey links issued for this booking yet."}
                </p>
              )}

              {/* Customer-visible Preparation Instructions (distinct from internal notes!) */}
              {canManage && (
                <div
                  className="sf-stack"
                  style={{
                    gap: "0.4rem",
                    marginTop: "0.35rem",
                    paddingTop: "0.65rem",
                    borderTop: "1px solid var(--sf-divider)",
                  }}
                >
                  <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem" }}>
                    <span style={{ fontSize: "var(--sf-text-xs)", fontWeight: 600 }}>
                      {locale === "vi"
                        ? "Hướng dẫn chuẩn bị hiển thị cho khách (công khai trên cổng)"
                        : "Customer-visible preparation instructions"}
                    </span>
                    <textarea
                      rows={2}
                      data-testid="journey-prep-notes-input"
                      value={prepDraft}
                      onChange={(e) => setPrepDraft(e.target.value)}
                      placeholder={
                        locale === "vi"
                          ? "VD: Đến trước 15 phút, mang giày cao gót màu kem và trang phục phụ…"
                          : "e.g. Arrive 15 minutes early, bring neutral shoes…"
                      }
                    />
                  </label>
                  <div className="sf-row" style={{ gap: "0.5rem", alignItems: "center" }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      data-testid="journey-save-prep-btn"
                      disabled={journeyBusy !== null}
                      onClick={() => void handleSavePrepNotes()}
                    >
                      {journeyBusy === "prep"
                        ? locale === "vi"
                          ? "Đang lưu…"
                          : "Saving…"
                        : locale === "vi"
                          ? "Lưu hướng dẫn chuẩn bị"
                          : "Save Preparation Notes"}
                    </Button>
                    {prepSavedNotice && (
                      <span
                        style={{
                          fontSize: "var(--sf-text-xs)",
                          color: "var(--sf-success-fg, #047857)",
                        }}
                      >
                        Đã lưu hướng dẫn
                      </span>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Permitted RBAC Footer Actions */}
        <div className="sf-sheet-footer">
          {booking.status === "draft" && canConfirm && (
            <Button
              variant="primary"
              size="sm"
              data-testid={`drawer-confirm-${booking.bookingCode}`}
              disabled={isConfirming || busyId !== null}
              onClick={() => onConfirm(booking)}
            >
              {isConfirming
                ? locale === "vi"
                  ? "Đang xác nhận…"
                  : "Confirming…"
                : locale === "vi"
                  ? "Xác nhận lịch"
                  : "Confirm Booking"}
            </Button>
          )}
          {(booking.status === "confirmed" || booking.status === "in_production") &&
            hasCompletedSession &&
            canManageProduction &&
            onStartProduction && (
              <Button
                variant="primary"
                size="sm"
                icon="arrowRight"
                data-testid={`drawer-production-${booking.bookingCode}`}
                onClick={() => {
                  onClose();
                  onStartProduction(booking.id);
                }}
              >
                {t("btnStartProduction")}
              </Button>
            )}
          {(booking.status === "draft" || booking.status === "confirmed") && canManage && (
            <Button
              variant="danger"
              size="sm"
              data-testid={`drawer-cancel-${booking.bookingCode}`}
              disabled={busyId !== null}
              onClick={() => onCancel(booking)}
            >
              {locale === "vi" ? "Hủy lịch" : "Cancel Booking"}
            </Button>
          )}
        </div>
      </aside>
    </div>
  );
}
