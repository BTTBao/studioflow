import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  type StaffRentalInquiryDTO,
  type StudioFlowClient,
  type TenantMemberDTO,
} from "../api/client";
import {
  AlertBanner,
  Button,
  EmptyState,
  SectionHeader,
  SkeletonLines,
  StatusBadge,
} from "../components/ui/Primitives";

interface Props {
  client: StudioFlowClient;
  permissions: string[];
  onOpenDraftOrders?: () => void;
}

type StatusFilter = "all" | "new" | "contacting" | "converted" | "rejected" | "cancelled";

const STATUS_TABS: Array<{ id: StatusFilter; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "new", label: "Mới" },
  { id: "contacting", label: "Đang tư vấn" },
  { id: "converted", label: "Đã tạo đơn nháp" },
  { id: "rejected", label: "Từ chối" },
];

const STATUS_META: Record<
  StaffRentalInquiryDTO["status"],
  { label: string; tone: "info" | "warning" | "success" | "danger" | "neutral" }
> = {
  new: { label: "Mới", tone: "info" },
  contacting: { label: "Đang tư vấn", tone: "warning" },
  converted: { label: "Đã tạo đơn nháp", tone: "success" },
  rejected: { label: "Đã từ chối", tone: "danger" },
  cancelled: { label: "Đã hủy", tone: "neutral" },
};

function formatVnDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function toDatetimeLocalValue(isoDate: string, hour: number): string {
  return `${isoDate}T${String(hour).padStart(2, "0")}:00`;
}

