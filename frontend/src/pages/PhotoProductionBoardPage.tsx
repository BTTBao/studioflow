import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type {
  PhotoAlbumDTO,
  PhotoProductionJobDTO,
  PhotoProductionStatus,
  PhotoProductionTaskDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import type { AlbumPrefillContext } from "../App";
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
import { formatTenantDisplayDateTime } from "../utils/dates";

interface PhotoProductionBoardPageProps {
  client: StudioFlowClient;
  permissions: string[];
  prefillBookingId?: string | null;
  onPrefillConsumed?: () => void;
  onOpenAlbumDelivery?: (ctx: AlbumPrefillContext) => void;
}

type TaskType = "culling" | "retouching" | "color_grading" | "qa_review" | "album_prep" | "other";

const TASK_TYPE_LABELS: Record<string, Record<TaskType, string>> = {
  vi: {
    culling: "Chọn lọc ảnh",
    retouching: "Retouch da",
    color_grading: "Chỉnh màu",
    qa_review: "Kiểm duyệt",
    album_prep: "Dựng album",
    other: "Khác",
  },
  en: {
    culling: "Culling",
    retouching: "Retouching",
    color_grading: "Color Grading",
    qa_review: "QA Review",
    album_prep: "Album Prep",
    other: "Other",
  },
};

function localizeBlocker(raw: string, locale: "vi" | "en"): string {
  if (locale === "en") return raw;
  if (raw.includes("No photo delivery album is linked")) {
    return "Chưa gắn album giao ảnh vào đơn hậu kỳ này.";
  }
  const editedMatch = /Edited photos completed \((\d+)\) is below required target \((\d+)\)/i.exec(
    raw,
  );
  if (editedMatch) {
    return `Số ảnh đã chỉnh (${editedMatch[1]}) chưa đạt mức gói yêu cầu (${editedMatch[2]} ảnh).`;
  }
  const statusMatch = /must reach 'ready_for_delivery'.*current status:\s*'([^']+)'/i.exec(raw);
  if (statusMatch) {
    return `Cần chuyển trạng thái đơn sang "Sẵn sàng giao ảnh" trước khi hoàn tất bàn giao.`;
  }
  if (raw.toLowerCase().includes("published")) {
    return "Album đính kèm cần được phát hành (published) trước khi giao khách.";
  }
  if (raw.toLowerCase().includes("visible") && raw.toLowerCase().includes("target")) {
    return "Số ảnh hiển thị cho khách trên album chưa đủ số lượng gói yêu cầu.";
  }
  if (raw.toLowerCase().includes("access link") || raw.toLowerCase().includes("grant")) {
    return "Chưa tạo đường dẫn nhận ảnh (Customer Link) đang hoạt động cho album.";
  }
  return raw;
}

const STATUS_FILTERS: Array<{ value: "all" | PhotoProductionStatus; labelVi: string; labelEn: string }> = [
  { value: "all", labelVi: "Tất cả", labelEn: "All" },
  { value: "not_started", labelVi: "Chưa bắt đầu", labelEn: "Not Started" },
  { value: "in_progress", labelVi: "Đang thực hiện", labelEn: "In Progress" },
  { value: "ready_for_review", labelVi: "Chờ duyệt ảnh", labelEn: "Ready for Review" },
  { value: "ready_for_delivery", labelVi: "Sẵn sàng giao", labelEn: "Ready for Delivery" },
  { value: "delivered", labelVi: "Đã giao ảnh", labelEn: "Delivered" },
];

