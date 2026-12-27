import { useCallback, useEffect, useState } from "react";
import type { ActiveSessionDTO, StudioFlowClient } from "../api/client";

interface SessionsPageProps {
  client: StudioFlowClient;
  onCurrentSessionRevoked: () => void;
}

export function SessionsPage({ client, onCurrentSessionRevoked }: SessionsPageProps) {
  const [sessions, setSessions] = useState<ActiveSessionDTO[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSessions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await client.listActiveSessions();
      setSessions(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load active sessions.");
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  async function handleRevokeSession(session: ActiveSessionDTO) {
    setError(null);
    setNotice(null);
    try {
      await client.revokeSession(session.id);
      if (session.isCurrent) {
        onCurrentSessionRevoked();
        return;
      }
      setNotice("Session revoked.");
      await loadSessions();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke session.");
    }
  }

  async function handleRevokeOthers() {
    setError(null);
    setNotice(null);
    try {
      const res = await client.revokeOtherSessions();
      setNotice(`Revoked ${res.revokedCount} other session(s).`);
      await loadSessions();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke other sessions.");
    }
  }

  return (
    <section className="sf-grid" data-testid="sessions-page">
      {error && <div className="sf-alert">{error}</div>}
      {notice && <div className="sf-notice">{notice}</div>}

      <div className="sf-card">
        <div className="sf-card-header">
          <div>
            <h2>Active Security Sessions ({sessions.length})</h2>
            <p className="sf-muted">
              Refresh tokens are stored strictly in HttpOnly cookies and never exposed to browser
              storage.
            </p>
          </div>
          <div className="sf-inline-form">
            <button type="button" onClick={() => void loadSessions()} disabled={loading}>
              Refresh
            </button>
            <button type="button" onClick={() => void handleRevokeOthers()}>
              Revoke Other Sessions
            </button>
          </div>
        </div>

        <div className="sf-table-wrap">
          <table className="sf-table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Client</th>
                <th>IP</th>
                <th>Last Used</th>
                <th>Expires</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.id}>
                  <td>
                    {s.isCurrent ? (
                      <span className="sf-badge">Current Session</span>
                    ) : (
                      <span className="sf-badge sf-badge-alt">Active</span>
                    )}
                  </td>
                  <td>{s.userAgent ?? "Unknown client"}</td>
                  <td><code>{s.ipAddress ?? "—"}</code></td>
                  <td>{s.lastUsedAt ?? s.createdAt}</td>
                  <td>{s.expiresAt}</td>
                  <td>
                    <button type="button" onClick={() => void handleRevokeSession(s)}>
                      Revoke
                    </button>
                  </td>
                </tr>
              ))}
              {sessions.length === 0 && (
                <tr>
                  <td colSpan={6} className="sf-muted">
                    No active sessions found.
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
