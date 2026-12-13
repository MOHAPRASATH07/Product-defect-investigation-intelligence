import { useCallback, useEffect, useState } from "react";
import { fetchAuditEvents } from "../../services/api";
import type { AuditEventResponse, Role } from "../../types/api";

interface AuditHistoryPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function AuditHistoryPage({
  token,
  organizationId,
  currentUserRole,
}: AuditHistoryPageProps) {
  const [events, setEvents] = useState<AuditEventResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await fetchAuditEvents(token, organizationId);
      setEvents(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit events");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            Audit History
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {currentUserRole === "quality_engineer"
              ? "Showing your own recorded activity in this workspace."
              : "Append-only organization audit trail enforced by PostgreSQL FORCE ROW LEVEL SECURITY."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
        >
          Refresh
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
          {error}
        </div>
      )}

      <section className="rounded-md border border-slate-200 bg-white p-4">
        {loading ? (
          <p className="text-sm text-slate-600">Loading audit events...</p>
        ) : events.length === 0 ? (
          <p className="text-sm text-slate-600">
            No audit events recorded for your scope in this workspace yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <caption className="visually-hidden">Organization audit events</caption>
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                  <th scope="col" className="py-2 pr-4 font-medium">Timestamp</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Event</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Actor</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Resource</th>
                  <th scope="col" className="py-2 font-medium">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {events.map((ev) => (
                  <tr key={ev.id}>
                    <td className="py-2 pr-4 font-mono text-xs text-slate-600 tabular-nums">
                      {new Date(ev.created_at).toISOString()}
                    </td>
                    <td className="py-2 pr-4 font-mono text-xs font-medium text-slate-900">
                      {ev.event_type}
                    </td>
                    <td className="py-2 pr-4 font-mono text-xs text-slate-700">
                      {ev.actor_email ?? ev.actor_id ?? "system"}
                    </td>
                    <td className="py-2 pr-4 font-mono text-xs text-slate-700">
                      {ev.resource_type}:{ev.resource_id}
                    </td>
                    <td className="py-2 font-mono text-xs text-slate-600">
                      {JSON.stringify(ev.details_json)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
