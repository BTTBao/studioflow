import { useId } from "react";
import type { ServiceBookingStatus } from "../../api/client";
import { useI18n } from "../../i18n";
import {
  DEFAULT_TENANT_TIMEZONE,
  formatTenantTimeRange,
  getTenantLocalDateParts,
} from "../../utils/dates";
import { SfIcon, type SfIconName } from "../ui/Icons";
import type { CalendarEventItem } from "./BookingCalendarPanel";

interface CalendarEventCardProps {
  event: CalendarEventItem;
  topPx: number;
  heightPx: number;
  colIndex: number;
  totalCols: number;
  dayColumnIndex: number; // 0..6 for smart popover flip on Sat/Sun
  isSingleDay: boolean;
  onSelect: (event: CalendarEventItem, triggerEl: HTMLButtonElement) => void;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

export function eventStatusClass(status: ServiceBookingStatus): string {
  switch (status) {
    case "confirmed":
      return "sf-ev-confirmed";
    case "in_production":
      return "sf-ev-production";
    case "completed":
      return "sf-ev-completed";
    case "draft":
      return "sf-ev-draft";
    case "cancelled":
      return "sf-ev-cancelled";
    default:
      return "sf-ev-confirmed";
  }
}

function eventStatusIcon(status: ServiceBookingStatus): SfIconName {
  switch (status) {
    case "completed":
      return "checkCircle";
    case "in_production":
      return "camera";
    case "draft":
      return "clock";
    case "cancelled":
      return "close";
    default:
      return "calendar";
  }
}

export function CalendarEventCard({
  event,
  topPx,
  heightPx,
  colIndex,
  totalCols,
  dayColumnIndex,
  isSingleDay,
  onSelect,
}: CalendarEventCardProps) {
  const { locale, statusLabel } = useI18n();
  const tooltipId = useId();
  const sb = event.session.studioBooking;
  const hasConflict = event.conflicts.length > 0;
  const durationMinutes = Math.max(15, event.endMinutes - event.startMinutes);

  const startParts = getTenantLocalDateParts(new Date(sb.startsAt), DEFAULT_TENANT_TIMEZONE);
  const startLabel = `${pad2(startParts.hour)}:${pad2(startParts.minute)}`;
  const fullRange = formatTenantTimeRange(sb.startsAt, sb.endsAt);

  const isNarrow = !isSingleDay && totalCols >= 2;
  const isVeryNarrow = !isSingleDay && totalCols >= 3;
  const isShort = durationMinutes <= 45 || heightPx < 44;

  const widthPct = 100 / totalCols;
  const leftPct = colIndex * widthPct;
  const gutterPx = isNarrow ? 2 : 4;

  const crewNames = sb.assignments.map((a) => a.resourceName);
  const primaryResource = crewNames[0] ?? "";
  const extraCrewCount = Math.max(0, crewNames.length - 1);
  const crewLine =
    crewNames.length === 0
      ? event.booking.bookingCode
      : extraCrewCount > 0 && !isSingleDay
        ? `${primaryResource} +${extraCrewCount}`
        : crewNames.join(" · ");

  const statusText = statusLabel(event.booking.status);
  const popoverAlignClass = !isSingleDay && dayColumnIndex >= 5 ? " sf-ev-pop-left" : "";

  const ariaSummary = [
    event.booking.customerName,
    fullRange,
    statusText,
    crewNames.length > 0 ? crewNames.join(", ") : event.booking.bookingCode,
    hasConflict
      ? locale === "vi"
        ? `Xung đột: ${event.conflicts.join("; ")}`
        : `Conflict: ${event.conflicts.join("; ")}`
      : "",
  ]
    .filter(Boolean)
    .join(" — ");

  return (
    <div
      className={`sf-cal-ev-slot${popoverAlignClass}`}
      style={{
        top: `${topPx + 1}px`,
        height: `${Math.max(30, heightPx)}px`,
        left: `calc(${leftPct}% + ${gutterPx}px)`,
        width: `calc(${widthPct}% - ${gutterPx * 2}px)`,
      }}
    >
      <button
        type="button"
        data-testid={`cal-event-${event.booking.bookingCode}`}
        data-conflict={hasConflict ? "true" : "false"}
        data-status={event.booking.status}
        data-density={isShort ? "short" : isNarrow ? "narrow" : "standard"}
        aria-label={ariaSummary}
        aria-describedby={tooltipId}
        className={`sf-ev-card ${eventStatusClass(event.booking.status)}${hasConflict ? " is-conflict" : ""}${isShort ? " is-short" : ""}${isNarrow ? " is-narrow" : ""}${isVeryNarrow ? " is-very-narrow" : ""}`}
        onClick={(e) => onSelect(event, e.currentTarget)}
      >
        {isShort ? (
          <div className="sf-ev-short-line">
            <span className="sf-ev-time sf-num">{startLabel}</span>
            <span className="sf-ev-customer-inline">{event.booking.customerName}</span>
            {hasConflict && (
              <span className="sf-ev-conflict-dot" aria-hidden="true">
                !
              </span>
            )}
          </div>
        ) : (
          <>
            <div className="sf-ev-header">
              <span className="sf-ev-time sf-num">{isNarrow ? startLabel : fullRange}</span>
              <span className="sf-ev-indicators">
                {hasConflict ? (
                  <span className="sf-ev-conflict-badge" aria-hidden="true">
                    !
                  </span>
                ) : !isVeryNarrow ? (
                  <SfIcon name={eventStatusIcon(event.booking.status)} size={11} className="sf-ev-status-ico" />
                ) : null}
              </span>
            </div>

            <div className="sf-ev-customer">{event.booking.customerName}</div>

            {!isVeryNarrow && heightPx >= 58 && (
              <div className="sf-ev-meta">{crewLine}</div>
            )}

            {!isNarrow && heightPx >= 82 && (
              <div className="sf-ev-footer">
                {hasConflict ? (
                  <span className="sf-ev-conflict-text">
                    {locale === "vi" ? "Xung đột lịch" : "Conflict"}
                  </span>
                ) : (
                  <span className="sf-ev-status-chip">{statusText}</span>
                )}
              </div>
            )}
          </>
        )}
      </button>

      {/* Accessible Hover / Keyboard-Focus Preview Popover */}
      <div id={tooltipId} role="tooltip" className="sf-ev-popover">
        <div className="sf-ev-pop-head">
          <strong>{event.booking.customerName}</strong>
          <span className="sf-ev-pop-status">{statusText}</span>
        </div>
        <div className="sf-ev-pop-row sf-num">
          <SfIcon name="clock" size={12} />
          <span>{fullRange}</span>
          <span className="sf-ev-pop-code" translate="no">
            {event.booking.bookingCode}
          </span>
        </div>
        {event.booking.packageSnapshot.packageName && (
          <div className="sf-ev-pop-sub">{event.booking.packageSnapshot.packageName}</div>
        )}
        {crewNames.length > 0 && (
          <div className="sf-ev-pop-sub">{crewNames.join(" · ")}</div>
        )}
        {hasConflict && (
          <div className="sf-ev-pop-conflict">
            <SfIcon name="alert" size={12} />
            <span>{event.conflicts[0]}</span>
          </div>
        )}
        <div className="sf-ev-pop-hint">
          {locale === "vi" ? "Nhấn để mở chi tiết & thao tác" : "Click to view details & actions"}
        </div>
      </div>
    </div>
  );
}
