import { useEffect, useState } from "react";
import { getDocumentPages } from "../../services/api";
import type {
  DocumentInspectionSummary,
  DocumentPagesResponse,
  ImportFileSummary,
  TabularInspectionSummary,
} from "../../types/api";

interface FileInspectionPanelProps {
  token: string;
  organizationId: string;
  file: ImportFileSummary;
}

function TabularInspector({ summary }: { summary: TabularInspectionSummary }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Encoding &amp; Delimiter</div>
          <div className="mt-1 font-mono text-sm font-semibold text-slate-900">
            {summary.encoding_detected}
            {summary.delimiter ? ` · ${summary.delimiter === "\t" ? "TAB" : summary.delimiter}` : ""}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Data Rows</div>
          <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-slate-900">
            {summary.row_count.toLocaleString()}
            {summary.truncated_at_row_limit ? " (truncated)" : ""}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Detected Columns</div>
          <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-slate-900">
            {summary.column_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Row Width Mismatches</div>
          <div
            className={`mt-1 font-mono text-sm font-semibold tabular-nums ${
              summary.column_mismatch_count > 0 ? "text-amber-700" : "text-slate-900"
            }`}
          >
            {summary.column_mismatch_count}
          </div>
        </div>
      </div>

      {summary.sheet_names.length > 0 && (
        <p className="text-xs text-slate-700">
          Workbook sheets:{" "}
          <span className="font-mono">{summary.sheet_names.join(", ")}</span> (active:{" "}
          <span className="font-mono font-semibold">{summary.active_sheet}</span>)
        </p>
      )}

      {summary.warnings.length > 0 && (
        <div
          role="status"
          className="rounded border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 space-y-1"
        >
          <div className="font-semibold">Structural Inspection Warnings</div>
          <ul className="list-disc pl-5">
            {summary.warnings.map((w) => (
              <li key={w} className="font-mono">
                {w}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
          Column Profiles (Type Inference &amp; Sample Values)
        </h3>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <caption className="visually-hidden">Detected tabular column profiles</caption>
            <thead>
              <tr className="border-b border-slate-200 text-slate-500 uppercase">
                <th scope="col" className="py-1.5 pr-3 font-medium">#</th>
                <th scope="col" className="py-1.5 pr-3 font-medium">Header</th>
                <th scope="col" className="py-1.5 pr-3 font-medium">Inferred Type</th>
                <th scope="col" className="py-1.5 pr-3 font-medium">Non-Empty (Sample)</th>
                <th scope="col" className="py-1.5 font-medium">Sample Values</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {summary.column_profiles.map((col) => (
                <tr key={col.index}>
                  <td className="py-1.5 pr-3 font-mono tabular-nums text-slate-500">
                    {col.index + 1}
                  </td>
                  <td className="py-1.5 pr-3 font-mono font-medium text-slate-900">
                    {col.name}
                    {col.is_empty_header && (
                      <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-900">
                        empty
                      </span>
                    )}
                  </td>
                  <td className="py-1.5 pr-3 font-mono text-slate-700">{col.inferred_type}</td>
                  <td className="py-1.5 pr-3 font-mono tabular-nums text-slate-700">
                    {col.non_empty_in_sample} / {col.sampled_rows}
                  </td>
                  <td className="py-1.5 font-mono text-slate-600">
                    {col.sample_values.length > 0 ? col.sample_values.join(" | ") : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {summary.sample_rows.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
            First {summary.sample_rows.length} Data Rows (Raw Preview)
          </h3>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <caption className="visually-hidden">Sample tabular rows</caption>
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  {summary.header_names.map((h, i) => (
                    <th key={`${i}-${h}`} scope="col" className="py-1.5 pr-3 font-mono font-medium">
                      {h || `(col_${i + 1})`}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summary.sample_rows.map((row, rIdx) => (
                  <tr key={rIdx}>
                    {summary.header_names.map((_, cIdx) => (
                      <td key={cIdx} className="py-1.5 pr-3 font-mono text-slate-700">
                        {row[cIdx] ?? ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {summary.column_mismatch_samples.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-amber-900">
            Row Width Mismatch Samples
          </h3>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <caption className="visually-hidden">Rows whose column count differs from header</caption>
              <thead>
                <tr className="border-b border-amber-200 text-amber-900">
                  <th scope="col" className="py-1.5 pr-3 font-medium">Source Row</th>
                  <th scope="col" className="py-1.5 pr-3 font-medium">Expected</th>
                  <th scope="col" className="py-1.5 pr-3 font-medium">Actual</th>
                  <th scope="col" className="py-1.5 font-medium">Preview</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-amber-100">
                {summary.column_mismatch_samples.map((m) => (
                  <tr key={m.row_number}>
                    <td className="py-1.5 pr-3 font-mono tabular-nums">{m.row_number}</td>
                    <td className="py-1.5 pr-3 font-mono tabular-nums">{m.expected_columns}</td>
                    <td className="py-1.5 pr-3 font-mono tabular-nums">{m.actual_columns}</td>
                    <td className="py-1.5 font-mono text-slate-700">{m.raw_preview.join(" | ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function DocumentInspector({
  token,
  organizationId,
  documentId,
  summary,
}: {
  token: string;
  organizationId: string;
  documentId: string;
  summary: DocumentInspectionSummary;
}) {
  const [pagesData, setPagesData] = useState<DocumentPagesResponse | null>(null);
  const [selectedPageNum, setSelectedPageNum] = useState<number>(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function fetchPages() {
      setLoading(true);
      setError(null);
      try {
        const res = await getDocumentPages(token, organizationId, documentId);
        if (!cancelled) {
          setPagesData(res);
          setSelectedPageNum(res.pages[0]?.page_number ?? 1);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load extracted pages");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void fetchPages();
    return () => {
      cancelled = true;
    };
  }, [token, organizationId, documentId]);

  const activePage = pagesData?.pages.find((p) => p.page_number === selectedPageNum) ?? null;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Pages Inspected</div>
          <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-slate-900">
            {summary.pages_inspected} / {summary.page_count}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Characters Extracted</div>
          <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-slate-900">
            {summary.total_chars_extracted.toLocaleString()}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Tables Detected</div>
          <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-slate-900">
            {summary.total_tables_detected}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-xs text-slate-500">Methods Used</div>
          <div className="mt-1 font-mono text-xs font-semibold text-slate-900">
            {summary.extraction_methods.join(", ") || "—"}
          </div>
        </div>
      </div>

      {summary.warnings.length > 0 && (
        <div
          role="status"
          className="rounded border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 space-y-1"
        >
          <div className="font-semibold">Extraction Warnings</div>
          <ul className="list-disc pl-5">
            {summary.warnings.map((w) => (
              <li key={w} className="font-mono">
                {w}
              </li>
            ))}
          </ul>
        </div>
      )}

      {loading && <p className="text-xs text-slate-600">Loading extracted pages...</p>}
      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-2 text-xs text-rose-900">
          {error}
        </div>
      )}

      {pagesData && pagesData.pages.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Document pages">
            {pagesData.pages.map((p) => {
              const active = p.page_number === selectedPageNum;
              return (
                <button
                  key={p.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSelectedPageNum(p.page_number)}
                  className={`rounded border px-2.5 py-1 text-xs font-mono font-medium ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  Page {p.page_number}
                  {p.confidence === "low" ? " !" : ""}
                </button>
              );
            })}
          </div>

          {activePage && (
            <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <span>
                  Page <strong className="font-mono">{activePage.page_number}</strong> · Method:{" "}
                  <span className="font-mono">{activePage.extraction_method}</span> · Confidence:{" "}
                  <span className="font-mono">{activePage.confidence}</span>
                </span>
                <span className="font-mono tabular-nums">
                  {activePage.char_count} chars · {activePage.image_count} images ·{" "}
                  {activePage.tables_json.length} tables
                </span>
              </div>

              {activePage.warnings_json.length > 0 && (
                <p className="text-xs font-mono text-amber-800">
                  Warnings: {activePage.warnings_json.join(", ")}
                </p>
              )}

              <div>
                <h4 className="text-xs font-semibold text-slate-700">
                  Extracted Text (Untrusted Source Excerpt)
                </h4>
                <pre className="mt-1 max-h-72 overflow-y-auto whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 font-mono text-xs text-slate-800">
                  {activePage.extracted_text || "(No machine-readable text extracted on this page.)"}
                </pre>
              </div>

              {activePage.tables_json.length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold text-slate-700">
                    Detected Tables on Page {activePage.page_number}
                  </h4>
                  {activePage.tables_json.map((tbl) => (
                    <div key={tbl.table_index} className="overflow-x-auto rounded border border-slate-200 bg-white p-2">
                      <table className="w-full border-collapse text-left text-xs">
                        <caption className="visually-hidden">
                          Extracted table {tbl.table_index + 1} on page {activePage.page_number}
                        </caption>
                        {tbl.headers.length > 0 && (
                          <thead>
                            <tr className="border-b border-slate-200 text-slate-600">
                              {tbl.headers.map((h, i) => (
                                <th key={i} scope="col" className="py-1 pr-3 font-mono font-medium">
                                  {h || `col_${i + 1}`}
                                </th>
                              ))}
                            </tr>
                          </thead>
                        )}
                        <tbody className="divide-y divide-slate-100">
                          {tbl.rows.slice(0, 15).map((r, rIdx) => (
                            <tr key={rIdx}>
                              {r.map((cell, cIdx) => (
                                <td key={cIdx} className="py-1 pr-3 font-mono text-slate-800">
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function FileInspectionPanel({
  token,
  organizationId,
  file,
}: FileInspectionPanelProps) {
  const summary = file.inspection_summary;
  return (
    <section
      aria-labelledby="file-inspection-heading"
      className="rounded-md border border-slate-200 bg-white p-4 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <h2 id="file-inspection-heading" className="text-sm font-semibold text-slate-900">
            Screen 4 — File Inspection: {file.document.original_filename}
          </h2>
          <p className="mt-0.5 font-mono text-xs text-slate-500">
            SHA-256: {file.document.sha256}
          </p>
        </div>
        <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
          {file.processing_status}
        </span>
      </div>

      {!summary && (
        <p className="text-sm text-slate-600">
          This file has not been inspected yet. Run <strong>Inspect Batch Files</strong> above to
          extract headers, sample rows, or PDF/DOCX pages.
        </p>
      )}
      {summary?.kind === "error" && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
          Inspection failed: {summary.error}
        </div>
      )}
      {summary?.kind === "tabular" && <TabularInspector summary={summary} />}
      {summary?.kind === "document" && (
        <DocumentInspector
          token={token}
          organizationId={organizationId}
          documentId={file.document.id}
          summary={summary}
        />
      )}
    </section>
  );
}
