import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  PhotoAlbumDTO,
  PhotoProductionJobDTO,
  PhotoProductionStatus,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";

interface PhotoProductionBoardPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function PhotoProductionBoardPage({
  client,
  permissions,
}: PhotoProductionBoardPageProps) {
  const canManage = permissions.includes("photo.production:manage");
  const canDeliver = permissions.includes("photo.production:deliver");

  const [jobs, setJobs] = useState<PhotoProductionJobDTO[]>([]);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedBookingId, setSelectedBookingId] = useState("");
  const [jobNotes, setJobNotes] = useState("");
  const [albumSelectionByJob, setAlbumSelectionByJob] = useState<Record<string, string>>({});
  const [editedInputByJob, setEditedInputByJob] = useState<Record<string, number>>({});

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
      if (!selectedBookingId && eligibleBookings.length > 0) {
        setSelectedBookingId(eligibleBookings[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load photo production board.");
    }
  }, [client, permissions, selectedBookingId, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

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
          <h2>Start Photo Production Job</h2>
          <form className="sf-form" onSubmit={handleCreateJob}>
            <div className="sf-row">
              <label>
                Confirmed Service Booking
                <select
                  data-testid="prod-booking-select"
                  value={selectedBookingId}
                  onChange={(e) => setSelectedBookingId(e.target.value)}
                  required
                >
                  <option value="">Select service booking...</option>
                  {bookings
                    .filter((b) => b.status === "confirmed" || b.status === "in_production")
                    .map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.bookingCode} — {b.customerName} ({b.status})
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Production Notes
                <input
                  value={jobNotes}
                  onChange={(e) => setJobNotes(e.target.value)}
                  placeholder="Color grading / skin retouching notes"
                />
              </label>
            </div>
            <button type="submit" data-testid="create-prod-job-btn">
              Create Production Job
            </button>
          </form>
        </div>
      )}

      <div className="sf-card">
        <h3>Photo Production Board</h3>
        <label>
          Filter by Status
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All Statuses</option>
            <option value="not_started">Not Started</option>
            <option value="in_progress">In Progress</option>
            <option value="ready_for_review">Ready for Review</option>
            <option value="ready_for_delivery">Ready for Delivery</option>
            <option value="delivered">Delivered</option>
          </select>
        </label>

        <table className="sf-table" data-testid="photo-production-table">
          <thead>
            <tr>
              <th>Booking &amp; Customer</th>
              <th>Status</th>
              <th>Editing Progress</th>
              <th>Linked Album &amp; Favorites</th>
              <th>Delivery Readiness</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => {
              const customerAlbums = albums.filter((a) => a.customerId === job.customerId);
              const nextStatus = nextStatusMap[job.status];
              return (
                <tr key={job.id} data-testid={`prod-row-${job.serviceBookingCode}`}>
                  <td>
                    <strong>{job.serviceBookingCode}</strong>
                    <div>{job.customerName}</div>
                    <div>
                      Op: <strong data-testid={`prod-op-status-${job.serviceBookingCode}`}>{job.operationalCompletionStatus}</strong> | Fin:{" "}
                      <span data-testid={`prod-fin-status-${job.serviceBookingCode}`}>{job.financialSettlementStatus}</span>
                    </div>
                  </td>
                  <td>
                    <span className="sf-badge" data-testid={`prod-status-${job.serviceBookingCode}`}>
                      {job.status.toUpperCase()}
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
                  </td>
                  <td>
                    {job.albumTitle ? (
                      <div>
                        <strong>{job.albumTitle}</strong> ({job.albumStatus})
                        <div>
                          Active Links: {job.activeAccessGrantsCount} | Customer Favorites:{" "}
                          <strong data-testid={`prod-favs-${job.serviceBookingCode}`}>
                            {job.customerFavoritesCount}
                          </strong>
                        </div>
                      </div>
                    ) : (
                      <span>No album linked</span>
                    )}
                    {canManage && job.status !== "delivered" && (
                      <div className="sf-row">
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
                          <option value="">Select customer album...</option>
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
                          Link Album
                        </button>
                      </div>
                    )}
                  </td>
                  <td>
                    {job.deliveryReady ? (
                      <span className="sf-badge" data-testid={`prod-ready-${job.serviceBookingCode}`}>
                        READY FOR DELIVERY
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
                    {canManage && nextStatus && (
                      <button
                        type="button"
                        data-testid={`prod-advance-${job.serviceBookingCode}`}
                        onClick={() => void handleTransition(job, nextStatus)}
                      >
                        Advance → {nextStatus}
                      </button>
                    )}
                    {canDeliver && job.status === "ready_for_delivery" && (
                      <button
                        type="button"
                        data-testid={`prod-deliver-${job.serviceBookingCode}`}
                        onClick={() => void handleDeliver(job)}
                      >
                        Finalize Delivery
                      </button>
                    )}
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
    </section>
  );
}
