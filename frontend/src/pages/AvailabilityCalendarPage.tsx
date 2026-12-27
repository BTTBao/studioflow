import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  AvailabilityCalendarResponseDTO,
  AvailabilityState,
  PhysicalAssetItem,
  StudioFlowClient,
  VariantItem,
} from "../api/client";

interface AvailabilityCalendarPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

const STATE_LABELS: Record<AvailabilityState, string> = {
  booked: "Booked",
  custody_unavailable: "Custody Unavailable",
  cleaning: "Cleaning",
  maintenance: "Maintenance",
};

function toDateInputValue(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function formatDateTime(iso: string | null): string {
  if (!iso) return "Open-ended (no known return)";
  return iso.replace("T", " ").slice(0, 16) + " UTC";
}

export function AvailabilityCalendarPage({ client, permissions }: AvailabilityCalendarPageProps) {
  const today = new Date();
  const defaultStart = new Date(today.getTime() - 2 * 24 * 60 * 60 * 1000);
  const defaultEnd = new Date(today.getTime() + 14 * 24 * 60 * 60 * 1000);

  const [startDate, setStartDate] = useState(toDateInputValue(defaultStart));
  const [endDate, setEndDate] = useState(toDateInputValue(defaultEnd));
  const [selectedAssetId, setSelectedAssetId] = useState("");
  const [selectedVariantId, setSelectedVariantId] = useState("");
  const [assets, setAssets] = useState<PhysicalAssetItem[]>([]);
  const [variants, setVariants] = useState<VariantItem[]>([]);
  const [calendar, setCalendar] = useState<AvailabilityCalendarResponseDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const canReadCalendar = permissions.includes("rental.reservation:read");

  const loadCalendar = useCallback(async () => {
    if (!canReadCalendar) return;
    setLoading(true);
    setError(null);
    try {
      const startsAt = `${startDate}T00:00:00Z`;
      const endsAt = `${endDate}T23:59:59Z`;
      const res = await client.getAvailabilityCalendar({
        startsAt,
        endsAt,
        assetId: selectedAssetId || undefined,
        variantId: selectedVariantId || undefined,
      });
      setCalendar(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load availability calendar.");
    } finally {
      setLoading(false);
    }
  }, [canReadCalendar, client, endDate, selectedAssetId, selectedVariantId, startDate]);

  useEffect(() => {
    if (!canReadCalendar) return;
    void Promise.all([client.listAssets(200, 0), client.listVariants(200, 0)])
      .then(([assetRes, variantRes]) => {
        setAssets(assetRes.items);
        setVariants(variantRes.items);
      })
      .catch(() => {
        // Optional filter lists; calendar query handles primary errors
      });
  }, [canReadCalendar, client]);

  useEffect(() => {
    void loadCalendar();
  }, [loadCalendar]);

  function handleFilterSubmit(e: FormEvent) {
    e.preventDefault();
    void loadCalendar();
  }

  if (!canReadCalendar) {
    return (
      <section className="sf-card">
        <h2>Availability Calendar</h2>
        <div className="sf-alert">You do not have permission to view rental availability.</div>
      </section>
    );
  }

  return (
    <section className="sf-grid" data-testid="availability-calendar-page">
      {error && <div className="sf-alert">{error}</div>}

      <div className="sf-card">
        <div className="sf-card-header">
          <div>
            <h2>Availability &amp; Operational Timeline (Read-Only)</h2>
            <p className="sf-muted">
              Informational view distinguishing reservations, physical custody, cleaning buffers,
              and maintenance blocks. Booking and handover commands always revalidate inside a
              database transaction.
            </p>
          </div>
        </div>

        <form className="sf-inline-form" onSubmit={handleFilterSubmit}>
          <label>
            From
            <input
              type="date"
              aria-label="Calendar start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              required
            />
          </label>
          <label>
            To
            <input
              type="date"
              aria-label="Calendar end date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              required
            />
          </label>
          <label>
            Asset
            <select
              aria-label="Filter by asset"
              value={selectedAssetId}
              onChange={(e) => setSelectedAssetId(e.target.value)}
            >
              <option value="">All assets</option>
              {assets.map((asset) => (
                <option key={asset.id} value={asset.id}>
                  {asset.assetCode}
                </option>
              ))}
            </select>
          </label>
          <label>
            Variant
            <select
              aria-label="Filter by variant"
              value={selectedVariantId}
              onChange={(e) => setSelectedVariantId(e.target.value)}
            >
              <option value="">All variants</option>
              {variants.map((variant) => (
                <option key={variant.id} value={variant.id}>
                  {variant.variantCode} ({variant.sizeLabel} / {variant.color})
                </option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={loading}>
            {loading ? "Loading..." : "Refresh"}
          </button>
        </form>

        <div className="sf-legend" aria-label="Availability state legend">
          {(Object.keys(STATE_LABELS) as AvailabilityState[]).map((stateKey) => (
            <span key={stateKey} className={`sf-state-pill sf-state-${stateKey}`}>
              {STATE_LABELS[stateKey]}
            </span>
          ))}
        </div>
      </div>

      <div className="sf-card">
        <div className="sf-card-header">
          <h3>Assets ({calendar?.total ?? 0})</h3>
          {calendar && (
            <span className="sf-muted">
              Window: [{formatDateTime(calendar.startsAt)}, {formatDateTime(calendar.endsAt)})
            </span>
          )}
        </div>

        <div className="sf-table-wrap">
          <table className="sf-table" data-testid="availability-calendar-table">
            <thead>
              <tr>
                <th>Asset</th>
                <th>Physical Status</th>
                <th>Distinct States</th>
                <th>Timeline Intervals</th>
                <th>Conflicts</th>
              </tr>
            </thead>
            <tbody>
              {calendar?.items.map((row) => (
                <tr key={row.assetId} data-testid={`calendar-row-${row.assetCode}`}>
                  <td>
                    <code>{row.assetCode}</code>
                    {row.sizeLabel && <div className="sf-muted">Size {row.sizeLabel}</div>}
                  </td>
                  <td>
                    <div>
                      <span
                        className={
                          row.isPhysicallyAvailable ? "sf-badge" : "sf-badge sf-badge-danger"
                        }
                      >
                        {row.isPhysicallyAvailable ? "Physically Ready" : "Physically Unavailable"}
                      </span>
                    </div>
                    <div className="sf-muted">
                      custody: {row.custodyStatus} · lifecycle: {row.lifecycleStatus}
                    </div>
                    {row.custodyUnavailability && (
                      <div className="sf-muted">
                        {row.custodyUnavailability.isOverdue
                          ? "Overdue return (unknown end)"
                          : row.custodyUnavailability.reasons.join(", ")}
                      </div>
                    )}
                  </td>
                  <td>
                    <div className="sf-state-group">
                      {row.activeStates.length === 0 ? (
                        <span className="sf-badge">clear</span>
                      ) : (
                        row.activeStates.map((st) => (
                          <span
                            key={st}
                            data-state={st}
                            className={`sf-state-pill sf-state-${st}`}
                          >
                            {STATE_LABELS[st]}
                          </span>
                        ))
                      )}
                    </div>
                  </td>
                  <td>
                    {row.timelineEntries.length === 0 ? (
                      <span className="sf-muted">No scheduled bookings or blocks</span>
                    ) : (
                      <ul className="sf-list sf-timeline-list">
                        {row.timelineEntries.map((entry) => (
                          <li key={`${entry.sourceType}-${entry.sourceId}-${entry.state}`}>
                            <span
                              data-state={entry.state}
                              className={`sf-state-pill sf-state-${entry.state}`}
                            >
                              {entry.state}
                            </span>{" "}
                            <span>{entry.label}</span>{" "}
                            <span className="sf-muted">
                              [{formatDateTime(entry.startsAt)} →{" "}
                              {entry.isOpenEnded ? "open-ended" : formatDateTime(entry.endsAt)})
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                  <td>
                    {row.conflicts.length === 0 ? (
                      <span className="sf-muted">None</span>
                    ) : (
                      <ul className="sf-list sf-conflict-list">
                        {row.conflicts.map((conflict) => (
                          <li
                            key={`${conflict.conflictType}-${conflict.affectedReservationId}-${conflict.sourceId}`}
                          >
                            <span className="sf-badge sf-badge-danger">
                              {conflict.conflictType}
                            </span>{" "}
                            {conflict.summary}{" "}
                            <code title={conflict.affectedReservationId}>
                              res:{conflict.affectedReservationId.slice(0, 8)}
                            </code>
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
              {calendar && calendar.items.length === 0 && (
                <tr>
                  <td colSpan={5} className="sf-muted">
                    No assets matched the selected filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
