/**
 * Tenant-local date/time utilities (default timezone: Asia/Ho_Chi_Minh, UTC+07:00).
 * Replaces hardcoded test dates across scheduling, bookings, orders, and policy quote forms.
 */

export const DEFAULT_TENANT_TIMEZONE = "Asia/Ho_Chi_Minh";

export interface LocalDateParts {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

export function getTenantLocalDateParts(
  now: Date = new Date(),
  timeZone: string = DEFAULT_TENANT_TIMEZONE,
): LocalDateParts {
  const fmt = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  const map: Record<string, string> = {};
  for (const part of fmt.formatToParts(now)) {
    if (part.type !== "literal") {
      map[part.type] = part.value;
    }
  }
  const hourNum = Number(map.hour ?? "0");
  return {
    year: Number(map.year),
    month: Number(map.month),
    day: Number(map.day),
    hour: hourNum === 24 ? 0 : hourNum,
    minute: Number(map.minute ?? "0"),
  };
}

/**
 * Add calendar days safely in tenant-local timezone (handles month-end & year-end rollovers).
 */
export function addTenantLocalDays(
  dayOffset: number,
  now: Date = new Date(),
  timeZone: string = DEFAULT_TENANT_TIMEZONE,
): { year: number; month: number; day: number } {
  const parts = getTenantLocalDateParts(now, timeZone);
  const utcAnchor = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + dayOffset));
  return {
    year: utcAnchor.getUTCFullYear(),
    month: utcAnchor.getUTCMonth() + 1,
    day: utcAnchor.getUTCDate(),
  };
}

export function formatTenantDateTimeLocal(
  dayOffset: number,
  hour: number,
  minute: number = 0,
  now: Date = new Date(),
  timeZone: string = DEFAULT_TENANT_TIMEZONE,
): string {
  const d = addTenantLocalDays(dayOffset, now, timeZone);
  return `${d.year}-${pad2(d.month)}-${pad2(d.day)}T${pad2(hour)}:${pad2(minute)}`;
}

export function formatTenantVnIso(
  dayOffset: number,
  hour: number,
  minute: number = 0,
  now: Date = new Date(),
): string {
  return `${formatTenantDateTimeLocal(dayOffset, hour, minute, now, DEFAULT_TENANT_TIMEZONE)}:00+07:00`;
}

export function toVnIsoFromLocalInput(localInput: string): string {
  if (!localInput) return "";
  if (localInput.includes("+") || localInput.endsWith("Z")) return localInput;
  return localInput.length === 16 ? `${localInput}:00+07:00` : `${localInput}+07:00`;
}

export function isoToTenantDateTimeLocal(
  iso: string,
  timeZone: string = DEFAULT_TENANT_TIMEZONE,
): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const p = getTenantLocalDateParts(dt, timeZone);
  return `${p.year}-${pad2(p.month)}-${pad2(p.day)}T${pad2(p.hour)}:${pad2(p.minute)}`;
}

export function formatTenantDisplayDateTime(
  iso: string,
  timeZone: string = DEFAULT_TENANT_TIMEZONE,
): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  const p = getTenantLocalDateParts(dt, timeZone);
  return `${pad2(p.day)}/${pad2(p.month)}/${p.year} ${pad2(p.hour)}:${pad2(p.minute)}`;
}
