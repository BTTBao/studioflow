import { useMemo } from "react";
import type {
  ServiceBookingDTO,
  ServiceBookingSessionDTO,
  ServiceBookingStatus,
  StudioAvailabilityCalendarDTO,
  StudioResourceDTO,
  StudioResourceType,
} from "../../api/client";
import { useI18n } from "../../i18n";
import {
  DEFAULT_TENANT_TIMEZONE,
  formatTenantTimeRange,
  getTenantLocalDateParts,
} from "../../utils/dates";
import { SfIcon } from "../ui/Icons";
import { AlertBanner, Button, EmptyState, StatusBadge, statusTone } from "../ui/Primitives";
import { CalendarEventCard, eventStatusClass } from "./CalendarEventCard";

export type CalendarViewMode = "week" | "day" | "month";

export interface CalendarDateParts {
  year: number;
  month: number; // 1-12
  day: number; // 1-31
}

export interface CalendarEventItem {
  id: string;
  booking: ServiceBookingDTO;
  session: ServiceBookingSessionDTO;
  dateKey: string;
  startMinutes: number;
  endMinutes: number;
  conflicts: string[];
}

export interface UnavailabilityCalendarItem {
  id: string;
  resourceName: string;
  resourceType: StudioResourceType;
  label: string;
  dateKey: string;
  startMinutes: number;
  endMinutes: number;
  startsAt: string;
  endsAt: string;
  hasConflict: boolean;
}

