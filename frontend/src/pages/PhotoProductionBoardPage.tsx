import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  PhotoAlbumDTO,
  PhotoProductionJobDTO,
  PhotoProductionStatus,
  PhotoProductionTaskDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import { useI18n } from "../i18n";
import { formatTenantDisplayDateTime } from "../utils/dates";

import type { AlbumPrefillContext } from "../App";

interface PhotoProductionBoardPageProps {
  client: StudioFlowClient;
  permissions: string[];
  prefillBookingId?: string | null;
  onPrefillConsumed?: () => void;
  onOpenAlbumDelivery?: (ctx: AlbumPrefillContext) => void;
}

export function PhotoProductionBoardPage({
  client,
  permissions,
  prefillBookingId,
  onPrefillConsumed,
  onOpenAlbumDelivery,
}: PhotoProductionBoardPageProps) {
  const { t, statusLabel } = useI18n();
  const canManage = permissions.includes("photo.production:manage");
  const canDeliver = permissions.includes("photo.production:deliver");

  const [jobs, setJobs] = useState<PhotoProductionJobDTO[]>([]);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedBookingId, setSelectedBookingId] = useState(prefillBookingId ?? "");
  const [jobNotes, setJobNotes] = useState("");
  const [albumSelectionByJob, setAlbumSelectionByJob] = useState<Record<string, string>>({});
  const [editedInputByJob, setEditedInputByJob] = useState<Record<string, number>>({});

  // B3: Production task & reopen state
  const [taskTitleByJob, setTaskTitleByJob] = useState<Record<string, string>>({});
  const [taskTypeByJob, setTaskTypeByJob] = useState<
    Record<string, "culling" | "retouching" | "color_grading" | "qa_review" | "album_prep" | "other">
  >({});
  const [reopenJobTarget, setReopenJobTarget] = useState<PhotoProductionJobDTO | null>(null);
  const [reopenReason, setReopenReason] = useState("Customer requested retouching revision");
  const [expandedAuditJobId, setExpandedAuditJobId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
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
      setError(err instanceof Error ? err.message : "Failed to load photo production board.");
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

  async function handleCreateJob(e: FormEvent) {
    e.preventDefault();
    if (!selectedBookingId) return;
    setError(null);
    setNotice(null);
    try {
      const created = await client.createProductionJob({
        serviceBookingId: selectedBookingId,
        notes: jobNotes || null,
      });
      setJobNotes("");
      setNotice(`Photo production job created for ${created.serviceBookingCode}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create production job.");
    }
  }

  async function handleLinkAlbum(job: PhotoProductionJobDTO) {
    const albumId = albumSelectionByJob[job.id];
    if (!albumId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.linkProductionAlbum(job.id, job.version, albumId);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(`Linked photo album to ${job.serviceBookingCode}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to link photo album.");
    }
  }

  async function handleSaveProgress(job: PhotoProductionJobDTO) {
    const count = editedInputByJob[job.id] ?? job.requiredEditedPhotosCount;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateProductionJob(job.id, {
        expectedVersion: job.version,
        editedPhotosCompletedCount: count,
      });
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(`Updated edited photo count (${count}) for ${job.serviceBookingCode}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update editing progress.");
    }
  }

  async function handleTransition(job: PhotoProductionJobDTO, next: PhotoProductionStatus) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.transitionProductionStatus(job.id, job.version, next);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      await loadData();
      setNotice(`Job ${job.serviceBookingCode} transitioned to ${next}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to transition status.");
    }
  }

  async function handleDeliver(job: PhotoProductionJobDTO) {
    setError(null);
    setNotice(null);
    try {
      const done = await client.recordProductionDelivery(
        job.id,
        job.version,
        "Verified deliverables and active customer portal link.",
      );
      setJobs((prev) => prev.map((j) => (j.id === done.id ? done : j)));
      await loadData();
      setNotice(
        `Delivery recorded for ${done.serviceBookingCode}! Operational status: ${done.operationalCompletionStatus} (Finance: ${done.financialSettlementStatus}).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delivery readiness check failed.");
    }
  }

  async function handleAddTask(job: PhotoProductionJobDTO) {
    const title = (taskTitleByJob[job.id] ?? "").trim();
    if (!title) return;
    setError(null);
    setNotice(null);
    try {
      await client.addProductionTask(job.id, {
        title,
        taskType: taskTypeByJob[job.id] ?? "retouching",
      });
      setTaskTitleByJob((prev) => ({ ...prev, [job.id]: "" }));
      await loadData();
      setNotice(`Added production task "${title}" to ${job.serviceBookingCode}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add production task.");
    }
  }

  async function handleToggleTaskStatus(job: PhotoProductionJobDTO, task: PhotoProductionTaskDTO) {
    const nextStatus: PhotoProductionTaskDTO["status"] =
      task.status === "done" ? "todo" : "done";
    setError(null);
    setNotice(null);
    try {
      await client.updateProductionTask(job.id, task.id, nextStatus);
      await loadData();
      setNotice(`Task "${task.title}" marked ${nextStatus}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update production task.");
    }
  }

  async function handleSubmitReopen(e: FormEvent) {
    e.preventDefault();
    if (!reopenJobTarget) return;
    setError(null);
    setNotice(null);
    try {
      const reopened = await client.reopenProductionJob(
        reopenJobTarget.id,
        reopenJobTarget.version,
        reopenReason.trim() || "Revision requested",
      );
      setJobs((prev) => prev.map((j) => (j.id === reopened.id ? reopened : j)));
      setReopenJobTarget(null);
      await loadData();
      setNotice(`Reopened production job ${reopened.serviceBookingCode} to in_progress.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reopen production job.");
    }
  }

  const nextStatusMap: Partial<Record<PhotoProductionStatus, PhotoProductionStatus>> = {
    not_started: "in_progress",
    in_progress: "ready_for_review",
    ready_for_review: "ready_for_delivery",
  };

  return (
    <section className="sf-grid" data-testid="photo-production-page">
      {error && (
        <div className="sf-alert" data-testid="photo-production-error">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-card" data-testid="photo-production-notice">
          {notice}
        </div>
      )}

      {canManage && (
        <div className="sf-card">
          <h2>Tạo đơn Hậu kỳ ảnh</h2>
          <form className="sf-form" onSubmit={handleCreateJob}>
            <div className="sf-row">
              <label>
                Lịch chụp đã xác nhận
                <select
                  data-testid="prod-booking-select"
                  value={selectedBookingId}
                  onChange={(e) => setSelectedBookingId(e.target.value)}
                  required
                >
                  <option value="">Chọn lịch chụp...</option>
                  {bookings
                    .filter((b) => b.status === "confirmed" || b.status === "in_production")
                    .map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.bookingCode} — {b.customerName} ({statusLabel(b.status)})
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Ghi chú hậu kỳ
                <input
                  value={jobNotes}
                  onChange={(e) => setJobNotes(e.target.value)}
                  placeholder="Chỉnh màu / retouch da / lưu ý khách hàng"
                />
              </label>
            </div>
            <button type="submit" data-testid="create-prod-job-btn">
              Tạo đơn hậu kỳ
            </button>
          </form>
        </div>
      )}

      <div className="sf-card">
        <div className="sf-card-header">
          <h3>Bảng theo dõi Hậu kỳ ảnh ({jobs.length})</h3>
          <label>
            Lọc trạng thái
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">Tất cả trạng thái</option>
              <option value="not_started">{statusLabel("not_started")}</option>
              <option value="in_progress">{statusLabel("in_progress")}</option>
              <option value="ready_for_review">{statusLabel("ready_for_review")}</option>
              <option value="ready_for_delivery">{statusLabel("ready_for_delivery")}</option>
              <option value="delivered">{statusLabel("delivered")}</option>
            </select>
          </label>
        </div>

        <div className="sf-table-wrap">
        <table className="sf-table" data-testid="photo-production-table">
          <thead>
            <tr>
              <th>Lịch chụp &amp; Khách hàng</th>
              <th>Trạng thái</th>
              <th>Tiến độ chỉnh ảnh &amp; Công việc</th>
              <th>Album giao ảnh &amp; Yêu thích</th>
              <th>Điều kiện giao ảnh</th>
              <th>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => {
              const customerAlbums = albums.filter((a) => a.customerId === job.customerId);
              const nextStatus = nextStatusMap[job.status];
              const remainingTasks = job.tasks.filter((t) => t.status !== "done").length;
              const canReopenStatus =
                job.status === "ready_for_review" ||
                job.status === "ready_for_delivery" ||
                job.status === "delivered";
              return (
                <tr key={job.id} data-testid={`prod-row-${job.serviceBookingCode}`}>
                  <td>
                    <strong>{job.serviceBookingCode}</strong>
                    <div>{job.customerName}</div>
                    <div>
                      <strong
                        data-testid={`prod-op-status-${job.serviceBookingCode}`}
                        data-status={job.operationalCompletionStatus}
                      >
                        {statusLabel(job.operationalCompletionStatus)}
                      </strong>{" "}
                      ·{" "}
                      <span
                        data-testid={`prod-fin-status-${job.serviceBookingCode}`}
                        data-status={job.financialSettlementStatus}
                      >
                        {statusLabel(job.financialSettlementStatus)}
                      </span>
                    </div>
                    <button
                      type="button"
                      style={{ marginTop: "0.35rem", fontSize: "0.8rem" }}
                      data-testid={`prod-audit-toggle-${job.serviceBookingCode}`}
                      onClick={() =>
                        setExpandedAuditJobId((prev) => (prev === job.id ? null : job.id))
                      }
                    >
                      History ({job.events.length})
                    </button>
                    {expandedAuditJobId === job.id && (
                      <ul
                        style={{ marginTop: "0.4rem", paddingLeft: "1rem", fontSize: "0.8rem" }}
                        data-testid={`prod-audit-list-${job.serviceBookingCode}`}
                      >
                        {job.events.slice(0, 8).map((ev) => (
                          <li key={ev.id}>
                            <strong>{ev.eventType}</strong>
                            {ev.toStatus ? ` → ${ev.toStatus}` : ""} (
                            {formatTenantDisplayDateTime(ev.occurredAt)})
                            {ev.notes ? `: ${ev.notes}` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                  <td>
                    <span
                      className="sf-badge"
                      data-testid={`prod-status-${job.serviceBookingCode}`}
                      data-status={job.status.toUpperCase()}
                    >
                      {statusLabel(job.status)}
                    </span>
                  </td>
                  <td>
                    <div>
                      Edited: {job.editedPhotosCompletedCount} / {job.requiredEditedPhotosCount}
                    </div>
                    <div>
                      Delivered Visible: {job.visibleAlbumAssetsCount} /{" "}
                      {job.requiredDeliveredPhotosCount}
                    </div>
                    {canManage && job.status !== "delivered" && (
                      <div className="sf-row">
                        <input
                          type="number"
                          min={0}
                          data-testid={`prod-edited-input-${job.serviceBookingCode}`}
                          value={
                            editedInputByJob[job.id] ?? job.requiredEditedPhotosCount
                          }
                          onChange={(e) =>
                            setEditedInputByJob((prev) => ({
                              ...prev,
                              [job.id]: Number(e.target.value),
                            }))
                          }
                        />
                        <button
                          type="button"
                          data-testid={`prod-save-edited-${job.serviceBookingCode}`}
                          onClick={() => void handleSaveProgress(job)}
                        >
                          Save Progress
                        </button>
                      </div>
                    )}
                    <div style={{ marginTop: "0.5rem" }} data-testid={`prod-tasks-box-${job.serviceBookingCode}`}>
                      <strong style={{ fontSize: "0.85rem" }}>
                        Tasks ({job.tasks.length - remainingTasks}/{job.tasks.length} done, {remainingTasks} remaining)
                      </strong>
                      {job.tasks.length > 0 && (
                        <ul style={{ margin: "0.25rem 0", paddingLeft: "1rem" }}>
                          {job.tasks.map((task) => (
                            <li key={task.id} data-testid={`prod-task-item-${task.id}`}>
                              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                                <input
                                  type="checkbox"
                                  data-testid={`prod-task-toggle-${task.id}`}
                                  checked={task.status === "done"}
                                  disabled={!canManage}
                                  onChange={() => void handleToggleTaskStatus(job, task)}
                                />
                                <span
                                  style={{
                                    textDecoration: task.status === "done" ? "line-through" : "none",
                                  }}
                                >
                                  [{task.taskType}] {task.title}
                                </span>
                              </label>
                            </li>
                          ))}
                        </ul>
                      )}
                      {canManage && job.status !== "delivered" && (
                        <div className="sf-row" style={{ gap: "0.35rem", marginTop: "0.35rem", flexWrap: "wrap" }}>
                          <input
                            type="text"
                            placeholder="Add task (e.g. Skin retouch)"
                            data-testid={`prod-add-task-input-${job.serviceBookingCode}`}
                            value={taskTitleByJob[job.id] ?? ""}
                            onChange={(e) =>
                              setTaskTitleByJob((prev) => ({ ...prev, [job.id]: e.target.value }))
                            }
                          />
                          <select
                            data-testid={`prod-add-task-type-${job.serviceBookingCode}`}
                            value={taskTypeByJob[job.id] ?? "retouching"}
                            onChange={(e) =>
                              setTaskTypeByJob((prev) => ({
                                ...prev,
                                [job.id]: e.target.value as
                                  | "culling"
                                  | "retouching"
                                  | "color_grading"
                                  | "qa_review"
                                  | "album_prep"
                                  | "other",
                              }))
                            }
                          >
                            <option value="culling">Culling</option>
                            <option value="retouching">Retouching</option>
                            <option value="color_grading">Color Grading</option>
                            <option value="qa_review">QA Review</option>
                            <option value="album_prep">Album Prep</option>
                            <option value="other">Other</option>
                          </select>
                          <button
                            type="button"
                            data-testid={`prod-add-task-btn-${job.serviceBookingCode}`}
                            onClick={() => void handleAddTask(job)}
                          >
                            + Task
                          </button>
                        </div>
                      )}
                    </div>
                  </td>
                  <td>
                    {job.albumTitle ? (
                      <div>
                        <strong>{job.albumTitle}</strong> ({statusLabel(job.albumStatus ?? "draft")})
                        <div>
                          Link đang mở: {job.activeAccessGrantsCount} · Yêu thích:{" "}
                          <strong data-testid={`prod-favs-${job.serviceBookingCode}`}>
                            {job.customerFavoritesCount}
                          </strong>
                        </div>
                      </div>
                    ) : (
                      <span className="sf-muted">Chưa gắn album</span>
                    )}
                    {onOpenAlbumDelivery && (
                      <div style={{ marginTop: "0.35rem" }}>
                        <button
                          type="button"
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
                        </button>
                      </div>
                    )}
                    {canManage && job.status !== "delivered" && (
                      <div className="sf-row" style={{ marginTop: "0.35rem" }}>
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
                          <option value="">Chọn album khách hàng...</option>
                          {customerAlbums.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.title} ({a.status})
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          data-testid={`prod-link-album-${job.serviceBookingCode}`}
                          onClick={() => void handleLinkAlbum(job)}
                        >
                          Gắn Album
                        </button>
                      </div>
                    )}
                  </td>
                  <td>
                    {job.deliveryReady ? (
                      <span className="sf-badge" data-testid={`prod-ready-${job.serviceBookingCode}`}>
                        {statusLabel("ready_for_delivery")}
                      </span>
                    ) : (
                      <ul>
                        {job.deliveryBlockers.map((blk, i) => (
                          <li key={i}>{blk}</li>
                        ))}
                      </ul>
                    )}
                  </td>
                  <td>
                    <div className="sf-row" style={{ gap: "0.35rem", flexWrap: "wrap" }}>
                    {canManage && nextStatus && (
                      <button
                        type="button"
                        data-testid={`prod-advance-${job.serviceBookingCode}`}
                        onClick={() => void handleTransition(job, nextStatus)}
                      >
                        Chuyển → {statusLabel(nextStatus)}
                      </button>
                    )}
                    {canDeliver && job.status === "ready_for_delivery" && (
                      <button
                        type="button"
                        data-testid={`prod-deliver-${job.serviceBookingCode}`}
                        onClick={() => void handleDeliver(job)}
                      >
                        Hoàn tất giao ảnh
                      </button>
                    )}
                    {canManage && canReopenStatus && (
                      <button
                        type="button"
                        data-testid={`prod-reopen-${job.serviceBookingCode}`}
                        onClick={() => {
                          setReopenJobTarget(job);
                          setReopenReason("Khách hàng yêu cầu chỉnh sửa thêm");
                        }}
                      >
                        Mở lại sửa
                      </button>
                    )}
                    </div>
                  </td>
                </tr>
              );
            })}
            {jobs.length === 0 && (
              <tr>
                <td colSpan={6}>No photo production jobs created yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </div>

      {reopenJobTarget && (
        <div className="sf-card" data-testid="prod-reopen-panel">
          <h3>Reopen Production Job — {reopenJobTarget.serviceBookingCode}</h3>
          <p className="sf-muted">
            Moves job back to <code>in_progress</code> for revisions while preserving full audit
            history.
          </p>
          <form className="sf-inline-form" onSubmit={(e) => void handleSubmitReopen(e)}>
            <input
              type="text"
              data-testid="prod-reopen-reason-input"
              value={reopenReason}
              onChange={(e) => setReopenReason(e.target.value)}
              placeholder="Revision reason"
              required
            />
            <button type="submit" data-testid="prod-reopen-confirm-btn">
              Confirm Reopen
            </button>
            <button type="button" onClick={() => setReopenJobTarget(null)}>
              Cancel
            </button>
          </form>
        </div>
      )}
    </section>
  );
}
