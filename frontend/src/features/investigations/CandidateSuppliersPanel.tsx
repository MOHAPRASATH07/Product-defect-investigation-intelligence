import { useCallback, useEffect, useState } from "react";
import { confirmCandidateSupplier, listCandidateSuppliers } from "../../services/api";
import type { CandidateSupplierResponse, Role } from "../../types/api";

interface CandidateSuppliersPanelProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function CandidateSuppliersPanel({
  token,
  organizationId,
  currentUserRole,
}: CandidateSuppliersPanelProps) {
  const canReview =
    currentUserRole === "quality_engineer" || currentUserRole === "quality_manager";

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [items, setItems] = useState<CandidateSupplierResponse[]>([]);
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadCandidates = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listCandidateSuppliers(
        token,
        organizationId,
        statusFilter || undefined
      );
      setItems(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load candidate suppliers");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId, statusFilter]);

  useEffect(() => {
    if (!canReview) {
      setLoading(false);
      return;
    }
    void loadCandidates();
  }, [canReview, loadCandidates]);

  async function handleDecision(supplierId: string, decision: "verified" | "rejected") {
    setSavingId(supplierId);
    setError(null);
    setNotice(null);
    try {
      const updated = await confirmCandidateSupplier(token, organizationId, supplierId, {
        decision,
        review_notes: notesById[supplierId]?.trim() || undefined,
      });
      setNotice(`Supplier "${updated.name}" marked as ${updated.verification_status}.`);
      await loadCandidates();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit supplier review");
    } finally {
      setSavingId(null);
    }
  }

  if (!canReview) {
    return (
      <section className="rounded-md border border-slate-200 bg-white p-6">
        <h2 className="text-base font-semibold text-slate-900">Candidate Suppliers Queue</h2>
        <p className="mt-2 text-sm text-slate-600">
          Viewing and confirming extracted candidate suppliers requires Quality Engineer or Quality
          Manager permissions.
        </p>
      </section>
    );
  }

  return (
    <section className="space-y-4">
      <div className="rounded-md border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Candidate Suppliers Extracted from Source Evidence
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Only organizations explicitly named via <code>SUPPLIED BY ...</code> phrases in
              onboarded records are queued here. Vehicle OEM manufacturers are never conflated
              with tier suppliers.
            </p>
          </div>
          <div>
            <label htmlFor="sup-status-filter" className="sr-only">
              Filter by verification status
            </label>
            <select
              id="sup-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value="">All Statuses</option>
              <option value="candidate">candidate (Pending Review)</option>
              <option value="verified">verified</option>
              <option value="rejected">rejected</option>
            </select>
          </div>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-600">Loading candidate suppliers…</p>
      ) : items.length === 0 ? (
        <div className="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-600">
          No candidate suppliers matched the current filter.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((sup) => (
            <article
              key={sup.id}
              className="rounded-md border border-slate-200 bg-white p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">{sup.name}</h3>
                    <span
                      className={`rounded px-2 py-0.5 text-xs font-medium ${
                        sup.verification_status === "verified"
                          ? "bg-emerald-100 text-emerald-800"
                          : sup.verification_status === "rejected"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {sup.verification_status}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-xs text-slate-500">
                    Source Record: {sup.source_record_key ?? "N/A"}
                    {sup.external_reference ? ` · Ref: ${sup.external_reference}` : ""}
                  </p>
                </div>
                {sup.reviewed_at && (
                  <p className="text-xs text-slate-500">
                    Reviewed {new Date(sup.reviewed_at).toLocaleString()}
                  </p>
                )}
              </div>

              {sup.source_excerpt && (
                <blockquote className="rounded border-l-4 border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                  {sup.source_excerpt}
                </blockquote>
              )}

              {sup.review_notes && (
                <p className="text-xs text-slate-600">
                  <span className="font-medium">Review note:</span> {sup.review_notes}
                </p>
              )}

              <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
                <div className="flex-1 min-w-[200px]">
                  <label
                    htmlFor={`sup-note-${sup.id}`}
                    className="block text-xs font-medium text-slate-700"
                  >
                    Reviewer Evidence Note
                  </label>
                  <input
                    id={`sup-note-${sup.id}`}
                    type="text"
                    value={notesById[sup.id] ?? ""}
                    onChange={(e) =>
                      setNotesById((prev) => ({ ...prev, [sup.id]: e.target.value }))
                    }
                    placeholder="Optional confirmation note or false-positive reason…"
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <button
                  type="button"
                  disabled={savingId === sup.id}
                  onClick={() => void handleDecision(sup.id, "verified")}
                  className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  Confirm Verified Supplier
                </button>
                <button
                  type="button"
                  disabled={savingId === sup.id}
                  onClick={() => void handleDecision(sup.id, "rejected")}
                  className="rounded border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                >
                  Reject Candidate
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