export function PhotoProductionBoardPage({
  client,
  permissions,
  prefillBookingId,
  onPrefillConsumed,
  onOpenAlbumDelivery,
}: PhotoProductionBoardPageProps) {
  const { locale, t, statusLabel } = useI18n();
  const canManage = permissions.includes("photo.production:manage");
  const canDeliver = permissions.includes("photo.production:deliver");

  const [jobs, setJobs] = useState<PhotoProductionJobDTO[]>([]);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedBookingId, setSelectedBookingId] = useState(prefillBookingId ?? "");
  const [jobNotes, setJobNotes] = useState("");
  const [albumSelectionByJob, setAlbumSelectionByJob] = useState<Record<string, string>>({});
  const [editedInputByJob, setEditedInputByJob] = useState<Record<string, number>>({});

  // Task & reopen state
  const [taskTitleByJob, setTaskTitleByJob] = useState<Record<string, string>>({});
  const [taskTypeByJob, setTaskTypeByJob] = useState<Record<string, TaskType>>({});
  const [reopenJobTarget, setReopenJobTarget] = useState<PhotoProductionJobDTO | null>(null);
  const [reopenReason, setReopenReason] = useState("Khách hàng yêu cầu chỉnh sửa thêm");
  const [expandedAuditJobId, setExpandedAuditJobId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      setError(null);
      const sf = statusFilter !== "all" ? (statusFilter as PhotoProductionStatus) : undefined;
      const [jobsRes, bkRes, albRes] = await Promise.all([
        client.listProductionJobs({ status: sf, limit: 50, offset: 0 }),
        permissions.includes("studio.service_booking:read")
          ? client.listServiceBookings({ limit: 50, offset: 0 })
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
        permissions.includes("photo.album:read")
          ? client.listPhotoAlbums(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
      ]);
      setJobs(jobsRes.items);
      setBookings(bkRes.items);
      setAlbums(albRes.items);

      const eligibleBookings = bkRes.items.filter(
        (b) => b.status === "confirmed" || b.status === "in_production",
      );
      if (!selectedBookingId && !prefillBookingId && eligibleBookings.length > 0) {
        setSelectedBookingId(eligibleBookings[0].id);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải danh sách đơn hậu kỳ ảnh.",
      );
    } finally {
      setLoading(false);
    }
  }, [client, permissions, prefillBookingId, selectedBookingId, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (prefillBookingId && bookings.some((b) => b.id === prefillBookingId)) {
      setSelectedBookingId(prefillBookingId);
      onPrefillConsumed?.();
    }
  }, [bookings, prefillBookingId, onPrefillConsumed]);

  const eligibleBookings = useMemo(
    () => bookings.filter((b) => b.status === "confirmed" || b.status === "in_production"),
    [bookings],
  );

  async function handleCreateJob(e: FormEvent) {
    e.preventDefault();
    if (!selectedBookingId) return;
    setBusyActionId("create-job");
    setError(null);
    setNotice(null);
    try {
      const created = await client.createProductionJob({
        serviceBookingId: selectedBookingId,
        notes: jobNotes.trim() || null,
      });
      setJobNotes("");
      setNotice(`Đã tạo đơn hậu kỳ ảnh cho lịch ${created.serviceBookingCode}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo đơn hậu kỳ mới.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleLinkAlbum(job: PhotoProductionJobDTO) {
    const albumId = albumSelectionByJob[job.id];
    if (!albumId) return;
    setBusyActionId(`link-${job.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.linkProductionAlbum(job.id, job.version, albumId);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(
        locale === "vi"
          ? `Đã gắn album giao ảnh vào đơn ${job.serviceBookingCode}.`
          : `Linked photo album to ${job.serviceBookingCode}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể gắn album ảnh.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleSaveProgress(job: PhotoProductionJobDTO) {
    const count = editedInputByJob[job.id] ?? job.requiredEditedPhotosCount;
    setBusyActionId(`edit-${job.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateProductionJob(job.id, {
        expectedVersion: job.version,
        editedPhotosCompletedCount: count,
      });
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(
        locale === "vi"
          ? `Đã lưu tiến độ chỉnh ảnh (${count} ảnh) cho đơn ${job.serviceBookingCode}.`
          : `Updated edited photo count (${count}) for ${job.serviceBookingCode}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật số ảnh đã chỉnh.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleTransition(job: PhotoProductionJobDTO, next: PhotoProductionStatus) {
    setBusyActionId(`advance-${job.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.transitionProductionStatus(job.id, job.version, next);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(`Đã chuyển đơn ${job.serviceBookingCode} sang "${statusLabel(next)}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chuyển trạng thái đơn hậu kỳ.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleDeliver(job: PhotoProductionJobDTO) {
    setBusyActionId(`deliver-${job.id}`);
    setError(null);
    setNotice(null);
    try {
      const done = await client.recordProductionDelivery(
        job.id,
        job.version,
        "Đã kiểm tra đủ ảnh và đường dẫn giao ảnh cho khách hàng.",
      );
      setJobs((prev) => prev.map((j) => (j.id === done.id ? done : j)));
      await loadData();
      setNotice(
        `Đã hoàn tất giao ảnh cho ${done.serviceBookingCode} (${statusLabel(done.operationalCompletionStatus)}).`,
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Chưa đủ điều kiện hoàn tất giao ảnh. Vui lòng kiểm tra danh sách điều kiện bên dưới.",
      );
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleAddTask(job: PhotoProductionJobDTO) {
    const title = (taskTitleByJob[job.id] ?? "").trim();
    if (!title) return;
    setBusyActionId(`add-task-${job.id}`);
    setError(null);
    setNotice(null);
    try {
      await client.addProductionTask(job.id, {
        title,
        taskType: taskTypeByJob[job.id] ?? "retouching",
      });
      setTaskTitleByJob((prev) => ({ ...prev, [job.id]: "" }));
      await loadData();
      setNotice(`Đã thêm công việc "${title}" vào đơn ${job.serviceBookingCode}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thêm công việc hậu kỳ.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleToggleTaskStatus(job: PhotoProductionJobDTO, task: PhotoProductionTaskDTO) {
    const nextStatus: PhotoProductionTaskDTO["status"] =
      task.status === "done" ? "todo" : "done";
    setBusyActionId(`task-${task.id}`);
    setError(null);
    setNotice(null);
    try {
      await client.updateProductionTask(job.id, task.id, nextStatus);
      await loadData();
      setNotice(
        nextStatus === "done"
          ? `Đã hoàn thành công việc "${task.title}".`
          : `Đã mở lại công việc "${task.title}".`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật trạng thái công việc.");
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleSubmitReopen(e: FormEvent) {
    e.preventDefault();
    if (!reopenJobTarget) return;
    setBusyActionId(`reopen-${reopenJobTarget.id}`);
    setError(null);
    setNotice(null);
    try {
      const reopened = await client.reopenProductionJob(
        reopenJobTarget.id,
        reopenJobTarget.version,
        reopenReason.trim() || "Yêu cầu chỉnh sửa bổ sung",
      );
      setJobs((prev) => prev.map((j) => (j.id === reopened.id ? reopened : j)));
      setReopenJobTarget(null);
      await loadData();
      setNotice(`Đã mở lại đơn ${reopened.serviceBookingCode} về trạng thái "Đang thực hiện".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể mở lại đơn hậu kỳ.");
    } finally {
      setBusyActionId(null);
    }
  }

  const nextStatusMap: Partial<Record<PhotoProductionStatus, PhotoProductionStatus>> = {
    not_started: "in_progress",
    in_progress: "ready_for_review",
    ready_for_review: "ready_for_delivery",
  };

  function taskTypeLabel(rawType: string): string {
    const map = TASK_TYPE_LABELS[locale] ?? TASK_TYPE_LABELS.vi;
    return map[rawType as TaskType] ?? rawType;
  }

  return (
    <section className="sf-stack" data-testid="photo-production-page">
      {/* Page Header */}
      <header className="sf-page-header">
        <div className="sf-page-header-main">
          <h2>{locale === "vi" ? "Hậu kỳ & Chỉnh sửa ảnh" : "Photo Production"}</h2>
          <p className="sf-page-subtitle">
            {locale === "vi"
              ? "Theo dõi tiến độ chọn lọc, retouch, gắn album và xác nhận điều kiện trước khi bàn giao khách hàng."
              : "Track photo selection, retouching tasks, album linking, and delivery readiness."}
          </p>
        </div>
        <div className="sf-page-header-actions">
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadData()}
            disabled={loading}
          >
            {t("refresh")}
          </Button>
        </div>
      </header>

      {error && (
        <AlertBanner
          tone="danger"
          message={error}
          testId="photo-production-error"
          action={
            <Button variant="secondary" size="sm" onClick={() => void loadData()}>
              {t("todayRetry")}
            </Button>
          }
        />
      )}
      {notice && (
        <AlertBanner tone="success" message={notice} testId="photo-production-notice" />
      )}

      {/* Create Production Job Bar */}
      {canManage && (
        <Card>
          <SectionHeader
            title={locale === "vi" ? "Tạo đơn hậu kỳ mới" : "Create Production Job"}
            subtitle={
              locale === "vi"
                ? "Chọn buổi chụp đã xác nhận để bắt đầu theo dõi chỉnh sửa và bàn giao."
                : "Select a confirmed photo booking to track editing and delivery."
            }
          />
          <form className="sf-prod-create-grid" onSubmit={(e) => void handleCreateJob(e)}>
            <label>
              <span>
                {locale === "vi" ? "Lịch chụp đã xác nhận" : "Confirmed Booking"}{" "}
                <span className="sf-req" aria-hidden="true">*</span>
              </span>
              <select
                name="productionBookingId"
                data-testid="prod-booking-select"
                value={selectedBookingId}
                onChange={(e) => setSelectedBookingId(e.target.value)}
                required
              >
                <option value="">
                  {locale === "vi" ? "Chọn lịch chụp…" : "Select booking…"}
                </option>
                {eligibleBookings.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.bookingCode} — {b.customerName} ({statusLabel(b.status)})
                  </option>
                ))}
              </select>
            </label>
            <label>
              {locale === "vi" ? "Ghi chú hậu kỳ (tùy chọn)" : "Production Notes (optional)"}
              <input
                type="text"
                name="productionNotes"
                value={jobNotes}
                onChange={(e) => setJobNotes(e.target.value)}
                placeholder={
                  locale === "vi"
                    ? "VD: Chỉnh màu sáng tự nhiên, retouch da nhẹ…"
                    : "e.g. Bright natural tones, light skin retouch…"
                }
              />
            </label>
            <Button
              type="submit"
              variant="primary"
              icon="plus"
              data-testid="create-prod-job-btn"
              disabled={busyActionId === "create-job" || eligibleBookings.length === 0}
            >
              {busyActionId === "create-job"
                ? locale === "vi"
                  ? "Đang tạo…"
                  : "Creating…"
                : locale === "vi"
                  ? "Tạo đơn hậu kỳ"
                  : "Create Job"}
            </Button>
          </form>
        </Card>
      )}

      {/* Filter Toolbar */}
      <div className="sf-toolbar-row">
        <div
          className="sf-filter-pills"
          role="group"
          aria-label={locale === "vi" ? "Lọc theo trạng thái hậu kỳ" : "Filter by status"}
        >
          {STATUS_FILTERS.map((f) => {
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
          {jobs.length} {locale === "vi" ? "đơn hậu kỳ" : "jobs"}
        </span>
      </div>

      {/* Reopen Modal / Inline Panel */}
      {reopenJobTarget && (
        <Card className="sf-reopen-card" data-testid="prod-reopen-panel">
          <SectionHeader
            title={
              locale === "vi"
                ? `Mở lại chỉnh sửa — ${reopenJobTarget.serviceBookingCode}`
                : `Reopen Production Job — ${reopenJobTarget.serviceBookingCode}`
            }
            subtitle={
              locale === "vi"
                ? "Đơn sẽ chuyển về trạng thái Đang thực hiện và lưu đầy đủ lịch sử chỉnh sửa."
                : "Moves job back to In Progress for revisions while preserving full audit history."
            }
          />
          <form className="sf-prod-reopen-form" onSubmit={(e) => void handleSubmitReopen(e)}>
            <label style={{ flex: 1 }}>
              <span>
                {locale === "vi" ? "Lý do mở lại chỉnh sửa" : "Revision reason"}{" "}
                <span className="sf-req" aria-hidden="true">*</span>
              </span>
              <input
                type="text"
                name="reopenReason"
                data-testid="prod-reopen-reason-input"
                value={reopenReason}
                onChange={(e) => setReopenReason(e.target.value)}
                placeholder={
                  locale === "vi" ? "VD: Khách yêu cầu chỉnh màu lại…" : "Revision reason…"
                }
                required
              />
            </label>
            <div className="sf-row" style={{ gap: "0.5rem" }}>
              <Button
                type="submit"
                variant="primary"
                data-testid="prod-reopen-confirm-btn"
                disabled={busyActionId === `reopen-${reopenJobTarget.id}`}
              >
                {locale === "vi" ? "Xác nhận mở lại" : "Confirm Reopen"}
              </Button>
              <Button variant="secondary" onClick={() => setReopenJobTarget(null)}>
                {locale === "vi" ? "Hủy" : "Cancel"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Structured Production Workflow Cards (Zero horizontal table clipping!) */}
      <div className="sf-stack" data-testid="photo-production-table">
        {loading && jobs.length === 0 ? (
          <Card>
            <SkeletonLines rows={3} label={t("loadingMetrics")} />
          </Card>
        ) : jobs.length === 0 ? (
          <Card>
            <EmptyState
              icon="camera"
              title={
                locale === "vi"
                  ? "Chưa có đơn hậu kỳ nào phù hợp"
                  : "No photo production jobs found"
              }
              description={
                locale === "vi"
                  ? "Tạo đơn hậu kỳ từ lịch chụp đã xác nhận phía trên hoặc đổi bộ lọc trạng thái."
                  : "Create a production job from a confirmed booking above or clear the status filter."
              }
              action={
                statusFilter !== "all" ? (
                  <Button variant="secondary" size="sm" onClick={() => setStatusFilter("all")}>
                    {locale === "vi" ? "Xem tất cả trạng thái" : "Show all statuses"}
                  </Button>
                ) : undefined
              }
            />
          </Card>
        ) : (
          jobs.map((job) => {
            const customerAlbums = albums.filter((a) => a.customerId === job.customerId);
            const nextStatus = nextStatusMap[job.status];
            const doneTasks = job.tasks.filter((tk) => tk.status === "done").length;
            const remainingTasks = job.tasks.length - doneTasks;
            const canReopenStatus =
              job.status === "ready_for_review" ||
              job.status === "ready_for_delivery" ||
              job.status === "delivered";
            const target = Math.max(job.requiredEditedPhotosCount, 1);
            const editPct = Math.min(
              100,
              Math.round((job.editedPhotosCompletedCount / target) * 100),
            );
            const isAuditOpen = expandedAuditJobId === job.id;
            const isJobBusy = busyActionId !== null && busyActionId.endsWith(job.id);

            return (
              <article
                key={job.id}
                className="sf-card sf-wf-card"
                data-testid={`prod-row-${job.serviceBookingCode}`}
              >
                {/* Primary Scan Band: Customer, Code, Status, Assignee, Updated + Next Action */}
                <div className="sf-wf-card-head">
                  <div className="sf-wf-card-identity">
                    <div className="sf-schedule-title-line">
                      <h3 className="sf-wf-customer">{job.customerName}</h3>
                      <span className="sf-schedule-code" translate="no">
                        {job.serviceBookingCode}
                      </span>
                      <StatusBadge
                        tone={statusTone(job.status)}
                        data-testid={`prod-status-${job.serviceBookingCode}`}
                        data-status={job.status.toUpperCase()}
                      >
                        {statusLabel(job.status)}
                      </StatusBadge>
                    </div>
                    <div className="sf-schedule-meta">
                      <span>
                        {locale === "vi" ? "Phụ trách:" : "Assigned:"}{" "}
                        <strong>{job.assignedStaffName ?? t("unassignedLabel")}</strong>
                      </span>
                      <span className="sf-num">
                        {locale === "vi" ? "Cập nhật:" : "Updated:"}{" "}
                        {formatTenantDisplayDateTime(job.updatedAt)}
                      </span>
                      {job.deliveredAt && (
                        <span className="sf-num">
                          {locale === "vi" ? "Đã giao:" : "Delivered:"}{" "}
                          {formatTenantDisplayDateTime(job.deliveredAt)}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Primary Next Actions */}
                  <div className="sf-wf-card-actions">
                    {canManage && nextStatus && (
                      <Button
                        variant="primary"
                        size="sm"
                        icon="arrowRight"
                        data-testid={`prod-advance-${job.serviceBookingCode}`}
                        disabled={isJobBusy}
                        onClick={() => void handleTransition(job, nextStatus)}
                      >
                        {locale === "vi"
                          ? `Chuyển sang ${statusLabel(nextStatus)}`
                          : `Move to ${statusLabel(nextStatus)}`}
                      </Button>
                    )}
                    {canDeliver && job.status === "ready_for_delivery" && (
                      <Button
                        variant="primary"
                        size="sm"
                        icon="checkCircle"
                        data-testid={`prod-deliver-${job.serviceBookingCode}`}
                        disabled={isJobBusy}
                        onClick={() => void handleDeliver(job)}
                      >
                        {locale === "vi" ? "Hoàn tất giao ảnh" : "Complete Delivery"}
                      </Button>
                    )}
                    {canManage && canReopenStatus && (
                      <Button
                        variant="secondary"
                        size="sm"
                        data-testid={`prod-reopen-${job.serviceBookingCode}`}
                        onClick={() => {
                          setReopenJobTarget(job);
                          setReopenReason("Khách hàng yêu cầu chỉnh sửa thêm");
                        }}
                      >
                        {locale === "vi" ? "Mở lại sửa" : "Reopen"}
                      </Button>
                    )}
                  </div>
                </div>

                {/* Balanced 2-Column Operational Workspace */}
                <div className="sf-wf-card-body">
                  {/* Column 1: Editing Progress & Tasks */}
                  <div className="sf-wf-col">
                    <div className="sf-wf-subhead">
                      <span>{locale === "vi" ? "Tiến độ chỉnh sửa" : "Editing Progress"}</span>
                      <span className="sf-num">
                        <strong>{job.editedPhotosCompletedCount}</strong> /{" "}
                        {job.requiredEditedPhotosCount}{" "}
                        {locale === "vi" ? "ảnh đã chỉnh" : "edited"} ·{" "}
                        <strong>{job.visibleAlbumAssetsCount}</strong> /{" "}
                        {job.requiredDeliveredPhotosCount}{" "}
                        {locale === "vi" ? "ảnh trên album" : "visible"}
                      </span>
                    </div>

                    <div
                      className="sf-progress-track"
                      role="progressbar"
                      aria-valuenow={editPct}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-label={`${job.serviceBookingCode} ${editPct}%`}
                    >
                      <div className="sf-progress-fill" style={{ width: `${editPct}%` }} />
                    </div>

                    {canManage && job.status !== "delivered" && (
                      <div className="sf-wf-inline-control">
                        <label className="sf-wf-compact-label">
                          <span>{locale === "vi" ? "Số ảnh đã chỉnh" : "Edited count"}</span>
                          <input
                            type="number"
                            min={0}
                            data-testid={`prod-edited-input-${job.serviceBookingCode}`}
                            value={editedInputByJob[job.id] ?? job.requiredEditedPhotosCount}
                            onChange={(e) =>
                              setEditedInputByJob((prev) => ({
                                ...prev,
                                [job.id]: Number(e.target.value),
                              }))
                            }
                          />
                        </label>
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid={`prod-save-edited-${job.serviceBookingCode}`}
                          disabled={isJobBusy}
                          onClick={() => void handleSaveProgress(job)}
                        >
                          {locale === "vi" ? "Lưu tiến độ" : "Save Progress"}
                        </Button>
                      </div>
                    )}

                    {/* Task Checklist */}
                    <div
                      className="sf-wf-tasks"
                      data-testid={`prod-tasks-box-${job.serviceBookingCode}`}
                    >
                      <div className="sf-wf-subhead">
                        <span>{locale === "vi" ? "Công việc hậu kỳ" : "Production Tasks"}</span>
                        <span className="sf-muted sf-num">
                          {doneTasks}/{job.tasks.length}{" "}
                          {locale === "vi" ? "hoàn thành" : "done"}
                          {remainingTasks > 0
                            ? ` (${remainingTasks} ${t("todayTasksLeft")})`
                            : ""}
                        </span>
                      </div>

                      {job.tasks.length > 0 && (
                        <ul className="sf-task-checklist">
                          {job.tasks.map((task) => (
                            <li
                              key={task.id}
                              className="sf-task-check-item"
                              data-testid={`prod-task-item-${task.id}`}
                            >
                              <label className="sf-task-check-label">
                                <input
                                  type="checkbox"
                                  data-testid={`prod-task-toggle-${task.id}`}
                                  checked={task.status === "done"}
                                  disabled={!canManage || busyActionId === `task-${task.id}`}
                                  onChange={() => void handleToggleTaskStatus(job, task)}
                                />
                                <span
                                  className={
                                    task.status === "done" ? "sf-task-done-text" : undefined
                                  }
                                >
                                  {task.title}
                                </span>
                                <span className="sf-task-type-tag">
                                  {taskTypeLabel(task.taskType)}
                                </span>
                              </label>
                            </li>
                          ))}
                        </ul>
                      )}

                      {canManage && job.status !== "delivered" && (
                        <div className="sf-wf-add-task">
                          <label className="sf-wf-grow-label">
                            <span>{locale === "vi" ? "Thêm đầu việc" : "New task"}</span>
                            <input
                              type="text"
                              placeholder={
                                locale === "vi"
                                  ? "VD: Chỉnh màu váy cưới…"
                                  : "e.g. Skin retouch…"
                              }
                              data-testid={`prod-add-task-input-${job.serviceBookingCode}`}
                              value={taskTitleByJob[job.id] ?? ""}
                              onChange={(e) =>
                                setTaskTitleByJob((prev) => ({
                                  ...prev,
                                  [job.id]: e.target.value,
                                }))
                              }
                            />
                          </label>
                          <label className="sf-wf-compact-label">
                            <span>{locale === "vi" ? "Loại việc" : "Category"}</span>
                            <select
                              data-testid={`prod-add-task-type-${job.serviceBookingCode}`}
                              value={taskTypeByJob[job.id] ?? "retouching"}
                              onChange={(e) =>
                                setTaskTypeByJob((prev) => ({
                                  ...prev,
                                  [job.id]: e.target.value as TaskType,
                                }))
                              }
                            >
                              <option value="culling">{taskTypeLabel("culling")}</option>
                              <option value="retouching">{taskTypeLabel("retouching")}</option>
                              <option value="color_grading">{taskTypeLabel("color_grading")}</option>
                              <option value="qa_review">{taskTypeLabel("qa_review")}</option>
                              <option value="album_prep">{taskTypeLabel("album_prep")}</option>
                              <option value="other">{taskTypeLabel("other")}</option>
                            </select>
                          </label>
                          <Button
                            variant="secondary"
                            size="sm"
                            icon="plus"
                            data-testid={`prod-add-task-btn-${job.serviceBookingCode}`}
                            disabled={busyActionId === `add-task-${job.id}`}
                            onClick={() => void handleAddTask(job)}
                          >
                            {locale === "vi" ? "Thêm việc" : "Add Task"}
                          </Button>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Column 2: Linked Delivery Album & Delivery Readiness */}
                  <div className="sf-wf-col sf-wf-col-divider">
                    <div className="sf-wf-subhead">
                      <span>{locale === "vi" ? "Album giao ảnh" : "Delivery Album"}</span>
                      {onOpenAlbumDelivery && (
                        <Button
                          variant="ghost"
                          size="sm"
                          data-testid={
                            job.photoAlbumId
                              ? `prod-open-album-${job.serviceBookingCode}`
                              : `prod-create-album-${job.serviceBookingCode}`
                          }
                          onClick={() =>
                            onOpenAlbumDelivery({
                              customerId: job.customerId,
                              suggestedTitle: `Album ${job.serviceBookingCode} — ${job.customerName}`,
                              albumId: job.photoAlbumId,
                              sourceBookingCode: job.serviceBookingCode,
                            })
                          }
                        >
                          {job.photoAlbumId ? t("btnOpenAlbum") : t("btnCreateAlbum")}
                        </Button>
                      )}
                    </div>

                    {job.albumTitle ? (
                      <div className="sf-wf-album-summary">
                        <div className="sf-schedule-title-line">
                          <strong>{job.albumTitle}</strong>
                          <StatusBadge tone={statusTone(job.albumStatus ?? "draft")}>
                            {statusLabel(job.albumStatus ?? "draft")}
                          </StatusBadge>
                        </div>
                        <div className="sf-schedule-meta sf-num">
                          <span>
                            {locale === "vi" ? "Link đang mở:" : "Active links:"}{" "}
                            {job.activeAccessGrantsCount}
                          </span>
                          <span>
                            {locale === "vi" ? "Ảnh khách thích:" : "Favorites:"}{" "}
                            <strong data-testid={`prod-favs-${job.serviceBookingCode}`}>
                              {job.customerFavoritesCount}
                            </strong>
                          </span>
                        </div>
                      </div>
                    ) : (
                      <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                        {locale === "vi"
                          ? "Chưa gắn album giao ảnh cho đơn này."
                          : "No delivery album linked yet."}
                      </p>
                    )}

                    {canManage && job.status !== "delivered" && (
                      <div className="sf-wf-inline-control">
                        <label className="sf-wf-grow-label">
                          <span>
                            {locale === "vi" ? "Chọn album khách hàng" : "Link customer album"}
                          </span>
                          <select
                            data-testid={`prod-album-select-${job.serviceBookingCode}`}
                            value={albumSelectionByJob[job.id] ?? job.photoAlbumId ?? ""}
                            onChange={(e) =>
                              setAlbumSelectionByJob((prev) => ({
                                ...prev,
                                [job.id]: e.target.value,
                              }))
                            }
                          >
                            <option value="">
                              {locale === "vi"
                                ? "Chọn album khách hàng…"
                                : "Select customer album…"}
                            </option>
                            {customerAlbums.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.title} ({statusLabel(a.status)})
                              </option>
                            ))}
                          </select>
                        </label>
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid={`prod-link-album-${job.serviceBookingCode}`}
                          disabled={
                            isJobBusy ||
                            !(albumSelectionByJob[job.id] ?? job.photoAlbumId)
                          }
                          onClick={() => void handleLinkAlbum(job)}
                        >
                          {locale === "vi" ? "Gắn album" : "Link Album"}
                        </Button>
                      </div>
                    )}

                    {/* Delivery Readiness Guards */}
                    <div className="sf-wf-readiness">
                      <div className="sf-wf-subhead">
                        <span>
                          {locale === "vi" ? "Điều kiện bàn giao" : "Delivery Readiness"}
                        </span>
                        {job.deliveryReady && (
                          <StatusBadge
                            tone="success"
                            data-testid={`prod-ready-${job.serviceBookingCode}`}
                          >
                            {statusLabel("ready_for_delivery")}
                          </StatusBadge>
                        )}
                      </div>
                      {!job.deliveryReady && (
                        <ul className="sf-blocker-list">
                          {job.deliveryBlockers.map((blk, i) => (
                            <li key={i}>{localizeBlocker(blk, locale)}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                </div>

                {/* Secondary Details Footer (Operational status, Notes, Collapsible Audit History) */}
                <div className="sf-wf-card-foot">
                  <div className="sf-wf-meta-strip">
                    <span>
                      {locale === "vi" ? "Bàn giao:" : "Ops:"}{" "}
                      <strong
                        data-testid={`prod-op-status-${job.serviceBookingCode}`}
                        data-status={job.operationalCompletionStatus}
                      >
                        {statusLabel(job.operationalCompletionStatus)}
                      </strong>
                    </span>
                    <span className="sf-muted">·</span>
                    <span
                      className="sf-muted"
                      data-testid={`prod-fin-status-${job.serviceBookingCode}`}
                      data-status={job.financialSettlementStatus}
                    >
                      {statusLabel(job.financialSettlementStatus)}
                    </span>
                    {job.notes && (
                      <>
                        <span className="sf-muted">·</span>
                        <span className="sf-muted">{job.notes}</span>
                      </>
                    )}
                  </div>

                  <Button
                    variant="ghost"
                    size="sm"
                    data-testid={`prod-audit-toggle-${job.serviceBookingCode}`}
                    aria-expanded={isAuditOpen}
                    onClick={() =>
                      setExpandedAuditJobId((prev) => (prev === job.id ? null : job.id))
                    }
                  >
                    {locale === "vi"
                      ? `Lịch sử (${job.events.length})`
                      : `History (${job.events.length})`}
                  </Button>
                </div>

                {isAuditOpen && (
                  <div className="sf-wf-audit-drawer">
                    <ul
                      className="sf-audit-list"
                      data-testid={`prod-audit-list-${job.serviceBookingCode}`}
                    >
                      {job.events.slice(0, 10).map((ev) => (
                        <li key={ev.id}>
                          <span className="sf-num sf-muted">
                            {formatTenantDisplayDateTime(ev.occurredAt)}
                          </span>{" "}
                          — <strong>{ev.eventType}</strong>
                          {ev.toStatus ? ` → ${statusLabel(ev.toStatus)}` : ""}
                          {ev.notes ? `: ${ev.notes}` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
    </section>
  );
}
