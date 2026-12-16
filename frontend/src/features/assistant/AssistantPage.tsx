import { type FormEvent, useCallback, useEffect, useId, useRef, useState } from "react";
import {
  evaluateAssistant,
  getDocumentPages,
  listAssistantRuns,
  queryAssistant,
} from "../../services/api";
import type {
  AssistantEvaluateResponse,
  AssistantQueryResponse,
  DocumentPagesResponse,
  ModelRunSummary,
  Role,
  SearchMode,
  SearchResultItem,
} from "../../types/api";

interface AssistantPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

const ASSISTANT_MODES: { value: SearchMode; label: string }[] = [
  { value: "hybrid_graph_rerank", label: "E6: Hybrid + Graph + Cross-Encoder Rerank (Recommended)" },
  { value: "hybrid_graph", label: "E5: Hybrid RRF + Graph Expansion" },
  { value: "hybrid", label: "E4: Hybrid (Exact + Keyword + Dense)" },
];

const MODEL_OPTIONS = [
  { value: "gemma3:latest", label: "gemma3:latest (3.3 GB local Ollama)" },
  { value: "llama3.2:latest", label: "llama3.2:latest (2.0 GB faster local fit)" },
];

const QUICK_PROBES: { label: string; query: string; campno?: string }[] = [
  {
    label: "23V236000 Kia Carnival Sliding Door",
    query: "What is documented for Kia Carnival recall 23V236000 and investigation PE22004?",
    campno: "23V236000",
  },
  {
    label: "11E015000 -> 10E057000 Supersession",
    query: "Meritor rear axle tie rod recall expansion campaign 11E015000 prior campaign",
  },
  {
    label: "AQ08001 Rescindment Contradiction",
    query: "Pace American AQ08001 aluminum wheels supplied by Tredit Tire rescindment retraction",
  },
  {
    label: "Factory CAPA Abstention Check",
    query: "Was an internal factory 30-day CAPA verification audit confirmed effective for 23V236000?",
  },
];

const REQUEST_TIMEOUT_MS = 150_000;