export function RentalInquiriesPage({ client, permissions, onOpenDraftOrders }: Props) {
  const canManage = permissions.includes("rental.inquiry:manage");
  const canWriteOrder = permissions.includes("rental.order:write");
  const canReadMembers = permissions.includes("tenant.member:read");

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [items, setItems] = useState<StaffRentalInquiryDTO[]>([]);
  const [countsByStatus, setCountsByStatus] = useState<Record<string, number>>({});
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<StaffRentalInquiryDTO | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [mobilePane, setMobilePane] = useState<"list" | "detail">("list");

  const [members, setMembers] = useState<TenantMemberDTO[]>([]);
  const [assignedStaffId, setAssignedStaffId] = useState("");
  const [consultNotes, setConsultNotes] = useState("");
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // Convert-to-draft-order form state
  const [showConvertForm, setShowConvertForm] = useState(false);
  const [selectedCustomerId, setSelectedCustomerId] = useState("");
  const [convStartsAt, setConvStartsAt] = useState("");
  const [convEndsAt, setConvEndsAt] = useState("");
  const [selectedAssetIds, setSelectedAssetIds] = useState<string[]>([]);
  const [convNotes, setConvNotes] = useState("");

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(searchInput.trim()), 260);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    if (!canReadMembers) return;
    void client
      .listTenantMembers()
      .then((m) => setMembers(m.filter((x) => x.isActive)))
      .catch(() => setMembers([]));
  }, [canReadMembers, client]);

  const loadInbox = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.listRentalInquiries({
        status: statusFilter === "all" ? undefined : statusFilter,
        search: debouncedSearch || undefined,
        limit: 50,
        offset: 0,
      });
      setItems(data.items);
      setTotal(data.total);
      setCountsByStatus(data.countsByStatus);
      setSelectedId((prev) => {
        if (prev && data.items.some((x) => x.id === prev)) return prev;
        return data.items[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu thuê đồ.");
    } finally {
      setLoading(false);
    }
  }, [client, debouncedSearch, statusFilter]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const loadDetail = useCallback(
    async (id: string) => {
      setDetailLoading(true);
      setError(null);
      try {
        const d = await client.getRentalInquiryDetail(id);
        setDetail(d);
        setAssignedStaffId(d.assignedStaffUserId ?? "");
        setConsultNotes(d.consultationNotes ?? "");
        setShowRejectBox(false);
        setRejectReason("");
        setShowConvertForm(false);
        setSelectedCustomerId(d.matchingCustomers[0]?.id ?? "");
        setConvStartsAt(toDatetimeLocalValue(d.requestedStartDate, 9));
        setConvEndsAt(toDatetimeLocalValue(d.requestedEndDate, 19));
        // Pre-select first available physical asset per requested product (staff can override manually)
        const autoPicked: string[] = [];
        for (const it of d.items) {
          const match = d.candidateAssets.find(
            (a) =>
              a.productId === it.productId &&
              a.isAvailableForWindow &&
              !autoPicked.includes(a.assetId) &&
              (!it.preferredSizeLabel ||
                (a.sizeLabel ?? "").toLowerCase() === it.preferredSizeLabel.toLowerCase()),
          );
          if (match) autoPicked.push(match.assetId);
        }
        setSelectedAssetIds(autoPicked);
        setConvNotes(
          d.customerNotes ? `Yêu cầu khách: ${d.customerNotes}` : `Chuyển từ ${d.inquiryCode}`,
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Không thể tải chi tiết yêu cầu thuê đồ.");
      } finally {
        setDetailLoading(false);
      }
    },
    [client],
  );

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [loadDetail, selectedId]);

  async function handleUpdate(nextStatus?: "new" | "contacting" | "rejected" | "cancelled") {
    if (!detail || !canManage) return;
    setBusyAction(nextStatus ?? "save-notes");
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateRentalInquiry(detail.id, {
        expectedVersion: detail.version,
        status: nextStatus,
        assignedStaffUserId: assignedStaffId || null,
        consultationNotes: consultNotes.trim() || null,
        rejectionReason: nextStatus === "rejected" ? rejectReason.trim() : undefined,
      });
      setDetail(updated);
      setShowRejectBox(false);
      setNotice("Đã cập nhật yêu cầu thuê trang phục.");
      await loadInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật yêu cầu thuê trang phục.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleConvertToDraftOrder(e: FormEvent) {
    e.preventDefault();
    if (!detail || !canManage || !canWriteOrder) return;
    setBusyAction("convert");
    setError(null);
    setNotice(null);
    try {
      const res = await client.convertRentalInquiryToDraftOrder(
        detail.id,
        {
          expectedVersion: detail.version,
          existingCustomerId: selectedCustomerId || null,
          startsAt: new Date(convStartsAt).toISOString(),
          endsAt: new Date(convEndsAt).toISOString(),
          assetIds: selectedAssetIds,
          notes: convNotes.trim() || null,
        },
        `conv-rinq-${detail.id}-v${detail.version}`,
      );
      setDetail(res.inquiry);
      setShowConvertForm(false);
      setNotice(
        `Đã tạo Đơn thuê Nháp ${res.orderCode} (${res.draftItemCount} tài sản vật lý, chưa giữ chỗ tự động).`,
      );
      await loadInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chuyển đổi sang đơn thuê nháp.");
    } finally {
      setBusyAction(null);
    }
  }

  function toggleAssetSelection(assetId: string) {
    setSelectedAssetIds((prev) =>
      prev.includes(assetId) ? prev.filter((x) => x !== assetId) : [...prev, assetId],
    );
  }

  const allCount = Object.values(countsByStatus).reduce((acc, v) => acc + v, 0);
  const isEligibleForActions = detail && (detail.status === "new" || detail.status === "contacting");

  return (
    <section className="sf-stack" data-testid="rental-inquiries-page">
      <SectionHeader
        title="Yêu cầu thuê trang phục"
        subtitle="Tiếp nhận yêu cầu tư vấn DressRent từ website, kiểm tra tồn kho thực tế và chuyển thành Đơn thuê Nháp."
      />

      {error && <AlertBanner tone="danger" message={error} />}
      {notice && <AlertBanner tone="success" message={notice} />}

      <div className={`sf-crm-shell is-mobile-${mobilePane}`}>
        <div className="sf-crm-toolbar">
          <div className="sf-crm-tabs" role="tablist" aria-label="Lọc trạng thái yêu cầu thuê đồ">
            {STATUS_TABS.map((tab) => {
              const cnt = tab.id === "all" ? allCount : countsByStatus[tab.id] ?? 0;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={statusFilter === tab.id}
                  className={`sf-crm-tab${statusFilter === tab.id ? " is-active" : ""}`}
                  data-testid={`rental-inq-filter-${tab.id}`}
                  onClick={() => {
                    setStatusFilter(tab.id);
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
              <input
                type="search"
                className="sf-crm-search-input"
                aria-label="Tìm yêu cầu thuê theo mã RINQ, tên khách, số điện thoại"
                data-testid="rental-inq-search-input"
                placeholder="Tìm mã RINQ, tên, SĐT…"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
            </div>
            <Button variant="secondary" size="sm" onClick={() => void loadInbox()} disabled={loading}>
              Làm mới
            </Button>
          </div>
        </div>

        {!loading && items.length === 0 && statusFilter === "all" && !debouncedSearch ? (
          <div className="sf-crm-empty-full" data-testid="rental-inq-empty">
            <EmptyState
              title="Chưa có yêu cầu thuê trang phục nào"
              description="Khi khách hàng gửi yêu cầu từ Tủ trang phục trên website công khai, danh sách sẽ xuất hiện tại đây để nhân sự kiểm tra lịch trống thực tế."
            />
          </div>
        ) : (
          <div className="sf-crm-split">
            {/* Left List Pane */}
            <aside className="sf-crm-list-pane" aria-label="Danh sách yêu cầu thuê trang phục">
              {loading ? (
                <div className="sf-crm-pad">
                  <SkeletonLines rows={4} />
                </div>
              ) : items.length === 0 ? (
                <div className="sf-crm-pad">
                  <EmptyState title="Không có yêu cầu phù hợp bộ lọc" />
                </div>
              ) : (
                <>
                  <div className="sf-crm-list-meta">
                    <span>
                      {items.length} / {total} yêu cầu
                    </span>
                  </div>
                  <div className="sf-crm-list" data-testid="rental-inq-list">
                    {items.map((item) => {
                      const meta = STATUS_META[item.status];
                      const isSelected = item.id === selectedId;
                      const isNew = item.status === "new";
                      return (
                        <button
                          key={item.id}
                          type="button"
                          aria-current={isSelected ? "true" : undefined}
                          className={`sf-crm-row${isSelected ? " is-selected" : ""}${isNew ? " is-new" : ""}`}
                          data-testid={`rental-inq-row-${item.inquiryCode}`}
                          onClick={() => {
                            setSelectedId(item.id);
                            setMobilePane("detail");
                          }}
                        >
                          <span
                            className={`sf-crm-avatar${isNew ? " is-new" : ""}`}
                            aria-hidden="true"
                          >
                            {getInitials(item.customerName)}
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
                                {meta.label}
                              </span>
                            </span>
                            <span className="sf-crm-row-service">
                              {item.items.map((x) => x.productNameSnapshot).join(", ")}
                            </span>
                            <span className="sf-crm-row-sub">
                              <span>
                                {formatVnDate(item.requestedStartDate)} –{" "}
                                {formatVnDate(item.requestedEndDate)}
                              </span>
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

            {/* Right Detail Pane */}
            <div className="sf-crm-detail-pane">
              {detailLoading ? (
                <div className="sf-crm-pad">
                  <SkeletonLines rows={6} />
                </div>
              ) : !detail ? (
                <div className="sf-crm-pad">
                  <EmptyState title="Chọn một yêu cầu để xem chi tiết" />
                </div>
              ) : (
                <div className="sf-crm-detail-inner">
                  <button
                    type="button"
                    className="sf-crm-mobile-back"
                    onClick={() => setMobilePane("list")}
                  >
                    ← Quay lại danh sách
                  </button>

                  <div className="sf-crm-detail-header">
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
                        <h2 style={{ margin: 0, fontSize: "1.2rem" }} data-testid="rental-inq-detail-name">
                          {detail.customerName}
                        </h2>
                        <StatusBadge
                          tone={STATUS_META[detail.status].tone}
                          data-testid="rental-inq-detail-status"
                          data-status={detail.status}
                        >
                          {STATUS_META[detail.status].label}
                        </StatusBadge>
                      </div>
                      <p className="sf-muted sf-crm-tabular" style={{ margin: "0.2rem 0 0", fontSize: "0.84rem" }}>
                        <strong data-testid="rental-inq-detail-code">{detail.inquiryCode}</strong> ·
                        Thời gian thuê dự kiến: {formatVnDate(detail.requestedStartDate)} –{" "}
                        {formatVnDate(detail.requestedEndDate)}
                      </p>
                    </div>

                    {canManage && isEligibleForActions && (
                      <div className="sf-crm-header-actions">
                        {detail.status === "new" && (
                          <Button
                            variant="secondary"
                            size="sm"
                            data-testid="rental-inq-mark-contacting-btn"
                            disabled={busyAction !== null}
                            onClick={() => void handleUpdate("contacting")}
                          >
                            Đánh dấu Đang tư vấn
                          </Button>
                        )}
                        {canWriteOrder && (
                          <Button
                            variant="primary"
                            size="sm"
                            data-testid="rental-inq-open-convert-btn"
                            disabled={busyAction !== null}
                            onClick={() => {
                              setShowConvertForm((v) => !v);
                              setShowRejectBox(false);
                            }}
                          >
                            Chuyển thành Đơn thuê Nháp
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          data-testid="rental-inq-open-reject-btn"
                          disabled={busyAction !== null}
                          onClick={() => {
                            setShowRejectBox((v) => !v);
                            setShowConvertForm(false);
                          }}
                        >
                          Từ chối
                        </Button>
                      </div>
                    )}
                  </div>

                  {/* Converted Banner */}
                  {detail.status === "converted" && detail.linkedRentalOrderCode && (
                    <div
                      className="sf-crm-converted-banner"
                      data-testid="rental-inq-converted-banner"
                    >
                      <span>
                        Đã chuyển sang Đơn thuê Nháp{" "}
                        <strong>{detail.linkedRentalOrderCode}</strong> (chưa xác nhận hay giữ hàng tự động).
                      </span>
                      {onOpenDraftOrders && (
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid="rental-inq-open-orders-btn"
                          onClick={onOpenDraftOrders}
                        >
                          Mở Đơn thuê Nháp →
                        </Button>
                      )}
                    </div>
                  )}

                  {/* Contextual Reject Panel */}
                  {showRejectBox && (
                    <div className="sf-crm-action-drawer">
                      <label style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                        <span style={{ fontSize: "0.84rem", fontWeight: 600 }}>
                          Lý do từ chối yêu cầu thuê *
                        </span>
                        <input
                          type="text"
                          data-testid="rental-inq-reject-reason-input"
                          placeholder="VD: Mẫu đã kín lịch trong ngày khách yêu cầu…"
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                        />
                      </label>
                      <div className="sf-crm-drawer-actions">
                        <Button
                          variant="danger"
                          size="sm"
                          data-testid="rental-inq-confirm-reject-btn"
                          disabled={busyAction !== null || !rejectReason.trim()}
                          onClick={() => void handleUpdate("rejected")}
                        >
                          Xác nhận từ chối
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setShowRejectBox(false)}>
                          Hủy
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Contextual Convert to DressRent Draft Order Form */}
                  {showConvertForm && (
                    <form
                      className="sf-crm-action-drawer"
                      data-testid="rental-inq-convert-form"
                      onSubmit={(e) => void handleConvertToDraftOrder(e)}
                    >
                      <h3 style={{ margin: "0 0 0.5rem", fontSize: "0.98rem" }}>
                        Tạo Đơn thuê Nháp (chọn thủ công tài sản vật lý đủ điều kiện)
                      </h3>
                      <div className="sf-form-grid">
                        <label className="sf-form-span-2">
                          <span>Khách hàng liên kết</span>
                          <select
                            data-testid="rental-inq-convert-customer-select"
                            value={selectedCustomerId}
                            onChange={(e) => setSelectedCustomerId(e.target.value)}
                          >
                            <option value="">
                              + Tạo khách hàng mới ({detail.customerName} — {detail.customerPhone})
                            </option>
                            {detail.matchingCustomers.map((c) => (
                              <option key={c.id} value={c.id}>
                                Dùng khách hiện có: {c.fullName} ({c.phone})
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          <span>Thời gian nhận *</span>
                          <input
                            type="datetime-local"
                            value={convStartsAt}
                            onChange={(e) => setConvStartsAt(e.target.value)}
                            required
                          />
                        </label>
                        <label>
                          <span>Thời gian trả *</span>
                          <input
                            type="datetime-local"
                            value={convEndsAt}
                            onChange={(e) => setConvEndsAt(e.target.value)}
                            required
                          />
                        </label>
                      </div>

                      {/* Manual Physical Asset Selection with Live Availability */}
                      <div style={{ marginTop: "0.75rem" }}>
                        <p style={{ margin: "0 0 0.45rem", fontSize: "0.84rem", fontWeight: 600 }}>
                          Chọn tài sản vật lý đưa vào Đơn thuê Nháp (đã kiểm tra lịch giữ chỗ & bảo trì thực tế):
                        </p>
                        {detail.candidateAssets.length === 0 ? (
                          <p className="sf-muted" style={{ fontSize: "0.84rem", margin: 0 }}>
                            Chưa có tài sản vật lý nào trong kho cho các mẫu được hỏi — đơn nháp vẫn có thể tạo trước và gán đồ sau.
                          </p>
                        ) : (
                          <div className="sf-stack" style={{ gap: "0.4rem" }}>
                            {detail.candidateAssets.map((a) => (
                              <label
                                key={a.assetId}
                                style={{
                                  display: "flex",
                                  alignItems: "center",
                                  justifyContent: "space-between",
                                  gap: "0.75rem",
                                  padding: "0.55rem 0.75rem",
                                  borderRadius: "10px",
                                  border: "1px solid var(--sf-border)",
                                  background: a.isAvailableForWindow ? "#ffffff" : "#f8fafc",
                                  opacity: a.isAvailableForWindow ? 1 : 0.72,
                                }}
                              >
                                <span style={{ display: "flex", alignItems: "center", gap: "0.55rem" }}>
                                  <input
                                    type="checkbox"
                                    data-testid={`rental-inq-asset-chk-${a.assetCode}`}
                                    checked={selectedAssetIds.includes(a.assetId)}
                                    disabled={!a.isAvailableForWindow}
                                    onChange={() => toggleAssetSelection(a.assetId)}
                                  />
                                  <span>
                                    <strong>{a.assetCode}</strong>
                                    {a.sizeLabel ? ` · Size ${a.sizeLabel}` : ""}
                                    {a.color ? ` · ${a.color}` : ""} ({a.conditionGrade})
                                  </span>
                                </span>
                                <StatusBadge
                                  tone={a.isAvailableForWindow ? "success" : "danger"}
                                  dot={false}
                                >
                                  {a.isAvailableForWindow
                                    ? "Trống lịch"
                                    : a.unavailableReason ?? "Không sẵn sàng"}
                                </StatusBadge>
                              </label>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="sf-crm-drawer-actions" style={{ marginTop: "0.85rem" }}>
                        <Button
                          type="submit"
                          variant="primary"
                          size="sm"
                          data-testid="rental-inq-confirm-convert-btn"
                          disabled={busyAction === "convert"}
                        >
                          {busyAction === "convert"
                            ? "Đang tạo đơn nháp…"
                            : "Xác nhận tạo Đơn thuê Nháp"}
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

                  {/* Requested Costumes & Contact Details */}
                  <div className="sf-crm-section">
                    <h3 className="sf-crm-section-title">Trang phục khách quan tâm</h3>
                    <ul style={{ margin: 0, paddingLeft: "1.15rem", display: "grid", gap: "0.35rem" }}>
                      {detail.items.map((it) => (
                        <li key={it.id}>
                          <strong>{it.productNameSnapshot}</strong>
                          {it.preferredSizeLabel ? ` — Size ${it.preferredSizeLabel}` : ""}
                          {it.preferredColor ? ` (${it.preferredColor})` : ""} · SL: {it.quantity}
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="sf-crm-section">
                    <h3 className="sf-crm-section-title">Thông tin liên hệ</h3>
                    <dl className="sf-crm-dl">
                      <div className="sf-crm-dl-item">
                        <dt>Số điện thoại</dt>
                        <dd>{detail.customerPhone}</dd>
                      </div>
                      <div className="sf-crm-dl-item">
                        <dt>Email</dt>
                        <dd>{detail.customerEmail || "—"}</dd>
                      </div>
                    </dl>
                    {detail.customerNotes && (
                      <blockquote className="sf-crm-quote" style={{ marginTop: "0.65rem" }}>
                        {detail.customerNotes}
                      </blockquote>
                    )}
                  </div>

                  {/* Internal Consultation Notes */}
                  {canManage && isEligibleForActions && (
                    <div className="sf-crm-section">
                      <h3 className="sf-crm-section-title">Ghi chú tư vấn nội bộ</h3>
                      <div className="sf-form-grid">
                        {canReadMembers && (
                          <label className="sf-form-span-2">
                            <span>Nhân sự phụ trách</span>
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
                            data-testid="rental-inq-consult-notes-input"
                            value={consultNotes}
                            onChange={(e) => setConsultNotes(e.target.value)}
                            placeholder="Ghi lại lịch hẹn thử đồ, số đo hoặc ghi chú tư vấn…"
                          />
                        </label>
                      </div>
                      <div className="sf-crm-notes-footer">
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={busyAction !== null}
                          onClick={() => void handleUpdate()}
                        >
                          Lưu ghi chú
                        </Button>
                      </div>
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
