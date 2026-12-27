import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  RentalOrderDTO,
  ServiceBookingDTO,
  ServiceBookingSessionDTO,
  ServicePackageDTO,
  StudioFlowClient,
  StudioResourceDTO,
} from "../api/client";
import { useI18n } from "../i18n";
import {
  DEFAULT_TENANT_TIMEZONE,
  formatTenantDateTimeLocal,
  formatTenantDisplayDateTime,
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

export function ServiceBookingsPage({
  client,
  permissions,
  prefillCustomerId,
  onPrefillConsumed,
  onStartProduction,
  onOpenPackages,
}: ServiceBookingsPageProps) {
  const { t, statusLabel, resourceTypeLabel } = useI18n();
  const canManage = permissions.includes("studio.service_booking:manage");
  const canConfirm = permissions.includes("studio.service_booking:confirm");
  const canCreateCustomer = permissions.includes("rental.customer:write");
  const canManageProduction = permissions.includes("photo.production:manage");

  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [packages, setPackages] = useState<ServicePackageDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [resources, setResources] = useState<StudioResourceDTO[]>([]);
  const [rentalOrders, setRentalOrders] = useState<RentalOrderDTO[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create form (dynamic tenant-local dates: tomorrow 09:00–11:00 +07:00)
  const [bookingCode, setBookingCode] = useState("");
  const [packageVersionId, setPackageVersionId] = useState("");
  const [customerId, setCustomerId] = useState(prefillCustomerId ?? "");
  const [linkedRentalOrderId, setLinkedRentalOrderId] = useState("");
  const [startsAt, setStartsAt] = useState(() => formatTenantDateTimeLocal(1, 9, 0));
  const [endsAt, setEndsAt] = useState(() => formatTenantDateTimeLocal(1, 11, 0));
  const [selectedResourceIds, setSelectedResourceIds] = useState<string[]>([]);
  const [cancelReason, setCancelReason] = useState("Khách hàng yêu cầu hủy lịch");

  // Inline quick-add customer state (reduces screen hopping in Step 1 -> Step 3)
  const [showQuickCustomer, setShowQuickCustomer] = useState(false);
  const [quickCustName, setQuickCustName] = useState("");
  const [quickCustPhone, setQuickCustPhone] = useState("");
  const [quickCustBusy, setQuickCustBusy] = useState(false);

  // Reschedule modal/panel state
  const [reschedTarget, setReschedTarget] = useState<{
    booking: ServiceBookingDTO;
    session: ServiceBookingSessionDTO;
  } | null>(null);
  const [reschedStartsAt, setReschedStartsAt] = useState("");
  const [reschedEndsAt, setReschedEndsAt] = useState("");
  const [reschedReason, setReschedReason] = useState("Khách hàng yêu cầu đổi giờ chụp");
  const [reschedResourceIds, setReschedResourceIds] = useState<string[]>([]);
  const [reschedBusy, setReschedBusy] = useState(false);

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const [bkRes, pkgRes, resList, custRes, ordRes] = await Promise.all([
        client.listServiceBookings({ limit: 50, offset: 0 }),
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
    }
  }, [client, customerId, packageVersionId, permissions, prefillCustomerId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Apply customer prefill once customer list includes the target customer
  useEffect(() => {
    if (prefillCustomerId && customers.some((c) => c.id === prefillCustomerId)) {
      setCustomerId(prefillCustomerId);
      onPrefillConsumed?.();
    }
  }, [customers, prefillCustomerId, onPrefillConsumed]);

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
    if (nextStart) {
      setEndsAt(addMinutesToLocalInput(nextStart, selectedPackageDuration));
    }
  }

  function toggleResource(id: string) {
    setSelectedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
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
    const resolvedCode = bookingCode.trim() || generateSuggestedBookingCode(bookings.length);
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
      setNotice(`Đã tạo lịch chụp nháp ${created.bookingCode}. Nhấn "Xác nhận lịch" để giữ phòng & nhân sự.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo lịch chụp.");
    }
  }

  async function handleConfirm(b: ServiceBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.confirmServiceBooking(b.id, b.version);
      setNotice(
        `Đã xác nhận lịch chụp ${updated.bookingCode} và giữ chỗ phòng/nhân sự thành công.`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xác nhận lịch chụp.");
    }
  }

  async function handleCompleteSession(b: ServiceBookingDTO, studioBookingId: string) {
    setError(null);
    setNotice(null);
    try {
      await client.completeServiceBookingSession(b.id, studioBookingId, b.version);
      setNotice(`Session completed for ${b.bookingCode}. Đã sẵn sàng chuyển sang Hậu kỳ ảnh!`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể đánh dấu hoàn thành buổi chụp.");
    }
  }

  async function handleCancel(b: ServiceBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      await client.cancelServiceBooking(b.id, b.version, cancelReason);
      setNotice(`Đã hủy lịch chụp ${b.bookingCode} và giải phóng phòng/nhân sự.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể hủy lịch chụp.");
    }
  }

  function openReschedule(booking: ServiceBookingDTO, session: ServiceBookingSessionDTO) {
    setError(null);
    setNotice(null);
    setReschedTarget({ booking, session });
    setReschedStartsAt(isoToTenantDateTimeLocal(session.studioBooking.startsAt));
    setReschedEndsAt(isoToTenantDateTimeLocal(session.studioBooking.endsAt));
    setReschedReason("Khách hàng yêu cầu đổi giờ chụp");
    setReschedResourceIds(session.studioBooking.assignments.map((a) => a.resourceId));
  }

  function toggleReschedResource(id: string) {
    setReschedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleSubmitReschedule(e: FormEvent) {
    e.preventDefault();
    if (!reschedTarget) return;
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
      await loadData();
      setNotice(
        `Rescheduled session for ${updated.bookingCode} — Đã dời lịch chụp thành công.`,
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Không thể dời lịch — lịch cũ đã xác nhận vẫn được giữ nguyên.",
      );
    } finally {
      setReschedBusy(false);
    }
  }

  const publishedPackages = packages.filter((p) => p.activeVersionId);

  return (
    <section className="sf-grid" data-testid="service-bookings-page">
      {error && (
        <div className="sf-alert" data-testid="service-bookings-error">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-notice" data-testid="service-bookings-notice">
          {notice}
        </div>
      )}

      {canManage && (
        <div className="sf-card">
          <div className="sf-card-header">
            <div>
              <h2>Tạo lịch chụp mới</h2>
              <p className="sf-muted">
                Chọn khách hàng, gói chụp, giờ chụp và phân công phòng / ekip trong một bước.
              </p>
            </div>
            {canCreateCustomer && (
              <button
                type="button"
                data-testid="quick-add-customer-toggle"
                onClick={() => setShowQuickCustomer((v) => !v)}
              >
                {showQuickCustomer ? t("btnHideQuickCustomer") : t("btnQuickAddCustomer")}
              </button>
            )}
          </div>

          {showQuickCustomer && canCreateCustomer && (
            <form
              className="sf-quick-customer-box sf-inline-form"
              onSubmit={(e) => void handleQuickCreateCustomer(e)}
              data-testid="quick-add-customer-form"
            >
              <input
                type="text"
                data-testid="quick-cust-name"
                placeholder="Họ tên khách hàng mới"
                value={quickCustName}
                onChange={(e) => setQuickCustName(e.target.value)}
                required
              />
              <input
                type="tel"
                data-testid="quick-cust-phone"
                placeholder="Số điện thoại"
                value={quickCustPhone}
                onChange={(e) => setQuickCustPhone(e.target.value)}
                required
              />
              <button type="submit" data-testid="quick-cust-submit" disabled={quickCustBusy}>
                {quickCustBusy ? "..." : "Lưu & chọn ngay"}
              </button>
            </form>
          )}

          {publishedPackages.length === 0 && (
            <div className="sf-workflow-banner" style={{ marginBottom: "0.75rem" }}>
              <span>Chưa có gói chụp nào được phát hành.</span>
              {onOpenPackages && (
                <button type="button" onClick={onOpenPackages}>
                  Mở quản lý Gói chụp →
                </button>
              )}
            </div>
          )}

          <form className="sf-form" onSubmit={handleCreate}>
            <div className="sf-row">
              <label>
                Khách hàng
                <select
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
                Gói chụp đã phát hành
                <select
                  data-testid="svcbk-package-select"
                  value={packageVersionId}
                  onChange={(e) => handlePackageChange(e.target.value)}
                  required
                >
                  <option value="">Chọn gói chụp...</option>
                  {publishedPackages.map((p) => (
                    <option key={p.id} value={p.activeVersionId!}>
                      {p.code} — {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Mã lịch chụp (tự tạo nếu để trống)
                <input
                  data-testid="svcbk-code-input"
                  value={bookingCode}
                  onChange={(e) => setBookingCode(e.target.value)}
                  placeholder={generateSuggestedBookingCode(bookings.length)}
                />
              </label>
            </div>
            <div className="sf-row">
              <label>
                Bắt đầu (+07:00)
                <input
                  data-testid="svcbk-starts-input"
                  type="datetime-local"
                  value={startsAt}
                  onChange={(e) => handleStartChange(e.target.value)}
                  required
                />
              </label>
              <label>
                Kết thúc (+07:00)
                <input
                  data-testid="svcbk-ends-input"
                  type="datetime-local"
                  value={endsAt}
                  onChange={(e) => setEndsAt(e.target.value)}
                  required
                />
              </label>
            </div>
            <div>
              <strong>Phân công phòng chụp &amp; nhân sự:</strong>
              {groupedResources.length === 0 ? (
                <p className="sf-muted">
                  Chưa có phòng chụp hoặc nhân sự. Hãy thêm tại tab &quot;Phòng &amp; Nhân sự&quot;.
                </p>
              ) : (
                groupedResources.map(([resType, items]) => (
                  <div key={resType} className="sf-resource-group">
                    <span className="sf-badge">{resourceTypeLabel(resType)}</span>
                    {items.map((r) => (
                      <label key={r.id}>
                        <input
                          type="checkbox"
                          data-testid={`svcbk-res-${r.code}`}
                          checked={selectedResourceIds.includes(r.id)}
                          onChange={() => toggleResource(r.id)}
                        />{" "}
                        {r.name} (<code>{r.code}</code>)
                      </label>
                    ))}
                  </div>
                ))
              )}
            </div>

            {rentalOrders.length > 0 && (
              <details>
                <summary className="sf-muted" style={{ cursor: "pointer", fontSize: "0.85rem" }}>
                  Tùy chọn nâng cao: Liên kết đơn thuê trang phục DressRent
                </summary>
                <div style={{ marginTop: "0.5rem" }}>
                  <label>
                    Đơn thuê nháp DressRent
                    <select
                      value={linkedRentalOrderId}
                      onChange={(e) => setLinkedRentalOrderId(e.target.value)}
                    >
                      <option value="">Không liên kết (độc lập với lịch chụp)</option>
                      {rentalOrders.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.orderCode} ({o.status})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </details>
            )}

            <button type="submit" data-testid="create-svcbk-btn">
              Tạo lịch chụp nháp
            </button>
          </form>
        </div>
      )}

      <div className="sf-card">
        <div className="sf-card-header">
          <h3>Danh sách Lịch chụp ({bookings.length})</h3>
          <label style={{ fontSize: "0.85rem" }}>
            Lý do hủy mặc định
            <input value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} />
          </label>
        </div>
        <div className="sf-table-wrap">
          <table className="sf-table" data-testid="service-bookings-table">
            <thead>
              <tr>
                <th>Mã lịch</th>
                <th>Gói chụp</th>
                <th>Khách hàng</th>
                <th>Buổi chụp &amp; Ekip</th>
                <th>Ghi chú</th>
                <th>Trạng thái</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {bookings.map((b) => {
                const currentSessions = b.sessions.filter((s) => s.isCurrent);
                const hasCompletedSession = currentSessions.some(
                  (s) => s.studioBooking.status === "completed",
                );
                return (
                  <tr key={b.id} data-testid={`svcbk-row-${b.bookingCode}`}>
                    <td>
                      <strong>{b.bookingCode}</strong>
                    </td>
                    <td>
                      {b.packageSnapshot.packageName} (v{b.packageSnapshot.versionNumber})
                      <div className="sf-muted" style={{ fontSize: "0.82rem" }}>
                        Tham khảo:{" "}
                        {(b.packageSnapshot.referencePriceVnd ?? 0).toLocaleString("en-US")} VND
                      </div>
                    </td>
                    <td>{b.customerName}</td>
                    <td>
                      <ul style={{ margin: 0, paddingLeft: "1rem" }}>
                        {currentSessions.map((s) => (
                          <li key={s.id}>
                            S{s.sessionSequence}: [{statusLabel(s.studioBooking.status)}]{" "}
                            {formatTenantDisplayDateTime(s.studioBooking.startsAt)} →{" "}
                            {formatTenantDisplayDateTime(s.studioBooking.endsAt)} ·{" "}
                            {s.studioBooking.assignments.map((a) => a.resourceCode).join(", ")}
                            <div
                              className="sf-row"
                              style={{ gap: "0.35rem", marginTop: "0.3rem", flexWrap: "wrap" }}
                            >
                              {s.studioBooking.status === "confirmed" && canConfirm && (
                                <button
                                  type="button"
                                  data-testid={`reschedule-session-${b.bookingCode}`}
                                  onClick={() => openReschedule(b, s)}
                                >
                                  Đổi giờ
                                </button>
                              )}
                              {s.studioBooking.status === "confirmed" && canManage && (
                                <button
                                  type="button"
                                  data-testid={`complete-session-${b.bookingCode}`}
                                  onClick={() =>
                                    void handleCompleteSession(b, s.studioBooking.id)
                                  }
                                >
                                  Hoàn thành buổi chụp
                                </button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </td>
                    <td>
                      <div
                        data-testid={`svcbk-rental-status-${b.bookingCode}`}
                        style={{ fontSize: "0.82rem" }}
                      >
                        {b.linkedRental?.notice}
                      </div>
                      <div
                        data-testid={`svcbk-fin-status-${b.bookingCode}`}
                        data-status={b.financialSettlementStatus}
                        className="sf-muted"
                        style={{ fontSize: "0.8rem" }}
                      >
                        {statusLabel(b.financialSettlementStatus)}
                      </div>
                    </td>
                    <td>
                      <span
                        className="sf-badge"
                        data-testid={`svcbk-status-${b.bookingCode}`}
                        data-status={b.status.toUpperCase()}
                      >
                        {statusLabel(b.status)}
                      </span>
                      <div
                        data-testid={`svcbk-op-status-${b.bookingCode}`}
                        data-status={b.operationalCompletionStatus}
                        className="sf-muted"
                        style={{ fontSize: "0.8rem", marginTop: "0.2rem" }}
                      >
                        {statusLabel(b.operationalCompletionStatus)}
                      </div>
                    </td>
                    <td>
                      <div className="sf-row" style={{ gap: "0.35rem", flexWrap: "wrap" }}>
                        {b.status === "draft" && canConfirm && (
                          <button
                            type="button"
                            data-testid={`confirm-svcbk-${b.bookingCode}`}
                            onClick={() => void handleConfirm(b)}
                          >
                            Xác nhận lịch
                          </button>
                        )}
                        {(b.status === "confirmed" || b.status === "in_production") &&
                          hasCompletedSession &&
                          canManageProduction &&
                          onStartProduction && (
                            <button
                              type="button"
                              data-testid={`start-production-${b.bookingCode}`}
                              onClick={() => onStartProduction(b.id)}
                            >
                              {t("btnStartProduction")}
                            </button>
                          )}
                        {(b.status === "draft" || b.status === "confirmed") && canManage && (
                          <button
                            type="button"
                            data-testid={`cancel-svcbk-${b.bookingCode}`}
                            onClick={() => void handleCancel(b)}
                          >
                            Hủy lịch
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {bookings.length === 0 && (
                <tr>
                  <td colSpan={7} className="sf-muted">
                    Chưa có lịch chụp nào.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {reschedTarget && (
        <div className="sf-card" data-testid="reschedule-panel">
          <h3>
            Đổi giờ buổi chụp S{reschedTarget.session.sessionSequence} —{" "}
            {reschedTarget.booking.bookingCode}
          </h3>
          <p className="sf-muted">
            Hệ thống kiểm tra trùng lịch phòng &amp; nhân sự tự động. Nếu khung giờ mới bị trùng,
            lịch chụp hiện tại vẫn được giữ nguyên an toàn.
          </p>
          <form className="sf-form" onSubmit={(e) => void handleSubmitReschedule(e)}>
            <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap" }}>
              <label>
                Bắt đầu mới (+07:00)
                <input
                  type="datetime-local"
                  data-testid="reschedule-starts-input"
                  value={reschedStartsAt}
                  onChange={(e) => setReschedStartsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                Kết thúc mới (+07:00)
                <input
                  type="datetime-local"
                  data-testid="reschedule-ends-input"
                  value={reschedEndsAt}
                  onChange={(e) => setReschedEndsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                Lý do đổi lịch
                <input
                  type="text"
                  data-testid="reschedule-reason-input"
                  value={reschedReason}
                  onChange={(e) => setReschedReason(e.target.value)}
                  required
                />
              </label>
            </div>
            <div>
              <strong>Phân công phòng &amp; nhân sự:</strong>
              <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap" }}>
                {resources.map((r) => (
                  <label key={r.id}>
                    <input
                      type="checkbox"
                      data-testid={`resched-res-${r.code}`}
                      checked={reschedResourceIds.includes(r.id)}
                      onChange={() => toggleReschedResource(r.id)}
                    />{" "}
                    {r.code} ({resourceTypeLabel(r.resourceType)})
                  </label>
                ))}
              </div>
            </div>
            <div className="sf-row" style={{ gap: "0.5rem" }}>
              <button type="submit" data-testid="reschedule-submit-btn" disabled={reschedBusy}>
                {reschedBusy ? "Đang cập nhật..." : "Xác nhận đổi lịch"}
              </button>
              <button
                type="button"
                data-testid="reschedule-cancel-btn"
                onClick={() => setReschedTarget(null)}
                disabled={reschedBusy}
              >
                Đóng
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
