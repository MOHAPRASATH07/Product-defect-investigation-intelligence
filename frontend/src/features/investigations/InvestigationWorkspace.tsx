import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  addActionRecurrence,
  addActionVerification,
  addCorrectiveAction,
  addRootCauseHypothesis,
  approveRootCauseHypothesis,
  downloadDocumentBlob,
  getDocumentPages,
  getInvestigationDetail,
  transitionInvestigationStage,
} from "../../services/api";
import type {
  DocumentPagesResponse,
  InvestigationDetail,
  InvestigationStage,
  Role,
} from "../../types/api";

const STAGES: { code: InvestigationStage; label: string; gated: boolean }[] = [
  { code: "D1", label: "Team", gated: false },
  { code: "D2", label: "Problem", gated: false },
  { code: "D3", label: "Containment", gated: false },
  { code: "D4", label: "Root Cause", gated: false },
  { code: "D5", label: "CAPA Plan", gated: true },
  { code: "D6", label: "Implement", gated: true },
  { code: "D7", label: "Prevent", gated: true },
  { code: "D8", label: "Closure", gated: true },
];

interface InvestigationWorkspaceProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
  investigationId: string;
  onBack: () => void;
  onUpdated: () => void;
}

export function InvestigationWorkspace({
  token,
  organizationId,
  currentUserRole,
  investigationId,
  onBack,
  onUpdated,
}: InvestigationWorkspaceProps) {
  const canEdit =
    currentUserRole === "quality_engineer" || currentUserRole === "quality_manager";
  const isManager = currentUserRole === "quality_manager";

  const [detail, setDetail] = useState<InvestigationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Stage transition / containment notes
  const [containmentInput, setContainmentInput] = useState("");
  const [stageNote, setStageNote] = useState("");
  const [busy, setBusy] = useState(false);

  // D4 Hypothesis form
  const [hypDesc, setHypDesc] = useState("");
  const [hypEvidence, setHypEvidence] = useState("");
  const [hypDocId, setHypDocId] = useState("");
  const [hypConf, setHypConf] = useState<"high" | "medium" | "low">("medium");
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});

  // D5-D7 CAPA form
  const [actType, setActType] = useState<"containment" | "internal_capa" | "scar">("internal_capa");
  const [actDesc, setActDesc] = useState("");
  const [actRootCauseId, setActRootCauseId] = useState("");
  const [actStatus, setActStatus] = useState<"planned" | "in_progress" | "implemented">(
    "planned"
  );
  const [actDueDate, setActDueDate] = useState("");

  // Screen 15 Verification form (opened per action id)
  const [verifyingActionId, setVerifyingActionId] = useState<string | null>(null);
  const [verMethod, setVerMethod] = useState("");
  const [verStatus, setVerStatus] = useState<
    | "unknown_insufficient_evidence"
    | "verified_effective"
    | "verification_failed"
    | "recurrence_observed"
  >("verified_effective");
  const [verResult, setVerResult] = useState("");
  const [verDays, setVerDays] = useState("");
  const [verDocId, setVerDocId] = useState("");
  const [verNotes, setVerNotes] = useState("");

  // Recurrence form (opened per action id)
  const [recurrActionId, setRecurrActionId] = useState<string | null>(null);
  const [recurrExcerpt, setRecurrExcerpt] = useState("");

  // Right-pane PDF inspector
  const [docPages, setDocPages] = useState<DocumentPagesResponse | null>(null);
  const [loadingDoc, setLoadingDoc] = useState(false);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getInvestigationDetail(token, organizationId, investigationId);
      setDetail(res);
      setContainmentInput(res.containment_notes ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation workspace");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId, investigationId]);

  useEffect(() => {
    setDocPages(null);
    void loadDetail();
  }, [loadDetail]);

  async function handleStageChange(targetStage: InvestigationStage) {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await transitionInvestigationStage(token, organizationId, detail.id, {
        target_stage: targetStage,
        containment_notes: containmentInput.trim() || undefined,
        notes: stageNote.trim() || undefined,
      });
      setDetail(updated);
      setStageNote("");
      setNotice(`Stage updated to ${updated.current_stage} (${updated.status}).`);
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stage transition rejected");
    } finally {
      setBusy(false);
    }
  }

  async function handleAddHypothesis(e: FormEvent) {
    e.preventDefault();
    if (!detail || !hypDesc.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await addRootCauseHypothesis(token, organizationId, detail.id, {
        description: hypDesc.trim(),
        evidence_summary: hypEvidence.trim() || undefined,
        supporting_document_id: hypDocId || undefined,
        confidence: hypConf,
      });
      setDetail(updated);
      setHypDesc("");
      setHypEvidence("");
      setHypDocId("");
      setNotice("Hypothesis added in unconfirmed state awaiting Quality Manager review.");
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add hypothesis");
    } finally {
      setBusy(false);
    }
  }

  async function handleApproveHypothesis(hypId: string, decision: "confirmed" | "rejected") {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await approveRootCauseHypothesis(token, organizationId, detail.id, hypId, {
        decision,
        review_notes: reviewNotes[hypId]?.trim() || undefined,
      });
      setDetail(updated);
      setNotice(`Hypothesis marked as ${decision}.`);
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to review hypothesis");
    } finally {
      setBusy(false);
    }
  }

  async function handleAddAction(e: FormEvent) {
    e.preventDefault();
    if (!detail || !actDesc.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await addCorrectiveAction(token, organizationId, detail.id, {
        root_cause_id: actRootCauseId || undefined,
        action_type: actType,
        description: actDesc.trim(),
        action_status: actStatus,
        due_date: actDueDate || undefined,
      });
      setDetail(updated);
      setActDesc("");
      setActRootCauseId("");
      setActDueDate("");
      setNotice("Corrective action recorded cleanly separate from NHTSA recall remedies.");
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record corrective action");
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitVerification(e: FormEvent) {
    e.preventDefault();
    if (!verifyingActionId || !verMethod.trim() || !verResult.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await addActionVerification(token, organizationId, verifyingActionId, {
        method: verMethod.trim(),
        verification_status: verStatus,
        verification_result: verResult.trim(),
        observation_period_days: verDays ? Number(verDays) : undefined,
        evidence_document_id: verDocId || undefined,
        evidence_notes: verNotes.trim() || undefined,
      });
      setVerifyingActionId(null);
      setVerMethod("");
      setVerResult("");
      setVerDays("");
      setVerDocId("");
      setVerNotes("");
      setNotice("Effectiveness verification recorded.");
      await loadDetail();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify effectiveness");
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitRecurrence(e: FormEvent) {
    e.preventDefault();
    if (!recurrActionId || !recurrExcerpt.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await addActionRecurrence(token, organizationId, recurrActionId, {
        evidence_excerpt: recurrExcerpt.trim(),
      });
      setRecurrActionId(null);
      setRecurrExcerpt("");
      setNotice("Recurrence event logged; action status updated to recurrence_observed.");
      await loadDetail();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to log recurrence event");
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenPdf(docId: string) {
    setLoadingDoc(true);
    setError(null);
    try {
      const pages = await getDocumentPages(token, organizationId, docId);
      setDocPages(pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Part 573 PDF text");
    } finally {
      setLoadingDoc(false);
    }
  }

  async function handleDownloadPdf(docId: string, filename: string) {
    try {
      await downloadDocumentBlob(token, organizationId, docId, filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    }
  }

  if (loading) {
    return <p className="text-sm text-slate-600">Loading 8D investigation workspace…</p>;
  }
  if (!detail) {
    return (
      <section className="rounded-md border border-slate-200 bg-white p-6 space-y-3">
        {error && <p role="alert" className="text-sm text-rose-800">{error}</p>}
        <button
          type="button"
          onClick={onBack}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Back to Investigations
        </button>
      </section>
    );
  }

  const confirmedCauses = detail.hypotheses.filter((h) => h.status === "confirmed");

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-md border border-slate-200 bg-white p-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onBack}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              &larr; All Investigations
            </button>
            <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-xs font-medium text-white">
              {detail.current_stage}
            </span>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-800">
              {detail.status}
            </span>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-mono text-slate-700">
              {detail.source_type}
            </span>
            {detail.external_reference && (
              <span className="font-mono text-xs text-slate-600">
                Ref: {detail.external_reference}
              </span>
            )}
          </div>
          <h2 className="text-lg font-semibold text-slate-900">{detail.title}</h2>
          <p className="text-xs text-slate-500">
            Priority: {detail.priority} · Opened: {detail.opened_date ?? "N/A"} · Closed:{" "}
            {detail.closed_date ?? "Open"} · Confirmed Root Causes: {confirmedCauses.length}
          </p>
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

      {/* 8D Stage Stepper */}
      <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">8D Stage Progress</h3>
          <span className="text-xs text-slate-600">
            Stages D5–D8 require Quality Manager role + at least 1 confirmed root cause.
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
          {STAGES.map((st) => {
            const isCurrent = detail.current_stage === st.code;
            const lockedForRole = st.gated && !isManager;
            const lockedNoRootCause = st.gated && confirmedCauses.length === 0;
            const disabled = !canEdit || busy || isCurrent;
            return (
              <button
                key={st.code}
                type="button"
                disabled={disabled}
                onClick={() => void handleStageChange(st.code)}
                title={
                  st.gated
                    ? "Quality Manager gate (requires confirmed root cause)"
                    : "Accessible to Quality Engineer or Quality Manager"
                }
                className={`rounded border px-2 py-2 text-left text-xs transition ${
                  isCurrent
                    ? "border-slate-900 bg-slate-900 text-white"
                    : lockedForRole || lockedNoRootCause
                    ? "border-amber-200 bg-amber-50 text-amber-900 hover:bg-amber-100"
                    : "border-slate-200 bg-slate-50 text-slate-800 hover:bg-slate-100"
                } disabled:opacity-70`}
              >
                <div className="font-mono font-semibold">
                  {st.code} {st.gated ? "🔒" : ""}
                </div>
                <div className="truncate">{st.label}</div>
              </button>
            );
          })}
        </div>

        {canEdit && (
          <div className="grid gap-3 md:grid-cols-2 border-t border-slate-100 pt-3">
            <div>
              <label htmlFor="d3-containment" className="block text-xs font-medium text-slate-700">
                D3 Containment Notes
              </label>
              <input
                id="d3-containment"
                type="text"
                value={containmentInput}
                onChange={(e) => setContainmentInput(e.target.value)}
                placeholder="Lot containment, dealer stop-sale, sorting instructions…"
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="stage-note" className="block text-xs font-medium text-slate-700">
                Transition Audit Note (Optional)
              </label>
              <input
                id="stage-note"
                type="text"
                value={stageNote}
                onChange={(e) => setStageNote(e.target.value)}
                placeholder="Reason for stage change or closure decision…"
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>
        )}
      </div>

      {/* Side-by-Side 8D Workspace + Evidence Inspector */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left Column: Problem, D4 Root Causes, D5-D7 CAPA & Screen 15 Verification */}
        <div className="lg:col-span-7 space-y-6">
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
            <h3 className="text-sm font-semibold text-slate-900">D2 Problem Description &amp; Summary</h3>
            <p className="whitespace-pre-wrap text-xs text-slate-700">
              {detail.problem_description ?? detail.summary ?? "Not Present in Source"}
            </p>
          </div>

          {/* D4 Root Cause Hypotheses */}
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">D4 Root-Cause Hypotheses</h3>
                <p className="text-xs text-slate-600">
                  Hypotheses always start unconfirmed. Only a Quality Manager can confirm a cause.
                </p>
              </div>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-mono">
                {confirmedCauses.length} confirmed / {detail.hypotheses.length} total
              </span>
            </div>

            {detail.hypotheses.length === 0 ? (
              <p className="text-xs text-slate-500">No root-cause hypotheses recorded yet.</p>
            ) : (
              <div className="space-y-3">
                {detail.hypotheses.map((h) => (
                  <div key={h.id} className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-medium ${
                          h.status === "confirmed"
                            ? "bg-emerald-100 text-emerald-800"
                            : h.status === "rejected"
                            ? "bg-rose-100 text-rose-800"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {h.status} · {h.confidence} confidence
                      </span>
                      {h.reviewed_at && (
                        <span className="text-xs text-slate-500">
                          Reviewed {new Date(h.reviewed_at).toLocaleDateString()}
                        </span>
                      )}
                    </div>
                    <p className="text-xs font-medium text-slate-900">{h.description}</p>
                    {h.evidence_summary && (
                      <p className="text-xs text-slate-700">Evidence: {h.evidence_summary}</p>
                    )}
                    {h.review_notes && (
                      <p className="text-xs text-slate-600">Manager note: {h.review_notes}</p>
                    )}

                    {isManager && h.status === "hypothesis" && (
                      <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-2">
                        <input
                          type="text"
                          aria-label={`Review notes for hypothesis ${h.description.slice(0, 24)}`}
                          value={reviewNotes[h.id] ?? ""}
                          onChange={(e) =>
                            setReviewNotes((prev) => ({ ...prev, [h.id]: e.target.value }))
                          }
                          placeholder="Manager approval notes…"
                          className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        />
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleApproveHypothesis(h.id, "confirmed")}
                          className="rounded bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                        >
                          Confirm Root Cause
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleApproveHypothesis(h.id, "rejected")}
                          className="rounded border border-rose-300 bg-white px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {canEdit && (
              <form onSubmit={handleAddHypothesis} className="space-y-2 border-t border-slate-200 pt-3">
                <h4 className="text-xs font-semibold text-slate-800">Propose Hypothesis</h4>
                <div>
                  <label htmlFor="hyp-desc" className="block text-xs text-slate-700">
                    Proposed Mechanism / Root Cause
                  </label>
                  <textarea
                    id="hyp-desc"
                    required
                    minLength={3}
                    rows={2}
                    value={hypDesc}
                    onChange={(e) => setHypDesc(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div className="grid gap-2 sm:grid-cols-3">
                  <div className="sm:col-span-2">
                    <label htmlFor="hyp-ev" className="block text-xs text-slate-700">
                      Supporting Evidence Summary
                    </label>
                    <input
                      id="hyp-ev"
                      type="text"
                      value={hypEvidence}
                      onChange={(e) => setHypEvidence(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label htmlFor="hyp-conf" className="block text-xs text-slate-700">
                      Confidence
                    </label>
                    <select
                      id="hyp-conf"
                      value={hypConf}
                      onChange={(e) => setHypConf(e.target.value as "high" | "medium" | "low")}
                      className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="high">high</option>
                      <option value="medium">medium</option>
                      <option value="low">low</option>
                    </select>
                  </div>
                </div>
                {detail.linked_documents.length > 0 && (
                  <div>
                    <label htmlFor="hyp-doc" className="block text-xs text-slate-700">
                      Supporting Linked PDF (Optional)
                    </label>
                    <select
                      id="hyp-doc"
                      value={hypDocId}
                      onChange={(e) => setHypDocId(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="">None</option>
                      {detail.linked_documents.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.original_filename}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                >
                  Propose Root-Cause Hypothesis
                </button>
              </form>
            )}
          </div>

          {/* D5-D7 Internal Corrective Actions & Screen 15 Verification */}
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-4">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                D5–D7 Internal CAPA &amp; Screen 15 Effectiveness Verification
              </h3>
              <p className="text-xs text-slate-600">
                Corrective actions default to <code>unknown_insufficient_evidence</code>. Marking{" "}
                <code>verified_effective</code> requires Quality Manager role + documented evidence.
              </p>
            </div>

            {detail.actions.length === 0 ? (
              <p className="text-xs text-slate-500">No internal corrective actions recorded yet.</p>
            ) : (
              <div className="space-y-3">
                {detail.actions.map((act) => (
                  <div key={act.id} className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-xs">
                          {act.action_type}
                        </span>
                        <span className="rounded bg-slate-200 px-2 py-0.5 text-xs">
                          {act.action_status}
                        </span>
                        <span
                          className={`rounded px-2 py-0.5 text-xs font-medium ${
                            act.implementation_status === "verified_effective"
                              ? "bg-emerald-100 text-emerald-800"
                              : act.implementation_status === "recurrence_observed" ||
                                act.implementation_status === "verification_failed"
                              ? "bg-rose-100 text-rose-800"
                              : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {act.implementation_status}
                        </span>
                      </div>
                      {act.due_date && (
                        <span className="text-xs text-slate-500">Due: {act.due_date}</span>
                      )}
                    </div>
                    <p className="text-xs font-medium text-slate-900">{act.description}</p>

                    {act.verifications.length > 0 && (
                      <ul className="space-y-1 border-t border-slate-200 pt-2 text-xs text-slate-700">
                        {act.verifications.map((v) => (
                          <li key={v.id}>
                            <span className="font-semibold">{v.verification_status}</span> via{" "}
                            {v.method}: {v.verification_result}
                            {v.evidence_notes ? ` — Evidence: ${v.evidence_notes}` : ""}
                          </li>
                        ))}
                      </ul>
                    )}

                    {act.recurrences.length > 0 && (
                      <ul className="space-y-1 border-t border-rose-200 pt-2 text-xs text-rose-800">
                        {act.recurrences.map((r) => (
                          <li key={r.id}>
                            Recurrence ({new Date(r.observed_at).toLocaleDateString()}):{" "}
                            {r.evidence_excerpt}
                          </li>
                        ))}
                      </ul>
                    )}

                    <div className="flex flex-wrap gap-2 pt-1">
                      {isManager && (
                        <button
                          type="button"
                          onClick={() =>
                            setVerifyingActionId(verifyingActionId === act.id ? null : act.id)
                          }
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                        >
                          Verify Effectiveness (Screen 15)
                        </button>
                      )}
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() =>
                            setRecurrActionId(recurrActionId === act.id ? null : act.id)
                          }
                          className="rounded border border-rose-300 bg-white px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                        >
                          Log Recurrence
                        </button>
                      )}
                    </div>

                    {verifyingActionId === act.id && isManager && (
                      <form
                        onSubmit={handleSubmitVerification}
                        className="mt-2 space-y-2 rounded border border-slate-300 bg-white p-3"
                      >
                        <h5 className="text-xs font-semibold text-slate-900">
                          Screen 15: Record Effectiveness Verification
                        </h5>
                        <div className="grid gap-2 sm:grid-cols-2">
                          <div>
                            <label htmlFor="ver-method" className="block text-xs text-slate-700">
                              Verification Method
                            </label>
                            <input
                              id="ver-method"
                              type="text"
                              required
                              minLength={2}
                              value={verMethod}
                              onChange={(e) => setVerMethod(e.target.value)}
                              placeholder="e.g., 30-day lot audit / bench test"
                              className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label htmlFor="ver-status" className="block text-xs text-slate-700">
                              Verification Outcome
                            </label>
                            <select
                              id="ver-status"
                              value={verStatus}
                              onChange={(e) =>
                                setVerStatus(
                                  e.target.value as
                                    | "unknown_insufficient_evidence"
                                    | "verified_effective"
                                    | "verification_failed"
                                    | "recurrence_observed"
                                )
                              }
                              className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                            >
                              <option value="verified_effective">verified_effective</option>
                              <option value="verification_failed">verification_failed</option>
                              <option value="recurrence_observed">recurrence_observed</option>
                              <option value="unknown_insufficient_evidence">
                                unknown_insufficient_evidence
                              </option>
                            </select>
                          </div>
                        </div>
                        <div>
                          <label htmlFor="ver-result" className="block text-xs text-slate-700">
                            Verification Result Summary
                          </label>
                          <input
                            id="ver-result"
                            type="text"
                            required
                            minLength={3}
                            value={verResult}
                            onChange={(e) => setVerResult(e.target.value)}
                            className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          <div>
                            <label htmlFor="ver-days" className="block text-xs text-slate-700">
                              Observation Days
                            </label>
                            <input
                              id="ver-days"
                              type="number"
                              min={0}
                              max={3650}
                              value={verDays}
                              onChange={(e) => setVerDays(e.target.value)}
                              className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                            />
                          </div>
                          <div>
                            <label htmlFor="ver-doc" className="block text-xs text-slate-700">
                              Evidence Document (Optional)
                            </label>
                            <select
                              id="ver-doc"
                              value={verDocId}
                              onChange={(e) => setVerDocId(e.target.value)}
                              className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                            >
                              <option value="">None</option>
                              {detail.linked_documents.map((d) => (
                                <option key={d.id} value={d.id}>
                                  {d.original_filename}
                                </option>
                              ))}
                            </select>
                          </div>
                        </div>
                        <div>
                          <label htmlFor="ver-notes" className="block text-xs text-slate-700">
                            Evidence Notes (Required for verified_effective if no document selected)
                          </label>
                          <input
                            id="ver-notes"
                            type="text"
                            value={verNotes}
                            onChange={(e) => setVerNotes(e.target.value)}
                            className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="submit"
                            disabled={busy}
                            className="rounded bg-emerald-700 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                          >
                            Save Verification
                          </button>
                          <button
                            type="button"
                            onClick={() => setVerifyingActionId(null)}
                            className="rounded border border-slate-300 px-3 py-1 text-xs text-slate-700"
                          >
                            Cancel
                          </button>
                        </div>
                      </form>
                    )}

                    {recurrActionId === act.id && canEdit && (
                      <form
                        onSubmit={handleSubmitRecurrence}
                        className="mt-2 space-y-2 rounded border border-rose-200 bg-white p-3"
                      >
                        <label htmlFor="recurr-excerpt" className="block text-xs font-medium text-rose-900">
                          Observed Recurrence Evidence Excerpt
                        </label>
                        <input
                          id="recurr-excerpt"
                          type="text"
                          required
                          minLength={3}
                          value={recurrExcerpt}
                          onChange={(e) => setRecurrExcerpt(e.target.value)}
                          className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                        />
                        <div className="flex gap-2">
                          <button
                            type="submit"
                            disabled={busy}
                            className="rounded bg-rose-700 px-3 py-1 text-xs font-medium text-white hover:bg-rose-800"
                          >
                            Record Recurrence
                          </button>
                          <button
                            type="button"
                            onClick={() => setRecurrActionId(null)}
                            className="rounded border border-slate-300 px-3 py-1 text-xs text-slate-700"
                          >
                            Cancel
                          </button>
                        </div>
                      </form>
                    )}
                  </div>
                ))}
              </div>
            )}

            {canEdit && (
              <form onSubmit={handleAddAction} className="space-y-2 border-t border-slate-200 pt-3">
                <h4 className="text-xs font-semibold text-slate-800">Add Corrective / Containment Action</h4>
                <div className="grid gap-2 sm:grid-cols-3">
                  <div>
                    <label htmlFor="act-type" className="block text-xs text-slate-700">
                      Action Type
                    </label>
                    <select
                      id="act-type"
                      value={actType}
                      onChange={(e) =>
                        setActType(e.target.value as "containment" | "internal_capa" | "scar")
                      }
                      className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="internal_capa">internal_capa</option>
                      <option value="containment">containment</option>
                      <option value="scar">scar</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="act-status" className="block text-xs text-slate-700">
                      Action Progress
                    </label>
                    <select
                      id="act-status"
                      value={actStatus}
                      onChange={(e) =>
                        setActStatus(e.target.value as "planned" | "in_progress" | "implemented")
                      }
                      className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="planned">planned</option>
                      <option value="in_progress">in_progress</option>
                      <option value="implemented">implemented</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="act-due" className="block text-xs text-slate-700">
                      Due Date
                    </label>
                    <input
                      id="act-due"
                      type="date"
                      value={actDueDate}
                      onChange={(e) => setActDueDate(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                    />
                  </div>
                </div>
                {detail.hypotheses.length > 0 && (
                  <div>
                    <label htmlFor="act-rc" className="block text-xs text-slate-700">
                      Linked Root Cause (Optional)
                    </label>
                    <select
                      id="act-rc"
                      value={actRootCauseId}
                      onChange={(e) => setActRootCauseId(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="">Not linked</option>
                      {detail.hypotheses.map((h) => (
                        <option key={h.id} value={h.id}>
                          [{h.status}] {h.description.slice(0, 70)}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <div>
                  <label htmlFor="act-desc" className="block text-xs text-slate-700">
                    Action Description
                  </label>
                  <textarea
                    id="act-desc"
                    required
                    minLength={3}
                    rows={2}
                    value={actDesc}
                    onChange={(e) => setActDesc(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                >
                  Record Corrective Action
                </button>
              </form>
            )}
          </div>
        </div>

        {/* Right Column: Side-by-Side Source Evidence Inspector */}
        <div className="lg:col-span-5 space-y-6">
          {/* Recall Campaign & Remedy (Kept distinct from Internal CAPA) */}
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
            <h3 className="text-sm font-semibold text-slate-900">
              Linked NHTSA Recall &amp; Remedy (External Public Record)
            </h3>
            {detail.recall_campaign ? (
              <div className="space-y-2 text-xs">
                <p className="font-mono font-semibold text-slate-900">
                  Campaign: {detail.recall_campaign.campno}
                </p>
                {detail.recall_campaign.date_range_warning && (
                  <p className="rounded bg-amber-50 p-2 text-amber-900">
                    Source warning: Raw BGMAN &gt; ENDMAN anomaly preserved verbatim.
                  </p>
                )}
                {detail.recall_remedy ? (
                  <div className="rounded border border-slate-200 bg-slate-50 p-2.5 space-y-1">
                    <p className="font-semibold text-slate-800">
                      NHTSA Recall Remedy (Not Verified Internal CAPA)
                    </p>
                    <p className="text-slate-700">{detail.recall_remedy.remedy_summary}</p>
                  </div>
                ) : (
                  <p className="text-slate-500">No recall remedy text linked.</p>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No NHTSA recall campaign linked.</p>
            )}
          </div>

          {/* Linked Quality Records */}
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
            <h3 className="text-sm font-semibold text-slate-900">
              Linked Quality Records ({detail.linked_records.length})
            </h3>
            {detail.linked_records.length === 0 ? (
              <p className="text-xs text-slate-500">No linked quality records.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <caption className="sr-only">Linked quality records for investigation</caption>
                  <thead className="bg-slate-50">
                    <tr>
                      <th scope="col" className="px-2 py-1.5 text-left font-medium text-slate-700">
                        Ref / Type
                      </th>
                      <th scope="col" className="px-2 py-1.5 text-left font-medium text-slate-700">
                        Manufacturer / Part
                      </th>
                      <th scope="col" className="px-2 py-1.5 text-left font-medium text-slate-700">
                        Source Row
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {detail.linked_records.map((rec) => (
                      <tr key={rec.id}>
                        <td className="px-2 py-1.5 font-mono">
                          <div>{rec.external_reference ?? "N/A"}</div>
                          <div className="text-slate-500">{rec.record_type}</div>
                        </td>
                        <td className="px-2 py-1.5">
                          <div>{rec.manufacturer_name ?? "Unknown"}</div>
                          <div className="text-slate-500">{rec.part_number_raw ?? "N/A"}</div>
                        </td>
                        <td className="px-2 py-1.5 font-mono text-slate-600">
                          {rec.source_filename}:{rec.source_row}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Linked Part 573 PDFs */}
          <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              Linked Part 573 Source PDFs ({detail.linked_documents.length})
            </h3>
            {detail.linked_documents.length === 0 ? (
              <p className="text-xs text-slate-500">No matching Part 573 PDF documents found.</p>
            ) : (
              <ul className="space-y-2 text-xs">
                {detail.linked_documents.map((doc) => (
                  <li
                    key={doc.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 p-2"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono font-medium text-slate-900">
                        {doc.original_filename}
                      </p>
                      <p className="font-mono text-[11px] text-slate-500">
                        SHA-256: {doc.sha256.slice(0, 16)}…
                      </p>
                    </div>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => void handleOpenPdf(doc.id)}
                        className="rounded bg-slate-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-slate-800"
                      >
                        Inspect Text
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDownloadPdf(doc.id, doc.original_filename)}
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
                      >
                        Download
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {loadingDoc && <p className="text-xs text-slate-600">Extracting PDF pages…</p>}
            {docPages && (
              <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="font-mono text-xs font-semibold text-slate-900">
                    {docPages.document.original_filename} ({docPages.total_pages} pages)
                  </h4>
                  <button
                    type="button"
                    onClick={() => setDocPages(null)}
                    className="text-xs text-slate-600 hover:text-slate-900"
                  >
                    Close
                  </button>
                </div>
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {docPages.pages.map((p) => (
                    <div key={p.id} className="rounded border border-slate-200 bg-white p-2 text-xs">
                      <p className="font-mono font-semibold text-slate-700">
                        Page {p.page_number} ({p.extraction_method})
                      </p>
                      <pre className="mt-1 whitespace-pre-wrap font-sans text-xs text-slate-800">
                        {p.extracted_text}
                      </pre>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
