import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  StudioAvailabilityCalendarDTO,
  StudioBookingDTO,
  StudioFlowClient,
  StudioResourceDTO,
  StudioResourceType,
} from "../api/client";
import {
  DEFAULT_TENANT_TIMEZONE,
  formatTenantDateTimeLocal,
  isoToTenantDateTimeLocal,
  toVnIsoFromLocalInput,
} from "../utils/dates";

interface StudioSchedulingPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

const DEFAULT_STUDIO_TZ = DEFAULT_TENANT_TIMEZONE;

function formatLocalTime(iso: string, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-GB", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function toIsoWithVnOffset(localInput: string): string {
  // datetime-local gives YYYY-MM-DDTHH:mm; attach +07:00 explicitly for Asia/Ho_Chi_Minh studio time
  if (!localInput) return "";
  return localInput.length === 16 ? `${localInput}:00+07:00` : `${localInput}+07:00`;
}

export function StudioSchedulingPage({ client, permissions }: StudioSchedulingPageProps) {
  const canManageResources = permissions.includes("studio.resource:manage");
  const canManageBookings = permissions.includes("studio.booking:manage");
  const canConfirmBookings = permissions.includes("studio.booking:confirm");

  const [resources, setResources] = useState<StudioResourceDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [bookings, setBookings] = useState<StudioBookingDTO[]>([]);
  const [availability, setAvailability] = useState<StudioAvailabilityCalendarDTO | null>(null);
  const [selectedBooking, setSelectedBooking] = useState<StudioBookingDTO | null>(null);
  const [resourceFilter, setResourceFilter] = useState<string>("all");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Calendar range (dynamic today → today + 7 days in Asia/Ho_Chi_Minh)
  const [calStart, setCalStart] = useState(() => formatTenantDateTimeLocal(0, 0, 0));
  const [calEnd, setCalEnd] = useState(() => formatTenantDateTimeLocal(7, 0, 0));

  // Create resource form
  const [resType, setResType] = useState<StudioResourceType>("studio_room");
  const [resCode, setResCode] = useState("");
  const [resName, setResName] = useState("");
  const [resNotes, setResNotes] = useState("");

  // Unavailability form (dynamic tomorrow 09:00–12:00 +07:00)
  const [unavailResourceId, setUnavailResourceId] = useState("");
  const [unavailReason, setUnavailReason] = useState<
    "leave" | "maintenance" | "studio_closure" | "other"
  >("maintenance");
  const [unavailStart, setUnavailStart] = useState(() => formatTenantDateTimeLocal(1, 9, 0));
  const [unavailEnd, setUnavailEnd] = useState(() => formatTenantDateTimeLocal(1, 12, 0));
  const [unavailNotes, setUnavailNotes] = useState("");

  // Create booking form (dynamic tomorrow 09:00–11:00 +07:00)
  const [bookingCode, setBookingCode] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [sessionType, setSessionType] = useState("Pre-wedding Studio Session");
  const [bookingStart, setBookingStart] = useState(() => formatTenantDateTimeLocal(1, 9, 0));
  const [bookingEnd, setBookingEnd] = useState(() => formatTenantDateTimeLocal(1, 11, 0));
  const [selectedResourceIds, setSelectedResourceIds] = useState<string[]>([]);
  const [bookingNotes, setBookingNotes] = useState("");

  // B5: Edit Draft Booking state
  const [editDraftBooking, setEditDraftBooking] = useState<StudioBookingDTO | null>(null);
  const [editSessionType, setEditSessionType] = useState("");
  const [editStart, setEditStart] = useState("");
  const [editEnd, setEditEnd] = useState("");
  const [editNotes, setEditNotes] = useState("");

  // Cancel reason
  const [cancelReason, setCancelReason] = useState("Customer requested reschedule");

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const typeParam =
        resourceFilter !== "all" ? (resourceFilter as StudioResourceType) : undefined;
      const [resList, bookingRes, availRes, custRes] = await Promise.all([
        client.listStudioResources({ resourceType: typeParam }),
        client.listStudioBookings({ limit: 50, offset: 0 }),
        client.getStudioAvailability({
          startsAt: toIsoWithVnOffset(calStart),
          endsAt: toIsoWithVnOffset(calEnd),
          resourceType: typeParam,
        }),
        permissions.includes("rental.customer:read")
          ? client.listCustomers(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
      ]);
      setResources(resList);
      setBookings(bookingRes.items);
      setAvailability(availRes);
      setCustomers(custRes.items);
      if (!customerId && custRes.items.length > 0) {
        setCustomerId(custRes.items[0].id);
      }
      if (!unavailResourceId && resList.length > 0) {
        setUnavailResourceId(resList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load studio scheduling data.");
    }
  }, [calEnd, calStart, client, customerId, permissions, resourceFilter, unavailResourceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function toggleResourceSelection(id: string) {
    setSelectedResourceIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleCreateResource(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await client.createStudioResource({
        resourceType: resType,
        code: resCode,
        name: resName,
        notes: resNotes || null,
      });
      setResCode("");
      setResName("");
      setResNotes("");
      setNotice("Studio resource created.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create resource.");
    }
  }

  async function handleCreateUnavailability(e: FormEvent) {
    e.preventDefault();
    if (!unavailResourceId) return;
    setError(null);
    setNotice(null);
    try {
      const created = await client.createStudioResourceUnavailability(unavailResourceId, {
        reasonType: unavailReason,
        startsAt: toIsoWithVnOffset(unavailStart),
        endsAt: toIsoWithVnOffset(unavailEnd),
        notes: unavailNotes || null,
      });
      if (created.affectedBookings.length > 0) {
        const codes = created.affectedBookings.map((b) => b.bookingCode).join(", ");
        setNotice(
          `Unavailability recorded. WARNING: overlaps confirmed booking(s): ${codes} (preserved for manual reconciliation).`,
        );
      } else {
        setNotice("Resource unavailability recorded.");
      }
      setUnavailNotes("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record unavailability.");
    }
  }

  async function handleCreateBooking(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await client.createStudioBooking({
        customerId,
        bookingCode,
        sessionType,
        startsAt: toIsoWithVnOffset(bookingStart),
        endsAt: toIsoWithVnOffset(bookingEnd),
        studioTimezone: DEFAULT_STUDIO_TZ,
        notes: bookingNotes || null,
        assignments: selectedResourceIds.map((id) => ({ resourceId: id })),
      });
      setBookingCode("");
      setBookingNotes("");
      setSelectedBooking(created);
      setNotice(`Draft booking ${created.bookingCode} created (drafts do not reserve resources).`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create booking.");
    }
  }

  async function handleConfirmBooking(booking: StudioBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.confirmStudioBooking(booking.id, booking.version);
      setSelectedBooking(updated);
      setNotice(`Booking ${updated.bookingCode} confirmed — resources atomically reserved.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to confirm booking.");
    }
  }

  async function handleCancelBooking(booking: StudioBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.cancelStudioBooking(booking.id, booking.version, cancelReason);
      setSelectedBooking(updated);
      setNotice(`Booking ${updated.bookingCode} cancelled and resource slots released.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel booking.");
    }
  }

  async function handleCompleteBooking(booking: StudioBookingDTO) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.completeStudioBooking(booking.id, booking.version);
      setSelectedBooking(updated);
      setNotice(`Booking ${updated.bookingCode} marked completed.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to complete booking.");
    }
  }

  function startEditDraftBooking(booking: StudioBookingDTO) {
    setEditDraftBooking(booking);
    setEditSessionType(booking.sessionType);
    setEditStart(isoToTenantDateTimeLocal(booking.startsAt));
    setEditEnd(isoToTenantDateTimeLocal(booking.endsAt));
    setEditNotes(booking.notes ?? "");
  }

  async function handleSaveDraftBooking(e: FormEvent) {
    e.preventDefault();
    if (!editDraftBooking) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateStudioBooking(editDraftBooking.id, {
        expectedVersion: editDraftBooking.version,
        sessionType: editSessionType.trim(),
        startsAt: toVnIsoFromLocalInput(editStart),
        endsAt: toVnIsoFromLocalInput(editEnd),
        notes: editNotes.trim() || null,
      });
      setEditDraftBooking(null);
      setSelectedBooking(updated);
      await loadData();
      setNotice(`Draft booking ${updated.bookingCode} updated.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update draft booking.");
    }
  }

  return (
    <section className="sf-grid" data-testid="studio-scheduling-page">
      {error && (
        <div className="sf-alert" data-testid="studio-scheduling-error">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-card" data-testid="studio-scheduling-notice">
          {notice}
        </div>
      )}

      {/* Studio Booking Calendar & Resource Availability */}
      <div className="sf-card">
        <h2>Studio Booking Calendar ({DEFAULT_STUDIO_TZ})</h2>
        <div className="sf-row">
          <label>
            Resource Filter
            <select
              data-testid="studio-resource-filter"
              value={resourceFilter}
              onChange={(e) => setResourceFilter(e.target.value)}
            >
              <option value="all">All Resources</option>
              <option value="studio_room">Studio Rooms</option>
              <option value="photographer">Photographers</option>
              <option value="makeup_artist">Makeup Artists</option>
              <option value="equipment">Equipment</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label>
            Window Start (+07:00)
            <input
              type="datetime-local"
              value={calStart}
              onChange={(e) => setCalStart(e.target.value)}
            />
          </label>
          <label>
            Window End (+07:00)
            <input
              type="datetime-local"
              value={calEnd}
              onChange={(e) => setCalEnd(e.target.value)}
            />
          </label>
          <button type="button" onClick={() => void loadData()}>
            Refresh Calendar
          </button>
        </div>

        <div className="sf-table-wrap">
        <table className="sf-table" data-testid="studio-availability-table">
          <thead>
            <tr>
              <th>Resource</th>
              <th>Type</th>
              <th>Status</th>
              <th>Scheduled Slots &amp; Warnings</th>
            </tr>
          </thead>
          <tbody>
            {availability?.resources.map((entry) => (
              <tr key={entry.resource.id}>
                <td>
                  <strong>{entry.resource.code}</strong> — {entry.resource.name}
                </td>
                <td>{entry.resource.resourceType}</td>
                <td>
                  {entry.hasConflicts ? (
                    <span className="sf-badge" data-testid="availability-conflict-badge">
                      CONFLICT WARNING
                    </span>
                  ) : entry.slots.length > 0 ? (
                    <span className="sf-badge">{entry.slots.length} slot(s)</span>
                  ) : (
                    <span>Available</span>
                  )}
                </td>
                <td>
                  {entry.slots.length === 0 ? (
                    <span>No active reservations or blocks</span>
                  ) : (
                    <ul>
                      {entry.slots.map((slot) => (
                        <li key={`${slot.kind}-${slot.referenceId}`}>
                          <strong>[{slot.kind}]</strong> {slot.label} (
                          {formatLocalTime(slot.startsAt, DEFAULT_STUDIO_TZ)} →{" "}
                          {formatLocalTime(slot.endsAt, DEFAULT_STUDIO_TZ)})
                          {slot.conflictBookingIds.length > 0 && (
                            <strong>
                              {" "}
                              — Conflicts with {slot.conflictBookingIds.length} booking(s)
                            </strong>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
            {(!availability || availability.resources.length === 0) && (
              <tr>
                <td colSpan={4}>No studio resources configured yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </div>

      {/* Resource Management (Owner/Manager) */}
      {canManageResources && (
        <div className="sf-card">
          <h3>Manage Studio Resources</h3>
          <form className="sf-form" onSubmit={handleCreateResource}>
            <div className="sf-row">
              <label>
                Type
                <select
                  data-testid="resource-type-select"
                  value={resType}
                  onChange={(e) => setResType(e.target.value as StudioResourceType)}
                >
                  <option value="studio_room">Studio Room</option>
                  <option value="photographer">Photographer</option>
                  <option value="makeup_artist">Makeup Artist</option>
                  <option value="equipment">Equipment</option>
                  <option value="other">Other</option>
                </select>
              </label>
              <label>
                Code
                <input
                  data-testid="resource-code-input"
                  value={resCode}
                  onChange={(e) => setResCode(e.target.value)}
                  placeholder="ROOM-A / PHOTO-01"
                  required
                />
              </label>
              <label>
                Name
                <input
                  data-testid="resource-name-input"
                  value={resName}
                  onChange={(e) => setResName(e.target.value)}
                  placeholder="Daylight Loft A"
                  required
                />
              </label>
              <label>
                Notes
                <input
                  value={resNotes}
                  onChange={(e) => setResNotes(e.target.value)}
                  placeholder="Optional"
                />
              </label>
            </div>
            <button type="submit" data-testid="create-resource-btn">
              Add Studio Resource
            </button>
          </form>

          <h4>Record Resource Unavailability (Leave / Maintenance / Closure)</h4>
          <form className="sf-form" onSubmit={handleCreateUnavailability}>
            <div className="sf-row">
              <label>
                Resource
                <select
                  value={unavailResourceId}
                  onChange={(e) => setUnavailResourceId(e.target.value)}
                >
                  {resources.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.code} — {r.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Reason
                <select
                  value={unavailReason}
                  onChange={(e) =>
                    setUnavailReason(
                      e.target.value as "leave" | "maintenance" | "studio_closure" | "other",
                    )
                  }
                >
                  <option value="leave">Staff Leave</option>
                  <option value="maintenance">Maintenance</option>
                  <option value="studio_closure">Studio Closure</option>
                  <option value="other">Other</option>
                </select>
              </label>
              <label>
                Starts (+07:00)
                <input
                  type="datetime-local"
                  value={unavailStart}
                  onChange={(e) => setUnavailStart(e.target.value)}
                  required
                />
              </label>
              <label>
                Ends (+07:00)
                <input
                  type="datetime-local"
                  value={unavailEnd}
                  onChange={(e) => setUnavailEnd(e.target.value)}
                  required
                />
              </label>
            </div>
            <button type="submit">Record Unavailability</button>
          </form>
        </div>
      )}

      {/* Create Draft Booking */}
      {canManageBookings && (
        <div className="sf-card">
          <h3>Create Studio Booking (Draft)</h3>
          <form className="sf-form" onSubmit={handleCreateBooking}>
            <div className="sf-row">
              <label>
                Booking Code
                <input
                  data-testid="booking-code-input"
                  value={bookingCode}
                  onChange={(e) => setBookingCode(e.target.value)}
                  placeholder="SB-2027-001"
                  required
                />
              </label>
              <label>
                Customer
                <select
                  data-testid="booking-customer-select"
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
              <label>
                Session Type
                <input
                  data-testid="booking-session-type-input"
                  value={sessionType}
                  onChange={(e) => setSessionType(e.target.value)}
                  required
                />
              </label>
            </div>
            <div className="sf-row">
              <label>
                Starts (+07:00)
                <input
                  data-testid="booking-starts-input"
                  type="datetime-local"
                  value={bookingStart}
                  onChange={(e) => setBookingStart(e.target.value)}
                  required
                />
              </label>
              <label>
                Ends (+07:00)
                <input
                  data-testid="booking-ends-input"
                  type="datetime-local"
                  value={bookingEnd}
                  onChange={(e) => setBookingEnd(e.target.value)}
                  required
                />
              </label>
              <label>
                Notes
                <input
                  value={bookingNotes}
                  onChange={(e) => setBookingNotes(e.target.value)}
                  placeholder="Optional lighting / backdrop notes"
                />
              </label>
            </div>
            <div>
              <strong>Assign Resources (Room / Photographer / Makeup Artist):</strong>
              <div className="sf-row">
                {resources
                  .filter((r) => r.isActive)
                  .map((r) => (
                    <label key={r.id}>
                      <input
                        type="checkbox"
                        data-testid={`assign-resource-${r.code}`}
                        checked={selectedResourceIds.includes(r.id)}
                        onChange={() => toggleResourceSelection(r.id)}
                      />{" "}
                      {r.code} ({r.resourceType})
                    </label>
                  ))}
              </div>
            </div>
            <button type="submit" data-testid="create-booking-btn">
              Create Draft Booking
            </button>
          </form>
        </div>
      )}

      {/* Booking List & Details */}
      <div className="sf-card">
        <h3>Studio Bookings</h3>
        <div className="sf-table-wrap">
        <table className="sf-table" data-testid="studio-bookings-table">
          <thead>
            <tr>
              <th>Code</th>
              <th>Customer</th>
              <th>Session</th>
              <th>Window ({DEFAULT_STUDIO_TZ})</th>
              <th>Resources</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {bookings.map((b) => (
              <tr key={b.id} data-testid={`booking-row-${b.bookingCode}`}>
                <td>
                  <button type="button" onClick={() => setSelectedBooking(b)}>
                    {b.bookingCode}
                  </button>
                </td>
                <td>{b.customerName}</td>
                <td>{b.sessionType}</td>
                <td>
                  {formatLocalTime(b.startsAt, b.studioTimezone)} →{" "}
                  {formatLocalTime(b.endsAt, b.studioTimezone)}
                </td>
                <td>{b.assignments.map((a) => a.resourceCode).join(", ") || "Unassigned"}</td>
                <td>
                  <span className="sf-badge" data-testid={`booking-status-${b.bookingCode}`}>
                    {b.status.toUpperCase()}
                  </span>
                </td>
                <td>
                  {b.status === "draft" && canManageBookings && (
                    <button
                      type="button"
                      data-testid={`edit-draft-booking-${b.bookingCode}`}
                      onClick={() => startEditDraftBooking(b)}
                    >
                      Edit Draft
                    </button>
                  )}
                  {b.status === "draft" && canConfirmBookings && (
                    <button
                      type="button"
                      data-testid={`confirm-booking-${b.bookingCode}`}
                      onClick={() => void handleConfirmBooking(b)}
                    >
                      Confirm
                    </button>
                  )}
                  {b.status === "confirmed" && canManageBookings && (
                    <button
                      type="button"
                      data-testid={`complete-booking-${b.bookingCode}`}
                      onClick={() => void handleCompleteBooking(b)}
                    >
                      Complete
                    </button>
                  )}
                  {(b.status === "draft" || b.status === "confirmed") && canManageBookings && (
                    <button
                      type="button"
                      data-testid={`cancel-booking-${b.bookingCode}`}
                      onClick={() => void handleCancelBooking(b)}
                    >
                      Cancel
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {bookings.length === 0 && (
              <tr>
                <td colSpan={7}>No studio bookings yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>

        {editDraftBooking && (
          <div className="sf-card" style={{ marginTop: "0.75rem" }} data-testid="edit-booking-draft-panel">
            <h4>Edit Draft Studio Booking: {editDraftBooking.bookingCode}</h4>
            <form className="sf-form" onSubmit={(e) => void handleSaveDraftBooking(e)}>
              <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap" }}>
                <label>
                  Session Type
                  <input
                    data-testid="edit-booking-session-input"
                    value={editSessionType}
                    onChange={(e) => setEditSessionType(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Starts (+07:00)
                  <input
                    type="datetime-local"
                    value={editStart}
                    onChange={(e) => setEditStart(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Ends (+07:00)
                  <input
                    type="datetime-local"
                    value={editEnd}
                    onChange={(e) => setEditEnd(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Notes
                  <input
                    value={editNotes}
                    onChange={(e) => setEditNotes(e.target.value)}
                  />
                </label>
              </div>
              <div className="sf-row" style={{ gap: "0.5rem" }}>
                <button type="submit" data-testid="save-booking-draft-btn">
                  Save Draft
                </button>
                <button type="button" onClick={() => setEditDraftBooking(null)}>
                  Cancel
                </button>
              </div>
            </form>
          </div>
        )}

        {selectedBooking && (
          <div className="sf-card" data-testid="booking-details-panel">
            <h4>Booking Details: {selectedBooking.bookingCode}</h4>
            <p>
              Status: <strong>{selectedBooking.status}</strong> | Version: {selectedBooking.version}{" "}
              | Timezone: {selectedBooking.studioTimezone}
            </p>
            {selectedBooking.cancellationReason && (
              <p>Cancellation Reason: {selectedBooking.cancellationReason}</p>
            )}
            <label>
              Cancellation Reason (used when clicking Cancel)
              <input
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
              />
            </label>
          </div>
        )}
      </div>
    </section>
  );
}
