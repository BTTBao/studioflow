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
  Card,
  EmptyState,
  SectionHeader,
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
  { label: string; tone: SemanticTone }
> = {
  new: { label: "Mới", tone: "info" },
  contacting: { label: "Đang tư vấn", tone: "warning" },
  converted: { label: "Đã tạo lịch nháp", tone: "success" },
  rejected: { label: "Từ chối", tone: "danger" },
  cancelled: { label: "Đã hủy", tone: "neutral" },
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
  const parts = ymd.split("-");
  if (parts.length !== 3) return ymd;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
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
  const [rejectReason, setRejectReason] = useState("");

  // Conversion form state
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
      if (res.items.length > 0 && !selectedId) {
        setSelectedId(res.items[0].id);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu đặt lịch.");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [canRead, client, debouncedSearch, selectedId, statusFilter]);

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

  const totalAllCount = useMemo(
    () => Object.values(countsByStatus).reduce((sum, n) => sum + n, 0),
    [countsByStatus],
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
      setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
      setNotice(`Đã cập nhật yêu cầu ${updated.inquiryCode}.`);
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
      setError("Vui lòng chọn gói chụp đã xuất bản trước khi tạo lịch nháp.");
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
        `Đã chuyển yêu cầu ${result.inquiry.inquiryCode} thành Lịch chụp Nháp ${result.bookingCode} (${result.createdNewCustomer ? "đã tạo khách hàng mới" : "đã gắn khách hàng hiện có"}).`,
      );
      void loadInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chuyển yêu cầu thành lịch nháp.");
    } finally {
      setBusyAction(null);
    }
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

  return (
    <section className="sf-stack" data-testid="booking-inquiries-page">
      <Card>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            flexWrap: "wrap",
            gap: "0.75rem",
          }}
        >
          <SectionHeader
            title="Hộp thư yêu cầu đặt lịch"
            subtitle="Tiếp nhận yêu cầu từ website công khai, ghi chú tư vấn và chuyển thành Lịch chụp Nháp (chưa giữ phòng hay xác nhận tự động)."
          />
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadInbox()}
            disabled={loading}
          >
            Làm mới
          </Button>
        </div>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "0.5rem",
            alignItems: "center",
            justifyContent: "space-between",
            marginTop: "0.9rem",
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }} role="tablist">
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
                  className={`sf-chip-btn${active ? " is-active" : ""}`}
                  onClick={() => {
                    setStatusFilter(tab.value);
                    setSelectedId(null);
                  }}
                >
                  {tab.label} ({cnt})
                </button>
              );
            })}
          </div>

          <input
            type="search"
            aria-label="Tìm yêu cầu theo mã, tên khách, số điện thoại"
            data-testid="inquiry-search-input"
            placeholder="Tìm mã INQ, tên, SĐT..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            style={{ minWidth: "220px", maxWidth: "300px" }}
          />
        </div>
      </Card>

      {error && <AlertBanner tone="danger" message={error} testId="inquiries-error" />}
      {notice && <AlertBanner tone="success" message={notice} testId="inquiries-notice" />}

      <div className="sf-inquiry-split">
        {/* Left: Compact Inquiry List */}
        <Card style={{ padding: "0.85rem" }}>
          {loading ? (
            <SkeletonLines rows={4} />
          ) : items.length === 0 ? (
            <EmptyState
              title="Chưa có yêu cầu nào"
              description="Khi khách hàng gửi yêu cầu đặt lịch từ website công khai của studio, yêu cầu sẽ xuất hiện tại đây."
            />
          ) : (
            <div className="sf-stack" style={{ gap: "0.5rem" }} data-testid="inquiry-list">
              <div style={{ fontSize: "0.78rem", color: "#64748b", padding: "0 0.25rem" }}>
                Hiển thị {items.length} / {total} yêu cầu
              </div>
              {items.map((item) => {
                const meta = STATUS_META[item.status];
                const isSelected = selectedId === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    data-testid={`inquiry-row-${item.inquiryCode}`}
                    onClick={() => setSelectedId(item.id)}
                    style={{
                      textAlign: "left",
                      width: "100%",
                      padding: "0.8rem 0.9rem",
                      borderRadius: "10px",
                      border: isSelected
                        ? "1.5px solid var(--sf-primary)"
                        : "1px solid var(--sf-border, #e2e8f0)",
                      background: isSelected
                        ? "var(--sf-brand-soft, #eff4fb)"
                        : "#ffffff",
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      gap: "0.3rem",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "0.5rem",
                      }}
                    >
                      <strong style={{ fontSize: "0.9rem", color: "var(--sf-ink)" }}>
                        {item.customerName}
                      </strong>
                      <StatusBadge tone={meta.tone} data-status={item.status}>
                        {meta.label}
                      </StatusBadge>
                    </div>
                    <div style={{ fontSize: "0.8rem", color: "#475569" }}>
                      <code>{item.inquiryCode}</code> ·{" "}
                      {item.serviceNameSnapshot || "Tư vấn chung"}
                    </div>
                    <div style={{ fontSize: "0.78rem", color: "#64748b" }}>
                      Ngày dự kiến: {formatVnDate(item.preferredDate)}
                      {item.preferredTimeSlot ? ` · ${item.preferredTimeSlot}` : ""}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* Right: Inquiry Detail & Conversion Panel */}
        <Card data-testid="inquiry-detail-panel">
          {!selectedId ? (
            <EmptyState
              title="Chọn một yêu cầu để xem chi tiết"
              description="Xem thông tin khách hàng, ghi chú tư vấn và chuyển thành lịch chụp nháp."
            />
          ) : detailLoading || !detail ? (
            <SkeletonLines rows={5} />
          ) : (
            <div className="sf-stack" style={{ gap: "1rem" }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  flexWrap: "wrap",
                  gap: "0.6rem",
                }}
              >
                <div>
                  <h3 style={{ margin: 0, fontSize: "1.1rem" }} data-testid="inquiry-detail-name">
                    {detail.customerName}
                  </h3>
                  <div style={{ fontSize: "0.82rem", color: "#64748b", marginTop: "0.2rem" }}>
                    <code data-testid="inquiry-detail-code">{detail.inquiryCode}</code> · Gửi lúc{" "}
                    {formatTenantDisplayDateTime(detail.createdAt)}
                  </div>
                </div>
                <StatusBadge
                  tone={STATUS_META[detail.status].tone}
                  data-testid="inquiry-detail-status"
                  data-status={detail.status}
                >
                  {STATUS_META[detail.status].label}
                </StatusBadge>
              </div>

              <div className="sf-form-grid" style={{ background: "#f8fafc", padding: "0.85rem", borderRadius: "10px" }}>
                <div>
                  <div style={{ fontSize: "0.76rem", color: "#64748b" }}>Số điện thoại</div>
                  <div style={{ fontWeight: 500 }}>
                    <a href={`tel:${detail.customerPhone.replace(/\s+/g, "")}`}>
                      {detail.customerPhone}
                    </a>
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "0.76rem", color: "#64748b" }}>Email</div>
                  <div>{detail.customerEmail || "—"}</div>
                </div>
                <div>
                  <div style={{ fontSize: "0.76rem", color: "#64748b" }}>Gói chụp quan tâm</div>
                  <div style={{ fontWeight: 500 }}>
                    {detail.serviceNameSnapshot || "Tư vấn chung"}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "0.76rem", color: "#64748b" }}>Thời gian dự kiến</div>
                  <div>
                    {formatVnDate(detail.preferredDate)}
                    {detail.preferredTimeSlot ? ` · ${detail.preferredTimeSlot}` : ""}
                  </div>
                </div>
                {detail.customerMessage && (
                  <div className="sf-form-span-2">
                    <div style={{ fontSize: "0.76rem", color: "#64748b" }}>Lời nhắn khách hàng</div>
                    <div style={{ whiteSpace: "pre-line", marginTop: "0.2rem" }}>
                      {detail.customerMessage}
                    </div>
                  </div>
                )}
              </div>

              {detail.status === "converted" && detail.linkedBookingCode && (
                <AlertBanner
                  tone="success"
                  testId="inquiry-converted-banner"
                  message={`Yêu cầu đã được chuyển thành Lịch chụp Nháp: ${detail.linkedBookingCode}. Vui lòng chọn phòng, ekip và xác nhận trong mục Đặt lịch chụp.`}
                  action={
                    onOpenBookings ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        data-testid="inquiry-open-bookings-btn"
                        onClick={onOpenBookings}
                      >
                        Mở Đặt lịch chụp →
                      </Button>
                    ) : undefined
                  }
                />
              )}

              {/* Consultation & Status Management */}
              {canManage && isEligibleForActions && (
                <div className="sf-stack" style={{ gap: "0.75rem", borderTop: "1px solid var(--sf-border, #e2e8f0)", paddingTop: "0.9rem" }}>
                  <div className="sf-form-grid">
                    {canReadMembers && (
                      <label>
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
                    <label>
                      <span>Lý do từ chối / hủy (nếu có)</span>
                      <input
                        type="text"
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        placeholder="VD: Ngày dự kiến đã kín lịch"
                      />
                    </label>
                    <label className="sf-form-span-2">
                      <span>Ghi chú tư vấn nội bộ</span>
                      <textarea
                        rows={3}
                        data-testid="inquiry-consult-notes-input"
                        value={consultNotes}
                        onChange={(e) => setConsultNotes(e.target.value)}
                        placeholder="Ghi lại nội dung đã trao đổi với khách hàng..."
                      />
                    </label>
                  </div>

                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      data-testid="inquiry-save-notes-btn"
                      disabled={busyAction !== null}
                      onClick={() => void handleUpdateInquiry()}
                    >
                      Lưu ghi chú
                    </Button>
                    {detail.status === "new" && (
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
                        onClick={() => setShowConvertForm((v) => !v)}
                      >
                        {showConvertForm ? "Đóng biểu mẫu chuyển đổi" : "Chuyển thành Lịch chụp Nháp"}
                      </Button>
                    )}
                    <Button
                      variant="danger"
                      size="sm"
                      data-testid="inquiry-reject-btn"
                      disabled={busyAction !== null}
                      onClick={() => void handleUpdateInquiry("rejected")}
                    >
                      Từ chối
                    </Button>
                  </div>
                </div>
              )}

              {/* Convert to Draft Service Booking Form */}
              {canConvert && isEligibleForActions && showConvertForm && (
                <form
                  onSubmit={(e) => void handleConvert(e)}
                  data-testid="inquiry-convert-form"
                  style={{
                    border: "1px solid var(--sf-border, #cbd5e1)",
                    borderRadius: "10px",
                    padding: "1rem",
                    background: "#f8fafc",
                    display: "flex",
                    flexDirection: "column",
                    gap: "0.85rem",
                  }}
                >
                  <SectionHeader
                    title="Chuyển thành Lịch chụp Nháp (Draft)"
                    subtitle="Thao tác này chỉ tạo lịch chụp ở trạng thái Nháp — không tự động giữ phòng, không phân công ekip và không tạo giao dịch tài chính."
                  />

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
                        Gói chụp (phiên bản đã xuất bản) <span className="sf-req">*</span>
                      </span>
                      <select
                        data-testid="inquiry-convert-package-select"
                        value={selectedPackageVersionId}
                        onChange={(e) => setSelectedPackageVersionId(e.target.value)}
                        required
                      >
                        <option value="">Chọn gói chụp...</option>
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

                  <div style={{ display: "flex", gap: "0.5rem" }}>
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
                      variant="secondary"
                      size="sm"
                      onClick={() => setShowConvertForm(false)}
                    >
                      Hủy
                    </Button>
                  </div>
                </form>
              )}
            </div>
          )}
        </Card>
      </div>
    </section>
  );
}
