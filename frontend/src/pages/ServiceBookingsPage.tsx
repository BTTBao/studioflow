import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  RentalOrderDTO,
  ServiceBookingDTO,
  ServiceBookingSessionDTO,
  ServiceBookingStatus,
  ServicePackageDTO,
  StudioAvailabilityCalendarDTO,
  StudioFlowClient,
  StudioResourceDTO,
  StudioResourceType,
} from "../api/client";
import {
  BookingCalendarPanel,
  buildBookingConflictMap,
  getCalendarWindowIso,
  todayTenantDateParts,
  type CalendarDateParts,
  type CalendarViewMode,
} from "../components/booking/BookingCalendarPanel";
import { BookingDetailDrawer } from "../components/booking/BookingDetailDrawer";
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
  DEFAULT_TENANT_TIMEZONE,
  formatTenantDateTimeLocal,
  formatTenantDisplayDateTime,
  formatTenantShortDate,
  formatTenantTimeRange,
  isoToTenantDateTimeLocal,
  toVnIsoFromLocalInput,
} from "../utils/dates";

interface ServiceBookingsPageProps {
  client: StudioFlowClient;
  permissions: string[];
  prefillCustomerId?: string | null;
  onPrefillConsumed?: () => void;
  onStartProduction?: (bookingId: string) => void;
  onOpenPackages?: () => void;
}

function addMinutesToLocalInput(localInput: string, minutes: number): string {
  if (!localInput || !Number.isFinite(minutes) || minutes <= 0) return localInput;
  const iso = toVnIsoFromLocalInput(localInput);
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return localInput;
  const end = new Date(dt.getTime() + minutes * 60_000);
  return isoToTenantDateTimeLocal(end.toISOString());
}

function generateSuggestedBookingCode(existingCount: number): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  const seq = String(existingCount + 1).padStart(3, "0");
  return `BK-${y}${m}${d}-${seq}`;
}

function formatBookingError(rawMessage: string, locale: "vi" | "en"): string {
  const lower = rawMessage.toLowerCase();
  if (lower.includes("overlap") || lower.includes("conflict") || lower.includes("exclusion")) {
    return locale === "vi"
      ? `Trùng lịch phòng chụp hoặc nhân sự (overlapping) — không thể giữ khung giờ này. Vui lòng đổi giờ chụp hoặc chọn ekip khác. (${rawMessage})`
      : rawMessage;
  }
  if (lower.includes("version") || lower.includes("stale") || lower.includes("concurrent")) {
    return locale === "vi"
      ? `Lịch chụp vừa được cập nhật bởi người khác. Vui lòng nhấn "Làm mới" và thử lại.`
      : rawMessage;
  }
  return rawMessage;
}

function localizeRentalNotice(notice: string | undefined, locale: "vi" | "en"): string | null {
  if (!notice) return null;
  if (locale === "en") return notice;
  if (notice.includes("does not include a DressRent costume")) {
    return "Gói chụp không kèm thuê trang phục DressRent.";
  }
  if (notice.toLowerCase().includes("not secured") || notice.toLowerCase().includes("not linked")) {
    return "Chưa gắn đơn giữ trang phục DressRent đi kèm.";
  }
  return notice;
}

const BOOKING_FILTERS: Array<{
  value: "all" | ServiceBookingStatus;
  labelVi: string;
  labelEn: string;
}> = [
  { value: "all", labelVi: "Tất cả", labelEn: "All" },
  { value: "draft", labelVi: "Nháp", labelEn: "Draft" },
  { value: "confirmed", labelVi: "Đã xác nhận", labelEn: "Confirmed" },
  { value: "in_production", labelVi: "Đang xử lý ảnh", labelEn: "In Production" },
  { value: "completed", labelVi: "Hoàn thành", labelEn: "Completed" },
  { value: "cancelled", labelVi: "Đã hủy", labelEn: "Cancelled" },
];