export function AssistantPage({
  token,
  organizationId,
  currentUserRole,
}: AssistantPageProps) {
  const formHeadingId = useId();
  const canEvaluate =
    currentUserRole === "org_admin" || currentUserRole === "quality_manager";

  const [subTab, setSubTab] = useState<"assistant" | "runs" | "eval">("assistant");

  // Query form state
  const [queryText, setQueryText] = useState("");
  const [retrievalMode, setRetrievalMode] = useState<SearchMode>("hybrid_graph_rerank");
  const [modelName, setModelName] = useState("gemma3:latest");
  const [campno, setCampno] = useState("");
  const [manufacturer, setManufacturer] = useState("");
  const [partNumber, setPartNumber] = useState("");

  // Execution / abort / timeout state
  const [loading, setLoading] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AssistantQueryResponse | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Evidence drawer selection & PDF inspection
  const [selectedEvCode, setSelectedEvCode] = useState<string | null>(null);
  const [docPages, setDocPages] = useState<DocumentPagesResponse | null>(null);
  const [highlightPage, setHighlightPage] = useState<number | null>(null);
  const [docLoading, setDocLoading] = useState(false);

  // Telemetry & evaluation
  const [runs, setRuns] = useState<ModelRunSummary[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [evalSplit, setEvalSplit] = useState<"dev_tuning" | "held_out_test" | "all">("dev_tuning");
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalResult, setEvalResult] = useState<AssistantEvaluateResponse | null>(null);

  const loadRuns = useCallback(async () => {
    setRunsLoading(true);
    try {
      const data = await listAssistantRuns(token, organizationId, 50);
      setRuns(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load model runs");
    } finally {
      setRunsLoading(false);
    }
  }, [token, organizationId]);

  useEffect(() => {
    setResult(null);
    setSelectedEvCode(null);
    setDocPages(null);
    setEvalResult(null);
    setError(null);
    void loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (!loading) {
      setElapsedSec(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSec((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [loading]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  async function handleQuerySubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = queryText.trim();
    if (trimmed.length < 2) {
      setError("Please enter an investigation question (at least 2 characters).");
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const timeoutId = window.setTimeout(() => {
      controller.abort("timeout");
    }, REQUEST_TIMEOUT_MS);

    setLoading(true);
    setError(null);
    setDocPages(null);
    setSelectedEvCode(null);

    try {
      const res = await queryAssistant(
        token,
        organizationId,
        {
          query: trimmed,
          retrieval_mode: retrievalMode,
          top_k: 6,
          model_name: modelName,
          filters: {
            campno: campno.trim() || undefined,
            manufacturer: manufacturer.trim() || undefined,
            part_number: partNumber.trim() || undefined,
          },
        },
        controller.signal
      );
      setResult(res);
      if (res.evidence_drawer.length > 0) {
        setSelectedEvCode(res.evidence_drawer[0].evidence_code);
      }
      void loadRuns();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError(
          controller.signal.reason === "timeout"
            ? "Request timed out after 150s waiting for local LLM inference. Try llama3.2:latest or narrow filters."
            : "Investigation query canceled."
        );
      } else if (typeof err === "string" && err === "timeout") {
        setError("Request timed out after 150s waiting for local LLM inference.");
      } else {
        setError(err instanceof Error ? err.message : "Assistant query failed");
      }
    } finally {
      window.clearTimeout(timeoutId);
      setLoading(false);
    }
  }

  function handleCancelQuery() {
    abortRef.current?.abort("user_canceled");
  }

  async function handleInspectDocument(item: SearchResultItem) {
    if (!item.document_id) return;
    setDocLoading(true);
    setError(null);
    try {
      const pages = await getDocumentPages(token, organizationId, item.document_id);
      setDocPages(pages);
      setHighlightPage(item.page_number ?? 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load PDF pages");
    } finally {
      setDocLoading(false);
    }
  }

  async function handleRunEvaluation() {
    setEvalLoading(true);
    setError(null);
    try {
      const res = await evaluateAssistant(token, organizationId, {
        split: evalSplit,
        retrieval_mode: retrievalMode,
        model_name: modelName,
      });
      setEvalResult(res);
      void loadRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "RAG evaluation failed");
    } finally {
      setEvalLoading(false);
    }
  }

  const drawerByCode = new Map<string, SearchResultItem>();
  if (result) {
    for (const item of result.evidence_drawer) {
      drawerByCode.set(item.evidence_code.toUpperCase(), item);
    }
  }

  return (
    <section aria-labelledby="assistant-page-heading" className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 id="assistant-page-heading" className="text-xl font-semibold text-slate-900">
            Screen 14 — Evidence-Grounded Investigation Assistant
          </h2>
          <p className="text-sm text-slate-600">
            Hybrid + graph retrieval with external citation, identifier, and verified CONFIRMED_AS causal guards.
          </p>
        </div>
        <div role="tablist" aria-label="Assistant Views" className="flex gap-2">
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "assistant"}
            onClick={() => setSubTab("assistant")}
            className={`rounded px-3 py-1.5 text-sm font-medium ${
              subTab === "assistant"
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            Assistant Workspace
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "runs"}
            onClick={() => setSubTab("runs")}
            className={`rounded px-3 py-1.5 text-sm font-medium ${
              subTab === "runs"
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            Model Runs ({runs.length})
          </button>
          {canEvaluate && (
            <button
              type="button"
              role="tab"
              aria-selected={subTab === "eval"}
              onClick={() => setSubTab("eval")}
              className={`rounded px-3 py-1.5 text-sm font-medium ${
                subTab === "eval"
                  ? "bg-slate-900 text-white"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              RAG Evaluation
            </button>
          )}
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900">
          {error}
        </div>
      )}

      {subTab === "assistant" && (
        <div className="space-y-6">
          {/* Query Form */}
          <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
            <search>
              <form aria-labelledby={formHeadingId} onSubmit={handleQuerySubmit} className="space-y-4">
                <h3 id={formHeadingId} className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                  Ask About Historical Defects &amp; Evidence
                </h3>

                <div>
                  <label htmlFor="assistant-query-input" className="block text-sm font-medium text-slate-800">
                    Investigation Question <span className="text-rose-700" aria-hidden="true">*</span>
                  </label>
                  <textarea
                    id="assistant-query-input"
                    name="query"
                    rows={3}
                    required
                    value={queryText}
                    onChange={(e) => setQueryText(e.target.value)}
                    aria-describedby="assistant-query-help"
                    placeholder="Ask about component failures, campaign relationships, Part 573 remedies, or anomalies..."
                    className="mt-1.5 w-full rounded border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-slate-700 focus:outline-none"
                  />
                  <p id="assistant-query-help" className="mt-1 text-xs text-slate-500">
                    Unsupported causal claims (&ldquo;root cause was&rdquo;, &ldquo;caused by&rdquo;, &ldquo;CAPA verified&rdquo;) without a human-reviewed CONFIRMED_AS edge are rejected automatically.
                  </p>
                </div>

                {/* Quick sample probes */}
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-slate-500">Sample NHTSA probes:</span>
                  {QUICK_PROBES.map((probe) => (
                    <button
                      key={probe.label}
                      type="button"
                      onClick={() => {
                        setQueryText(probe.query);
                        setCampno(probe.campno ?? "");
                      }}
                      className="rounded border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-100"
                    >
                      {probe.label}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-5">
                  <div className="lg:col-span-2">
                    <label htmlFor="assistant-mode-select" className="block text-xs font-medium text-slate-700">
                      Retrieval Pipeline
                    </label>
                    <select
                      id="assistant-mode-select"
                      name="retrieval_mode"
                      value={retrievalMode}
                      onChange={(e) => setRetrievalMode(e.target.value as SearchMode)}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      {ASSISTANT_MODES.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="assistant-model-select" className="block text-xs font-medium text-slate-700">
                      Ollama Model
                    </label>
                    <select
                      id="assistant-model-select"
                      name="model_name"
                      value={modelName}
                      onChange={(e) => setModelName(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      {MODEL_OPTIONS.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="assistant-campno-filter" className="block text-xs font-medium text-slate-700">
                      Campaign Filter
                    </label>
                    <input
                      id="assistant-campno-filter"
                      name="campno"
                      type="text"
                      value={campno}
                      onChange={(e) => setCampno(e.target.value)}
                      spellCheck={false}
                      autoCorrect="off"
                      placeholder="e.g. 23V236000"
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="assistant-part-filter" className="block text-xs font-medium text-slate-700">
                      Part / Mfr Filter
                    </label>
                    <input
                      id="assistant-part-filter"
                      name="part_number"
                      type="text"
                      value={partNumber || manufacturer}
                      onChange={(e) => {
                        setPartNumber(e.target.value);
                        setManufacturer("");
                      }}
                      spellCheck={false}
                      autoCorrect="off"
                      placeholder="e.g. 83870-R0004"
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-sm"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="submit"
                    disabled={loading}
                    className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {loading ? `Analyzing with ${modelName} (${elapsedSec}s)...` : "Run Evidence-Grounded Query"}
                  </button>
                  {loading && (
                    <button
                      type="button"
                      onClick={handleCancelQuery}
                      className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-800 hover:bg-rose-100"
                    >
                      Cancel Request
                    </button>
                  )}
                  <span aria-live="polite" className="text-xs text-slate-500">
                    {loading ? "Waiting for retrieval + Ollama synthesis + external citation guard..." : ""}
                  </span>
                </div>
              </form>
            </search>
          </div>

          {/* Two-Pane Grounded Answer & Evidence Drawer */}
          {result && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              {/* Left 7 columns: Guarded Synthesis, Claims, Contradictions, Missing */}
              <div className="space-y-4 lg:col-span-7">
                {/* Run Telemetry Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-700">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded px-2 py-0.5 font-semibold ${
                        result.outcome === "grounded"
                          ? "bg-emerald-100 text-emerald-900"
                          : result.outcome === "abstained"
                            ? "bg-amber-100 text-amber-900"
                            : "bg-rose-100 text-rose-900"
                      }`}
                    >
                      {result.outcome.toUpperCase()}
                    </span>
                    <span className="font-mono">{result.provider}/{result.model_name}</span>
                    <span>•</span>
                    <span>{result.retrieval_mode}</span>
                    <span>•</span>
                    <span>prompt: {result.prompt_version}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 font-mono">
                    <span>support {(result.claim_support_rate * 100).toFixed(0)}%</span>
                    <span>tokens {result.prompt_tokens}/{result.completion_tokens}</span>
                    <span>{result.latency_ms.toFixed(0)} ms</span>
                  </div>
                </div>

                {/* Abstention Banner */}
                {result.abstained && (
                  <div
                    role="status"
                    className="rounded-lg border-2 border-amber-400 bg-amber-50 p-4 text-sm text-amber-950"
                  >
                    <h3 className="font-semibold">
                      Abstained — Insufficient Verified Evidence
                    </h3>
                    <p className="mt-1">
                      {result.abstention_reason ?? result.summary}
                    </p>
                  </div>
                )}

                {/* Citation / Causal Guard Rejection Banner */}
                {(!result.citation_valid ||
                  result.unsupported_claims_rejected.length > 0 ||
                  result.rejected_citation_codes.length > 0) && (
                  <div
                    role="alert"
                    className="rounded-lg border-2 border-rose-300 bg-rose-50 p-4 text-sm text-rose-950"
                  >
                    <h3 className="font-semibold">
                      External Citation &amp; Causal Guard Blocked Unsupported Content
                    </h3>
                    {result.rejected_citation_codes.length > 0 && (
                      <p className="mt-1 font-mono text-xs">
                        Rejected unknown citation codes: {result.rejected_citation_codes.join(", ")}
                      </p>
                    )}
                    {result.unsupported_claims_rejected.length > 0 && (
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">
                        {result.unsupported_claims_rejected.map((msg, idx) => (
                          <li key={idx}>{msg}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {/* Verified Summary & Claims */}
                {!result.abstained && (
                  <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="text-sm font-semibold text-slate-900">
                      Grounded Synthesis
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-slate-800">
                      {result.summary}
                    </p>

                    <h4 className="mt-5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Verified Claims ({result.claims.length})
                    </h4>
                    {result.claims.length === 0 ? (
                      <p className="mt-2 text-sm text-slate-600">
                        No claims passed external citation verification.
                      </p>
                    ) : (
                      <ul className="mt-2 space-y-2.5">
                        {result.claims.map((claim, idx) => (
                          <li
                            key={idx}
                            className="rounded border border-slate-200 bg-slate-50 p-3 text-sm"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span
                                className={`rounded px-2 py-0.5 text-xs font-medium ${
                                  claim.claim_kind === "documented_fact"
                                    ? "bg-emerald-100 text-emerald-900"
                                    : "bg-sky-100 text-sky-900"
                                }`}
                              >
                                {claim.claim_kind === "documented_fact"
                                  ? "Documented Fact"
                                  : "Open Hypothesis (Unconfirmed Cause)"}
                              </span>
                              <span className="font-mono text-xs text-slate-500">
                                {claim.support_reason}
                              </span>
                            </div>
                            <p className="mt-1.5 text-slate-900">{claim.statement}</p>
                            <div className="mt-2 flex flex-wrap gap-1.5">
                              {claim.evidence_codes.map((code) => (
                                <button
                                  key={code}
                                  type="button"
                                  onClick={() => {
                                    setSelectedEvCode(code.toUpperCase());
                                    setDocPages(null);
                                  }}
                                  className={`rounded border px-2 py-0.5 font-mono text-xs font-semibold ${
                                    selectedEvCode === code.toUpperCase()
                                      ? "border-slate-900 bg-slate-900 text-white"
                                      : "border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
                                  }`}
                                >
                                  [{code}]
                                </button>
                              ))}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {/* Contradictions (Strictly Conflicting Sources) */}
                <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-4">
                  <h3 className="text-sm font-semibold text-amber-950">
                    Conflicting Source Evidence ({result.contradictions.length})
                  </h3>
                  {result.contradictions.length === 0 ? (
                    <p className="mt-1 text-xs text-amber-900/80">
                      No direct inter-source contradictions detected across retrieved records.
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-2 text-sm text-amber-950">
                      {result.contradictions.map((c, idx) => (
                        <li key={idx} className="rounded border border-amber-300 bg-white p-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-amber-800">
                            <span className="font-semibold">{c.source}</span>
                            <div className="flex gap-1">
                              {c.evidence_codes.map((code) => (
                                <button
                                  key={code}
                                  type="button"
                                  onClick={() => setSelectedEvCode(code.toUpperCase())}
                                  className="rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 font-mono text-xs"
                                >
                                  [{code}]
                                </button>
                              ))}
                            </div>
                          </div>
                          <p className="mt-1">{c.description}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {/* Missing Information & Limitations (Separate from Contradictions) */}
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Missing Evidence &amp; Explicit Unknowns ({result.missing_evidence.length})
                  </h3>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-700">
                    {result.missing_evidence.map((gap, idx) => (
                      <li key={idx}>{gap}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {/* Right 5 columns: Evidence Drawer & Provenance / PDF Viewer */}
              <aside aria-label="Evidence Drawer" className="space-y-4 lg:col-span-5">
                <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Evidence Drawer ({result.evidence_drawer.length} Retrieved Records)
                  </h3>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Click any [EV-xxxx] tag or item below to inspect full provenance &amp; graph paths.
                  </p>

                  <div className="mt-3 max-h-[520px] space-y-2.5 overflow-y-auto pr-1">
                    {result.evidence_drawer.map((item) => {
                      const active = selectedEvCode === item.evidence_code.toUpperCase();
                      return (
                        <div
                          key={item.evidence_item_id}
                          className={`rounded border p-3 text-xs ${
                            active
                              ? "border-slate-900 bg-slate-50 ring-1 ring-slate-900"
                              : "border-slate-200 bg-white"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedEvCode(item.evidence_code.toUpperCase());
                                setDocPages(null);
                              }}
                              className="font-mono text-sm font-bold text-slate-900 underline-offset-2 hover:underline"
                            >
                              [{item.evidence_code}]
                            </button>
                            <div className="flex flex-wrap gap-1">
                              <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[11px] text-slate-800">
                                {item.source_type}
                              </span>
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
                                score {item.score.toFixed(4)}
                              </span>
                            </div>
                          </div>

                          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px] text-slate-600">
                            {item.external_reference && <span>ref: {item.external_reference}</span>}
                            {item.campno && <span>campno: {item.campno}</span>}
                            {item.part_number && <span>part: {item.part_number}</span>}
                            {item.page_number !== null && <span>page: {item.page_number}</span>}
                          </div>
                          {item.manufacturer_name && (
                            <p className="mt-0.5 text-[11px] font-medium text-slate-700">
                              Manufacturer: {item.manufacturer_name}
                            </p>
                          )}

                          <p className="mt-2 whitespace-pre-wrap leading-relaxed text-slate-800">
                            {item.snippet}
                          </p>

                          {item.match_signals.length > 0 && (
                            <div className="mt-2 flex flex-wrap gap-1">
                              {item.match_signals.map((sig) => (
                                <span
                                  key={sig}
                                  className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600"
                                >
                                  {sig}
                                </span>
                              ))}
                            </div>
                          )}

                          {item.graph_paths.length > 0 && (
                            <div className="mt-2 rounded border border-indigo-200 bg-indigo-50/70 p-2">
                              <div className="text-[11px] font-semibold text-indigo-950">
                                Graph Relationships:
                              </div>
                              <ul className="mt-1 space-y-1 text-[11px] text-indigo-900">
                                {item.graph_paths.map((gp, gi) => (
                                  <li key={gi}>
                                    <span className="font-mono font-semibold">
                                      {gp.source_label ?? "?"} —[{gp.relationship_type}]→{" "}
                                      {gp.target_label ?? "?"}
                                    </span>{" "}
                                    <span className="text-[10px] text-indigo-700">
                                      ({gp.verification_status}, causal={String(gp.is_causal)})
                                    </span>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}

                          {item.document_id && (
                            <div className="mt-2">
                              <button
                                type="button"
                                disabled={docLoading}
                                onClick={() => handleInspectDocument(item)}
                                className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                              >
                                {docLoading ? "Loading PDF..." : `Inspect PDF Page ${item.page_number ?? 1}`}
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Selected PDF Page Viewer */}
                {docPages && (
                  <div className="rounded-lg border border-slate-300 bg-white p-4 shadow-sm">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h4 className="text-sm font-semibold text-slate-900">
                          {docPages.document.original_filename}
                        </h4>
                        <p className="text-xs text-slate-500">
                          {docPages.total_pages} extracted page(s) • Highlighted page {highlightPage ?? 1}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setDocPages(null)}
                        className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-100"
                      >
                        Close PDF
                      </button>
                    </div>
                    <div className="mt-3 max-h-80 space-y-2 overflow-y-auto">
                      {docPages.pages.map((pg) => (
                        <div
                          key={pg.id}
                          className={`rounded border p-2.5 text-xs ${
                            pg.page_number === highlightPage
                              ? "border-amber-400 bg-amber-50"
                              : "border-slate-200 bg-slate-50"
                          }`}
                        >
                          <div className="flex justify-between font-mono text-[11px] text-slate-600">
                            <span>Page {pg.page_number}</span>
                            <span>{pg.extraction_method}</span>
                          </div>
                          <pre className="mt-1 whitespace-pre-wrap font-sans text-slate-800">
                            {pg.extracted_text}
                          </pre>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Selected Drawer Metadata Debug Box */}
                {selectedEvCode && drawerByCode.get(selectedEvCode) && (
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                    <div className="font-semibold text-slate-900">
                      Selected Provenance Metadata — [{selectedEvCode}]
                    </div>
                    <pre className="mt-1 overflow-x-auto font-mono text-[11px]">
                      {JSON.stringify(drawerByCode.get(selectedEvCode)?.metadata ?? {}, null, 2)}
                    </pre>
                  </div>
                )}
              </aside>
            </div>
          )}
        </div>
      )}

      {subTab === "runs" && (
        <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-900">
              Tenant-Isolated Assistant Run Telemetry (`model_runs`)
            </h3>
            <button
              type="button"
              onClick={() => void loadRuns()}
              disabled={runsLoading}
              className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {runsLoading ? "Refreshing..." : "Refresh"}
            </button>
          </div>
          {runs.length === 0 ? (
            <p className="text-sm text-slate-600">No assistant runs recorded for this workspace yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <th scope="col" className="px-3 py-2">Query</th>
                    <th scope="col" className="px-3 py-2">Model / Prompt</th>
                    <th scope="col" className="px-3 py-2">Outcome</th>
                    <th scope="col" className="px-3 py-2">Support</th>
                    <th scope="col" className="px-3 py-2">Tokens</th>
                    <th scope="col" className="px-3 py-2">Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.id} className="border-b border-slate-100">
                      <td className="max-w-xs px-3 py-2 font-medium text-slate-900">{r.query_text}</td>
                      <td className="px-3 py-2 font-mono text-slate-700">
                        {r.provider}/{r.model_name} ({r.prompt_version})
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`rounded px-1.5 py-0.5 font-semibold ${
                            r.outcome === "grounded"
                              ? "bg-emerald-100 text-emerald-900"
                              : r.outcome === "abstained"
                                ? "bg-amber-100 text-amber-900"
                                : "bg-rose-100 text-rose-900"
                          }`}
                        >
                          {r.outcome}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono">
                        {(r.claim_support_rate * 100).toFixed(0)}% ({r.total_claims_count - r.unsupported_claims_count}/{r.total_claims_count})
                      </td>
                      <td className="px-3 py-2 font-mono">
                        {r.prompt_tokens}/{r.completion_tokens}
                      </td>
                      <td className="px-3 py-2 font-mono">{r.latency_ms.toFixed(0)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {subTab === "eval" && canEvaluate && (
        <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Grounded RAG Evaluation Suite (`E7_RAG`)
              </h3>
              <p className="text-xs text-slate-600">
                Runs grounded citation validity, claim support, unsupported claim rate, and abstention checks. Note: live local Ollama across 8–18 questions takes 2–10 minutes on 4 GB VRAM.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <label htmlFor="eval-split-select" className="text-xs font-medium text-slate-700">
                Split
              </label>
              <select
                id="eval-split-select"
                value={evalSplit}
                onChange={(e) => setEvalSplit(e.target.value as "dev_tuning" | "held_out_test" | "all")}
                className="rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              >
                <option value="dev_tuning">dev_tuning (8 Qs)</option>
                <option value="held_out_test">held_out_test (Regression 18 Qs)</option>
                <option value="all">all</option>
              </select>
              <button
                type="button"
                disabled={evalLoading}
                onClick={handleRunEvaluation}
                className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {evalLoading ? "Running Evaluation..." : "Run RAG Evaluation"}
              </button>
            </div>
          </div>

          {evalResult && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Citation Validity Rate</div>
                  <div className="mt-1 text-lg font-bold text-slate-900">
                    {(evalResult.citation_validity_rate * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Claim Support Rate</div>
                  <div className="mt-1 text-lg font-bold text-slate-900">
                    {(evalResult.claim_support_rate * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Abstention Accuracy</div>
                  <div className="mt-1 text-lg font-bold text-slate-900">
                    {(evalResult.abstention_accuracy * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="rounded border border-slate-200 bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Latency p50 / p95</div>
                  <div className="mt-1 font-mono text-sm font-bold text-slate-900">
                    {(evalResult.latency_ms_p50 / 1000).toFixed(1)}s / {(evalResult.latency_ms_p95 / 1000).toFixed(1)}s
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                      <th scope="col" className="px-3 py-2">QID</th>
                      <th scope="col" className="px-3 py-2">Category</th>
                      <th scope="col" className="px-3 py-2">Outcome</th>
                      <th scope="col" className="px-3 py-2">Claims</th>
                      <th scope="col" className="px-3 py-2">Latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evalResult.per_question.map((q) => (
                      <tr key={q.question_id} className="border-b border-slate-100">
                        <td className="px-3 py-2 font-mono font-semibold">{q.question_id}</td>
                        <td className="px-3 py-2">{q.query_category}</td>
                        <td className="px-3 py-2 font-mono">{q.outcome}</td>
                        <td className="px-3 py-2 font-mono">
                          {q.supported_claims_count}/{q.claims_count}
                        </td>
                        <td className="px-3 py-2 font-mono">{q.latency_ms.toFixed(0)} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
