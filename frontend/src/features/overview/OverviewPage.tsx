import { useCallback, useEffect, useState } from "react";
import { fetchOverview } from "../../services/api";
import type { OverviewResponse } from "../../types/api";

export type OverviewTargetTab =
  | "records"
  | "investigations"
  | "graph"
  | "search"
  | "assistant"
  | "onboarding"
  | "audit";

interface OverviewPageProps {
  token: string;
  organizationId: string;
  onNavigate: (tab: OverviewTargetTab) => void;
}

export function OverviewPage({ token, organizationId, onNavigate }: OverviewPageProps) {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchOverview(token, organizationId);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load overview metrics");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-labelledby="overview-heading" className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 id="overview-heading" className="text-xl font-semibold text-slate-900">
            Screen 2 — Workspace Overview
          </h2>
          <p className="text-sm text-slate-600">
            SQL-aggregated quality posture scoped by tenant row-level security (no fabricated KPIs).
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => onNavigate("onboarding")}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            Start Import
          </button>
          <button
            type="button"
            onClick={() => onNavigate("investigations")}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            Open Investigations
          </button>
          <button
            type="button"
            onClick={() => onNavigate("assistant")}
            className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            Ask Assistant
          </button>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900">
          {error}
        </div>
      )}

      {loading && !data && (
        <p className="text-sm text-slate-600">Calculating tenant SQL aggregations...</p>
      )}

      {data && (
        <div className="space-y-6">
          {/* Primary Metric Grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Quality Records</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {data.total_quality_records}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {data.total_recall_campaigns} recall campaigns
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Open Investigations</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {data.open_investigations_count}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {data.pending_hypothesis_approvals_count} hypotheses pending D4
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Overdue Actions</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {data.overdue_corrective_actions_count}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {data.unresolved_validation_warnings_count} unreviewed warnings
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Intelligence Corpus</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {data.total_evidence_items}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {data.total_graph_edges} graph edges • {data.total_model_runs} AI runs
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Factory CAPA Effectiveness</div>
              <div className="mt-1 text-sm font-semibold text-slate-900">
                {data.verified_capa_status_label}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                Verified count: {data.verified_capa_count}
              </div>
            </div>
          </div>

          {/* Activity Tables */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Recent Incidents &amp; Recalls</h3>
                <button
                  type="button"
                  onClick={() => onNavigate("records")}
                  className="text-xs font-medium text-slate-700 underline underline-offset-2 hover:text-slate-950"
                >
                  View all
                </button>
              </div>
              {data.recent_incidents.length === 0 ? (
                <p className="text-xs text-slate-500">No quality records imported yet.</p>
              ) : (
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="sr-only">Recent imported incidents and recall items</caption>
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th scope="col" className="py-1.5 pr-2">Ref</th>
                      <th scope="col" className="py-1.5 pr-2">Type</th>
                      <th scope="col" className="py-1.5 pr-2">Summary</th>
                      <th scope="col" className="py-1.5">Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_incidents.map((rec) => (
                      <tr key={rec.id} className="border-b border-slate-100">
                        <td className="py-2 pr-2 font-mono font-semibold text-slate-900">
                          {rec.campno ?? rec.external_reference ?? "—"}
                        </td>
                        <td className="py-2 pr-2 font-mono text-slate-600">{rec.record_type}</td>
                        <td className="py-2 pr-2 text-slate-700">
                          {rec.defect_excerpt ?? "Unknown / Not Present in Source"}
                        </td>
                        <td className="py-2 font-mono text-slate-500">
                          {rec.date_status}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Recent Investigations</h3>
                <button
                  type="button"
                  onClick={() => onNavigate("investigations")}
                  className="text-xs font-medium text-slate-700 underline underline-offset-2 hover:text-slate-950"
                >
                  Open workspace
                </button>
              </div>
              {data.recent_investigations.length === 0 ? (
                <p className="text-xs text-slate-500">No investigations created yet.</p>
              ) : (
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="sr-only">Recent 8D and NHTSA investigations</caption>
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th scope="col" className="py-1.5 pr-2">Title</th>
                      <th scope="col" className="py-1.5 pr-2">Stage</th>
                      <th scope="col" className="py-1.5">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_investigations.map((inv) => (
                      <tr key={inv.id} className="border-b border-slate-100">
                        <td className="py-2 pr-2 font-medium text-slate-900">
                          {inv.external_reference ? `${inv.external_reference}: ` : ""}
                          {inv.title}
                        </td>
                        <td className="py-2 pr-2 font-mono text-slate-700">{inv.current_stage}</td>
                        <td className="py-2 font-mono text-slate-600">{inv.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Recent Import Batches</h3>
                <button
                  type="button"
                  onClick={() => onNavigate("onboarding")}
                  className="text-xs font-medium text-slate-700 underline underline-offset-2 hover:text-slate-950"
                >
                  Onboarding
                </button>
              </div>
              {data.recent_import_batches.length === 0 ? (
                <p className="text-xs text-slate-500">No import batches uploaded yet.</p>
              ) : (
                <ul className="space-y-1.5 text-xs">
                  {data.recent_import_batches.map((b) => (
                    <li
                      key={b.id}
                      className="flex items-center justify-between rounded border border-slate-100 bg-slate-50 px-3 py-2"
                    >
                      <span className="font-mono text-slate-800">
                        {b.source_domain} • {b.id.slice(0, 8)}
                      </span>
                      <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[11px] text-slate-800">
                        {b.status}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Recent Audit Activity</h3>
                <button
                  type="button"
                  onClick={() => onNavigate("audit")}
                  className="text-xs font-medium text-slate-700 underline underline-offset-2 hover:text-slate-950"
                >
                  Audit log
                </button>
              </div>
              {data.recent_audit_events.length === 0 ? (
                <p className="text-xs text-slate-500">No recent audit events visible for your role.</p>
              ) : (
                <ul className="space-y-1.5 text-xs">
                  {data.recent_audit_events.map((ev) => (
                    <li
                      key={ev.id}
                      className="flex items-center justify-between rounded border border-slate-100 bg-slate-50 px-3 py-2"
                    >
                      <span className="font-mono text-slate-900">{ev.event_type}</span>
                      <span className="font-mono text-[11px] text-slate-500">
                        {ev.resource_type}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