export function ServiceBookingsPage({
  client,
  permissions,
  prefillCustomerId,
  onPrefillConsumed,
  onStartProduction,
  onOpenPackages,
}: ServiceBookingsPageProps) {
  const { locale, t, statusLabel, resourceTypeLabel } = useI18n();
  const canManage = permissions.includes("studio.service_booking:manage");
  const canConfirm = permissions.includes("studio.service_booking:confirm");
  const canReadAvailability = permissions.includes("studio.booking:read");
  const canCreateCustomer = permissions.includes("rental.customer:write");
  const canManageProduction = permissions.includes("photo.production:manage");

  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [totalBookings, setTotalBookings] = useState(0);
  const [loadingMoreList, setLoadingMoreList] = useState(false);
  const [calendarBookings, setCalendarBookings] = useState<ServiceBookingDTO[]>([]);
  const [calendarTruncatedTotal, setCalendarTruncatedTotal] = useState<number | null>(null);
  const [calendarLoading, setCalendarLoading] = useState(true);
  const [calendarError, setCalendarError] = useState<string | null>(null);
  const [packages, setPackages] = useState<ServicePackageDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [resources, setResources] = useState<StudioResourceDTO[]>([]);
  const [rentalOrders, setRentalOrders] = useState<RentalOrderDTO[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | ServiceBookingStatus>("all");
  const [expandedBookingId, setExpandedBookingId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Calendar-first state (reuses real backend /api/v1/studio/availability & bounded date-range query)
  const [calendarView, setCalendarView] = useState<CalendarViewMode>("week");
  const [anchorDate, setAnchorDate] = useState<CalendarDateParts>(() => todayTenantDateParts());
  const [resourceTypeFilter, setResourceTypeFilter] = useState<"all" | StudioResourceType>("all");
  const [resourceIdFilter, setResourceIdFilter] = useState<string>("all");
  const [availability, setAvailability] = useState<StudioAvailabilityCalendarDTO | null>(null);
  const [availabilityLoading, setAvailabilityLoading] = useState(false);
  const calendarReqSeqRef = useRef(0);
  const calendarAbortRef = useRef<AbortController | null>(null);
  const availAbortRef = useRef<AbortController | null>(null);

  // Booking detail slide-over drawer with return-focus support
  const [drawerBookingId, setDrawerBookingId] = useState<string | null>(null);
  const drawerTriggerRef = useRef<HTMLElement | null>(null);
  const createSectionRef = useRef<HTMLDivElement | null>(null);
  const createCodeInputRef = useRef<HTMLInputElement | null>(null);
  const endsAtInputRef = useRef<HTMLInputElement | null>(null);

  // Create form (dynamic tenant-local dates: tomorrow 09:00–11:00 +07:00)
  const [bookingCode, setBookingCode] = useState("");
  const [packageVersionId, setPackageVersionId] = useState("");
  const [customerId, setCustomerId] = useState(prefillCustomerId ?? "");
  const [linkedRentalOrderId, setLinkedRentalOrderId] = useState("");
  const [startsAt, setStartsAt] = useState(() => formatTenantDateTimeLocal(1, 9, 0));
  const [endsAt, setEndsAt] = useState(() => formatTenantDateTimeLocal(1, 11, 0));
  const [selectedResourceIds, setSelectedResourceIds] = useState<string[]>([]);
  const [formValidationError, setFormValidationError] = useState<string | null>(null);

  // Inline quick-add customer
  const [showQuickCustomer, setShowQuickCustomer] = useState(false);
  const [quickCustName, setQuickCustName] = useState("");
  const [quickCustPhone, setQuickCustPhone] = useState("");
  const [quickCustBusy, setQuickCustBusy] = useState(false);

  // Confirmation panel for destructive cancel
  const [cancelTarget, setCancelTarget] = useState<ServiceBookingDTO | null>(null);
  const [cancelReason, setCancelReason] = useState("Khách hàng yêu cầu hủy lịch");

  // Reschedule panel state (with dirty tracking for unsaved-change protection)
  const [reschedTarget, setReschedTarget] = useState<{
    booking: ServiceBookingDTO;
    session: ServiceBookingSessionDTO;
  } | null>(null);
  const [reschedStartsAt, setReschedStartsAt] = useState("");
  const [reschedEndsAt, setReschedEndsAt] = useState("");
  const [reschedReason, setReschedReason] = useState("Khách hàng yêu cầu đổi giờ chụp");
  const [reschedResourceIds, setReschedResourceIds] = useState<string[]>([]);
  const [reschedBusy, setReschedBusy] = useState(false);
  const [reschedValidationError, setReschedValidationError] = useState<string | null>(null);
  const [confirmDiscardResched, setConfirmDiscardResched] = useState(false);

  const loadAvailability = useCallback(async () => {
    if (!canReadAvailability) return;
    availAbortRef.current?.abort();
    const controller = new AbortController();
    availAbortRef.current = controller;
    setAvailabilityLoading(true);
    try {
      const range = getCalendarWindowIso(calendarView, anchorDate);
      const avail = await client.getStudioAvailability({
        startsAt: range.startsAt,
        endsAt: range.endsAt,
        resourceType: resourceTypeFilter !== "all" ? resourceTypeFilter : undefined,
        resourceId: resourceIdFilter !== "all" ? resourceIdFilter : undefined,
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setAvailability(avail);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      // Availability overlay is informational; keep core booking schedule usable if unavailable
    } finally {
      if (!controller.signal.aborted) {
        setAvailabilityLoading(false);
      }
    }
  }, [anchorDate, calendarView, canReadAvailability, client, resourceIdFilter, resourceTypeFilter]);

  const loadCalendarBookings = useCallback(async () => {
    calendarAbortRef.current?.abort();
    const controller = new AbortController();
    calendarAbortRef.current = controller;
    const reqSeq = ++calendarReqSeqRef.current;

    setCalendarLoading(true);
    setCalendarError(null);
    try {
      const range = getCalendarWindowIso(calendarView, anchorDate);
      const PAGE_LIMIT = 200;
      const MAX_PAGES = 10;
      const collected: ServiceBookingDTO[] = [];
      let offset = 0;
      let total = 0;

      for (let pageIdx = 0; pageIdx < MAX_PAGES; pageIdx++) {
        const res = await client.listServiceBookings({
          status: statusFilter !== "all" ? statusFilter : undefined,
          startsAt: range.startsAt,
          endsAt: range.endsAt,
          limit: PAGE_LIMIT,
          offset,
          signal: controller.signal,
        });
        if (controller.signal.aborted || reqSeq !== calendarReqSeqRef.current) {
          return;
        }
        total = res.total;
        collected.push(...res.items);
        offset += res.items.length;
        if (collected.length >= total || res.items.length < PAGE_LIMIT) {
          break;
        }
      }

      if (!controller.signal.aborted && reqSeq === calendarReqSeqRef.current) {
        setCalendarBookings(collected);
        setCalendarTruncatedTotal(total > collected.length ? total : null);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (reqSeq === calendarReqSeqRef.current) {
        setCalendarError(
          err instanceof Error
            ? err.message
            : locale === "vi"
              ? "Không thể tải dữ liệu lịch chụp cho khung thời gian này."
              : "Failed to load calendar bookings for this date range.",
        );
      }
    } finally {
      if (!controller.signal.aborted && reqSeq === calendarReqSeqRef.current) {
        setCalendarLoading(false);
      }
    }
  }, [anchorDate, calendarView, client, locale, statusFilter]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      setError(null);
      const [bkRes, pkgRes, resList, custRes, ordRes] = await Promise.all([
        client.listServiceBookings({
          status: statusFilter !== "all" ? statusFilter : undefined,
          limit: 50,
          offset: 0,
        }),
        client.listServicePackages({ status: "active", limit: 50, offset: 0 }),
        client.listStudioResources({ activeOnly: true }),
        permissions.includes("rental.customer:read")
          ? client.listCustomers(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
        permissions.includes("rental.order:read")
          ? client.listOrders(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
      ]);
      setBookings(bkRes.items);
      setTotalBookings(bkRes.total);
      setPackages(pkgRes.items);
      setResources(resList);
      setCustomers(custRes.items);
      setRentalOrders(ordRes.items);
      if (!customerId && !prefillCustomerId && custRes.items.length > 0) {
        setCustomerId(custRes.items[0].id);
      }
      if (!packageVersionId && pkgRes.items.length > 0 && pkgRes.items[0].activeVersionId) {
        setPackageVersionId(pkgRes.items[0].activeVersionId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách lịch chụp.");
    } finally {
      setLoading(false);
    }
  }, [client, customerId, packageVersionId, permissions, prefillCustomerId, statusFilter]);

  async function handleLoadMoreBookings() {
    setLoadingMoreList(true);
    setError(null);
    try {
      const next = await client.listServiceBookings({
        status: statusFilter !== "all" ? statusFilter : undefined,
        limit: 50,
        offset: bookings.length,
      });
      setBookings((prev) => {
        const seen = new Set(prev.map((b) => b.id));
        const merged = [...prev];
        for (const item of next.items) {
          if (!seen.has(item.id)) merged.push(item);
        }
        return merged;
      });
      setTotalBookings(next.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải thêm lịch chụp.");
    } finally {
      setLoadingMoreList(false);
    }
  }

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    void loadCalendarBookings();
    return () => {
      calendarAbortRef.current?.abort();
    };
  }, [loadCalendarBookings]);

  useEffect(() => {
    void loadAvailability();
    return () => {
      availAbortRef.current?.abort();
    };
  }, [loadAvailability]);

  useEffect(() => {
    if (prefillCustomerId && customers.some((c) => c.id === prefillCustomerId)) {
      setCustomerId(prefillCustomerId);
      onPrefillConsumed?.();
      createSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [customers, prefillCustomerId, onPrefillConsumed]);

  const isCreateDirty = Boolean(bookingCode.trim() || selectedResourceIds.length > 0);
  const isReschedDirty = useMemo(() => {
    if (!reschedTarget) return false;
    const origStart = isoToTenantDateTimeLocal(reschedTarget.session.studioBooking.startsAt);
    const origEnd = isoToTenantDateTimeLocal(reschedTarget.session.studioBooking.endsAt);
    const origRes = reschedTarget.session.studioBooking.assignments.map((a) => a.resourceId).sort().join(",");
    const currRes = [...reschedResourceIds].sort().join(",");
    return (
      reschedStartsAt !== origStart ||
      reschedEndsAt !== origEnd ||
      currRes !== origRes
    );
  }, [reschedEndsAt, reschedResourceIds, reschedStartsAt, reschedTarget]);

  // Warn before unloading page if user has unsaved booking edits
  useEffect(() => {
    if (!isCreateDirty && !isReschedDirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [isCreateDirty, isReschedDirty]);

  const conflictMap = useMemo(
    () => buildBookingConflictMap(availability, locale),
    [availability, locale],
  );

  const drawerBooking = useMemo(() => {
    if (!drawerBookingId) return null;
    return (
      calendarBookings.find((b) => b.id === drawerBookingId) ??
      bookings.find((b) => b.id === drawerBookingId) ??
      null
    );
  }, [bookings, calendarBookings, drawerBookingId]);

  const selectedPackageDuration = useMemo(() => {
    const pkg = packages.find((p) => p.activeVersionId === packageVersionId);
    const ver = pkg?.versions.find((v) => v.id === packageVersionId);
    return ver?.plannedDurationMinutes ?? 120;
  }, [packages, packageVersionId]);

  const groupedResources = useMemo(() => {
    const groups = new Map<string, StudioResourceDTO[]>();
    for (const r of resources) {
      const list = groups.get(r.resourceType) ?? [];
      list.push(r);
      groups.set(r.resourceType, list);
    }
    return Array.from(groups.entries());
  }, [resources]);

  function handleJumpToCreateForm() {
    createSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    window.setTimeout(() => {
      createCodeInputRef.current?.focus();
    }, 220);
  }

  function handlePackageChange(nextVersionId: string) {
    setPackageVersionId(nextVersionId);
    const pkg = packages.find((p) => p.activeVersionId === nextVersionId);
    const ver = pkg?.versions.find((v) => v.id === nextVersionId);
    if (ver?.plannedDurationMinutes && startsAt) {
      setEndsAt(addMinutesToLocalInput(startsAt, ver.plannedDurationMinutes));
    }
  }

  function handleStartChange(nextStart: string) {
    setStartsAt(nextStart);
    setFormValidationError(null);
    if (nextStart) {
      setEndsAt(addMinutesToLocalInput(nextStart, selectedPackageDuration));
    }
  }

  function toggleResource(id: string) {
    setSelectedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function refreshAll() {
    await Promise.all([loadData(), loadCalendarBookings(), loadAvailability()]);
  }

  async function handleQuickCreateCustomer(e: FormEvent) {
    e.preventDefault();
    if (!quickCustName.trim() || !quickCustPhone.trim()) return;
    setQuickCustBusy(true);
    setError(null);
    try {
      const created = await client.createCustomer({
        fullName: quickCustName.trim(),
        phone: quickCustPhone.trim(),
      });
      setCustomers((prev) => [created, ...prev]);
      setCustomerId(created.id);
      setQuickCustName("");
      setQuickCustPhone("");
      setShowQuickCustomer(false);
      setNotice(`Đã thêm khách hàng "${created.fullName}" và tự động chọn vào lịch chụp.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo khách hàng nhanh.");
    } finally {
      setQuickCustBusy(false);
    }
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setFormValidationError(null);

    const startDate = new Date(toVnIsoFromLocalInput(startsAt));
    const endDate = new Date(toVnIsoFromLocalInput(endsAt));
    if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime()) || endDate <= startDate) {
      setFormValidationError(
        locale === "vi"
          ? "Giờ kết thúc phải sau giờ bắt đầu buổi chụp."
          : "End time must be after start time.",
      );
      endsAtInputRef.current?.focus();
      return;
    }

    const resolvedCode = bookingCode.trim() || generateSuggestedBookingCode(bookings.length);
    setBusyId("create");
    try {
      const created = await client.createServiceBooking({
        bookingCode: resolvedCode,
        customerId,
        packageVersionId,
        linkedRentalOrderId: linkedRentalOrderId || null,
        sessions: [
          {
            startsAt: toVnIsoFromLocalInput(startsAt),
            endsAt: toVnIsoFromLocalInput(endsAt),
            studioTimezone: DEFAULT_TENANT_TIMEZONE,
            assignments: selectedResourceIds.map((id) => ({ resourceId: id })),
          },
        ],
      });
      setBookingCode("");
      setNotice(
        `Đã tạo lịch chụp nháp ${created.bookingCode}. Nhấn "Xác nhận lịch" để chính thức giữ phòng & ekip.`,
      );
      await refreshAll();
    } catch (err) {
      setError(
        formatBookingError(
          err instanceof Error ? err.message : "Không thể tạo lịch chụp.",
          locale,
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirm(b: ServiceBookingDTO) {
    setBusyId(`confirm-${b.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.confirmServiceBooking(b.id, b.version);
      setNotice(
        `Đã xác nhận lịch chụp ${updated.bookingCode} và giữ chỗ phòng/nhân sự thành công.`,
      );
      await refreshAll();
    } catch (err) {
      setError(
        formatBookingError(
          err instanceof Error ? err.message : "Không thể xác nhận lịch chụp.",
          locale,
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleCompleteSession(b: ServiceBookingDTO, studioBookingId: string) {
    setBusyId(`complete-${studioBookingId}`);
    setError(null);
    setNotice(null);
    try {
      await client.completeServiceBookingSession(b.id, studioBookingId, b.version);
      setNotice(`Session completed for ${b.bookingCode}. Đã sẵn sàng chuyển sang Hậu kỳ ảnh.`);
      await refreshAll();
    } catch (err) {
      setError(
        formatBookingError(
          err instanceof Error ? err.message : "Không thể đánh dấu hoàn thành buổi chụp.",
          locale,
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirmCancel(e: FormEvent) {
    e.preventDefault();
    if (!cancelTarget) return;
    setBusyId(`cancel-${cancelTarget.id}`);
    setError(null);
    setNotice(null);
    try {
      await client.cancelServiceBooking(
        cancelTarget.id,
        cancelTarget.version,
        cancelReason.trim() || "Khách hàng yêu cầu hủy lịch",
      );
      setNotice(`Đã hủy lịch chụp ${cancelTarget.bookingCode} và giải phóng phòng/nhân sự.`);
      if (drawerBookingId === cancelTarget.id) {
        setDrawerBookingId(null);
      }
      setCancelTarget(null);
      await refreshAll();
    } catch (err) {
      setError(
        formatBookingError(
          err instanceof Error ? err.message : "Không thể hủy lịch chụp.",
          locale,
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  function openReschedule(booking: ServiceBookingDTO, session: ServiceBookingSessionDTO) {
    setError(null);
    setNotice(null);
    setCancelTarget(null);
    setDrawerBookingId(null);
    setReschedValidationError(null);
    setConfirmDiscardResched(false);
    setReschedTarget({ booking, session });
    setReschedStartsAt(isoToTenantDateTimeLocal(session.studioBooking.startsAt));
    setReschedEndsAt(isoToTenantDateTimeLocal(session.studioBooking.endsAt));
    setReschedReason("Khách hàng yêu cầu đổi giờ chụp");
    setReschedResourceIds(session.studioBooking.assignments.map((a) => a.resourceId));
  }

  function handleRequestCloseReschedule() {
    if (isReschedDirty && !confirmDiscardResched) {
      setConfirmDiscardResched(true);
      return;
    }
    setConfirmDiscardResched(false);
    setReschedValidationError(null);
    setReschedTarget(null);
  }

  function toggleReschedResource(id: string) {
    setReschedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleSubmitReschedule(e: FormEvent) {
    e.preventDefault();
    if (!reschedTarget) return;
    setReschedValidationError(null);
    const rs = new Date(toVnIsoFromLocalInput(reschedStartsAt));
    const re = new Date(toVnIsoFromLocalInput(reschedEndsAt));
    if (Number.isNaN(rs.getTime()) || Number.isNaN(re.getTime()) || re <= rs) {
      setReschedValidationError(
        locale === "vi"
          ? "Giờ kết thúc mới phải sau giờ bắt đầu mới."
          : "New end time must be after new start time.",
      );
      return;
    }
    setReschedBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.rescheduleServiceBookingSession(
        reschedTarget.booking.id,
        {
          expectedVersion: reschedTarget.booking.version,
          sessionLinkId: reschedTarget.session.id,
          reason: reschedReason.trim() || "Đổi lịch qua bảng điều khiển",
          newStartsAt: toVnIsoFromLocalInput(reschedStartsAt),
          newEndsAt: toVnIsoFromLocalInput(reschedEndsAt),
          studioTimezone: DEFAULT_TENANT_TIMEZONE,
          assignments: reschedResourceIds.map((id) => ({ resourceId: id })),
        },
        `resched-${reschedTarget.booking.id}-v${reschedTarget.booking.version}-${Date.now()}`,
      );
      setReschedTarget(null);
      setConfirmDiscardResched(false);
      await refreshAll();
      setNotice(`Rescheduled session for ${updated.bookingCode} — Đã dời lịch chụp thành công.`);
    } catch (err) {
      setError(
        formatBookingError(
          err instanceof Error
            ? err.message
            : "Không thể dời lịch — lịch cũ đã xác nhận vẫn được giữ nguyên.",
          locale,
        ),
      );
    } finally {
      setReschedBusy(false);
    }
  }

  const publishedPackages = packages.filter((p) => p.activeVersionId);

  return (
    <section className="sf-stack sf-bookings-stack" data-testid="service-bookings-page">
      <header className="sf-compact-page-bar">
        <div className="sf-cal-heading-row">
          <span className="sf-cal-heading-icon" aria-hidden="true">
            <SfIcon name="calendar" size={18} />
          </span>
          <h2>{locale === "vi" ? "Lịch chụp Studio" : "Studio Calendar"}</h2>
          <span className="sf-count-pill" aria-label={locale === "vi" ? "Tổng số lịch chụp" : "Total bookings"}>
            {totalBookings}
          </span>
        </div>
        <div className="sf-compact-page-actions">
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void refreshAll()}
            disabled={loading}
          >
            {t("refresh")}
          </Button>
        </div>
      </header>

      {error && (
        <AlertBanner tone="danger" message={error} testId="service-bookings-error" />
      )}
      {notice && (
        <AlertBanner tone="success" message={notice} testId="service-bookings-notice" />
      )}
      {calendarTruncatedTotal !== null && (
        <AlertBanner
          tone="warning"
          testId="calendar-incomplete-warning"
          message={
            locale === "vi"
              ? `Lịch đang hiển thị ${calendarBookings.length} / ${calendarTruncatedTotal} lịch chụp trong khung thời gian này (đạt giới hạn hiển thị 2.000 lịch). Vui lòng chuyển sang xem Ngày/Tuần hoặc lọc theo trạng thái để xem đầy đủ.`
              : `Calendar is showing ${calendarBookings.length} of ${calendarTruncatedTotal} bookings in this date range (reached the 2,000-record view cap). Narrow to Day/Week view or filter by status to view all bookings.`
          }
        />
      )}

      {/* Destructive Action Confirmation Panel (Cancel Booking) */}
      {cancelTarget && (
        <Card className="sf-reopen-card" data-testid="cancel-booking-panel">
          <SectionHeader
            title={
              locale === "vi"
                ? `Xác nhận hủy lịch chụp — ${cancelTarget.bookingCode}`
                : `Confirm Cancellation — ${cancelTarget.bookingCode}`
            }
            subtitle={
              locale === "vi"
                ? `Khách hàng: ${cancelTarget.customerName}. Hành động này sẽ hủy lịch chụp và giải phóng phòng chụp cùng ekip đã phân công.`
                : `Customer: ${cancelTarget.customerName}. This cancels the booking and releases reserved rooms and crew.`
            }
          />
          <form className="sf-prod-reopen-form" onSubmit={(e) => void handleConfirmCancel(e)}>
            <label style={{ flex: 1 }}>
              <span>
                {locale === "vi" ? "Lý do hủy lịch" : "Cancellation reason"}{" "}
                <span className="sf-req" aria-hidden="true">*</span>
              </span>
              <input
                type="text"
                name="cancelReason"
                data-testid="cancel-reason-input"
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                required
              />
            </label>
            <div className="sf-row" style={{ gap: "0.5rem" }}>
              <Button
                type="submit"
                variant="danger"
                data-testid="confirm-cancel-booking-btn"
                disabled={busyId === `cancel-${cancelTarget.id}`}
              >
                {busyId === `cancel-${cancelTarget.id}`
                  ? locale === "vi"
                    ? "Đang hủy lịch…"
                    : "Cancelling…"
                  : locale === "vi"
                    ? "Xác nhận hủy lịch"
                    : "Confirm Cancel"}
              </Button>
              <Button variant="secondary" onClick={() => setCancelTarget(null)}>
                {locale === "vi" ? "Giữ lại lịch" : "Keep Booking"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Reschedule Panel */}
      {reschedTarget && (
        <Card className="sf-reopen-card" data-testid="reschedule-panel">
          <SectionHeader
            title={
              locale === "vi"
                ? `Đổi giờ buổi chụp S${reschedTarget.session.sessionSequence} — ${reschedTarget.booking.bookingCode}`
                : `Reschedule Session S${reschedTarget.session.sessionSequence} — ${reschedTarget.booking.bookingCode}`
            }
            subtitle={
              locale === "vi"
                ? "Hệ thống tự động kiểm tra trùng lịch phòng & ekip. Nếu khung giờ mới bị trùng, lịch chụp cũ vẫn được giữ nguyên an toàn."
                : "Resource conflicts are checked atomically. Your existing confirmed slot stays intact if a conflict occurs."
            }
          />
          <form className="sf-stack" onSubmit={(e) => void handleSubmitReschedule(e)}>
            <div className="sf-form-grid-3">
              <label>
                <span>
                  {locale === "vi" ? "Bắt đầu mới (+07:00)" : "New Start (+07:00)"}{" "}
                  <span className="sf-req" aria-hidden="true">*</span>
                </span>
                <input
                  type="datetime-local"
                  name="rescheduleStartsAt"
                  data-testid="reschedule-starts-input"
                  value={reschedStartsAt}
                  onChange={(e) => {
                    setReschedStartsAt(e.target.value);
                    setReschedValidationError(null);
                    setConfirmDiscardResched(false);
                  }}
                  required
                />
              </label>
              <label>
                <span>
                  {locale === "vi" ? "Kết thúc mới (+07:00)" : "New End (+07:00)"}{" "}
                  <span className="sf-req" aria-hidden="true">*</span>
                </span>
                <input
                  type="datetime-local"
                  name="rescheduleEndsAt"
                  data-testid="reschedule-ends-input"
                  aria-invalid={Boolean(reschedValidationError)}
                  value={reschedEndsAt}
                  onChange={(e) => {
                    setReschedEndsAt(e.target.value);
                    setReschedValidationError(null);
                    setConfirmDiscardResched(false);
                  }}
                  required
                />
              </label>
              <label>
                <span>
                  {locale === "vi" ? "Lý do đổi lịch" : "Reschedule reason"}{" "}
                  <span className="sf-req" aria-hidden="true">*</span>
                </span>
                <input
                  type="text"
                  name="rescheduleReason"
                  data-testid="reschedule-reason-input"
                  value={reschedReason}
                  onChange={(e) => setReschedReason(e.target.value)}
                  required
                />
              </label>
            </div>
            {reschedValidationError && (
              <p className="sf-field-error" role="alert">
                {reschedValidationError}
              </p>
            )}
            <fieldset className="sf-fieldset">
              <legend>
                {locale === "vi" ? "Phân công phòng & nhân sự" : "Assigned Room & Crew"}
              </legend>
              <div className="sf-resource-group">
                {resources.map((r) => (
                  <label key={r.id} className="sf-check-chip">
                    <input
                      type="checkbox"
                      data-testid={`resched-res-${r.code}`}
                      checked={reschedResourceIds.includes(r.id)}
                      onChange={() => {
                        toggleReschedResource(r.id);
                        setConfirmDiscardResched(false);
                      }}
                    />
                    <span>
                      {r.name} <span className="sf-muted">({r.code})</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            {confirmDiscardResched && (
              <div className="sf-unsaved-bar" role="status" data-testid="reschedule-discard-guard">
                <span>
                  {locale === "vi"
                    ? "Bạn có thay đổi giờ chụp chưa lưu. Bạn chắc chắn muốn đóng?"
                    : "You have unsaved schedule changes. Discard them?"}
                </span>
                <div className="sf-row" style={{ gap: "0.4rem" }}>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => {
                      setConfirmDiscardResched(false);
                      setReschedTarget(null);
                    }}
                  >
                    {locale === "vi" ? "Bỏ thay đổi" : "Discard"}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setConfirmDiscardResched(false)}
                  >
                    {locale === "vi" ? "Tiếp tục sửa" : "Keep editing"}
                  </Button>
                </div>
              </div>
            )}
            <div className="sf-row" style={{ gap: "0.5rem", alignItems: "center" }}>
              <Button
                type="submit"
                variant="primary"
                data-testid="reschedule-submit-btn"
                disabled={reschedBusy}
              >
                {reschedBusy
                  ? locale === "vi"
                    ? "Đang cập nhật…"
                    : "Updating…"
                  : locale === "vi"
                    ? "Xác nhận đổi lịch"
                    : "Confirm Reschedule"}
              </Button>
              <Button
                variant="secondary"
                data-testid="reschedule-cancel-btn"
                onClick={handleRequestCloseReschedule}
                disabled={reschedBusy}
              >
                {locale === "vi" ? "Đóng" : "Close"}
              </Button>
              {isReschedDirty && (
                <span className="sf-dirty-pill">
                  {locale === "vi" ? "Có thay đổi chưa lưu" : "Unsaved changes"}
                </span>
              )}
            </div>
          </form>
        </Card>
      )}

      {/* Calendar-First Studio Workspace (Range-Complete Server Query) */}
      <BookingCalendarPanel
        bookings={calendarBookings}
        resources={resources}
        availability={availability}
        calendarLoading={calendarLoading}
        calendarError={calendarError}
        onRetryCalendar={() => void loadCalendarBookings()}
        availabilityLoading={availabilityLoading}
        viewMode={calendarView}
        onViewModeChange={setCalendarView}
        anchorDate={anchorDate}
        onAnchorDateChange={setAnchorDate}
        resourceTypeFilter={resourceTypeFilter}
        onResourceTypeFilterChange={setResourceTypeFilter}
        resourceIdFilter={resourceIdFilter}
        onResourceIdFilterChange={setResourceIdFilter}
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        onSelectBooking={(bk, triggerEl) => {
          drawerTriggerRef.current = triggerEl ?? null;
          setDrawerBookingId(bk.id);
        }}
        onCreateClick={canManage ? handleJumpToCreateForm : undefined}
        canManage={canManage}
      />

      {/* Create Booking Form */}
      {canManage && (
        <div id="create-booking-section" ref={createSectionRef}>
          <Card>
            <SectionHeader
              title={locale === "vi" ? "Tạo lịch chụp mới" : "New Photo Booking"}
              subtitle={
                locale === "vi"
                  ? "Chọn khách hàng, gói chụp (tự động tính thời lượng), giờ chụp và phân công phòng / ekip."
                  : "Select customer, published package, shoot time, and studio room / crew."
              }
              action={
                canCreateCustomer && (
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={showQuickCustomer ? "close" : "plus"}
                    data-testid="quick-add-customer-toggle"
                    onClick={() => setShowQuickCustomer((v) => !v)}
                  >
                    {showQuickCustomer
                      ? t("btnHideQuickCustomer")
                      : locale === "vi"
                        ? "Khách mới"
                        : "New Customer"}
                  </Button>
                )
              }
            />

            {showQuickCustomer && canCreateCustomer && (
              <form
                className="sf-quick-customer-box sf-quick-cust-grid"
                onSubmit={(e) => void handleQuickCreateCustomer(e)}
                data-testid="quick-add-customer-form"
              >
                <label>
                  {locale === "vi" ? "Họ tên khách hàng mới" : "New customer name"}
                  <input
                    type="text"
                    name="quickCustomerName"
                    data-testid="quick-cust-name"
                    placeholder="VD: Nguyễn Thu Trang…"
                    value={quickCustName}
                    onChange={(e) => setQuickCustName(e.target.value)}
                    required
                  />
                </label>
                <label>
                  {locale === "vi" ? "Số điện thoại" : "Phone number"}
                  <input
                    type="tel"
                    name="quickCustomerPhone"
                    data-testid="quick-cust-phone"
                    placeholder="VD: 0909123456…"
                    value={quickCustPhone}
                    onChange={(e) => setQuickCustPhone(e.target.value)}
                    required
                  />
                </label>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  data-testid="quick-cust-submit"
                  disabled={quickCustBusy}
                >
                  {quickCustBusy ? "Đang lưu…" : "Lưu & chọn ngay"}
                </Button>
              </form>
            )}

            {publishedPackages.length === 0 && (
              <div style={{ marginBottom: "0.85rem" }}>
                <AlertBanner
                  tone="warning"
                  message={
                    locale === "vi"
                      ? "Chưa có gói chụp nào được phát hành. Hãy phát hành ít nhất 1 gói chụp để đặt lịch."
                      : "No published photo packages yet. Publish a package before creating a booking."
                  }
                  action={
                    onOpenPackages ? (
                      <Button variant="secondary" size="sm" onClick={onOpenPackages}>
                        {locale === "vi" ? "Mở quản lý Gói chụp" : "Open Packages"}
                      </Button>
                    ) : undefined
                  }
                />
              </div>
            )}

            <form className="sf-stack" onSubmit={(e) => void handleCreate(e)}>
              <div className="sf-form-grid-3">
                <label>
                  <span>
                    {locale === "vi" ? "Khách hàng" : "Customer"}{" "}
                    <span className="sf-req" aria-hidden="true">*</span>
                  </span>
                  <select
                    name="bookingCustomerId"
                    data-testid="svcbk-customer-select"
                    value={customerId}
                    onChange={(e) => setCustomerId(e.target.value)}
                    required
                  >
                    {customers.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.fullName} ({c.phone})
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>
                    {locale === "vi" ? "Gói chụp đã phát hành" : "Published Package"}{" "}
                    <span className="sf-req" aria-hidden="true">*</span>
                  </span>
                  <select
                    name="bookingPackageVersionId"
                    data-testid="svcbk-package-select"
                    value={packageVersionId}
                    onChange={(e) => handlePackageChange(e.target.value)}
                    required
                  >
                    <option value="">
                      {locale === "vi" ? "Chọn gói chụp…" : "Select package…"}
                    </option>
                    {publishedPackages.map((p) => (
                      <option key={p.id} value={p.activeVersionId!}>
                        {p.code} — {p.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>
                    {locale === "vi"
                      ? "Mã lịch chụp (tự tạo nếu để trống)"
                      : "Booking code (auto if blank)"}
                  </span>
                  <input
                    ref={createCodeInputRef}
                    type="text"
                    name="bookingCode"
                    autoComplete="off"
                    spellCheck={false}
                    data-testid="svcbk-code-input"
                    value={bookingCode}
                    onChange={(e) => setBookingCode(e.target.value)}
                    placeholder={generateSuggestedBookingCode(bookings.length)}
                  />
                </label>
              </div>

              <div className="sf-form-grid-2">
                <label>
                  <span>
                    {locale === "vi" ? "Bắt đầu (+07:00)" : "Starts (+07:00)"}{" "}
                    <span className="sf-req" aria-hidden="true">*</span>
                  </span>
                  <input
                    name="bookingStartsAt"
                    data-testid="svcbk-starts-input"
                    type="datetime-local"
                    aria-invalid={Boolean(formValidationError)}
                    value={startsAt}
                    onChange={(e) => handleStartChange(e.target.value)}
                    required
                  />
                </label>
                <label>
                  <span>
                    {locale === "vi" ? "Kết thúc (+07:00)" : "Ends (+07:00)"}{" "}
                    <span className="sf-req" aria-hidden="true">*</span>
                  </span>
                  <input
                    ref={endsAtInputRef}
                    name="bookingEndsAt"
                    data-testid="svcbk-ends-input"
                    type="datetime-local"
                    aria-invalid={Boolean(formValidationError)}
                    aria-describedby={formValidationError ? "svcbk-time-error" : undefined}
                    value={endsAt}
                    onChange={(e) => {
                      setEndsAt(e.target.value);
                      setFormValidationError(null);
                    }}
                    required
                  />
                  {formValidationError && (
                    <span id="svcbk-time-error" className="sf-field-error" role="alert">
                      {formValidationError}
                    </span>
                  )}
                </label>
              </div>

              <fieldset className="sf-fieldset">
                <legend>
                  {locale === "vi" ? "Phân công phòng chụp & ekip" : "Assign Room & Crew"}
                </legend>
                {groupedResources.length === 0 ? (
                  <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                    {locale === "vi"
                      ? 'Chưa có phòng chụp hoặc nhân sự. Hãy thêm tại tab "Phòng & Nhân sự".'
                      : 'No active studio resources. Add rooms or crew in "Rooms & Crew".'}
                  </p>
                ) : (
                  <div className="sf-resource-groups-wrap">
                    {groupedResources.map(([resType, items]) => (
                      <div key={resType} className="sf-resource-group">
                        <StatusBadge tone="neutral" dot={false}>
                          {resourceTypeLabel(resType)}
                        </StatusBadge>
                        {items.map((r) => (
                          <label key={r.id} className="sf-check-chip">
                            <input
                              type="checkbox"
                              data-testid={`svcbk-res-${r.code}`}
                              checked={selectedResourceIds.includes(r.id)}
                              onChange={() => toggleResource(r.id)}
                            />
                            <span>
                              {r.name} <span className="sf-muted">({r.code})</span>
                            </span>
                          </label>
                        ))}
                      </div>
                    ))}
                  </div>
                )}
              </fieldset>

              {/* Progressive Disclosure: Optional DressRent Linkage */}
              {rentalOrders.length > 0 && (
                <details className="sf-analytics-disclosure">
                  <summary className="sf-analytics-summary">
                    <SfIcon name="chevronDown" size={15} />
                    <span>
                      {locale === "vi"
                        ? "Tùy chọn nâng cao: Liên kết đơn thuê trang phục DressRent"
                        : "Advanced: Link DressRent rental order"}
                    </span>
                  </summary>
                  <div style={{ marginTop: "0.65rem", maxWidth: "420px" }}>
                    <label>
                      {locale === "vi" ? "Đơn thuê nháp DressRent" : "Draft Rental Order"}
                      <select
                        name="linkedRentalOrderId"
                        value={linkedRentalOrderId}
                        onChange={(e) => setLinkedRentalOrderId(e.target.value)}
                      >
                        <option value="">
                          {locale === "vi"
                            ? "Không liên kết (độc lập với lịch chụp)"
                            : "Do not link (independent booking)"}
                        </option>
                        {rentalOrders.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.orderCode} ({statusLabel(o.status)})
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                </details>
              )}

              <div className="sf-row" style={{ alignItems: "center", gap: "0.75rem" }}>
                <Button
                  type="submit"
                  variant="primary"
                  icon="plus"
                  data-testid="create-svcbk-btn"
                  disabled={busyId === "create" || publishedPackages.length === 0}
                >
                  {busyId === "create"
                    ? locale === "vi"
                      ? "Đang tạo lịch…"
                      : "Creating…"
                    : locale === "vi"
                      ? "Tạo lịch chụp nháp"
                      : "Create Draft Booking"}
                </Button>
                {isCreateDirty && (
                  <span className="sf-dirty-pill">
                    {locale === "vi" ? "Biểu mẫu chưa lưu" : "Draft form unsaved"}
                  </span>
                )}
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* Status Filter Toolbar */}
      <div className="sf-toolbar-row">
        <div
          className="sf-filter-pills"
          role="group"
          aria-label={locale === "vi" ? "Lọc lịch chụp theo trạng thái" : "Filter bookings"}
        >
          {BOOKING_FILTERS.map((f) => {
            const active = statusFilter === f.value;
            return (
              <button
                key={f.value}
                type="button"
                className={`sf-filter-pill${active ? " active" : ""}`}
                aria-pressed={active}
                onClick={() => setStatusFilter(f.value)}
              >
                {locale === "vi" ? f.labelVi : f.labelEn}
              </button>
            );
          })}
        </div>
        <span className="sf-muted sf-num" style={{ fontSize: "var(--sf-text-xs)" }}>
          {locale === "vi"
            ? `Hiển thị ${bookings.length} / ${totalBookings} lịch chụp`
            : `Showing ${bookings.length} of ${totalBookings} bookings`}
        </span>
      </div>

      {/* Bookings List + Detail Drawer Trigger */}
      <Card data-testid="service-bookings-table">
        <SectionHeader
          title={locale === "vi" ? "Danh sách lịch chụp" : "Bookings List"}
          count={bookings.length}
        />

        {loading && bookings.length === 0 ? (
          <SkeletonLines rows={3} label={t("loadingMetrics")} />
        ) : bookings.length === 0 ? (
          <EmptyState
            icon="calendar"
            title={
              locale === "vi"
                ? "Chưa có lịch chụp nào phù hợp"
                : "No photo bookings match this filter"
            }
            description={
              locale === "vi"
                ? "Tạo lịch chụp nháp phía trên hoặc chuyển bộ lọc trạng thái."
                : "Create a booking above or clear the status filter."
            }
            action={
              statusFilter !== "all" ? (
                <Button variant="secondary" size="sm" onClick={() => setStatusFilter("all")}>
                  {locale === "vi" ? "Xem tất cả" : "Show all"}
                </Button>
              ) : undefined
            }
          />
        ) : (
          <ul className="sf-ed-list">
            {bookings.map((b) => {
              const currentSessions = b.sessions.filter((s) => s.isCurrent);
              const hasCompletedSession = currentSessions.some(
                (s) => s.studioBooking.status === "completed",
              );
              const isExpanded = expandedBookingId === b.id;
              const isDraft = b.status === "draft";
              const rentalNotice = localizeRentalNotice(b.linkedRental?.notice, locale);
              const bookingConflicts = currentSessions.flatMap(
                (s) => conflictMap.get(s.studioBooking.id) ?? [],
              );

              return (
                <li
                  key={b.id}
                  className={`sf-ed-row sf-booking-row${isDraft ? " sf-ed-row-draft" : ""}`}
                  data-testid={`svcbk-row-${b.bookingCode}`}
                >
                  <div className="sf-booking-main">
                    <div className="sf-schedule-title-line">
                      <span className="sf-schedule-customer">{b.customerName}</span>
                      <span className="sf-schedule-code" translate="no">
                        {b.bookingCode}
                      </span>
                      <StatusBadge
                        tone={statusTone(b.status)}
                        data-testid={`svcbk-status-${b.bookingCode}`}
                        data-status={b.status.toUpperCase()}
                      >
                        {statusLabel(b.status)}
                      </StatusBadge>
                      {bookingConflicts.length > 0 && (
                        <StatusBadge tone="danger">
                          {locale === "vi" ? "Xung đột lịch" : "Conflict"}
                        </StatusBadge>
                      )}
                    </div>

                    <div className="sf-schedule-meta">
                      <span>
                        {b.packageSnapshot.packageName} (v{b.packageSnapshot.versionNumber})
                      </span>
                      <span className="sf-num">
                        {locale === "vi" ? "Giá tham khảo:" : "Ref:"}{" "}
                        {(b.packageSnapshot.referencePriceVnd ?? 0).toLocaleString("vi-VN")} VND
                      </span>
                    </div>

                    {/* Active sessions with direct session actions */}
                    <div className="sf-booking-sessions">
                      {currentSessions.map((s) => {
                        const sb = s.studioBooking;
                        const crew = sb.assignments.map((a) => a.resourceName).join(" · ");
                        return (
                          <div key={s.id} className="sf-session-strip">
                            <div className="sf-session-info">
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
                              {crew && <span className="sf-crew-line">{crew}</span>}
                            </div>
                            <div className="sf-session-actions">
                              {sb.status === "confirmed" && canConfirm && (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  data-testid={`reschedule-session-${b.bookingCode}`}
                                  onClick={() => openReschedule(b, s)}
                                >
                                  {locale === "vi" ? "Đổi giờ" : "Reschedule"}
                                </Button>
                              )}
                              {sb.status === "confirmed" && canManage && (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  icon="checkCircle"
                                  data-testid={`complete-session-${b.bookingCode}`}
                                  disabled={busyId === `complete-${sb.id}`}
                                  onClick={() => void handleCompleteSession(b, sb.id)}
                                >
                                  {locale === "vi" ? "Hoàn thành buổi chụp" : "Complete Session"}
                                </Button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Expandable Detail Section */}
                    {isExpanded && (
                      <div className="sf-detail-inset" data-testid={`svcbk-detail-${b.bookingCode}`}>
                        <div className="sf-detail-kv-grid">
                          <div>
                            <span className="sf-muted">
                              {locale === "vi" ? "Tiến độ vận hành:" : "Operational:"}
                            </span>{" "}
                            <strong
                              data-testid={`svcbk-op-status-${b.bookingCode}`}
                              data-status={b.operationalCompletionStatus}
                            >
                              {statusLabel(b.operationalCompletionStatus)}
                            </strong>
                          </div>
                          <div>
                            <span className="sf-muted">
                              {locale === "vi" ? "Thanh toán:" : "Settlement:"}
                            </span>{" "}
                            <span
                              data-testid={`svcbk-fin-status-${b.bookingCode}`}
                              data-status={b.financialSettlementStatus}
                            >
                              {statusLabel(b.financialSettlementStatus)}
                            </span>
                          </div>
                          <div className="sf-num">
                            <span className="sf-muted">
                              {locale === "vi" ? "Tạo lúc:" : "Created:"}
                            </span>{" "}
                            {formatTenantDisplayDateTime(b.createdAt)}
                          </div>
                          {rentalNotice && (
                            <div data-testid={`svcbk-rental-status-${b.bookingCode}`}>
                              <span className="sf-muted">{rentalNotice}</span>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Booking-level actions */}
                  <div className="sf-booking-actions">
                    {b.status === "draft" && canConfirm && (
                      <Button
                        variant="accent"
                        size="sm"
                        data-testid={`confirm-svcbk-${b.bookingCode}`}
                        disabled={busyId === `confirm-${b.id}`}
                        onClick={() => void handleConfirm(b)}
                      >
                        {locale === "vi" ? "Xác nhận lịch" : "Confirm Booking"}
                      </Button>
                    )}
                    {(b.status === "confirmed" || b.status === "in_production") &&
                      hasCompletedSession &&
                      canManageProduction &&
                      onStartProduction && (
                        <Button
                          variant="primary"
                          size="sm"
                          icon="arrowRight"
                          data-testid={`start-production-${b.bookingCode}`}
                          onClick={() => onStartProduction(b.id)}
                        >
                          {t("btnStartProduction")}
                        </Button>
                      )}
                    <Button
                      variant="secondary"
                      size="sm"
                      data-testid={`open-drawer-${b.bookingCode}`}
                      onClick={(e) => {
                        drawerTriggerRef.current = e.currentTarget;
                        setDrawerBookingId(b.id);
                      }}
                    >
                      {locale === "vi" ? "Quản lý & Cổng khách" : "Manage & Portal"}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-expanded={isExpanded}
                      onClick={() => setExpandedBookingId((prev) => (prev === b.id ? null : b.id))}
                    >
                      {isExpanded
                        ? locale === "vi"
                          ? "Ẩn chi tiết"
                          : "Hide"
                        : locale === "vi"
                          ? "Chi tiết"
                          : "Details"}
                    </Button>
                    {(b.status === "draft" || b.status === "confirmed") && canManage && (
                      <Button
                        variant="danger"
                        size="sm"
                        data-testid={`cancel-svcbk-${b.bookingCode}`}
                        onClick={() => {
                          setReschedTarget(null);
                          setCancelTarget(b);
                          setCancelReason("Khách hàng yêu cầu hủy lịch");
                        }}
                      >
                        {locale === "vi" ? "Hủy lịch" : "Cancel"}
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        {bookings.length < totalBookings && (
          <div style={{ marginTop: "0.9rem", display: "flex", justifyContent: "center" }}>
            <Button
              variant="secondary"
              size="sm"
              data-testid="load-more-bookings-btn"
              disabled={loadingMoreList}
              onClick={() => void handleLoadMoreBookings()}
            >
              {loadingMoreList
                ? locale === "vi"
                  ? "Đang tải thêm…"
                  : "Loading more…"
                : locale === "vi"
                  ? `Tải thêm lịch chụp (${bookings.length}/${totalBookings})`
                  : `Load more bookings (${bookings.length}/${totalBookings})`}
            </Button>
          </div>
        )}
      </Card>

      {/* Reusable Booking Detail Drawer (Desktop Right Slide-Over / Mobile Full Sheet) */}
      {drawerBooking && (
        <BookingDetailDrawer
          client={client}
          booking={drawerBooking}
          conflicts={drawerBooking.sessions
            .filter((s) => s.isCurrent)
            .flatMap((s) => conflictMap.get(s.studioBooking.id) ?? [])}
          rentalNotice={localizeRentalNotice(drawerBooking.linkedRental?.notice, locale)}
          canManage={canManage}
          canConfirm={canConfirm}
          canManageProduction={canManageProduction}
          canReadJourney={permissions.includes("customer_journey:read")}
          canManageJourney={permissions.includes("customer_journey:manage")}
          busyId={busyId}
          returnFocusTo={drawerTriggerRef.current}
          onClose={() => setDrawerBookingId(null)}
          onConfirm={(bk) => void handleConfirm(bk)}
          onReschedule={(bk, s) => openReschedule(bk, s)}
          onCompleteSession={(bk, sbId) => void handleCompleteSession(bk, sbId)}
          onStartProduction={onStartProduction}
          onCancel={(bk) => {
            setDrawerBookingId(null);
            setReschedTarget(null);
            setCancelTarget(bk);
            setCancelReason("Khách hàng yêu cầu hủy lịch");
          }}
        />
      )}
    </section>
  );
}
