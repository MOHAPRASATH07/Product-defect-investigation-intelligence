import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  createInvestigation,
  listInvestigations,
  listQualityRecords,
  listRecallCampaigns,
} from "../../services/api";
import type {
  InvestigationsPageResponse,
  QualityRecordSummary,
  RecallCampaignSummary,
  Role,
} from "../../types/api";
import { CandidateSuppliersPanel } from "./CandidateSuppliersPanel";
import { InvestigationWorkspace } from "./InvestigationWorkspace";

interface InvestigationsPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function InvestigationsPage({
  token,
  organizationId,
  currentUserRole,
}: InvestigationsPageProps) {
  const canCreate =
    currentUserRole === "quality_engineer" || currentUserRole === "quality_manager";

  const [subTab, setSubTab] = useState<"investigations" | "suppliers">("investigations");
  const [selectedInvestigationId, setSelectedInvestigationId] = useState<string | null>(null);

  // Filters & pagination
  const [queryInput, setQueryInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [sourceTypeFilter, setSourceTypeFilter] = useState("");
  const [stageFilter, setStageFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [pageData, setPageData] = useState<InvestigationsPageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Screen 10 Create Investigation drawer
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<"low" | "medium" | "high" | "critical">("medium");
  const [dueDate, setDueDate] = useState("");
  const [problemDescription, setProblemDescription] = useState("");
  const [containmentNotes, setContainmentNotes] = useState("");
  const [selectedCampaignId, setSelectedCampaignId] = useState("");
  const [selectedRecordIds, setSelectedRecordIds] = useState<string[]>([]);
  const [availableCampaigns, setAvailableCampaigns] = useState<RecallCampaignSummary[]>([]);
  const [availableRecords, setAvailableRecords] = useState<QualityRecordSummary[]>([]);
  const [creating, setCreating] = useState(false);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listInvestigations(token, organizationId, {
        q: appliedQuery || undefined,
        sourceType: sourceTypeFilter || undefined,
        stage: stageFilter || undefined,
        status: statusFilter || undefined,
        limit,
        offset,
      });
      setPageData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigations");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId, appliedQuery, sourceTypeFilter, stageFilter, statusFilter, offset]);

  useEffect(() => {
    if (subTab === "investigations" && !selectedInvestigationId) {
      void loadList();
    }
  }, [subTab, selectedInvestigationId, loadList]);

  useEffect(() => {
    if (!showCreateForm) return;
    let cancelled = false;
    void (async () => {
      try {
        const [rcRes, qrRes] = await Promise.all([
          listRecallCampaigns(token, organizationId, { limit: 50 }),
          listQualityRecords(token, organizationId, { limit: 30 }),
        ]);
        if (!cancelled) {
          setAvailableCampaigns(rcRes.items);
          setAvailableRecords(qrRes.items);
        }
      } catch {
        // Non-fatal: users can still create an 8D investigation without linking records
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [showCreateForm, token, organizationId]);

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    setOffset(0);
    setAppliedQuery(queryInput.trim());
  }

  function toggleRecordSelection(recId: string) {
    setSelectedRecordIds((prev) =>
      prev.includes(recId) ? prev.filter((id) => id !== recId) : [...prev, recId]
    );
  }

  async function handleCreateSubmit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await createInvestigation(token, organizationId, {
        title: title.trim(),
        priority,
        due_date: dueDate || undefined,
        problem_description: problemDescription.trim() || undefined,
        containment_notes: containmentNotes.trim() || undefined,
        recall_campaign_id: selectedCampaignId || undefined,
        quality_record_ids: selectedRecordIds,
      });
      setTitle("");
      setPriority("medium");
      setDueDate("");
      setProblemDescription("");
      setContainmentNotes("");
      setSelectedCampaignId("");
      setSelectedRecordIds([]);
      setShowCreateForm(false);
      setSelectedInvestigationId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create investigation");
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            8D Investigations &amp; Candidate Suppliers
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage grouped NHTSA defect investigations and internal 8D workflows with strict
            Quality Manager confirmation gates and evidence-backed CAPA verification.
          </p>
        </div>

        <div className="flex rounded border border-slate-300 bg-white p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => {
              setSubTab("investigations");
            }}
            className={`rounded px-3 py-1.5 ${
              subTab === "investigations"
                ? "bg-slate-900 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Investigations (8D)
          </button>
          <button
            type="button"
            onClick={() => {
              setSubTab("suppliers");
              setSelectedInvestigationId(null);
            }}
            className={`rounded px-3 py-1.5 ${
              subTab === "suppliers"
                ? "bg-slate-900 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Candidate Suppliers
          </button>
        </div>
      </div>

      {subTab === "suppliers" ? (
        <CandidateSuppliersPanel
          token={token}
          organizationId={organizationId}
          currentUserRole={currentUserRole}
        />
      ) : selectedInvestigationId ? (
        <InvestigationWorkspace
          token={token}
          organizationId={organizationId}
          currentUserRole={currentUserRole}
          investigationId={selectedInvestigationId}
          onBack={() => setSelectedInvestigationId(null)}
          onUpdated={() => void loadList()}
        />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <form
              onSubmit={handleSearchSubmit}
              className="flex flex-1 flex-wrap items-end gap-2 rounded-md border border-slate-200 bg-white p-3"
            >
              <div className="flex-1 min-w-[200px]">
                <label htmlFor="inv-search-q" className="block text-xs font-medium text-slate-700">
                  Search Title, Ref, Campaign (`CAMPNO`), or Defect Summary
                </label>
                <input
                  id="inv-search-q"
                  type="search"
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                  placeholder="e.g., 23V236000, AQ08001, Door, Seat Belt…"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="inv-source-filter" className="block text-xs font-medium text-slate-700">
                  Source Type
                </label>
                <select
                  id="inv-source-filter"
                  value={sourceTypeFilter}
                  onChange={(e) => {
                    setSourceTypeFilter(e.target.value);
                    setOffset(0);
                  }}
                  className="mt-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  <option value="">All Sources</option>
                  <option value="nhtsa_investigation">nhtsa_investigation</option>
                  <option value="internal_8d">internal_8d</option>
                </select>
              </div>
              <div>
                <label htmlFor="inv-stage-filter" className="block text-xs font-medium text-slate-700">
                  Stage
                </label>
                <select
                  id="inv-stage-filter"
                  value={stageFilter}
                  onChange={(e) => {
                    setStageFilter(e.target.value);
                    setOffset(0);
                  }}
                  className="mt-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  <option value="">All Stages</option>
                  {["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"].map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="inv-status-filter" className="block text-xs font-medium text-slate-700">
                  Status
                </label>
                <select
                  id="inv-status-filter"
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value);
                    setOffset(0);
                  }}
                  className="mt-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  <option value="">All Statuses</option>
                  <option value="open">open</option>
                  <option value="in_progress">in_progress</option>
                  <option value="closed">closed</option>
                </select>
              </div>
              <button
                type="submit"
                className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800"
              >
                Search
              </button>
            </form>

            {canCreate && (
              <button
                type="button"
                onClick={() => setShowCreateForm((v) => !v)}
                className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                {showCreateForm ? "Hide Creation Form" : "+ New 8D Investigation"}
              </button>
            )}
          </div>

          {/* Screen 10: New 8D Investigation Form */}
          {showCreateForm && canCreate && (
            <form
              onSubmit={handleCreateSubmit}
              className="rounded-md border border-slate-200 bg-white p-4 space-y-3"
            >
              <h2 className="text-base font-semibold text-slate-900">
                Screen 10: Create 8D Investigation
              </h2>
              <div className="grid gap-3 md:grid-cols-4">
                <div className="md:col-span-2">
                  <label htmlFor="new-inv-title" className="block text-xs font-medium text-slate-700">
                    Investigation Title
                  </label>
                  <input
                    id="new-inv-title"
                    type="text"
                    required
                    minLength={3}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g., 8D Power Sliding Door Latch Investigation"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="new-inv-prio" className="block text-xs font-medium text-slate-700">
                    Priority
                  </label>
                  <select
                    id="new-inv-prio"
                    value={priority}
                    onChange={(e) =>
                      setPriority(e.target.value as "low" | "medium" | "high" | "critical")
                    }
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                  >
                    <option value="low">low</option>
                    <option value="medium">medium</option>
                    <option value="high">high</option>
                    <option value="critical">critical</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="new-inv-due" className="block text-xs font-medium text-slate-700">
                    Target Due Date
                  </label>
                  <input
                    id="new-inv-due"
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <label htmlFor="new-inv-desc" className="block text-xs font-medium text-slate-700">
                    D2 Problem Description
                  </label>
                  <textarea
                    id="new-inv-desc"
                    rows={2}
                    value={problemDescription}
                    onChange={(e) => setProblemDescription(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="new-inv-cont" className="block text-xs font-medium text-slate-700">
                    D3 Initial Containment Notes
                  </label>
                  <textarea
                    id="new-inv-cont"
                    rows={2}
                    value={containmentNotes}
                    onChange={(e) => setContainmentNotes(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <label htmlFor="new-inv-camp" className="block text-xs font-medium text-slate-700">
                    Link NHTSA Recall Campaign (Optional)
                  </label>
                  <select
                    id="new-inv-camp"
                    value={selectedCampaignId}
                    onChange={(e) => setSelectedCampaignId(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  >
                    <option value="">None linked</option>
                    {availableCampaigns.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.campno} — {c.manufacturer_name ?? "Unknown"}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <span className="block text-xs font-medium text-slate-700">
                    Link Imported Quality Records ({selectedRecordIds.length} selected)
                  </span>
                  <div className="mt-1 max-h-28 overflow-y-auto rounded border border-slate-300 p-2 space-y-1">
                    {availableRecords.length === 0 ? (
                      <p className="text-xs text-slate-500">No quality records available.</p>
                    ) : (
                      availableRecords.map((rec) => (
                        <label key={rec.id} className="flex items-center gap-2 text-xs text-slate-700">
                          <input
                            type="checkbox"
                            checked={selectedRecordIds.includes(rec.id)}
                            onChange={() => toggleRecordSelection(rec.id)}
                          />
                          <span className="font-mono">{rec.external_reference ?? rec.id.slice(0, 8)}</span>
                          <span className="truncate text-slate-500">
                            {rec.record_type} · {rec.manufacturer_name ?? "Unknown"}
                          </span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating}
                  className="rounded bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {creating ? "Creating…" : "Create 8D Investigation"}
                </button>
              </div>
            </form>
          )}

          {error && (
            <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
              {error}
            </div>
          )}

          {loading ? (
            <p className="text-sm text-slate-600">Loading investigations…</p>
          ) : !pageData || pageData.items.length === 0 ? (
            <div className="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No investigations matched the selected filters.
            </div>
          ) : (
            <div className="rounded-md border border-slate-200 bg-white overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <caption className="sr-only">
                  8D Investigations and grouped NHTSA defect investigations ({pageData.total} total)
                </caption>
                <thead className="bg-slate-50">
                  <tr>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Ref / Title
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Source
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Stage / Status
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Campaign
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Evidence / Causes / CAPA
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {pageData.items.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50">
                      <td className="px-3 py-2">
                        <div className="font-mono font-semibold text-slate-900">
                          {item.external_reference ?? "Internal 8D"}
                        </div>
                        <div className="text-slate-700">{item.title}</div>
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-600">{item.source_type}</td>
                      <td className="px-3 py-2">
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-white">
                          {item.current_stage}
                        </span>{" "}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">
                          {item.status}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-700">
                        {item.campno ?? "N/A"}
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-600">
                        {item.linked_records_count} rec · {item.confirmed_root_causes_count} rc ·{" "}
                        {item.actions_count} capa
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => setSelectedInvestigationId(item.id)}
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                        >
                          Open Workspace
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div className="flex items-center justify-between border-t border-slate-200 px-3 py-2 text-xs text-slate-600">
                <span>
                  Showing {offset + 1}–{Math.min(offset + limit, pageData.total)} of {pageData.total}
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - limit))}
                    className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={offset + limit >= pageData.total}
                    onClick={() => setOffset(offset + limit)}
                    className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
