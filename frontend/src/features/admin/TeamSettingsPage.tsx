import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  addMember,
  ApiError,
  fetchCurrentOrganization,
  fetchMembers,
  updateMember,
  updateOrganizationSettings,
} from "../../services/api";
import type { MemberResponse, OrganizationResponse, Role } from "../../types/api";

interface TeamSettingsPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function TeamSettingsPage({
  token,
  organizationId,
  currentUserRole,
}: TeamSettingsPageProps) {
  const [org, setOrg] = useState<OrganizationResponse | null>(null);
  const [members, setMembers] = useState<MemberResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [permissionDenied, setPermissionDenied] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [retentionDays, setRetentionDays] = useState("365");
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<Role>("quality_engineer");
  const [saving, setSaving] = useState(false);

  const isAdmin = currentUserRole === "org_admin";

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(null);
    try {
      const orgData = await fetchCurrentOrganization(token, organizationId);
      setOrg(orgData);
      setRetentionDays(String(orgData.retention_days));

      try {
        const memberRows = await fetchMembers(token, organizationId);
        setMembers(memberRows);
      } catch (err) {
        if (err instanceof ApiError && err.status === 403) {
          setPermissionDenied("Your role cannot view or manage organization member records.");
          setMembers([]);
        } else {
          throw err;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load organization settings");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleSaveSettings(e: FormEvent) {
    e.preventDefault();
    if (!isAdmin) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateOrganizationSettings(token, organizationId, {
        retention_days: Number(retentionDays),
      });
      setOrg(updated);
      setNotice("Organization settings updated and recorded in audit log.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update settings");
    } finally {
      setSaving(false);
    }
  }

  async function handleAddMember(e: FormEvent) {
    e.preventDefault();
    if (!isAdmin) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await addMember(token, organizationId, {
        email: newEmail,
        full_name: newName || undefined,
        password: newPassword || undefined,
        role: newRole,
      });
      setNewEmail("");
      setNewName("");
      setNewPassword("");
      setNotice("Member added to workspace.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add member");
    } finally {
      setSaving(false);
    }
  }

  async function handleRoleOrStatusChange(
    memberId: string,
    patch: { role?: Role; status?: "active" | "inactive" }
  ) {
    setError(null);
    setNotice(null);
    try {
      await updateMember(token, organizationId, memberId, patch);
      setNotice("Member updated and audited.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update member");
    }
  }

  if (loading) {
    return <p className="text-sm text-slate-600">Loading workspace settings and members...</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            Team &amp; Organization Settings
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Workspace ID: <code className="font-mono text-xs">{organizationId}</code>
          </p>
        </div>
        {org?.is_test_tenant && (
          <span className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1 font-mono text-xs font-medium text-amber-900">
            LABELED TEST TENANT
          </span>
        )}
      </div>

      {notice && (
        <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
          {error}
        </div>
      )}

      <section className="rounded-md border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">Workspace Retention Policy</h2>
        <form onSubmit={handleSaveSettings} className="mt-3 flex flex-wrap items-end gap-4">
          <div>
            <label htmlFor="org-retention" className="block text-xs font-medium text-slate-700">
              Retention Days (30–3650)
            </label>
            <input
              id="org-retention"
              type="number"
              min={30}
              max={3650}
              disabled={!isAdmin || saving}
              value={retentionDays}
              onChange={(e) => setRetentionDays(e.target.value)}
              className="mt-1 w-40 rounded border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
            />
          </div>
          {isAdmin && (
            <button
              type="submit"
              disabled={saving}
              className="rounded bg-slate-900 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Save Policy
            </button>
          )}
        </form>
      </section>

      <section className="rounded-md border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">Workspace Members</h2>

        {permissionDenied ? (
          <div className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
            {permissionDenied}
          </div>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <caption className="visually-hidden">Organization members and assigned roles</caption>
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                  <th scope="col" className="py-2 pr-4 font-medium">Name</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Email</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Role</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Status</th>
                  {isAdmin && <th scope="col" className="py-2 font-medium">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {members.map((m) => (
                  <tr key={m.id}>
                    <td className="py-2.5 pr-4 font-medium text-slate-900">{m.full_name}</td>
                    <td className="py-2.5 pr-4 font-mono text-xs text-slate-700">{m.email}</td>
                    <td className="py-2.5 pr-4">
                      {isAdmin ? (
                        <select
                          aria-label={`Role for ${m.email}`}
                          value={m.role}
                          onChange={(e) =>
                            void handleRoleOrStatusChange(m.id, { role: e.target.value as Role })
                          }
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          <option value="org_admin">org_admin</option>
                          <option value="quality_manager">quality_manager</option>
                          <option value="quality_engineer">quality_engineer</option>
                        </select>
                      ) : (
                        <span className="font-mono text-xs">{m.role}</span>
                      )}
                    </td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`inline-block rounded border px-2 py-0.5 text-xs font-medium ${
                          m.status === "active"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : "border-slate-200 bg-slate-100 text-slate-600"
                        }`}
                      >
                        {m.status}
                      </span>
                    </td>
                    {isAdmin && (
                      <td className="py-2.5">
                        <button
                          type="button"
                          onClick={() =>
                            void handleRoleOrStatusChange(m.id, {
                              status: m.status === "active" ? "inactive" : "active",
                            })
                          }
                          className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                        >
                          {m.status === "active" ? "Deactivate" : "Reactivate"}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {isAdmin && (
          <form onSubmit={handleAddMember} className="mt-6 border-t border-slate-200 pt-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Add Member to Workspace
            </h3>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label htmlFor="add-member-email" className="block text-xs font-medium text-slate-700">
                  Email
                </label>
                <input
                  id="add-member-email"
                  type="email"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="add-member-name" className="block text-xs font-medium text-slate-700">
                  Full Name (if new)
                </label>
                <input
                  id="add-member-name"
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="add-member-password" className="block text-xs font-medium text-slate-700">
                  Initial Password (if new)
                </label>
                <input
                  id="add-member-password"
                  type="password"
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="add-member-role" className="block text-xs font-medium text-slate-700">
                  Role
                </label>
                <select
                  id="add-member-role"
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as Role)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                >
                  <option value="quality_engineer">quality_engineer</option>
                  <option value="quality_manager">quality_manager</option>
                  <option value="org_admin">org_admin</option>
                </select>
              </div>
            </div>
            <button
              type="submit"
              disabled={saving}
              className="mt-3 rounded bg-slate-900 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Add Member
            </button>
          </form>
        )}
      </section>
    </div>
  );
}
