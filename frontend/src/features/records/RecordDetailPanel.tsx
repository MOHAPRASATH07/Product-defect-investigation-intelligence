import { type FormEvent, useEffect, useState } from "react";
import {
  downloadDocumentBlob,
  getDocumentPages,
  getQualityRecordDetail,
  updateQualityRecord,
} from "../../services/api";
import type {
  DocumentPagesResponse,
  QualityRecordDetail,
  Role,
} from "../../types/api";

interface RecordDetailPanelProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
  recordId: string;
  onRecordUpdated: () => void;
}

export function RecordDetailPanel({
  token,
  organizationId,
  currentUserRole,
  recordId,
  onRecordUpdated,
}: RecordDetailPanelProps) {
  const canEdit =
    currentUserRole === "org_admin" ||
    currentUserRole === "quality_manager" ||
    currentUserRole === "quality_engineer";

  const [detail, setDetail] = useState<QualityRecordDetail | null>(null);
  const [correctedText, setCorrectedText] = useState("");
  const [statusVal, setStatusVal] = useState("imported");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [activeDocPages, setActiveDocPages] = useState<DocumentPagesResponse | null>(null);
  const [loadingDoc, setLoadingDoc] = useState(false);
  const [showRawPayload, setShowRawPayload] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      setNotice(null);
      setActiveDocPages(null);
      try {
        const res = await getQualityRecordDetail(token, organizationId, recordId);
        if (!cancelled) {
          setDetail(res);
          setCorrectedText(res.corrected_description ?? "");
          setStatusVal(res.status);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load quality record detail");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [token, organizationId, recordId]);

  async function handleSaveCorrection(e: FormEvent) {
    e.preventDefault();
    if (!canEdit || !detail) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateQualityRecord(token, organizationId, detail.id, {
        corrected_description: correctedText,
        status: statusVal,
      });
      setDetail(updated);
      setCorrectedText(updated.corrected_description ?? "");
      setStatusVal(updated.status);
      setNotice(
        "Human correction saved cleanly. Original imported source value remains untouched."
      );
      onRecordUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save human correction");
    } finally {
      setSaving(false);
    }
  }

  async function handleInspectLinkedPdf(docId: string) {
    setLoadingDoc(true);
    setError(null);
    try {
      const pages = await getDocumentPages(token, organizationId, docId);
      setActiveDocPages(pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load document pages");
    } finally {
      setLoadingDoc(false);
    }
  }

  if (loading) {
    return (
      <section className="rounded-md border border-slate-200 bg-white p-4">
        <p className="text-sm text-slate-600">Loading record provenance and evidence...</p>
      </section>
    );
  }

  if (!detail) {
    return (
      <section className="rounded-md border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900">
        {error ?? "Quality record unavailable."}
      </section>
    );
  }

  return (
    <section
      aria-labelledby="record-detail-heading"
      className="rounded-md border border-slate-200 bg-white p-4 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
        <div>
          <h2 id="record-detail-heading" className="text-sm font-semibold text-slate-900">
            Screen 9 — Quality Record Detail:{" "}
            <span className="font-mono">{detail.external_reference ?? detail.id.slice(0, 8)}</span>
          </h2>
          <p className="mt-0.5 font-mono text-xs text-slate-600">
            Type: {detail.record_type} · Date: {detail.incident_date ?? "Unknown"} (
            {detail.date_status}) · Source Row: #{detail.provenance.source_row}
          </p>
        </div>
        <span className="rounded border border-slate-200 bg-slate-100 px-2.5 py-0.5 font-mono text-xs text-slate-800">
          {detail.status}
        </span>
      </div>

      {notice && (
        <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
          {error}
        </div>
      )}

      {/* Separated Entities & Honest Boundaries */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500">Filing Manufacturer (OEM)</div>
          <div className="mt-1 font-semibold text-slate-900">
            {detail.manufacturer?.name ?? "Unknown / Not Present in Source"}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500">Upstream Component Supplier</div>
          <div className="mt-1 font-mono text-slate-700">{detail.supplier_status}</div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500">Component &amp; Part Number</div>
          <div className="mt-1 font-semibold text-slate-900">
            {detail.component?.name ?? "Unknown"}
          </div>
          <div className="mt-0.5 font-mono text-[11px] text-slate-700">
            {detail.part?.part_number_raw ?? "No part number in source"}
            {detail.part?.is_anomalous_part_string && (
              <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-950">
                prose/anomalous
              </span>
            )}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500">Internal Factory CAPA / Verification</div>
          <div className="mt-1 font-mono text-slate-700">{detail.internal_capa_status}</div>
        </div>
      </div>

      {/* Imported Source Value vs Human-Corrected Value */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-800">
              Imported Source Description
            </span>
            <span className="rounded border border-slate-300 bg-white px-2 py-0.5 font-mono text-[10px] text-slate-700">
              IMMUTABLE SOURCE
            </span>
          </div>
          <p className="whitespace-pre-wrap text-xs text-slate-800 leading-relaxed">
            {detail.defect_description ?? "(Not present in mapped source column; inspect raw_payload below.)"}
          </p>
        </div>

        <form onSubmit={handleSaveCorrection} className="rounded border border-slate-200 bg-white p-3 space-y-3">
          <div className="flex items-center justify-between">
            <label htmlFor="human-corrected-desc" className="text-xs font-semibold text-slate-800">
              Human-Corrected / Annotated Description
            </label>
            <span className="rounded border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-[10px] text-indigo-900">
              USER-CORRECTED LAYER
            </span>
          </div>
          <textarea
            id="human-corrected-desc"
            rows={4}
            disabled={!canEdit}
            value={correctedText}
            onChange={(e) => setCorrectedText(e.target.value)}
            placeholder="Optional engineer clarification or normalized summary (never overwrites imported text)..."
            className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <label htmlFor="record-status-select" className="text-xs font-medium text-slate-700">
                Status
              </label>
              <select
                id="record-status-select"
                disabled={!canEdit}
                value={statusVal}
                onChange={(e) => setStatusVal(e.target.value)}
                className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
              >
                <option value="imported">imported</option>
                <option value="under_review">under_review</option>
                <option value="verified">verified</option>
                <option value="closed">closed</option>
              </select>
            </div>
            {canEdit && (
              <button
                type="submit"
                disabled={saving}
                className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {saving ? "Saving..." : "Save Annotation"}
              </button>
            )}
          </div>
        </form>
      </div>

      {/* Linked Recall Campaign & Public Remedy (Strictly Not Factory CAPA) */}
      {detail.recall_campaign && (
        <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-semibold text-slate-900">
              Linked Public Recall Campaign:{" "}
              <span className="font-mono">{detail.recall_campaign.campno}</span>
              {detail.recall_campaign.mfg_campno
                ? ` (${detail.recall_campaign.mfg_campno})`
                : ""}
            </div>
            <div className="flex flex-wrap gap-2 font-mono text-[11px]">
              {detail.recall_campaign.date_range_warning && (
                <span className="rounded border border-amber-300 bg-amber-100 px-2 py-0.5 text-amber-950">
                  BGMAN &gt; ENDMAN warning
                </span>
              )}
              <span className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-700">
                Affected: {detail.recall_campaign.potential_units_affected?.toLocaleString() ?? "Unknown"}
              </span>
            </div>
          </div>
          {detail.recall_remedy && (
            <div className="rounded border border-slate-200 bg-white p-2.5 space-y-1">
              <div className="font-semibold text-slate-800">
                Public Recall Remedy (NHTSA CORRECTIVE_ACTION — Not Internal CAPA)
              </div>
              <p className="text-slate-700 whitespace-pre-wrap">
                {detail.recall_remedy.remedy_summary}
              </p>
            </div>
          )}
        </div>
      )}

      {/* Linked Source PDFs */}
      <div className="space-y-2 text-xs">
        <h3 className="font-semibold uppercase tracking-wide text-slate-700">
          Linked Source Documents &amp; Part 573 PDFs ({detail.linked_documents.length})
        </h3>
        {detail.linked_documents.length === 0 ? (
          <p className="text-slate-600">
            No matching PDF/DOCX documents found in this workspace for this campaign.
          </p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {detail.linked_documents.map((doc) => (
              <div
                key={doc.id}
                className="flex items-center gap-2 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5"
              >
                <span className="font-mono font-medium text-slate-900">
                  {doc.original_filename}
                </span>
                <button
                  type="button"
                  onClick={() => void handleInspectLinkedPdf(doc.id)}
                  className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                >
                  View Pages
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void downloadDocumentBlob(token, organizationId, doc.id, doc.original_filename)
                  }
                  className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                >
                  Download
                </button>
              </div>
            ))}
          </div>
        )}

        {loadingDoc && <p className="text-slate-600">Loading extracted PDF pages...</p>}
        {activeDocPages && (
          <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-mono font-semibold text-slate-900">
                {activeDocPages.document.original_filename} ({activeDocPages.total_pages} pages)
              </span>
              <button
                type="button"
                onClick={() => setActiveDocPages(null)}
                className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px]"
              >
                Close Preview
              </button>
            </div>
            <div className="max-h-72 overflow-y-auto space-y-2">
              {activeDocPages.pages.map((p) => (
                <div key={p.id} className="rounded border border-slate-200 bg-white p-2.5">
                  <div className="mb-1 font-mono text-[11px] text-slate-500">
                    Page {p.page_number} · {p.extraction_method} · {p.char_count} chars
                  </div>
                  <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-800">
                    {p.extracted_text}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Import Provenance & Raw Payload */}
      <div className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="font-semibold text-slate-800">Import Provenance:</span>{" "}
            <span className="font-mono">{detail.provenance.original_filename}</span> · Row{" "}
            <span className="font-mono">#{detail.provenance.source_row}</span> · SHA-256:{" "}
            <span className="font-mono">{detail.provenance.document_sha256.slice(0, 16)}...</span>
          </div>
          <button
            type="button"
            onClick={() => setShowRawPayload((v) => !v)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
          >
            {showRawPayload ? "Hide Raw Source Columns" : "Show All Raw Source Columns"}
          </button>
        </div>

        {showRawPayload && (
          <div className="max-h-64 overflow-y-auto rounded border border-slate-200 bg-white p-2">
            <table className="w-full border-collapse text-left text-[11px]">
              <caption className="visually-hidden">Immutable raw source columns</caption>
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th scope="col" className="py-1 pr-3 font-medium">Source Column</th>
                  <th scope="col" className="py-1 font-medium">Raw Value</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(detail.provenance.raw_payload).map(([k, v]) => (
                  <tr key={k}>
                    <td className="py-1 pr-3 font-mono font-medium text-slate-800">{k}</td>
                    <td className="py-1 font-mono text-slate-700">{String(v ?? "") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {detail.edit_history.length > 0 && (
        <div className="space-y-1.5 text-xs">
          <h3 className="font-semibold uppercase tracking-wide text-slate-700">Edit History</h3>
          <ul className="space-y-1">
            {detail.edit_history.map((ev) => (
              <li key={ev.id} className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[11px]">
                {new Date(ev.created_at).toLocaleString()} · {ev.event_type} ·{" "}
                {JSON.stringify(ev.details_json)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
