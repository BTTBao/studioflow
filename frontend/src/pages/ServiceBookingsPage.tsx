import { useCallback, useEffect, useState, type FormEvent } from "react";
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
}

export function ServiceBookingsPage({ client, permissions }: ServiceBookingsPageProps) {
  const { statusLabel, resourceTypeLabel } = useI18n();
  const canManage = permissions.includes("studio.service_booking:manage");
  const canConfirm = permissions.includes("studio.service_booking:confirm");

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
  const [customerId, setCustomerId] = useState("");
  const [linkedRentalOrderId, setLinkedRentalOrderId] = useState("");
  const [startsAt, setStartsAt] = useState(() => formatTenantDateTimeLocal(1, 9, 0));
  const [endsAt, setEndsAt] = useState(() => formatTenantDateTimeLocal(1, 11, 0));
  const [selectedResourceIds, setSelectedResourceIds] = useState<string[]>([]);
  const [cancelReason, setCancelReason] = useState("Customer requested cancellation");

  // Reschedule modal/panel state (B2 / PILOT0-04)
  const [reschedTarget, setReschedTarget] = useState<{
    booking: ServiceBookingDTO;
    session: ServiceBookingSessionDTO;
  } | null>(null);
  const [reschedStartsAt, setReschedStartsAt] = useState("");
  const [reschedEndsAt, setReschedEndsAt] = useState("");
  const [reschedReason, setReschedReason] = useState("Customer requested schedule adjustment");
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
      if (!customerId && custRes.items.length > 0) {
        setCustomerId(custRes.items[0].id);
      }
      if (!packageVersionId && pkgRes.items.length > 0 && pkgRes.items[0].activeVersionId) {
        setPackageVersionId(pkgRes.items[0].activeVersionId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load service bookings.");
    }
  }, [client, customerId, packageVersionId, permissions]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function toggleResource(id: string) {
    setSelectedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await client.createServiceBooking({
        bookingCode,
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
      setNotice(`Service booking ${created.bookingCode} created in draft.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create service booking.");
    }
  }

  async function handleConfirm(b: ServiceBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.confirmServiceBooking(b.id, b.version);
      setNotice(
        `Service booking ${updated.bookingCode} confirmed atomically! (DressRent costume status remains independent.)`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to confirm service booking.");
    }
  }

  async function handleCompleteSession(b: ServiceBookingDTO, studioBookingId: string) {
    setError(null);
    setNotice(null);
    try {
      await client.completeServiceBookingSession(b.id, studioBookingId, b.version);
      setNotice(`Session completed for ${b.bookingCode}. Ready for Photo Production!`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to complete session.");
    }
  }

  async function handleCancel(b: ServiceBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      await client.cancelServiceBooking(b.id, b.version, cancelReason);
      setNotice(`Service booking ${b.bookingCode} cancelled and resources released.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel service booking.");
    }
  }

  function openReschedule(booking: ServiceBookingDTO, session: ServiceBookingSessionDTO) {
    setError(null);
    setNotice(null);
    setReschedTarget({ booking, session });
    setReschedStartsAt(isoToTenantDateTimeLocal(session.studioBooking.startsAt));
    setReschedEndsAt(isoToTenantDateTimeLocal(session.studioBooking.endsAt));
    setReschedReason("Customer requested schedule adjustment");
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
          reason: reschedReason.trim() || "Rescheduled via console",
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
        `Rescheduled session for ${updated.bookingCode} atomically. Previous booking history preserved.`,
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Reschedule rejected — previous confirmed reservation was preserved.",
      );
    } finally {
      setReschedBusy(false);
    }
  }

  return (
    <section className="sf-grid" data-testid="service-bookings-page">
      {error && (
        <div className="sf-alert" data-testid="service-bookings-error">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-card" data-testid="service-bookings-notice">
          {notice}
        </div>
      )}

      {canManage && (
        <div className="sf-card">
          <h2>Create Studio Service Booking</h2>
          <form className="sf-form" onSubmit={handleCreate}>
            <div className="sf-row">
              <label>
                Booking Code
                <input
                  data-testid="svcbk-code-input"
                  value={bookingCode}
                  onChange={(e) => setBookingCode(e.target.value)}
                  placeholder="SVCBK-2027-001"
                  required
                />
              </label>
              <label>
                Published Package
                <select
                  data-testid="svcbk-package-select"
                  value={packageVersionId}
                  onChange={(e) => setPackageVersionId(e.target.value)}
                  required
                >
                  <option value="">Select published package...</option>
                  {packages
                    .filter((p) => p.activeVersionId)
                    .map((p) => (
                      <option key={p.id} value={p.activeVersionId!}>
                        {p.code} — {p.name}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Customer
                <select
                  data-testid="svcbk-customer-select"
                  value={customerId}
                  onChange={(e) => setCustomerId(e.target.value)}
                  required
                >
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.fullName}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="sf-row">
              <label>
                Session Starts (+07:00)
                <input
                  data-testid="svcbk-starts-input"
                  type="datetime-local"
                  value={startsAt}
                  onChange={(e) => setStartsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                Session Ends (+07:00)
                <input
                  data-testid="svcbk-ends-input"
                  type="datetime-local"
                  value={endsAt}
                  onChange={(e) => setEndsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                Optional DressRent Draft Order
                <select
                  value={linkedRentalOrderId}
                  onChange={(e) => setLinkedRentalOrderId(e.target.value)}
                >
                  <option value="">None (separate from photo session)</option>
                  {rentalOrders.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.orderCode} ({o.status})
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div>
              <strong>Assign Required Studio Resources:</strong>
              <div className="sf-row">
                {resources.map((r) => (
                  <label key={r.id}>
                    <input
                      type="checkbox"
                      data-testid={`svcbk-res-${r.code}`}
                      checked={selectedResourceIds.includes(r.id)}
                      onChange={() => toggleResource(r.id)}
                    />{" "}
                    {r.code} ({resourceTypeLabel(r.resourceType)})
                  </label>
                ))}
              </div>
            </div>
            <button type="submit" data-testid="create-svcbk-btn">
              Create Service Booking Draft
            </button>
          </form>
        </div>
      )}

      <div className="sf-card">
        <h3>Studio Service Bookings</h3>
        <label>
          Cancellation Reason
          <input value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} />
        </label>
        <div className="sf-table-wrap">
        <table className="sf-table" data-testid="service-bookings-table">
          <thead>
            <tr>
              <th>Code</th>
              <th>Package Snapshot</th>
              <th>Customer</th>
              <th>Sessions &amp; Resources</th>
              <th>DressRent &amp; Finance</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {bookings.map((b) => {
              const currentSessions = b.sessions.filter((s) => s.isCurrent);
              return (
                <tr key={b.id} data-testid={`svcbk-row-${b.bookingCode}`}>
                  <td>
                    <strong>{b.bookingCode}</strong>
                  </td>
                  <td>
                    {b.packageSnapshot.packageName} (v{b.packageSnapshot.versionNumber})
                    <div>
                      Ref:{" "}
                      {(b.packageSnapshot.referencePriceVnd ?? 0).toLocaleString("en-US")} VND
                    </div>
                  </td>
                  <td>{b.customerName}</td>
                  <td>
                    <ul>
                      {currentSessions.map((s) => (
                        <li key={s.id}>
                          S{s.sessionSequence}: [{s.studioBooking.status}]{" "}
                          {formatTenantDisplayDateTime(s.studioBooking.startsAt)} →{" "}
                          {formatTenantDisplayDateTime(s.studioBooking.endsAt)} ·{" "}
                          {s.studioBooking.assignments.map((a) => a.resourceCode).join(", ")}
                          <div className="sf-row" style={{ gap: "0.35rem", marginTop: "0.25rem", flexWrap: "wrap" }}>
                            {s.studioBooking.status === "confirmed" && canConfirm && (
                              <button
                                type="button"
                                data-testid={`reschedule-session-${b.bookingCode}`}
                                onClick={() => openReschedule(b, s)}
                              >
                                Reschedule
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
                                Complete Session
                              </button>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td>
                    <div data-testid={`svcbk-rental-status-${b.bookingCode}`}>
                      {b.linkedRental?.notice}
                    </div>
                    <div
                      data-testid={`svcbk-fin-status-${b.bookingCode}`}
                      data-status={b.financialSettlementStatus}
                    >
                      <strong>{statusLabel(b.financialSettlementStatus)}</strong>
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
                    >
                      {statusLabel(b.operationalCompletionStatus)}
                    </div>
                  </td>
                  <td>
                    {b.status === "draft" && canConfirm && (
                      <button
                        type="button"
                        data-testid={`confirm-svcbk-${b.bookingCode}`}
                        onClick={() => void handleConfirm(b)}
                      >
                        Confirm
                      </button>
                    )}
                    {(b.status === "draft" || b.status === "confirmed") && canManage && (
                      <button
                        type="button"
                        data-testid={`cancel-svcbk-${b.bookingCode}`}
                        onClick={() => void handleCancel(b)}
                      >
                        Cancel
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
            {bookings.length === 0 && (
              <tr>
                <td colSpan={7}>No studio service bookings yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </div>

      {reschedTarget && (
        <div className="sf-card" data-testid="reschedule-panel">
          <h3>
            Reschedule Session S{reschedTarget.session.sessionSequence} —{" "}
            {reschedTarget.booking.bookingCode}
          </h3>
          <p className="sf-muted">
            Backend enforces atomic resource locking and GiST exclusion. If the new time or
            resources conflict, your existing confirmed session remains intact.
          </p>
          <form className="sf-form" onSubmit={(e) => void handleSubmitReschedule(e)}>
            <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap" }}>
              <label>
                New Start (+07:00)
                <input
                  type="datetime-local"
                  data-testid="reschedule-starts-input"
                  value={reschedStartsAt}
                  onChange={(e) => setReschedStartsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                New End (+07:00)
                <input
                  type="datetime-local"
                  data-testid="reschedule-ends-input"
                  value={reschedEndsAt}
                  onChange={(e) => setReschedEndsAt(e.target.value)}
                  required
                />
              </label>
              <label>
                Reason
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
              <strong>Assigned Studio Resources:</strong>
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
                {reschedBusy ? "Rescheduling..." : "Confirm Reschedule"}
              </button>
              <button
                type="button"
                data-testid="reschedule-cancel-btn"
                onClick={() => setReschedTarget(null)}
                disabled={reschedBusy}
              >
                Close
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
