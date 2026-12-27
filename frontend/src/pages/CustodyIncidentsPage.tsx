import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  IncidentDTO,
  OperationalBlockDTO,
  PhysicalAssetItem,
  StudioFlowClient,
} from "../api/client";
import { useI18n } from "../i18n";

interface CustodyIncidentsPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function CustodyIncidentsPage({ client, permissions }: CustodyIncidentsPageProps) {
  const { statusLabel } = useI18n();
  const [assets, setAssets] = useState<PhysicalAssetItem[]>([]);
  const [blocks, setBlocks] = useState<OperationalBlockDTO[]>([]);
  const [incidents, setIncidents] = useState<IncidentDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [assetId, setAssetId] = useState("");
  const [incidentType, setIncidentType] = useState<IncidentDTO["incidentType"]>("damage");
  const [description, setDescription] = useState("");

  const canManageCustody = permissions.includes("rental.custody:manage");
  const canWriteIncident = permissions.includes("rental.incident:write");
  const canResolveIncident = permissions.includes("rental.incident:resolve");

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [assetRes, blockRes, incRes] = await Promise.all([
        client.listAssets(),
        client.listOperationalBlocks(true),
        client.listIncidents(),
      ]);
      setAssets(assetRes.items);
      setBlocks(blockRes);
      setIncidents(incRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load custody & incident data.");
    }
  }, [client]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleReportIncident(e: FormEvent) {
    e.preventDefault();
    if (!assetId || !description.trim()) return;
    setError(null);
    try {
      await client.createIncident({
        assetId,
        incidentType,
        severity: "high",
        description: description.trim(),
      });
      setDescription("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to report incident.");
    }
  }

  async function handleResolve(incidentId: string) {
    setError(null);
    try {
      await client.resolveIncident(incidentId, "Resolved via operations console");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve incident.");
    }
  }

  async function handleCompleteCleaning(id: string) {
    setError(null);
    try {
      await client.completeCleaning(id);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to complete cleaning.");
    }
  }

  async function handleMarkAvailable(id: string) {
    setError(null);
    try {
      await client.markAssetAvailable(id);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cannot mark asset available.");
    }
  }

  const assetCodeById = new Map(assets.map((a) => [a.id, a.assetCode]));

  function formatLocalTime(iso: string): string {
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toLocaleString("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  return (
    <section className="sf-grid">
      {error && <div className="sf-alert">{error}</div>}

      <div className="sf-card">
        <h2>Physical Custody & Lifecycle Status</h2>
        <div className="sf-table-wrap">
          <table className="sf-table">
            <thead>
              <tr>
                <th>Asset Code</th>
                <th>Custody</th>
                <th>Lifecycle</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {assets.map((asset) => (
                <tr key={asset.id}>
                  <td><code>{asset.assetCode}</code></td>
                  <td><span className="sf-badge sf-badge-alt">{statusLabel(asset.custodyStatus)}</span></td>
                  <td><span className="sf-badge">{statusLabel(asset.lifecycleStatus)}</span></td>
                  <td>
                    {canManageCustody && asset.lifecycleStatus === "cleaning" && (
                      <button type="button" onClick={() => void handleCompleteCleaning(asset.id)}>
                        Finish Cleaning
                      </button>
                    )}{" "}
                    {canManageCustody && asset.lifecycleStatus !== "available" && (
                      <button type="button" onClick={() => void handleMarkAvailable(asset.id)}>
                        Mark Available
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sf-card">
        <h2>Active Cleaning & Maintenance Blocks ({blocks.length})</h2>
        <ul className="sf-list">
          {blocks.map((b) => (
            <li key={b.id}>
              <span className="sf-badge">{b.blockType}</span>{" "}
              <code>{assetCodeById.get(b.assetId) ?? b.assetId.slice(0, 8)}</code> (
              {formatLocalTime(b.startsAt)} → {formatLocalTime(b.endsAt)})
            </li>
          ))}
          {blocks.length === 0 && <li className="sf-muted">No active operational blocks.</li>}
        </ul>
      </div>

      <div className="sf-card">
        <h2>Operational Incidents ({incidents.length})</h2>
        {canWriteIncident && (
          <form className="sf-inline-form" onSubmit={handleReportIncident}>
            <select value={assetId} onChange={(e) => setAssetId(e.target.value)} required>
              <option value="">Select asset...</option>
              {assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.assetCode}
                </option>
              ))}
            </select>
            <select
              value={incidentType}
              onChange={(e) => setIncidentType(e.target.value as IncidentDTO["incidentType"])}
            >
              <option value="damage">Damage</option>
              <option value="late_return">Late Return</option>
              <option value="lost_asset">Lost Asset</option>
              <option value="maintenance_conflict">Maintenance Conflict</option>
            </select>
            <input
              placeholder="Incident details"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              required
            />
            <button type="submit">Report Incident</button>
          </form>
        )}

        <div className="sf-table-wrap">
          <table className="sf-table">
            <thead>
              <tr>
                <th>Asset Code</th>
                <th>Type</th>
                <th>Status</th>
                <th>Impacted Future Bookings</th>
                <th>Description</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {incidents.map((inc) => (
                <tr key={inc.id}>
                  <td><code>{assetCodeById.get(inc.assetId) ?? inc.assetId.slice(0, 8)}</code></td>
                  <td><code>{inc.incidentType}</code></td>
                  <td>
                    <span className={inc.status === "open" ? "sf-badge sf-badge-danger" : "sf-badge"}>
                      {statusLabel(inc.status)}
                    </span>
                  </td>
                  <td>{inc.affectedReservationIds.length}</td>
                  <td>{inc.description}</td>
                  <td>
                    {canResolveIncident && inc.status === "open" && (
                      <button type="button" onClick={() => void handleResolve(inc.id)}>
                        Resolve
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {incidents.length === 0 && (
                <tr>
                  <td colSpan={6} className="sf-muted">No incidents recorded.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
