import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  MembershipAuditLogDTO,
  StaffInviteDTO,
  StudioFlowClient,
  TenantMemberDTO,
} from "../api/client";

interface StaffManagementPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

const ROLES: TenantMemberDTO["role"][] = ["owner", "manager", "staff", "cashier"];

export function StaffManagementPage({ client, permissions }: StaffManagementPageProps) {
  const canRead = permissions.includes("tenant.member:read");
  const canManage = permissions.includes("tenant.member:manage");

  const [members, setMembers] = useState<TenantMemberDTO[]>([]);
  const [invites, setInvites] = useState<StaffInviteDTO[]>([]);
  const [auditLogs, setAuditLogs] = useState<MembershipAuditLogDTO[]>([]);
  const [roleDrafts, setRoleDrafts] = useState<Record<string, TenantMemberDTO["role"]>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newEmail, setNewEmail] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newRole, setNewRole] = useState<TenantMemberDTO["role"]>("staff");
  const [newPassword, setNewPassword] = useState("");

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteRole, setInviteRole] = useState<TenantMemberDTO["role"]>("staff");
  const [latestInviteLink, setLatestInviteLink] = useState<{
    email: string;
    url: string;
  } | null>(null);

  const loadAll = useCallback(async () => {
    if (!canRead) return;
    setError(null);
    try {
      const memberList = await client.listTenantMembers();
      setMembers(memberList);
      const nextDrafts: Record<string, TenantMemberDTO["role"]> = {};
      for (const m of memberList) {
        nextDrafts[m.membershipId] = m.role;
      }
      setRoleDrafts(nextDrafts);

      if (canManage) {
        const [invList, logs] = await Promise.all([
          client.listStaffInvites(),
          client.listMembershipAuditLogs(),
        ]);
        setInvites(invList);
        setAuditLogs(logs);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load studio staff.");
    }
  }, [canManage, canRead, client]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleProvision(e: FormEvent) {
    e.preventDefault();
    if (!canManage) return;
    setError(null);
    setNotice(null);
    try {
      await client.provisionTenantMember({
        email: newEmail.trim(),
        fullName: newFullName.trim(),
        role: newRole,
        initialPassword: newPassword.trim() || undefined,
      });
      setNewEmail("");
      setNewFullName("");
      setNewPassword("");
      setNotice("Staff member added to studio.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add staff member.");
    }
  }

  async function handleCreateInvite(e: FormEvent) {
    e.preventDefault();
    if (!canManage) return;
    setError(null);
    setNotice(null);
    try {
      const created = await client.createStaffInvite({
        email: inviteEmail.trim(),
        fullName: inviteName.trim(),
        role: inviteRole,
      });
      const inviteUrl = `${window.location.origin}/accept-invite#token=${encodeURIComponent(created.inviteToken)}`;
      setLatestInviteLink({ email: created.email, url: inviteUrl });
      setInviteEmail("");
      setInviteName("");
      setNotice(
        `Invite created for ${created.email} (status: ${created.status}, manual sharing required — email delivery is not configured).`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create invite.");
    }
  }

  async function handleChangeRole(member: TenantMemberDTO) {
    const targetRole = roleDrafts[member.membershipId] ?? member.role;
    if (targetRole === member.role) return;
    if (
      member.role === "owner" &&
      targetRole !== "owner" &&
      !window.confirm(`Demote Owner ${member.email} to ${targetRole}?`)
    ) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await client.updateMemberRole(member.membershipId, targetRole, "Updated via Staff Console");
      setNotice(`Updated role for ${member.email} to ${targetRole}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role.");
    }
  }

  async function handleToggleActive(member: TenantMemberDTO) {
    setError(null);
    setNotice(null);
    try {
      if (member.isActive) {
        if (!window.confirm(`Disable studio membership for ${member.email}?`)) {
          return;
        }
        await client.disableMember(member.membershipId, "Disabled via Staff Console");
        setNotice(`Disabled membership for ${member.email}.`);
      } else {
        await client.reactivateMember(member.membershipId, "Reactivated via Staff Console");
        setNotice(`Reactivated membership for ${member.email}.`);
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to change membership status.");
    }
  }

  if (!canRead) {
    return (
      <section className="sf-card" data-testid="staff-forbidden">
        <h2>Studio Staff Management</h2>
        <div className="sf-alert">You do not have permission to view studio staff memberships.</div>
      </section>
    );
  }

  return (
    <section className="sf-grid" data-testid="staff-management-page">
      {error && (
        <div className="sf-alert" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-notice" role="status" data-testid="staff-notice">
          {notice}
        </div>
      )}

      <div className="sf-card">
        <div className="sf-card-header">
          <h2>Studio Staff Memberships ({members.length})</h2>
          <button type="button" onClick={() => void loadAll()}>
            Refresh
          </button>
        </div>

        {canManage && (
          <form className="sf-inline-form" onSubmit={handleProvision} data-testid="add-staff-form">
            <input
              type="email"
              placeholder="Staff email"
              aria-label="New staff email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              required
            />
            <input
              type="text"
              placeholder="Full name"
              aria-label="New staff full name"
              value={newFullName}
              onChange={(e) => setNewFullName(e.target.value)}
              required
            />
            <select
              aria-label="New staff role"
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as TenantMemberDTO["role"])}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <input
              type="password"
              placeholder="Initial password (min 12 chars)"
              aria-label="New staff initial password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              minLength={12}
            />
            <button type="submit">Add Staff Member</button>
          </form>
        )}

        <div className="sf-table-wrap">
          <table className="sf-table" data-testid="staff-members-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                {canManage && <th>Actions</th>}
              </tr>
            </thead>
            <tbody>
              {members.map((member) => (
                <tr key={member.membershipId} data-testid={`staff-row-${member.email}`}>
                  <td>{member.fullName}</td>
                  <td><code>{member.email}</code></td>
                  <td>
                    {canManage ? (
                      <div className="sf-inline-form" style={{ marginBottom: 0 }}>
                        <select
                          aria-label={`Role for ${member.email}`}
                          value={roleDrafts[member.membershipId] ?? member.role}
                          onChange={(e) =>
                            setRoleDrafts((prev) => ({
                              ...prev,
                              [member.membershipId]: e.target.value as TenantMemberDTO["role"],
                            }))
                          }
                        >
                          {ROLES.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                        <button type="button" onClick={() => void handleChangeRole(member)}>
                          Save Role
                        </button>
                      </div>
                    ) : (
                      <span className="sf-badge">{member.role}</span>
                    )}
                  </td>
                  <td>
                    <span className={member.isActive ? "sf-badge" : "sf-badge sf-badge-danger"}>
                      {member.isActive ? "active" : "disabled"}
                    </span>
                  </td>
                  {canManage && (
                    <td>
                      <button type="button" onClick={() => void handleToggleActive(member)}>
                        {member.isActive ? "Disable" : "Reactivate"}
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {canManage && (
        <div className="sf-card">
          <h3>Pending Staff Invites ({invites.length})</h3>
          <p className="sf-muted">
            MVP invites generate secure one-time hashed tokens for manual sharing; email delivery is
            not automatically sent.
          </p>
          <form className="sf-inline-form" onSubmit={handleCreateInvite}>
            <input
              type="email"
              placeholder="Invite email"
              data-testid="invite-email-input"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              required
            />
            <input
              type="text"
              placeholder="Full name"
              data-testid="invite-fullname-input"
              value={inviteName}
              onChange={(e) => setInviteName(e.target.value)}
              required
            />
            <select
              data-testid="invite-role-select"
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as TenantMemberDTO["role"])}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <button type="submit" data-testid="create-invite-btn">
              Create Invite
            </button>
          </form>
          {latestInviteLink && (
            <div className="sf-notice" data-testid="generated-invite-link-box">
              <div>
                <strong>One-Time Staff Invite Link for {latestInviteLink.email}</strong> (shown
                once — copy and send privately):
              </div>
              <div className="sf-row" style={{ gap: "0.5rem", marginTop: "0.4rem", flexWrap: "wrap" }}>
                <code data-testid="generated-invite-link" style={{ wordBreak: "break-all" }}>
                  {latestInviteLink.url}
                </code>
                <button
                  type="button"
                  data-testid="copy-invite-link-btn"
                  onClick={() => {
                    void navigator.clipboard
                      ?.writeText(latestInviteLink.url)
                      .then(() => setNotice("Invite link copied to clipboard."))
                      .catch(() => setNotice("Copy failed — select and copy the link manually."));
                  }}
                >
                  Copy Invite Link
                </button>
              </div>
            </div>
          )}
          <ul className="sf-list">
            {invites.map((inv) => (
              <li key={inv.id}>
                <strong>{inv.fullName}</strong> (<code>{inv.email}</code>) — {inv.role} —{" "}
                <span className="sf-badge">{inv.status}</span>{" "}
                {inv.status === "pending" && (
                  <button
                    type="button"
                    onClick={() => void client.revokeStaffInvite(inv.id).then(loadAll)}
                  >
                    Revoke
                  </button>
                )}
              </li>
            ))}
            {invites.length === 0 && <li className="sf-muted">No staff invites created.</li>}
          </ul>
        </div>
      )}

      {canManage && (
        <div className="sf-card">
          <h3>Membership Audit Trail ({auditLogs.length})</h3>
          <ul className="sf-list">
            {auditLogs.map((log) => (
              <li key={log.id}>
                <span className="sf-badge">{log.action}</span>{" "}
                {log.fromRoleCode && log.toRoleCode && (
                  <>
                    ({log.fromRoleCode} → {log.toRoleCode}){" "}
                  </>
                )}
                {log.reason && <span>— {log.reason} </span>}
                <span className="sf-muted">{log.createdAt}</span>
              </li>
            ))}
            {auditLogs.length === 0 && <li className="sf-muted">No audit events recorded yet.</li>}
          </ul>
        </div>
      )}
    </section>
  );
}
