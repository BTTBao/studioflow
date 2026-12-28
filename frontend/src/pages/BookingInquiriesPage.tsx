import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type {
  BookingInquiryStatusType,
  ServicePackageDTO,
  StaffBookingInquiryDTO,
  StudioFlowClient,
  TenantMemberDTO,
} from "../api/client";
import {
  AlertBanner,
  Button,
  EmptyState,
  SkeletonLines,
  StatusBadge,
  type SemanticTone,
} from "../components/ui/Primitives";
import {
  DEFAULT_TENANT_TIMEZONE,
  formatTenantDisplayDateTime,
  toVnIsoFromLocalInput,
} from "../utils/dates";

interface BookingInquiriesPageProps {
  client: StudioFlowClient;
  permissions: string[];
  onOpenBookings?: () => void;
}

const STATUS_META: Record<
  BookingInquiryStatusType,
  { label: string; shortLabel: string; tone: SemanticTone }
> = {
  new: { label: "Mới", shortLabel: "Mới", tone: "info" },
  contacting: { label: "Đang tư vấn", shortLabel: "Đang tư vấn", tone: "warning" },
  converted: { label: "Đã tạo lịch nháp", shortLabel: "Lịch nháp", tone: "success" },
  rejected: { label: "Từ chối", shortLabel: "Từ chối", tone: "danger" },
  cancelled: { label: "Đã hủy", shortLabel: "Đã hủy", tone: "neutral" },
};

const FILTER_TABS: Array<{ value: "all" | BookingInquiryStatusType; label: string }> = [
  { value: "all", label: "Tất cả" },
  { value: "new", label: "Mới" },
  { value: "contacting", label: "Đang tư vấn" },
  { value: "converted", label: "Đã tạo lịch nháp" },
  { value: "rejected", label: "Từ chối" },
  { value: "cancelled", label: "Đã hủy" },
];

function formatVnDate(ymd: string): string {
  const parts = ymd.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return ymd;
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "UTC",
  }).format(dt);
}

function getCustomerInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "KH";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[parts.length - 2][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function defaultStartLocalFromDate(ymd: string, slot: string | null): string {
  if (slot && slot.includes("13:30")) return `${ymd}T13:30`;
  if (slot && slot.includes("14:00")) return `${ymd}T14:00`;
  if (slot && slot.includes("17:30")) return `${ymd}T17:30`;
  return `${ymd}T09:00`;
}

function defaultEndLocalFromDate(ymd: string, slot: string | null): string {
  if (slot && slot.includes("13:30")) return `${ymd}T15:30`;
  if (slot && slot.includes("14:00")) return `${ymd}T16:00`;
  if (slot && slot.includes("17:30")) return `${ymd}T19:30`;
  return `${ymd}T11:00`;
}

export function BookingInquiriesPage({
  client,
  permissions,
  onOpenBookings,
}: BookingInquiriesPageProps) {
  const canRead = permissions.includes("public_inquiry:read");
  const canManage = permissions.includes("public_inquiry:manage");
  const canConvert =
    permissions.includes("public_inquiry:convert") &&
    permissions.includes("studio.service_booking:manage");
  const canReadMembers = permissions.includes("tenant.member:read");

  const [items, setItems] = useState<StaffBookingInquiryDTO[]>([]);
  const [total, setTotal] = useState(0);
  const [countsByStatus, setCountsByStatus] = useState<Record<string, number>>({});
  const [statusFilter, setStatusFilter] = useState<"all" | BookingInquiryStatusType>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mobilePane, setMobilePane] = useState<"list" | "detail">("list");
  const [detail, setDetail] = useState<StaffBookingInquiryDTO | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [members, setMembers] = useState<TenantMemberDTO[]>([]);
  const [packages, setPackages] = useState<ServicePackageDTO[]>([]);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Consultation form state
  const [consultNotes, setConsultNotes] = useState("");
  const [assignedStaffId, setAssignedStaffId] = useState("");

  // Contextual rejection disclosure
  const [showRejectPanel, setShowRejectPanel] = useState(false);
  const [rejectReason, setRejectReason] = useState("");

  // Focused conversion form disclosure
  const [showConvertForm, setShowConvertForm] = useState(false);
  const [selectedExistingCustomerId, setSelectedExistingCustomerId] = useState<string>("");
  const [selectedPackageVersionId, setSelectedPackageVersionId] = useState<string>("");
  const [convStartsAt, setConvStartsAt] = useState("");
  const [convEndsAt, setConvEndsAt] = useState("");
  const [convNotes, setConvNotes] = useState("");
  const [convIdemKey, setConvIdemKey] = useState("");

  const listAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(searchInput.trim()), 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const loadInbox = useCallback(async () => {
    if (!canRead) {
      setLoading(false);
      return;
    }
    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const res = await client.listBookingInquiries({
        status: statusFilter,
        search: debouncedSearch || undefined,
        limit: 50,
        offset: 0,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setItems(res.items);
      setTotal(res.total);
      setCountsByStatus(res.countsByStatus);
      setSelectedId((prev) => {
        if (prev && res.items.some((it) => it.id === prev)) return prev;
        return res.items.length > 0 ? res.items[0].id : null;
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu đặt lịch.");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [canRead, client, debouncedSearch, statusFilter]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  useEffect(() => {
    if (!canRead) return;
    if (canReadMembers) {
      void client
        .listTenantMembers()
        .then((list) => setMembers(list.filter((m) => m.isActive)))
        .catch(() => setMembers([]));
    }
    if (permissions.includes("studio.package:read")) {
      void client
        .listServicePackages({ status: "active", limit: 50, offset: 0 })
        .then((res) => setPackages(res.items.filter((p) => Boolean(p.activeVersionId))))
        .catch(() => setPackages([]));
    }
  }, [canRead, canReadMembers, client, permissions]);

  const loadDetail = useCallback(
    async (id: string) => {
      setDetailLoading(true);
      setError(null);
      try {
        const d = await client.getBookingInquiryDetail(id);
        setDetail(d);
        setConsultNotes(d.consultationNotes ?? "");
        setAssignedStaffId(d.assignedStaffUserId ?? "");
        setRejectReason(d.rejectionReason ?? "");
        setShowRejectPanel(false);
        setShowConvertForm(false);
        setSelectedExistingCustomerId(d.matchingCustomers[0]?.id ?? "");
        setSelectedPackageVersionId(
          d.packageVersionId ?? packages[0]?.activeVersionId ?? "",
        );
        setConvStartsAt(defaultStartLocalFromDate(d.preferredDate, d.preferredTimeSlot));
        setConvEndsAt(defaultEndLocalFromDate(d.preferredDate, d.preferredTimeSlot));
        setConvNotes(d.consultationNotes || d.customerMessage || "");
        setConvIdemKey(`conv-${d.id}-v${d.version}-${Date.now()}`);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Không thể tải chi tiết yêu cầu.");
      } finally {
        setDetailLoading(false);
      }
    },
    [client, packages],
  );

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [loadDetail, selectedId]);

  useEffect(() => {
    if (!showRejectPanel && !showConvertForm) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setShowRejectPanel(false);
        setShowConvertForm(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [showConvertForm, showRejectPanel]);

  const totalAllCount = useMemo(
    () => Object.values(countsByStatus).reduce((sum, n) => sum + n, 0),
    [countsByStatus],
  );

  const hasUnsavedConsultChanges = Boolean(
    detail &&
      (consultNotes.trim() !== (detail.consultationNotes ?? "").trim() ||
        assignedStaffId !== (detail.assignedStaffUserId ?? "")),
  );

  async function handleUpdateInquiry(
    nextStatus?: "new" | "contacting" | "rejected" | "cancelled",
  ) {
    if (!detail || !canManage) return;
    setBusyAction(nextStatus ? `status-${nextStatus}` : "save-notes");
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateBookingInquiry(detail.id, {
        expectedVersion: detail.version,
        status: nextStatus,
        assignedStaffUserId: assignedStaffId || null,
        consultationNotes: consultNotes.trim() || null,
        rejectionReason:
          nextStatus === "rejected" || nextStatus === "cancelled"
            ? rejectReason.trim() || null
            : detail.rejectionReason,
      });
      setDetail(updated);
      setShowRejectPanel(false);
      setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
      setNotice(
        nextStatus === "rejected"
          ? `Đã từ chối yêu cầu ${updated.inquiryCode}.`
          : nextStatus === "contacting"
            ? `Đã chuyển yêu cầu ${updated.inquiryCode} sang Đang tư vấn.`
            : `Đã lưu ghi chú cho yêu cầu ${updated.inquiryCode}.`,
      );
      void loadInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật yêu cầu đặt lịch.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleConvert(e: FormEvent) {
    e.preventDefault();
    if (!detail || !canConvert) return;
    if (!selectedPackageVersionId) {
      setError("Chọn gói chụp đã xuất bản trước khi tạo lịch nháp.");
      return;
    }
    setBusyAction("convert");
    setError(null);
    setNotice(null);
    try {
      const result = await client.convertBookingInquiryToDraft(
        detail.id,
        {
          expectedVersion: detail.version,
          existingCustomerId: selectedExistingCustomerId || null,
          packageVersionId: selectedPackageVersionId,
          startsAt: toVnIsoFromLocalInput(convStartsAt),
          endsAt: toVnIsoFromLocalInput(convEndsAt),
          studioTimezone: DEFAULT_TENANT_TIMEZONE,
          notes: convNotes.trim() || null,
        },
        convIdemKey || `conv-${detail.id}-v${detail.version}`,
      );
      setDetail(result.inquiry);
      setShowConvertForm(false);
      setNotice(
        `Đã chuyển yêu cầu ${result.inquiry.inquiryCode} thành Lịch chụp Nháp ${result.bookingCode} (${result.createdNewCustomer ? "tạo khách hàng mới" : "gắn khách hàng hiện có"}).`,
      );
      void loadInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chuyển yêu cầu thành lịch nháp.");
    } finally {
      setBusyAction(null);
    }
  }

  function handleSelectRow(id: string) {
    setSelectedId(id);
    setMobilePane("detail");
  }

  if (!canRead) {
    return (
      <section className="sf-stack" data-testid="inquiries-forbidden">
        <AlertBanner
          tone="warning"
          message="Tài khoản của bạn không có quyền xem Hộp thư yêu cầu đặt lịch trực tuyến."
        />
      </section>
    );
  }

  const isEligibleForActions =
    detail && (detail.status === "new" || detail.status === "contacting");
  const isFilteredEmpty = items.length === 0 && (statusFilter !== "all" || Boolean(debouncedSearch));

  return (
    <section className="sf-stack" data-testid="booking-inquiries-page">
      {error && <AlertBanner tone="danger" message={error} testId="inquiries-error" />}
      {notice && <AlertBanner tone="success" message={notice} testId="inquiries-notice" />}

      {/* Unified Lightweight Soft Minimal CRM Surface */}
      <div className={`sf-crm-shell is-mobile-${mobilePane}`}>
        {/* Top Toolbar: Lightweight Status Tabs + Integrated Search */}
        <div className="sf-crm-toolbar">
          <div className="sf-crm-tabs" role="tablist" aria-label="Lọc theo trạng thái yêu cầu">
            {FILTER_TABS.map((tab) => {
              const cnt =
                tab.value === "all" ? totalAllCount : countsByStatus[tab.value] ?? 0;
              const active = statusFilter === tab.value;
              return (
                <button
                  key={tab.value}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  data-testid={`inquiry-filter-${tab.value}`}
                  className={`sf-crm-tab${active ? " is-active" : ""}`}
                  onClick={() => {
                    setStatusFilter(tab.value);
                    setSelectedId(null);
                    setMobilePane("list");
                  }}
                >
                  <span>{tab.label}</span>
                  <span className="sf-crm-tab-count">{cnt}</span>
                </button>
              );
            })}
          </div>

          <div className="sf-crm-toolbar-controls">
            <div className="sf-crm-search-wrap">
              <svg
                className="sf-crm-search-icon"
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="M20 20l-3.5-3.5" strokeLinecap="round" />
              </svg>
              <input
                type="search"
                className="sf-crm-search-input"
                aria-label="Tìm yêu cầu theo mã, tên khách, số điện thoại"
                data-testid="inquiry-search-input"
                placeholder="Tìm mã INQ, tên, SĐT…"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
            </div>

            <button
              type="button"
              className="sf-crm-icon-btn"
              aria-label="Làm mới danh sách yêu cầu"
              title="Làm mới"
              onClick={() => void loadInbox()}
              disabled={loading}
            >
              <svg
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                <path d="M21 3v6h-6" />
              </svg>
            </button>
          </div>
        </div>

        {/* Empty Inbox State (Zero Inquiries Across Workspace) */}
        {!loading && items.length === 0 && !isFilteredEmpty ? (
          <div className="sf-crm-empty-full" data-testid="inquiry-inbox-empty">
            <EmptyState
              title="Chưa có yêu cầu đặt lịch trực tuyến"
              description="Khi khách hàng gửi yêu cầu từ website công khai của studio, danh sách tư vấn sẽ xuất hiện tại đây để đội ngũ tiếp nhận và chuyển thành lịch chụp nháp."
            />
          </div>
        ) : (
          <div className="sf-crm-split">
            {/* Left Pane: Scannable Inquiry List */}
            <aside className="sf-crm-list-pane" aria-label="Danh sách yêu cầu đặt lịch">
              {loading ? (
                <div className="sf-crm-pad">
                  <SkeletonLines rows={4} />
                </div>
              ) : items.length === 0 ? (
                <div className="sf-crm-pad">
                  <EmptyState
                    title="Không có yêu cầu phù hợp"
                    description="Thử đổi bộ lọc trạng thái hoặc từ khóa tìm kiếm."
                    action={
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          setStatusFilter("all");
                          setSearchInput("");
                        }}
                      >
                        Xem tất cả yêu cầu
                      </Button>
                    }
                  />
                </div>
              ) : (
                <>
                  <div className="sf-crm-list-meta">
                    <span>
                      {items.length} / {total} yêu cầu
                    </span>
                  </div>
                  <div className="sf-crm-list" data-testid="inquiry-list">
                    {items.map((item) => {
                      const meta = STATUS_META[item.status];
                      const isSelected = selectedId === item.id;
                      const isNew = item.status === "new";
                      return (
                        <button
                          key={item.id}
                          type="button"
                          data-testid={`inquiry-row-${item.inquiryCode}`}
                          aria-current={isSelected ? "true" : undefined}
                          className={`sf-crm-row${isSelected ? " is-selected" : ""}${isNew ? " is-new" : ""}`}
                          onClick={() => handleSelectRow(item.id)}
                        >
                          <span
                            className={`sf-crm-avatar${isNew ? " is-new" : ""}`}
                            aria-hidden="true"
                          >
                            {getCustomerInitials(item.customerName)}
                          </span>

                          <span className="sf-crm-row-content">
                            <span className="sf-crm-row-top">
                              <span className="sf-crm-row-name-wrap">
                                {isNew && (
                                  <span
                                    className="sf-crm-new-dot"
                                    title="Yêu cầu mới"
                                    aria-label="Yêu cầu mới"
                                  />
                                )}
                                <span className="sf-crm-row-name">{item.customerName}</span>
                              </span>
                              <span className={`sf-crm-status-text is-${meta.tone}`}>
                                {meta.shortLabel}
                              </span>
                            </span>

                            <span className="sf-crm-row-service">
                              {item.serviceNameSnapshot || "Tư vấn riêng"}
                            </span>

                            <span className="sf-crm-row-sub">
                              <span>{formatVnDate(item.preferredDate)}</span>
                              <span aria-hidden="true">·</span>
                              <span className="sf-crm-code-muted" translate="no">
                                {item.inquiryCode}
                              </span>
                            </span>
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </>
              )}
            </aside>

            {/* Right Pane: Structured Detail & Contextual Actions */}
            <div className="sf-crm-detail-pane" data-testid="inquiry-detail-panel">
              {!selectedId ? (
                <div className="sf-crm-pad">
                  <EmptyState
                    title="Chọn một yêu cầu để xử lý"
                    description="Xem thông tin liên hệ, ghi chú tư vấn và chuyển thành lịch chụp nháp."
                  />
                </div>
              ) : detailLoading || !detail ? (
                <div className="sf-crm-pad">
                  <SkeletonLines rows={5} />
                </div>
              ) : (
                <div className="sf-crm-detail-inner">
                  {/* Mobile Back Button */}
                  <button
                    type="button"
                    className="sf-crm-mobile-back"
                    data-testid="inquiry-mobile-back-btn"
                    onClick={() => setMobilePane("list")}
                  >
                    <svg
                      width="15"
                      height="15"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      aria-hidden="true"
                    >
                      <path d="M15 18l-6-6 6-6" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                    <span>Danh sách yêu cầu</span>
                  </button>

                  {/* Detail Header */}
                  <header className="sf-crm-detail-header">
                    <div className="sf-crm-detail-identity">
                      <span
                        className={`sf-crm-avatar is-lg${detail.status === "new" ? " is-new" : ""}`}
                        aria-hidden="true"
                      >
                        {getCustomerInitials(detail.customerName)}
                      </span>
                      <div className="sf-crm-detail-title-col">
                        <div className="sf-crm-detail-name-row">
                          <h2 className="sf-crm-detail-name" data-testid="inquiry-detail-name">
                            {detail.customerName}
                          </h2>
                          <StatusBadge
                            tone={STATUS_META[detail.status].tone}
                            data-testid="inquiry-detail-status"
                            data-status={detail.status}
                          >
                            {STATUS_META[detail.status].label}
                          </StatusBadge>
                        </div>
                        <div className="sf-crm-detail-meta">
                          <span
                            className="sf-crm-detail-code"
                            translate="no"
                            data-testid="inquiry-detail-code"
                          >
                            {detail.inquiryCode}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span>Gửi lúc {formatTenantDisplayDateTime(detail.createdAt)}</span>
                        </div>
                      </div>
                    </div>

                    {/* Contextual Primary Actions */}
                    {isEligibleForActions && (canConvert || canManage) && (
                      <div className="sf-crm-header-actions">
                        {canManage && detail.status === "new" && (
                          <Button
                            variant="secondary"
                            size="sm"
                            data-testid="inquiry-mark-contacting-btn"
                            disabled={busyAction !== null}
                            onClick={() => void handleUpdateInquiry("contacting")}
                          >
                            Đánh dấu Đang tư vấn
                          </Button>
                        )}
                        {canConvert && (
                          <Button
                            variant="primary"
                            size="sm"
                            data-testid="inquiry-open-convert-btn"
                            disabled={busyAction !== null}
                            onClick={() => {
                              setShowRejectPanel(false);
                              setShowConvertForm((v) => !v);
                            }}
                          >
                            {showConvertForm ? "Đóng tạo lịch nháp" : "Tạo Lịch chụp Nháp"}
                          </Button>
                        )}
                        {canManage && (
                          <button
                            type="button"
                            className="sf-crm-danger-link"
                            data-testid="inquiry-open-reject-btn"
                            disabled={busyAction !== null}
                            onClick={() => {
                              setShowConvertForm(false);
                              setShowRejectPanel((v) => !v);
                            }}
                          >
                            Từ chối
                          </button>
                        )}
                      </div>
                    )}
                  </header>

                  {/* Converted State Banner */}
                  {detail.status === "converted" && detail.linkedBookingCode && (
                    <AlertBanner
                      tone="success"
                      testId="inquiry-converted-banner"
                      message={`Đã chuyển thành Lịch chụp Nháp ${detail.linkedBookingCode}. Chọn phòng, phân công ekip và xác nhận trong mục Đặt lịch chụp.`}
                      action={
                        onOpenBookings ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            data-testid="inquiry-open-bookings-btn"
                            onClick={onOpenBookings}
                          >
                            Mở Đặt lịch chụp
                          </Button>
                        ) : undefined
                      }
                    />
                  )}

                  {/* Rejected / Cancelled Summary */}
                  {(detail.status === "rejected" || detail.status === "cancelled") &&
                    detail.rejectionReason && (
                      <div className="sf-crm-closed-note">
                        <span className="sf-crm-field-label">Lý do đã ghi nhận</span>
                        <p>{detail.rejectionReason}</p>
                      </div>
                    )}

                  {/* Contextual Rejection Panel — Shown ONLY when rejecting */}
                  {canManage && isEligibleForActions && showRejectPanel && (
                    <div
                      className="sf-crm-action-drawer is-danger"
                      data-testid="inquiry-reject-panel"
                    >
                      <div className="sf-crm-drawer-head">
                        <h3>Từ chối yêu cầu đặt lịch</h3>
                        <p>Yêu cầu sẽ chuyển sang trạng thái Từ chối và không tạo lịch chụp.</p>
                      </div>
                      <label className="sf-crm-drawer-field">
                        <span>Lý do từ chối (tùy chọn)</span>
                        <input
                          type="text"
                          data-testid="inquiry-reject-reason-input"
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                          placeholder="VD: Ngày dự kiến đã kín phòng chụp…"
                        />
                      </label>
                      <div className="sf-crm-drawer-actions">
                        <Button
                          variant="danger"
                          size="sm"
                          data-testid="inquiry-reject-btn"
                          disabled={busyAction !== null}
                          onClick={() => void handleUpdateInquiry("rejected")}
                        >
                          {busyAction === "status-rejected"
                            ? "Đang từ chối…"
                            : "Xác nhận từ chối"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setShowRejectPanel(false)}
                        >
                          Hủy
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Focused Draft Booking Conversion Panel */}
                  {canConvert && isEligibleForActions && showConvertForm && (
                    <form
                      onSubmit={(e) => void handleConvert(e)}
                      data-testid="inquiry-convert-form"
                      className="sf-crm-action-drawer"
                    >
                      <div className="sf-crm-drawer-head">
                        <h3>Tạo Lịch chụp Nháp</h3>
                        <p>
                          Chỉ tạo lịch ở trạng thái Nháp — không giữ phòng, không phân công ekip và
                          không phát sinh giao dịch tài chính.
                        </p>
                      </div>

                      <div className="sf-form-grid">
                        <label className="sf-form-span-2">
                          <span>Khách hàng liên kết</span>
                          <select
                            data-testid="inquiry-convert-customer-select"
                            value={selectedExistingCustomerId}
                            onChange={(e) => setSelectedExistingCustomerId(e.target.value)}
                          >
                            <option value="">
                              + Tạo khách hàng mới ({detail.customerName} — {detail.customerPhone})
                            </option>
                            {detail.matchingCustomers.map((c) => (
                              <option key={c.id} value={c.id}>
                                Dùng khách hàng hiện có: {c.fullName} ({c.phone})
                              </option>
                            ))}
                          </select>
                        </label>

                        <label className="sf-form-span-2">
                          <span>
                            Gói chụp đã xuất bản <span className="sf-req">*</span>
                          </span>
                          <select
                            data-testid="inquiry-convert-package-select"
                            value={selectedPackageVersionId}
                            onChange={(e) => setSelectedPackageVersionId(e.target.value)}
                            required
                          >
                            <option value="">Chọn gói chụp…</option>
                            {packages.map((p) =>
                              p.activeVersionId ? (
                                <option key={p.id} value={p.activeVersionId}>
                                  {p.name} ({p.code})
                                </option>
                              ) : null,
                            )}
                          </select>
                        </label>

                        <label>
                          <span>
                            Bắt đầu dự kiến <span className="sf-req">*</span>
                          </span>
                          <input
                            type="datetime-local"
                            data-testid="inquiry-convert-starts-input"
                            value={convStartsAt}
                            onChange={(e) => setConvStartsAt(e.target.value)}
                            required
                          />
                        </label>

                        <label>
                          <span>
                            Kết thúc dự kiến <span className="sf-req">*</span>
                          </span>
                          <input
                            type="datetime-local"
                            data-testid="inquiry-convert-ends-input"
                            value={convEndsAt}
                            onChange={(e) => setConvEndsAt(e.target.value)}
                            required
                          />
                        </label>

                        <label className="sf-form-span-2">
                          <span>Ghi chú lịch chụp nháp</span>
                          <textarea
                            rows={2}
                            value={convNotes}
                            onChange={(e) => setConvNotes(e.target.value)}
                          />
                        </label>
                      </div>

                      <div className="sf-crm-drawer-actions">
                        <Button
                          type="submit"
                          variant="primary"
                          size="sm"
                          data-testid="inquiry-confirm-convert-btn"
                          disabled={busyAction === "convert"}
                        >
                          {busyAction === "convert"
                            ? "Đang tạo lịch nháp…"
                            : "Xác nhận tạo Lịch chụp Nháp"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setShowConvertForm(false)}
                        >
                          Đóng
                        </Button>
                      </div>
                    </form>
                  )}

                  {/* Section 1: Contact & Shoot Preferences */}
                  <div className="sf-crm-section">
                    <h3 className="sf-crm-section-title">Thông tin liên hệ &amp; lịch mong muốn</h3>
                    <dl className="sf-crm-dl">
                      <div className="sf-crm-dl-item">
                        <dt>Số điện thoại</dt>
                        <dd>
                          <a
                            className="sf-inquiry-phone-link"
                            href={`tel:${detail.customerPhone.replace(/\s+/g, "")}`}
                          >
                            {detail.customerPhone}
                          </a>
                        </dd>
                      </div>
                      <div className="sf-crm-dl-item">
                        <dt>Email</dt>
                        <dd>
                          {detail.customerEmail ? (
                            <a
                              className="sf-crm-subtle-link"
                              href={`mailto:${detail.customerEmail}`}
                            >
                              {detail.customerEmail}
                            </a>
                          ) : (
                            <span className="sf-crm-muted">—</span>
                          )}
                        </dd>
                      </div>
                      <div className="sf-crm-dl-item">
                        <dt>Gói chụp quan tâm</dt>
                        <dd>{detail.serviceNameSnapshot || "Tư vấn riêng"}</dd>
                      </div>
                      <div className="sf-crm-dl-item">
                        <dt>Thời gian dự kiến</dt>
                        <dd className="sf-crm-tabular">
                          {formatVnDate(detail.preferredDate)}
                          {detail.preferredTimeSlot ? ` · ${detail.preferredTimeSlot}` : ""}
                        </dd>
                      </div>
                    </dl>
                  </div>

                  {/* Section 2: Customer Message */}
                  {detail.customerMessage && (
                    <div className="sf-crm-section">
                      <h3 className="sf-crm-section-title">Lời nhắn của khách hàng</h3>
                      <blockquote className="sf-crm-quote">{detail.customerMessage}</blockquote>
                    </div>
                  )}

                  {/* Section 3: Internal Consultation & Staff Assignment */}
                  {canManage && isEligibleForActions && (
                    <div className="sf-crm-section">
                      <h3 className="sf-crm-section-title">Tư vấn nội bộ</h3>
                      <div className="sf-form-grid">
                        {canReadMembers && (
                          <label className="sf-form-span-2">
                            <span>Nhân sự phụ trách tư vấn</span>
                            <select
                              value={assignedStaffId}
                              onChange={(e) => setAssignedStaffId(e.target.value)}
                            >
                              <option value="">Chưa phân công</option>
                              {members.map((m) => (
                                <option key={m.userId} value={m.userId}>
                                  {m.fullName} ({m.role})
                                </option>
                              ))}
                            </select>
                          </label>
                        )}
                        <label className="sf-form-span-2">
                          <span>Ghi chú trao đổi</span>
                          <textarea
                            rows={3}
                            data-testid="inquiry-consult-notes-input"
                            value={consultNotes}
                            onChange={(e) => setConsultNotes(e.target.value)}
                            placeholder="Ghi lại nhu cầu, concept hoặc lịch hẹn đã trao đổi với khách…"
                          />
                        </label>
                      </div>
                      <div className="sf-crm-notes-footer">
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid="inquiry-save-notes-btn"
                          disabled={busyAction !== null}
                          onClick={() => void handleUpdateInquiry()}
                        >
                          {busyAction === "save-notes" ? "Đang lưu…" : "Lưu ghi chú"}
                        </Button>
                        {hasUnsavedConsultChanges && (
                          <span className="sf-crm-unsaved-hint">Có thay đổi chưa lưu</span>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Read-only notes for closed/converted inquiries */}
                  {(!canManage || !isEligibleForActions) && detail.consultationNotes && (
                    <div className="sf-crm-section">
                      <h3 className="sf-crm-section-title">Ghi chú tư vấn đã lưu</h3>
                      <p className="sf-crm-readonly-note">{detail.consultationNotes}</p>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
