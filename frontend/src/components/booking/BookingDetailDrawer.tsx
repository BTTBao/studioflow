import { useEffect, useRef } from "react";
import type { ServiceBookingDTO, ServiceBookingSessionDTO } from "../../api/client";
import { useI18n } from "../../i18n";
import {
  formatTenantDisplayDateTime,
  formatTenantShortDate,
  formatTenantTimeRange,
} from "../../utils/dates";
import { SfIcon } from "../ui/Icons";
import { AlertBanner, Button, StatusBadge, statusTone } from "../ui/Primitives";

interface BookingDetailDrawerProps {
  booking: ServiceBookingDTO;
  conflicts: string[];
  rentalNotice: string | null;
  canManage: boolean;
  canConfirm: boolean;
  canManageProduction: boolean;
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
  booking,
  conflicts,
  rentalNotice,
  canManage,
  canConfirm,
  canManageProduction,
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
                {locale === "vi" ? "Ghi chú" : "Notes"}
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