interface BookingCalendarPanelProps {
  bookings: ServiceBookingDTO[];
  resources: StudioResourceDTO[];
  availability: StudioAvailabilityCalendarDTO | null;
  calendarLoading?: boolean;
  calendarError?: string | null;
  onRetryCalendar?: () => void;
  availabilityLoading: boolean;
  viewMode: CalendarViewMode;
  onViewModeChange: (mode: CalendarViewMode) => void;
  anchorDate: CalendarDateParts;
  onAnchorDateChange: (next: CalendarDateParts) => void;
  resourceTypeFilter: "all" | StudioResourceType;
  onResourceTypeFilterChange: (next: "all" | StudioResourceType) => void;
  resourceIdFilter: string;
  onResourceIdFilterChange: (next: string) => void;
  statusFilter: "all" | ServiceBookingStatus;
  onStatusFilterChange: (next: "all" | ServiceBookingStatus) => void;
  onSelectBooking: (booking: ServiceBookingDTO, triggerEl?: HTMLElement | null) => void;
  onCreateClick?: () => void;
  canManage: boolean;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

export function toDateKey(d: CalendarDateParts): string {
  return `${d.year}-${pad2(d.month)}-${pad2(d.day)}`;
}

export function todayTenantDateParts(): CalendarDateParts {
  const p = getTenantLocalDateParts(new Date(), DEFAULT_TENANT_TIMEZONE);
  return { year: p.year, month: p.month, day: p.day };
}

export function addCalendarDays(d: CalendarDateParts, delta: number): CalendarDateParts {
  const dt = new Date(Date.UTC(d.year, d.month - 1, d.day + delta));
  return {
    year: dt.getUTCFullYear(),
    month: dt.getUTCMonth() + 1,
    day: dt.getUTCDate(),
  };
}

export function addCalendarMonths(d: CalendarDateParts, delta: number): CalendarDateParts {
  const dt = new Date(Date.UTC(d.year, d.month - 1 + delta, 1));
  return {
    year: dt.getUTCFullYear(),
    month: dt.getUTCMonth() + 1,
    day: 1,
  };
}

/** 0 = Monday ... 6 = Sunday */
function mondayIndex(d: CalendarDateParts): number {
  const dow = new Date(Date.UTC(d.year, d.month - 1, d.day)).getUTCDay();
  return (dow + 6) % 7;
}

export function getWeekStartMonday(d: CalendarDateParts): CalendarDateParts {
  return addCalendarDays(d, -mondayIndex(d));
}

export function getCalendarWindowIso(
  viewMode: CalendarViewMode,
  anchor: CalendarDateParts,
): { startsAt: string; endsAt: string } {
  if (viewMode === "day") {
    const end = addCalendarDays(anchor, 1);
    return {
      startsAt: `${toDateKey(anchor)}T00:00:00+07:00`,
      endsAt: `${toDateKey(end)}T00:00:00+07:00`,
    };
  }
  if (viewMode === "month") {
    const firstOfMonth: CalendarDateParts = { year: anchor.year, month: anchor.month, day: 1 };
    const gridStart = getWeekStartMonday(firstOfMonth);
    const gridEnd = addCalendarDays(gridStart, 42);
    return {
      startsAt: `${toDateKey(gridStart)}T00:00:00+07:00`,
      endsAt: `${toDateKey(gridEnd)}T00:00:00+07:00`,
    };
  }
  const weekStart = getWeekStartMonday(anchor);
  const weekEnd = addCalendarDays(weekStart, 7);
  return {
    startsAt: `${toDateKey(weekStart)}T00:00:00+07:00`,
    endsAt: `${toDateKey(weekEnd)}T00:00:00+07:00`,
  };
}

const WEEKDAY_SHORT_VI = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
const WEEKDAY_SHORT_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const WEEKDAY_FULL_VI = [
  "Thứ Hai",
  "Thứ Ba",
  "Thứ Tư",
  "Thứ Năm",
  "Thứ Sáu",
  "Thứ Bảy",
  "Chủ Nhật",
];
const WEEKDAY_FULL_EN = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

const RESOURCE_TYPE_OPTIONS: Array<{
  value: "all" | StudioResourceType;
  labelVi: string;
  labelEn: string;
}> = [
  { value: "all", labelVi: "Tất cả", labelEn: "All" },
  { value: "studio_room", labelVi: "Phòng chụp", labelEn: "Rooms" },
  { value: "photographer", labelVi: "Nhiếp ảnh gia", labelEn: "Photographers" },
  { value: "makeup_artist", labelVi: "Trang điểm", labelEn: "Makeup" },
  { value: "equipment", labelVi: "Thiết bị", labelEn: "Equipment" },
];

const STATUS_SELECT_OPTIONS: Array<{
  value: "all" | ServiceBookingStatus;
  labelVi: string;
  labelEn: string;
}> = [
  { value: "all", labelVi: "Mọi trạng thái", labelEn: "All statuses" },
  { value: "draft", labelVi: "Nháp", labelEn: "Draft" },
  { value: "confirmed", labelVi: "Đã xác nhận", labelEn: "Confirmed" },
  { value: "in_production", labelVi: "Đang xử lý ảnh", labelEn: "In Production" },
  { value: "completed", labelVi: "Hoàn thành", labelEn: "Completed" },
  { value: "cancelled", labelVi: "Đã hủy", labelEn: "Cancelled" },
];

interface PositionedEvent<T> {
  item: T;
  colIndex: number;
  totalCols: number;
}

function layoutOverlappingBlocks<T extends { startMinutes: number; endMinutes: number }>(
  items: T[],
): Array<PositionedEvent<T>> {
  const sorted = [...items].sort(
    (a, b) => a.startMinutes - b.startMinutes || b.endMinutes - a.endMinutes,
  );
  const positioned: Array<PositionedEvent<T>> = [];
  let cluster: Array<{ item: T; col: number }> = [];
  let clusterEnd = -1;

  const flushCluster = () => {
    if (cluster.length === 0) return;
    const totalCols = Math.max(...cluster.map((c) => c.col)) + 1;
    for (const c of cluster) {
      positioned.push({ item: c.item, colIndex: c.col, totalCols });
    }
    cluster = [];
    clusterEnd = -1;
  };

  let colEnds: number[] = [];
  for (const item of sorted) {
    const safeEnd = Math.max(item.endMinutes, item.startMinutes + 30);
    if (cluster.length > 0 && item.startMinutes >= clusterEnd) {
      flushCluster();
      colEnds = [];
    }
    let placedCol = colEnds.findIndex((endMin) => endMin <= item.startMinutes);
    if (placedCol === -1) {
      placedCol = colEnds.length;
      colEnds.push(safeEnd);
    } else {
      colEnds[placedCol] = safeEnd;
    }
    cluster.push({ item, col: placedCol });
    clusterEnd = Math.max(clusterEnd, safeEnd);
  }
  flushCluster();
  return positioned;
}

export function localizeAvailabilityLabel(rawLabel: string, locale: "vi" | "en"): string {
  if (locale === "en") return rawLabel;
  const lower = rawLabel.toLowerCase();
  if (lower.includes("maintenance")) return "Lịch bận (Bảo trì)";
  if (lower.includes("leave")) return "Lịch bận (Nghỉ phép)";
  if (lower.includes("studio_closure")) return "Lịch bận (Đóng cửa studio)";
  if (lower.includes("unavailable")) return "Lịch bận tài nguyên";
  return rawLabel;
}

export function buildBookingConflictMap(
  availability: StudioAvailabilityCalendarDTO | null,
  locale: "vi" | "en" = "vi",
): Map<string, string[]> {
  const map = new Map<string, string[]>();
  if (!availability) return map;
  for (const resAvail of availability.resources) {
    for (const slot of resAvail.slots) {
      if (slot.conflictBookingIds.length === 0) continue;
      const msg = `${resAvail.resource.name}: ${localizeAvailabilityLabel(slot.label, locale)}`;
      for (const conflictId of slot.conflictBookingIds) {
        const list = map.get(conflictId) ?? [];
        if (!list.includes(msg)) list.push(msg);
        map.set(conflictId, list);
      }
      if (slot.kind === "confirmed_booking") {
        const list = map.get(slot.referenceId) ?? [];
        if (!list.includes(msg)) list.push(msg);
        map.set(slot.referenceId, list);
      }
    }
  }
  return map;
}

export function BookingCalendarPanel({
  bookings,
  resources,
  availability,
  calendarLoading = false,
  calendarError = null,
  onRetryCalendar,
  availabilityLoading,
  viewMode,
  onViewModeChange,
  anchorDate,
  onAnchorDateChange,
  resourceTypeFilter,
  onResourceTypeFilterChange,
  resourceIdFilter,
  onResourceIdFilterChange,
  statusFilter,
  onStatusFilterChange,
  onSelectBooking,
  onCreateClick,
  canManage,
}: BookingCalendarPanelProps) {
  const { locale, statusLabel } = useI18n();
  const todayParts = useMemo(() => todayTenantDateParts(), []);
  const todayKey = toDateKey(todayParts);
  const nowParts = useMemo(
    () => getTenantLocalDateParts(new Date(), DEFAULT_TENANT_TIMEZONE),
    [],
  );
  const nowMinutes = nowParts.hour * 60 + nowParts.minute;
  const nowTimeText = `${pad2(nowParts.hour)}:${pad2(nowParts.minute)}`;

  const weekDays = useMemo(() => {
    const mon = getWeekStartMonday(anchorDate);
    return Array.from({ length: 7 }, (_, i) => addCalendarDays(mon, i));
  }, [anchorDate]);

  const monthCells = useMemo(() => {
    const first: CalendarDateParts = { year: anchorDate.year, month: anchorDate.month, day: 1 };
    const start = getWeekStartMonday(first);
    return Array.from({ length: 42 }, (_, i) => addCalendarDays(start, i));
  }, [anchorDate]);

  const conflictMap = useMemo(
    () => buildBookingConflictMap(availability, locale),
    [availability, locale],
  );

  // Real backend unavailability blocks projected into tenant-local calendar days
  const unavailabilityByDate = useMemo(() => {
    const byDate = new Map<string, UnavailabilityCalendarItem[]>();
    if (!availability) return byDate;
    for (const resAvail of availability.resources) {
      if (resourceIdFilter !== "all" && resAvail.resource.id !== resourceIdFilter) continue;
      if (resourceTypeFilter !== "all" && resAvail.resource.resourceType !== resourceTypeFilter) {
        continue;
      }
      for (const slot of resAvail.slots) {
        if (slot.kind !== "unavailability") continue;
        const s = getTenantLocalDateParts(new Date(slot.startsAt), DEFAULT_TENANT_TIMEZONE);
        const e = getTenantLocalDateParts(new Date(slot.endsAt), DEFAULT_TENANT_TIMEZONE);
        const dateKey = `${s.year}-${pad2(s.month)}-${pad2(s.day)}`;
        const startMin = s.hour * 60 + s.minute;
        const sameDay = s.year === e.year && s.month === e.month && s.day === e.day;
        const endMin = sameDay ? Math.max(startMin + 30, e.hour * 60 + e.minute) : 21 * 60;
        const list = byDate.get(dateKey) ?? [];
        list.push({
          id: `${resAvail.resource.id}-${slot.referenceId}`,
          resourceName: resAvail.resource.name,
          resourceType: resAvail.resource.resourceType,
          label: localizeAvailabilityLabel(slot.label, locale),
          dateKey,
          startMinutes: startMin,
          endMinutes: endMin,
          startsAt: slot.startsAt,
          endsAt: slot.endsAt,
          hasConflict: slot.conflictBookingIds.length > 0,
        });
        byDate.set(dateKey, list);
      }
    }
    return byDate;
  }, [availability, locale, resourceIdFilter, resourceTypeFilter]);

  // Project real service booking sessions onto dates
  const eventsByDate = useMemo(() => {
    const byDate = new Map<string, CalendarEventItem[]>();
    for (const b of bookings) {
      const currentSessions = b.sessions.filter((s) => s.isCurrent);
      for (const s of currentSessions) {
        const sb = s.studioBooking;
        if (resourceTypeFilter !== "all") {
          const matchesType = sb.assignments.some((a) => a.resourceType === resourceTypeFilter);
          if (!matchesType) continue;
        }
        if (resourceIdFilter !== "all") {
          const matchesRes = sb.assignments.some((a) => a.resourceId === resourceIdFilter);
          if (!matchesRes) continue;
        }
        const sp = getTenantLocalDateParts(new Date(sb.startsAt), DEFAULT_TENANT_TIMEZONE);
        const ep = getTenantLocalDateParts(new Date(sb.endsAt), DEFAULT_TENANT_TIMEZONE);
        const dateKey = `${sp.year}-${pad2(sp.month)}-${pad2(sp.day)}`;
        const startMin = sp.hour * 60 + sp.minute;
        const sameDay = sp.year === ep.year && sp.month === ep.month && sp.day === ep.day;
        const endMin = sameDay ? Math.max(startMin + 25, ep.hour * 60 + ep.minute) : 22 * 60;
        const conflicts = conflictMap.get(sb.id) ?? [];
        const list = byDate.get(dateKey) ?? [];
        list.push({
          id: `${b.id}-${s.id}`,
          booking: b,
          session: s,
          dateKey,
          startMinutes: startMin,
          endMinutes: endMin,
          conflicts,
        });
        byDate.set(dateKey, list);
      }
    }
    for (const [k, list] of byDate.entries()) {
      list.sort((a, b) => a.startMinutes - b.startMinutes);
      byDate.set(k, list);
    }
    return byDate;
  }, [bookings, conflictMap, resourceIdFilter, resourceTypeFilter]);

  // Summary of conflicts in visible window
  const visibleConflictResources = useMemo(() => {
    if (!availability) return [];
    return availability.resources.filter((r) => r.hasConflicts);
  }, [availability]);

  // Compute grid hours (default 08:00 – 20:00; auto-expand if any event sits outside)
  const { startHour, endHour } = useMemo(() => {
    let minH = 8;
    let maxH = 20;
    const targetDays =
      viewMode === "day" ? [toDateKey(anchorDate)] : weekDays.map((d) => toDateKey(d));
    for (const dk of targetDays) {
      for (const ev of eventsByDate.get(dk) ?? []) {
        minH = Math.min(minH, Math.floor(ev.startMinutes / 60));
        maxH = Math.max(maxH, Math.ceil(ev.endMinutes / 60));
      }
      for (const un of unavailabilityByDate.get(dk) ?? []) {
        minH = Math.min(minH, Math.floor(un.startMinutes / 60));
        maxH = Math.max(maxH, Math.ceil(un.endMinutes / 60));
      }
    }
    return { startHour: Math.max(0, minH), endHour: Math.min(24, Math.max(maxH, minH + 8)) };
  }, [anchorDate, eventsByDate, unavailabilityByDate, viewMode, weekDays]);

  const hours = useMemo(
    () => Array.from({ length: endHour - startHour }, (_, i) => startHour + i),
    [endHour, startHour],
  );
  const HOUR_HEIGHT_PX = 52;
  const gridTotalHeight = hours.length * HOUR_HEIGHT_PX;

  const filteredResourcesForSelect = useMemo(() => {
    if (resourceTypeFilter === "all") return resources;
    return resources.filter((r) => r.resourceType === resourceTypeFilter);
  }, [resources, resourceTypeFilter]);

  const hasActiveFilters =
    resourceTypeFilter !== "all" || resourceIdFilter !== "all" || statusFilter !== "all";

  function handlePrev() {
    if (viewMode === "day") {
      onAnchorDateChange(addCalendarDays(anchorDate, -1));
    } else if (viewMode === "month") {
      onAnchorDateChange(addCalendarMonths(anchorDate, -1));
    } else {
      onAnchorDateChange(addCalendarDays(anchorDate, -7));
    }
  }

  function handleNext() {
    if (viewMode === "day") {
      onAnchorDateChange(addCalendarDays(anchorDate, 1));
    } else if (viewMode === "month") {
      onAnchorDateChange(addCalendarMonths(anchorDate, 1));
    } else {
      onAnchorDateChange(addCalendarDays(anchorDate, 7));
    }
  }

  function handleToday() {
    onAnchorDateChange(todayTenantDateParts());
  }

  const rangeTitle = useMemo(() => {
    if (viewMode === "day") {
      const idx = mondayIndex(anchorDate);
      const dayName = locale === "vi" ? WEEKDAY_FULL_VI[idx] : WEEKDAY_FULL_EN[idx];
      return `${dayName}, ${pad2(anchorDate.day)}/${pad2(anchorDate.month)}/${anchorDate.year}`;
    }
    if (viewMode === "month") {
      return locale === "vi"
        ? `Tháng ${anchorDate.month}, ${anchorDate.year}`
        : new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(
            new Date(Date.UTC(anchorDate.year, anchorDate.month - 1, 1)),
          );
    }
    const first = weekDays[0];
    const last = weekDays[6];
    if (first.year !== last.year) {
      return `${pad2(first.day)}/${pad2(first.month)}/${first.year} – ${pad2(last.day)}/${pad2(last.month)}/${last.year}`;
    }
    return `${pad2(first.day)}.${pad2(first.month)} – ${pad2(last.day)}.${pad2(last.month)}.${last.year}`;
  }, [anchorDate, locale, viewMode, weekDays]);

  const anchorDateKey = toDateKey(anchorDate);
  const mobileAgendaEvents = eventsByDate.get(anchorDateKey) ?? [];
  const mobileAgendaUnavail = unavailabilityByDate.get(anchorDateKey) ?? [];

  function renderTimeGridColumns(days: CalendarDateParts[]) {
    const isSingleDay = days.length === 1;
    const includesToday = days.some((d) => toDateKey(d) === todayKey);
    const showNowBadge =
      includesToday && nowMinutes >= startHour * 60 && nowMinutes <= endHour * 60;
    const nowTopPx = ((nowMinutes - startHour * 60) / 60) * HOUR_HEIGHT_PX;

    return (
      <div
        className={`sf-cal-grid-wrap${isSingleDay ? " sf-cal-grid-day" : ""}`}
        data-testid={isSingleDay ? "booking-calendar-day-grid" : "booking-calendar-week-grid"}
      >
        <div className="sf-cal-body-scroll">
          {/* Sticky Column Headers inside scroll container */}
          <div
            className="sf-cal-header-row sf-cal-header-sticky"
            style={{
              gridTemplateColumns: `58px repeat(${days.length}, minmax(0, 1fr))`,
            }}
          >
            <div className="sf-cal-gutter-head" aria-hidden="true">
              <span className="sf-cal-tz-label">ICT</span>
            </div>
            {days.map((d) => {
              const dk = toDateKey(d);
              const isToday = dk === todayKey;
              const idx = mondayIndex(d);
              const dayShort = locale === "vi" ? WEEKDAY_SHORT_VI[idx] : WEEKDAY_SHORT_EN[idx];
              const dayCount = (eventsByDate.get(dk) ?? []).length;
              return (
                <button
                  key={dk}
                  type="button"
                  className={`sf-cal-day-head${isToday ? " is-today" : ""}`}
                  onClick={() => {
                    onAnchorDateChange(d);
                    if (!isSingleDay) onViewModeChange("day");
                  }}
                  title={
                    locale === "vi"
                      ? `Xem chi tiết ngày ${pad2(d.day)}/${pad2(d.month)} (${dayCount} buổi chụp)`
                      : `View ${pad2(d.day)}/${pad2(d.month)} (${dayCount} session(s))`
                  }
                >
                  <span className="sf-cal-day-pill">
                    <span className="sf-cal-day-weekday">{dayShort}</span>
                    <span className="sf-cal-day-date sf-num">
                      {pad2(d.day)}.{pad2(d.month)}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          {/* Time Grid Body */}
          <div
            className="sf-cal-body-grid"
            style={{
              gridTemplateColumns: `58px repeat(${days.length}, minmax(0, 1fr))`,
              height: `${gridTotalHeight}px`,
            }}
          >
            {/* Hour Gutter + Live Current-Time Pill */}
            <div className="sf-cal-time-gutter" aria-hidden="true">
              {hours.map((h) => (
                <div
                  key={h}
                  className="sf-cal-hour-label sf-num"
                  style={{ height: `${HOUR_HEIGHT_PX}px` }}
                >
                  {pad2(h)}:00
                </div>
              ))}
              {showNowBadge && (
                <span
                  className="sf-cal-now-pill sf-num"
                  style={{ top: `${nowTopPx}px` }}
                >
                  {nowTimeText}
                </span>
              )}
            </div>

            {/* Day Columns */}
            {days.map((d, dayColIdx) => {
              const dk = toDateKey(d);
              const isToday = dk === todayKey;
              const dayEvents = eventsByDate.get(dk) ?? [];
              const dayUnavail = unavailabilityByDate.get(dk) ?? [];
              const positioned = layoutOverlappingBlocks(dayEvents);
              const showNowLine = isToday && showNowBadge;

              return (
                <div
                  key={dk}
                  className={`sf-cal-day-col${isToday ? " is-today" : ""}`}
                  data-date={dk}
                >
                  {hours.map((h) => (
                    <div
                      key={h}
                      className="sf-cal-hour-cell"
                      style={{ height: `${HOUR_HEIGHT_PX}px` }}
                    />
                  ))}

                  {/* Unavailability blocks from backend /api/v1/studio/availability */}
                  {dayUnavail.map((u) => {
                    const topPx = Math.max(
                      0,
                      ((u.startMinutes - startHour * 60) / 60) * HOUR_HEIGHT_PX,
                    );
                    const heightPx = Math.max(
                      24,
                      ((u.endMinutes - u.startMinutes) / 60) * HOUR_HEIGHT_PX,
                    );
                    return (
                      <div
                        key={u.id}
                        className={`sf-cal-unavail-block${u.hasConflict ? " has-conflict" : ""}`}
                        style={{ top: `${topPx + 1}px`, height: `${heightPx - 2}px` }}
                        data-testid={`cal-unavail-${u.id}`}
                        title={`${u.resourceName} — ${u.label}`}
                      >
                        <div className="sf-cal-unavail-title">
                          <SfIcon name="alert" size={11} />
                          <span>{u.resourceName}</span>
                        </div>
                        {heightPx >= 42 && (
                          <div className="sf-cal-unavail-meta">{u.label}</div>
                        )}
                      </div>
                    );
                  })}

                  {/* Live Current-Time Indicator */}
                  {showNowLine && (
                    <div
                      className="sf-cal-now-line"
                      style={{ top: `${nowTopPx}px` }}
                      aria-hidden="true"
                    />
                  )}

                  {/* Real Service Booking Events (Reusable Progressive Event Cards) */}
                  {positioned.map(({ item: ev, colIndex, totalCols }) => {
                    const topPx = Math.max(
                      0,
                      ((ev.startMinutes - startHour * 60) / 60) * HOUR_HEIGHT_PX,
                    );
                    const rawHeight = ((ev.endMinutes - ev.startMinutes) / 60) * HOUR_HEIGHT_PX;
                    const heightPx = Math.max(30, rawHeight - 3);

                    return (
                      <CalendarEventCard
                        key={ev.id}
                        event={ev}
                        topPx={topPx}
                        heightPx={heightPx}
                        colIndex={colIndex}
                        totalCols={totalCols}
                        dayColumnIndex={dayColIdx}
                        isSingleDay={isSingleDay}
                        onSelect={(selected, triggerEl) =>
                          onSelectBooking(selected.booking, triggerEl)
                        }
                      />
                    );
                  })}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="sf-cal-card" data-testid="booking-calendar-panel">
      {/* Unified Single-Row Calendar Toolbar */}
      <div className="sf-cal-toolbar">
        <div className="sf-cal-toolbar-left">
          {canManage && onCreateClick && (
            <Button
              variant="primary"
              size="sm"
              icon="plus"
              data-testid="cal-new-booking-btn"
              onClick={onCreateClick}
            >
              {locale === "vi" ? "Đặt lịch mới" : "New Booking"}
            </Button>
          )}
        </div>

        <div className="sf-cal-toolbar-center">
          <button
            type="button"
            className="sf-cal-nav-arrow"
            data-testid="cal-prev-btn"
            aria-label={locale === "vi" ? "Khoảng thời gian trước" : "Previous period"}
            onClick={handlePrev}
          >
            <SfIcon name="chevronLeft" size={16} />
          </button>
          <h3 className="sf-cal-range-title sf-num" data-testid="cal-range-title">
            {rangeTitle}
          </h3>
          <button
            type="button"
            className="sf-cal-nav-arrow"
            data-testid="cal-next-btn"
            aria-label={locale === "vi" ? "Khoảng thời gian sau" : "Next period"}
            onClick={handleNext}
          >
            <SfIcon name="chevronRight" size={16} />
          </button>
          <button
            type="button"
            className="sf-cal-today-btn"
            data-testid="cal-today-btn"
            onClick={handleToday}
          >
            {locale === "vi" ? "Hôm nay" : "Today"}
          </button>
        </div>

        <div className="sf-cal-toolbar-right">
          <div
            className="sf-segmented sf-cal-view-switch"
            role="group"
            aria-label={locale === "vi" ? "Chế độ xem lịch" : "Calendar view mode"}
          >
            {(
              [
                { id: "week", labelVi: "Tuần", labelEn: "Week" },
                { id: "day", labelVi: "Ngày", labelEn: "Day" },
                { id: "month", labelVi: "Tháng", labelEn: "Month" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                data-testid={`cal-view-${opt.id}`}
                aria-pressed={viewMode === opt.id}
                className={`sf-segmented-btn${viewMode === opt.id ? " active" : ""}`}
                onClick={() => onViewModeChange(opt.id)}
              >
                {locale === "vi" ? opt.labelVi : opt.labelEn}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Cohesive Resource + Status Filter Bar */}
      <div className="sf-cal-filters-bar">
        <div
          className="sf-filter-pills sf-cal-res-pills"
          role="group"
          aria-label={locale === "vi" ? "Lọc theo loại tài nguyên" : "Filter by resource type"}
        >
          {RESOURCE_TYPE_OPTIONS.map((opt) => {
            const active = resourceTypeFilter === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                data-testid={`cal-res-type-${opt.value}`}
                aria-pressed={active}
                className={`sf-filter-pill sf-filter-pill-compact${active ? " active" : ""}`}
                onClick={() => {
                  onResourceTypeFilterChange(opt.value);
                  onResourceIdFilterChange("all");
                }}
              >
                {locale === "vi" ? opt.labelVi : opt.labelEn}
              </button>
            );
          })}
        </div>

        <div className="sf-cal-filters-right">
          {filteredResourcesForSelect.length > 0 && (
            <label className="sf-cal-res-select-wrap">
              <span className="sf-sr-only">
                {locale === "vi" ? "Chọn phòng hoặc nhân sự cụ thể" : "Select specific resource"}
              </span>
              <select
                name="calendarResourceFilter"
                data-testid="cal-resource-select"
                value={resourceIdFilter}
                onChange={(e) => onResourceIdFilterChange(e.target.value)}
              >
                <option value="all">
                  {locale === "vi" ? "Tất cả phòng & ekip" : "All rooms & crew"}
                </option>
                {filteredResourcesForSelect.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.code})
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="sf-cal-res-select-wrap">
            <span className="sf-sr-only">
              {locale === "vi" ? "Lọc lịch theo trạng thái" : "Filter calendar by status"}
            </span>
            <select
              name="calendarStatusFilter"
              data-testid="cal-status-select"
              value={statusFilter}
              onChange={(e) =>
                onStatusFilterChange(e.target.value as "all" | ServiceBookingStatus)
              }
            >
              {STATUS_SELECT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {locale === "vi" ? opt.labelVi : opt.labelEn}
                </option>
              ))}
            </select>
          </label>

          {hasActiveFilters && (
            <button
              type="button"
              className="sf-cal-clear-btn"
              data-testid="cal-clear-filters-btn"
              onClick={() => {
                onResourceTypeFilterChange("all");
                onResourceIdFilterChange("all");
                onStatusFilterChange("all");
              }}
            >
              {locale === "vi" ? "Xóa lọc" : "Reset"}
            </button>
          )}

          {(calendarLoading || availabilityLoading) && (
            <span
              className="sf-muted"
              style={{ fontSize: "var(--sf-text-xs)" }}
              aria-live="polite"
              data-testid="cal-loading-indicator"
            >
              {locale === "vi" ? "Đang tải lịch…" : "Loading schedule…"}
            </span>
          )}
        </div>
      </div>

      {/* Calendar Range Error Banner with Retry */}
      {calendarError && (
        <AlertBanner
          tone="danger"
          testId="cal-range-error"
          message={calendarError}
          action={
            onRetryCalendar ? (
              <Button variant="secondary" size="sm" onClick={onRetryCalendar}>
                {locale === "vi" ? "Thử lại" : "Retry"}
              </Button>
            ) : undefined
          }
        />
      )}

      {/* Slim Real Backend Conflict Strip */}
      {visibleConflictResources.length > 0 && (
        <div
          className="sf-cal-conflict-banner"
          role="status"
          aria-live="polite"
          data-testid="cal-conflict-banner"
        >
          <SfIcon name="alert" size={15} />
          <span>
            {locale === "vi"
              ? `Xung đột lịch bận trên ${visibleConflictResources.map((r) => r.resource.name).join(", ")} — nhấn vào buổi chụp viền đỏ để kiểm tra hoặc đổi giờ.`
              : `Schedule conflict on ${visibleConflictResources.map((r) => r.resource.name).join(", ")} — select highlighted bookings to review or reschedule.`}
          </span>
        </div>
      )}

      {/* Desktop / Tablet Calendar Views (Week / Day / Month) */}
      <div className="sf-cal-desktop-view">
        {viewMode === "week" && renderTimeGridColumns(weekDays)}
        {viewMode === "day" && renderTimeGridColumns([anchorDate])}
        {viewMode === "month" && (
          <div className="sf-cal-month-wrap" data-testid="booking-calendar-month-grid">
            <div className="sf-cal-month-weekdays">
              {(locale === "vi" ? WEEKDAY_SHORT_VI : WEEKDAY_SHORT_EN).map((lbl) => (
                <div key={lbl} className="sf-cal-month-weekday">
                  {lbl}
                </div>
              ))}
            </div>
            <div className="sf-cal-month-grid">
              {monthCells.map((cell) => {
                const dk = toDateKey(cell);
                const isToday = dk === todayKey;
                const isCurrentMonth = cell.month === anchorDate.month;
                const cellEvents = eventsByDate.get(dk) ?? [];
                const cellUnavail = unavailabilityByDate.get(dk) ?? [];
                const visibleSlice = cellEvents.slice(0, 3);
                const overflowCount = cellEvents.length - visibleSlice.length;

                return (
                  <div
                    key={dk}
                    className={`sf-cal-month-cell${isCurrentMonth ? "" : " is-outside"}${isToday ? " is-today" : ""}`}
                    data-date={dk}
                  >
                    <div className="sf-cal-month-cell-head">
                      <button
                        type="button"
                        className={`sf-cal-month-day-btn sf-num${isToday ? " is-today" : ""}`}
                        onClick={() => {
                          onAnchorDateChange(cell);
                          onViewModeChange("day");
                        }}
                      >
                        {cell.day}
                      </button>
                      {cellUnavail.length > 0 && (
                        <span
                          className="sf-cal-month-unavail-dot"
                          title={cellUnavail.map((u) => `${u.resourceName}: ${u.label}`).join("; ")}
                        />
                      )}
                    </div>
                    <div className="sf-cal-month-chips">
                      {visibleSlice.map((ev) => {
                        const sb = ev.session.studioBooking;
                        const hasConflict = ev.conflicts.length > 0;
                        const sp = getTenantLocalDateParts(
                          new Date(sb.startsAt),
                          DEFAULT_TENANT_TIMEZONE,
                        );
                        return (
                          <button
                            key={ev.id}
                            type="button"
                            className={`sf-cal-month-chip ${eventStatusClass(ev.booking.status)}${hasConflict ? " is-conflict" : ""}`}
                            onClick={(e) => onSelectBooking(ev.booking, e.currentTarget)}
                            title={`${ev.booking.customerName} (${formatTenantTimeRange(sb.startsAt, sb.endsAt)})`}
                          >
                            <span className="sf-num">
                              {pad2(sp.hour)}:{pad2(sp.minute)}
                            </span>
                            <span className="sf-cal-month-chip-name">{ev.booking.customerName}</span>
                          </button>
                        );
                      })}
                      {overflowCount > 0 && (
                        <button
                          type="button"
                          className="sf-cal-month-more"
                          onClick={() => {
                            onAnchorDateChange(cell);
                            onViewModeChange("day");
                          }}
                        >
                          +{overflowCount} {locale === "vi" ? "lịch khác" : "more"}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Mobile Compact Daily Agenda (< 768px) */}
      <div className="sf-cal-mobile-view" data-testid="booking-mobile-agenda">
        <div
          className="sf-mobile-day-strip"
          role="tablist"
          aria-label={locale === "vi" ? "Chọn ngày trong tuần" : "Select day of week"}
        >
          {weekDays.map((d) => {
            const dk = toDateKey(d);
            const isSelected = dk === anchorDateKey;
            const isToday = dk === todayKey;
            const count = (eventsByDate.get(dk) ?? []).length;
            const hasDayConflict = (eventsByDate.get(dk) ?? []).some(
              (e) => e.conflicts.length > 0,
            );
            const idx = mondayIndex(d);
            const dayShort = locale === "vi" ? WEEKDAY_SHORT_VI[idx] : WEEKDAY_SHORT_EN[idx];

            return (
              <button
                key={dk}
                type="button"
                role="tab"
                aria-selected={isSelected}
                data-testid={`mobile-agenda-day-${dk}`}
                className={`sf-mobile-day-pill${isSelected ? " is-selected" : ""}${isToday ? " is-today" : ""}`}
                onClick={() => onAnchorDateChange(d)}
              >
                <span className="sf-mobile-day-name">{dayShort}</span>
                <span className="sf-mobile-day-num sf-num">{pad2(d.day)}</span>
                <span className="sf-mobile-day-dots" aria-hidden="true">
                  {count > 0 && (
                    <span className={`sf-mobile-dot${hasDayConflict ? " is-conflict" : ""}`} />
                  )}
                </span>
              </button>
            );
          })}
        </div>

        <div className="sf-mobile-agenda-head">
          <strong className="sf-num">
            {locale === "vi"
              ? WEEKDAY_FULL_VI[mondayIndex(anchorDate)]
              : WEEKDAY_FULL_EN[mondayIndex(anchorDate)]}
            , {pad2(anchorDate.day)}/{pad2(anchorDate.month)}/{anchorDate.year}
          </strong>
          <span className="sf-muted sf-num" style={{ fontSize: "var(--sf-text-xs)" }}>
            {mobileAgendaEvents.length} {locale === "vi" ? "buổi chụp" : "session(s)"}
          </span>
        </div>

        {mobileAgendaUnavail.length > 0 && (
          <div className="sf-mobile-unavail-list">
            {mobileAgendaUnavail.map((u) => (
              <div
                key={u.id}
                className={`sf-mobile-unavail-item${u.hasConflict ? " has-conflict" : ""}`}
              >
                <SfIcon name="alert" size={14} />
                <div>
                  <strong>{u.resourceName}</strong> · {formatTenantTimeRange(u.startsAt, u.endsAt)}
                  <div className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                    {u.label}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {mobileAgendaEvents.length === 0 ? (
          <EmptyState
            icon="calendar"
            title={
              locale === "vi"
                ? "Không có buổi chụp nào trong ngày này"
                : "No shoots scheduled for this day"
            }
            description={
              locale === "vi"
                ? "Chọn ngày khác trên thanh tuần hoặc đặt lịch chụp mới."
                : "Pick another day above or create a new photo booking."
            }
            action={
              canManage && onCreateClick ? (
                <Button variant="secondary" size="sm" icon="plus" onClick={onCreateClick}>
                  {locale === "vi" ? "Đặt lịch chụp" : "Book Shoot"}
                </Button>
              ) : undefined
            }
          />
        ) : (
          <ul className="sf-mobile-agenda-list">
            {mobileAgendaEvents.map((ev) => {
              const sb = ev.session.studioBooking;
              const hasConflict = ev.conflicts.length > 0;
              const crew = sb.assignments.map((a) => a.resourceName).join(" · ");
              return (
                <li key={ev.id}>
                  <button
                    type="button"
                    data-testid={`mobile-agenda-item-${ev.booking.bookingCode}`}
                    className={`sf-mobile-agenda-card ${eventStatusClass(ev.booking.status)}${hasConflict ? " is-conflict" : ""}`}
                    onClick={(e) => onSelectBooking(ev.booking, e.currentTarget)}
                  >
                    <div className="sf-mobile-agenda-top">
                      <span className="sf-time-chip">
                        <SfIcon name="clock" size={13} />
                        <span>{formatTenantTimeRange(sb.startsAt, sb.endsAt)}</span>
                      </span>
                      <StatusBadge tone={statusTone(ev.booking.status)}>
                        {statusLabel(ev.booking.status)}
                      </StatusBadge>
                    </div>
                    <div className="sf-mobile-agenda-customer">
                      <span>{ev.booking.customerName}</span>
                      <span className="sf-schedule-code" translate="no">
                        {ev.booking.bookingCode}
                      </span>
                    </div>
                    <div className="sf-mobile-agenda-meta">
                      <span>{ev.booking.packageSnapshot.packageName}</span>
                      {crew && <span>· {crew}</span>}
                    </div>
                    {hasConflict && (
                      <div className="sf-mobile-conflict-note">
                        <SfIcon name="alert" size={13} />
                        <span>{ev.conflicts[0]}</span>
                      </div>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Compact Semantic Status Legend */}
      <div
        className="sf-cal-legend"
        aria-label={locale === "vi" ? "Chú thích trạng thái lịch" : "Calendar status legend"}
      >
        <span className="sf-cal-legend-item">
          <span className="sf-cal-swatch sf-ev-confirmed" />
          {locale === "vi" ? "Đã xác nhận" : "Confirmed"}
        </span>
        <span className="sf-cal-legend-item">
          <span className="sf-cal-swatch sf-ev-draft" />
          {locale === "vi" ? "Nháp" : "Draft"}
        </span>
        <span className="sf-cal-legend-item">
          <span className="sf-cal-swatch sf-ev-production" />
          {locale === "vi" ? "Đang xử lý ảnh" : "In Production"}
        </span>
        <span className="sf-cal-legend-item">
          <span className="sf-cal-swatch sf-ev-completed" />
          {locale === "vi" ? "Hoàn thành" : "Completed"}
        </span>
        <span className="sf-cal-legend-item">
          <span className="sf-cal-swatch sf-cal-swatch-conflict" />
          {locale === "vi" ? "Xung đột" : "Conflict"}
        </span>
      </div>
    </div>
  );
}
