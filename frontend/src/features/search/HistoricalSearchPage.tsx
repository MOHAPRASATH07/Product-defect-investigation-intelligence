import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  getDocumentPages,
  indexSearchCorpus,
  listRetrievalEvaluations,
  runRetrievalBenchmarks,
  searchEvidence,
} from "../../services/api";
import type {
  DocumentPagesResponse,
  EvaluationDashboardResponse,
  Role,
  SearchMode,
  SearchResponse,
} from "../../types/api";

const SEARCH_MODES: { value: SearchMode; label: string }[] = [
  { value: "hybrid_graph_rerank", label: "E6: Hybrid + Graph + Cross-Encoder Reranker" },
  { value: "hybrid_graph", label: "E5: Hybrid (RRF) + Graph Expansion" },
  { value: "hybrid", label: "E4: Hybrid (Exact + Keyword + Dense RRF)" },
  { value: "dense", label: "E3: Dense Vector Only (pgvector)" },
  { value: "keyword", label: "E2: PostgreSQL Keyword FTS" },
  { value: "exact", label: "E1: Exact Metadata & Identifier SQL" },
];

interface HistoricalSearchPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function HistoricalSearchPage({
  token,
  organizationId,
  currentUserRole,
}: HistoricalSearchPageProps) {
  const canBenchmark =
    currentUserRole === "org_admin" || currentUserRole === "quality_manager";

  const [subTab, setSubTab] = useState<"search" | "benchmarks">("search");

  // Search state
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid_graph_rerank");
  const [manufacturer, setManufacturer] = useState("");
  const [partNumber, setPartNumber] = useState("");
  const [campno, setCampno] = useState("");
  const [sourceType, setSourceType] = useState("");
  const [searchResult, setSearchResult] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  // PDF inspection state
  const [docPages, setDocPages] = useState<DocumentPagesResponse | null>(null);
  const [highlightPage, setHighlightPage] = useState<number | null>(null);

  // Evaluation state
  const [evalDashboard, setEvalDashboard] = useState<EvaluationDashboardResponse | null>(null);
  const [benchSplit, setBenchSplit] = useState<"held_out_test" | "dev_tuning" | "all">(
    "held_out_test"
  );
  const [includeColbert, setIncludeColbert] = useState(true);
  const [runningBench, setRunningBench] = useState(false);
  const [indexing, setIndexing] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadEvaluations = useCallback(async () => {
    try {
      const res = await listRetrievalEvaluations(token, organizationId);
      setEvalDashboard(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation dashboard");
    }
  }, [token, organizationId]);

  useEffect(() => {
    setSearchResult(null);
    setDocPages(null);
    void loadEvaluations();
  }, [loadEvaluations]);

  async function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    setDocPages(null);
    try {
      const res = await searchEvidence(token, organizationId, {
        query: query.trim(),
        mode,
        top_k: 10,
        filters: {
          manufacturer: manufacturer.trim() || undefined,
          part_number: partNumber.trim() || undefined,
          campno: campno.trim() || undefined,
          source_type: sourceType || undefined,
        },
        include_graph_paths: true,
      });
      setSearchResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search request failed");
    } finally {
      setSearching(false);
    }
  }

  async function handleInspectPdf(docId: string, pageNum: number | null) {
    setError(null);
    try {
      const pages = await getDocumentPages(token, organizationId, docId);
      setDocPages(pages);
      setHighlightPage(pageNum);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load PDF pages");
    }
  }

  async function handleIndexCorpus() {
    setIndexing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await indexSearchCorpus(token, organizationId);
      setNotice(
        `Indexed ${res.total_evidence_items} evidence items (${res.embeddings_created} new embeddings via ${res.embedding_model}).`
      );
      await loadEvaluations();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Corpus indexing failed");
    } finally {
      setIndexing(false);
    }
  }

  async function handleRunBenchmarks() {
    setRunningBench(true);
    setError(null);
    setNotice(null);
    try {
      const runs = await runRetrievalBenchmarks(token, organizationId, {
        split: benchSplit,
        top_k: 5,
        include_colbert: includeColbert,
      });
      setNotice(
        `Completed ${runs.length} benchmark experiments (${runs.map((r) => r.experiment_code).join(", ")}) on ${benchSplit}.`
      );
      await loadEvaluations();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark run failed");
    } finally {
      setRunningBench(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            Historical Search &amp; Retrieval Benchmarks (Screen 12)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Search records and Part 573 PDFs across exact SQL, PostgreSQL FTS, dense{" "}
            <code>pgvector</code>, RRF hybrid fusion, bounded graph expansion, and cross-encoder
            reranking — with reproducible ablations (`E1`–`E6` + ColBERT) and zero LLM dependency.
          </p>
        </div>

        <div className="flex rounded border border-slate-300 bg-white p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => setSubTab("search")}
            className={`rounded px-3 py-1.5 ${
              subTab === "search" ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Historical Search
          </button>
          <button
            type="button"
            onClick={() => setSubTab("benchmarks")}
            className={`rounded px-3 py-1.5 ${
              subTab === "benchmarks"
                ? "bg-slate-900 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Benchmarks ({evalDashboard?.total_runs ?? 0})
          </button>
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

      {subTab === "search" ? (
        <div className="space-y-4">
          <form
            onSubmit={handleSearchSubmit}
            className="rounded-md border border-slate-200 bg-white p-4 space-y-3"
          >
            <div className="grid gap-3 md:grid-cols-12">
              <div className="md:col-span-7">
                <label htmlFor="hist-search-q" className="block text-xs font-medium text-slate-700">
                  Defect Symptom, Investigation ID (`PE22004`), Campaign (`23V236000`), or Part #
                </label>
                <input
                  id="hist-search-q"
                  type="search"
                  required
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="e.g., motorized minivan side door fails to reverse, or 11E015000, or DG9C-2078-A"
                  className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div className="md:col-span-5">
                <label htmlFor="hist-search-mode" className="block text-xs font-medium text-slate-700">
                  Retrieval Mode (Ablation Selectable)
                </label>
                <select
                  id="hist-search-mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as SearchMode)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                >
                  {SEARCH_MODES.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5 items-end">
              <div>
                <label htmlFor="flt-mfr" className="block text-xs text-slate-600">
                  Manufacturer Filter
                </label>
                <input
                  id="flt-mfr"
                  type="text"
                  value={manufacturer}
                  onChange={(e) => setManufacturer(e.target.value)}
                  placeholder="e.g., Kia, Ford"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="flt-part" className="block text-xs text-slate-600">
                  Part # Filter
                </label>
                <input
                  id="flt-part"
                  type="text"
                  value={partNumber}
                  onChange={(e) => setPartNumber(e.target.value)}
                  placeholder="e.g., 83870-R0004"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="flt-camp" className="block text-xs text-slate-600">
                  Campaign Filter
                </label>
                <input
                  id="flt-camp"
                  type="text"
                  value={campno}
                  onChange={(e) => setCampno(e.target.value)}
                  placeholder="e.g., 23V236000"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label htmlFor="flt-stype" className="block text-xs text-slate-600">
                  Evidence Type
                </label>
                <select
                  id="flt-stype"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                >
                  <option value="">All Types</option>
                  <option value="investigation">investigation</option>
                  <option value="recall_campaign">recall_campaign</option>
                  <option value="document_page">document_page (Part 573 PDF)</option>
                  <option value="quality_record">quality_record</option>
                </select>
              </div>
              <button
                type="submit"
                disabled={searching}
                className="rounded bg-slate-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {searching ? "Searching…" : "Search Evidence"}
              </button>
            </div>
          </form>

          {searchResult && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <span>
                  Returned <strong>{searchResult.results.length}</strong> results from{" "}
                  <strong>{searchResult.total_candidates_considered}</strong> candidates in{" "}
                  <strong>{searchResult.latency_ms} ms</strong> ({searchResult.mode})
                </span>
                <span>
                  {searchResult.embedding_model ? `Embed: ${searchResult.embedding_model}` : ""}
                  {searchResult.reranker_model ? ` · Rerank: ${searchResult.reranker_model}` : ""}
                </span>
              </div>

              {searchResult.results.length === 0 ? (
                <div className="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-600">
                  No matching evidence items found in this organization.
                </div>
              ) : (
                <div className="space-y-3">
                  {searchResult.results.map((item, idx) => (
                    <article
                      key={item.evidence_item_id}
                      className="rounded-md border border-slate-200 bg-white p-4 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-xs font-semibold text-white">
                            #{idx + 1} · [{item.evidence_code}]
                          </span>
                          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-800">
                            {item.source_type}
                          </span>
                          {item.external_reference && (
                            <span className="font-mono text-xs font-semibold text-slate-900">
                              {item.external_reference}
                            </span>
                          )}
                          {item.campno && (
                            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
                              CAMPNO: {item.campno}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-xs">
                          {item.match_signals.map((sig) => (
                            <span
                              key={sig}
                              className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-700"
                            >
                              {sig}
                            </span>
                          ))}
                          <span className="font-mono text-slate-600">
                            score: {item.score.toFixed(4)}
                          </span>
                        </div>
                      </div>

                      <p className="text-xs text-slate-500">
                        Mfr: {item.manufacturer_name ?? "Unknown"} · Part:{" "}
                        {item.part_number ?? "N/A"} · Component: {item.component_name ?? "N/A"}
                        {item.page_number ? ` · Page ${item.page_number}` : ""}
                        {item.source_row ? ` · Source row ${item.source_row}` : ""}
                      </p>

                      <p className="text-xs text-slate-800 whitespace-pre-wrap">{item.snippet}</p>

                      {item.graph_paths.length > 0 && (
                        <div className="rounded border border-slate-200 bg-slate-50 p-2 space-y-1">
                          <p className="text-[11px] font-semibold text-slate-700">
                            Connected Evidence Graph Paths
                          </p>
                          <ul className="space-y-0.5 text-[11px] font-mono text-slate-700">
                            {item.graph_paths.map((gp, gIdx) => (
                              <li key={gIdx}>
                                {gp.source_label ?? "?"} &rarr; [{gp.relationship_type}] &rarr;{" "}
                                {gp.target_label ?? "?"} ({gp.verification_status})
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {item.document_id && (
                        <div>
                          <button
                            type="button"
                            onClick={() => void handleInspectPdf(item.document_id!, item.page_number)}
                            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                          >
                            Inspect Source PDF {item.page_number ? `(Page ${item.page_number})` : ""}
                          </button>
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          {docPages && (
            <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
              <div className="flex items-center justify-between">
                <h2 className="font-mono text-sm font-semibold text-slate-900">
                  {docPages.document.original_filename} ({docPages.total_pages} pages)
                </h2>
                <button
                  type="button"
                  onClick={() => setDocPages(null)}
                  className="text-xs text-slate-600 hover:text-slate-900"
                >
                  Close
                </button>
              </div>
              <div className="max-h-80 space-y-2 overflow-y-auto">
                {docPages.pages.map((p) => (
                  <div
                    key={p.id}
                    className={`rounded border p-2 text-xs ${
                      highlightPage === p.page_number
                        ? "border-slate-900 bg-amber-50"
                        : "border-slate-200 bg-slate-50"
                    }`}
                  >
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
      ) : (
        /* Retrieval Benchmarks Sub-Tab (FR-18) */
        <div className="space-y-4">
          <div className="rounded-md border border-slate-200 bg-white p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-3 text-xs">
              <span className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono">
                Evidence Items: <strong>{evalDashboard?.corpus_stats.evidence_items ?? 0}</strong>
              </span>
              <span className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono">
                Chunks: <strong>{evalDashboard?.corpus_stats.document_chunks ?? 0}</strong>
              </span>
              <span className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono">
                Embeddings: <strong>{evalDashboard?.corpus_stats.document_embeddings ?? 0}</strong>
              </span>
            </div>

            {canBenchmark && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={indexing}
                  onClick={() => void handleIndexCorpus()}
                  className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  {indexing ? "Indexing…" : "Index / Refresh Corpus"}
                </button>
                <label htmlFor="bench-split" className="sr-only">
                  Benchmark Split
                </label>
                <select
                  id="bench-split"
                  value={benchSplit}
                  onChange={(e) =>
                    setBenchSplit(e.target.value as "held_out_test" | "dev_tuning" | "all")
                  }
                  className="rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                >
                  <option value="held_out_test">held_out_test</option>
                  <option value="dev_tuning">dev_tuning</option>
                  <option value="all">all</option>
                </select>
                <label className="flex items-center gap-1.5 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={includeColbert}
                    onChange={(e) => setIncludeColbert(e.target.checked)}
                  />
                  ColBERT
                </label>
                <button
                  type="button"
                  disabled={runningBench}
                  onClick={() => void handleRunBenchmarks()}
                  className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {runningBench ? "Running E1–E6…" : "Run E1–E6 Benchmark"}
                </button>
              </div>
            )}
          </div>

          {!evalDashboard || evalDashboard.runs.length === 0 ? (
            <div className="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No retrieval benchmark runs recorded for this workspace yet.
            </div>
          ) : (
            <div className="rounded-md border border-slate-200 bg-white overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <caption className="sr-only">
                  Stored E1 through E6 and ColBERT retrieval evaluation metrics
                </caption>
                <thead className="bg-slate-50">
                  <tr>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Exp
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Run Name / Split
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      Precision@5
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      Recall@5
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      MRR
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      NDCG@5
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      Graph Recall
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      p50 / p95 ms
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {evalDashboard.runs.map((run) => {
                    const m = run.metrics_json as Record<string, number | null | undefined>;
                    return (
                      <tr key={run.id} className="hover:bg-slate-50">
                        <td className="px-3 py-2 font-mono font-semibold text-slate-900">
                          {run.experiment_code}
                        </td>
                        <td className="px-3 py-2">
                          <div className="text-slate-900">{run.run_name}</div>
                          <div className="font-mono text-slate-500">{run.split}</div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {typeof m.precision_at_k === "number" ? m.precision_at_k.toFixed(4) : "—"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {typeof m.recall_at_k === "number" ? m.recall_at_k.toFixed(4) : "—"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {typeof m.mrr === "number" ? m.mrr.toFixed(4) : "—"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {typeof m.ndcg_at_k === "number" ? m.ndcg_at_k.toFixed(4) : "—"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {typeof m.graph_evidence_recall === "number"
                            ? m.graph_evidence_recall.toFixed(4)
                            : "N/A"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-slate-600">
                          {run.latency_ms_p50.toFixed(1)} / {run.latency_ms_p95.toFixed(1)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
