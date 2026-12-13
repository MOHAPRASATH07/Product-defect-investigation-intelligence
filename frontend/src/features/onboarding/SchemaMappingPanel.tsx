import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  confirmBatchMapping,
  getMappingSuggestions,
  listCanonicalFields,
  listMappingTemplates,
} from "../../services/api";
import type {
  CanonicalFieldDef,
  ImportBatchDetail,
  MappingSuggestionsResponse,
  MappingTemplateResponse,
  Role,
} from "../../types/api";

interface SchemaMappingPanelProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
  batch: ImportBatchDetail;
  onMappingConfirmed: (updated: ImportBatchDetail, template: MappingTemplateResponse | null) => void;
}

interface RowDraft {
  source_column: string;
  inferred_type: string;
  sample_values: string[];
  confidence: string;
  reason: string;
  is_ambiguous: boolean;
  action: "map" | "ignore";
  canonical_field: string;
  ignore_reason: string;
  confirmed_by_human: boolean;
}

function confidenceBadgeClass(confidence: string): string {
  if (confidence === "high") {
    return "border-emerald-200 bg-emerald-50 text-emerald-900";
  }
  if (confidence === "medium" || confidence === "low") {
    return "border-amber-300 bg-amber-50 text-amber-950";
  }
  return "border-rose-200 bg-rose-50 text-rose-900";
}

export function SchemaMappingPanel({
  token,
  organizationId,
  currentUserRole,
  batch,
  onMappingConfirmed,
}: SchemaMappingPanelProps) {
  const isAdmin = currentUserRole === "org_admin";
  const isApproved = batch.status === "approved";

  const [canonicalFields, setCanonicalFields] = useState<CanonicalFieldDef[]>([]);
  const [templates, setTemplates] = useState<MappingTemplateResponse[]>([]);
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>(
    batch.mapping_template_id ?? ""
  );
  const [suggestionsData, setSuggestionsData] = useState<MappingSuggestionsResponse | null>(null);
  const [drafts, setDrafts] = useState<RowDraft[]>([]);
  const [preserveUnmapped, setPreserveUnmapped] = useState(true);
  const [saveTemplateName, setSaveTemplateName] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const hasInspectedTabular = batch.files.some(
    (f) => f.inspection_summary?.kind === "tabular" && f.processing_status === "inspected"
  );

  const buildDraftsFromSuggestions = useCallback(
    (res: MappingSuggestionsResponse): RowDraft[] => {
      const snapshotByCol = new Map(
        (batch.mapping_snapshot?.columns ?? []).map((c) => [c.source_column, c])
      );
      const seen = new Set<string>();
      const out: RowDraft[] = [];
      for (const file of res.tabular_files) {
        for (const s of file.suggestions) {
          if (seen.has(s.source_column)) continue;
          seen.add(s.source_column);
          const existing = snapshotByCol.get(s.source_column);
          out.push({
            source_column: s.source_column,
            inferred_type: s.inferred_type,
            sample_values: s.sample_values,
            confidence: s.confidence,
            reason: s.reason,
            is_ambiguous: s.is_ambiguous,
            action: existing ? existing.action : s.suggested_action,
            canonical_field: existing
              ? (existing.canonical_field ?? "")
              : (s.suggested_field ?? ""),
            ignore_reason: existing ? (existing.ignore_reason ?? "") : "",
            confirmed_by_human: existing ? existing.confirmed_by_human : false,
          });
        }
      }
      return out;
    },
    [batch.mapping_snapshot]
  );

  const loadSuggestions = useCallback(
    async (templateId?: string) => {
      if (!isAdmin || !hasInspectedTabular) return;
      setLoading(true);
      setError(null);
      try {
        const [fieldsRes, tplsRes, suggRes] = await Promise.all([
          listCanonicalFields(token, organizationId),
          listMappingTemplates(token, organizationId),
          getMappingSuggestions(token, organizationId, batch.id, templateId || undefined),
        ]);
        setCanonicalFields(fieldsRes);
        setTemplates(tplsRes);
        setSuggestionsData(suggRes);
        setDrafts(buildDraftsFromSuggestions(suggRes));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load mapping suggestions");
      } finally {
        setLoading(false);
      }
    },
    [token, organizationId, batch.id, isAdmin, hasInspectedTabular, buildDraftsFromSuggestions]
  );

  useEffect(() => {
    void loadSuggestions(batch.mapping_template_id ?? undefined);
  }, [batch.id, batch.status, batch.mapping_template_id, loadSuggestions]);

  const validationIssues = useMemo(() => {
    const issues: string[] = [];
    const targetCounts = new Map<string, number>();

    for (const d of drafts) {
      if (!d.confirmed_by_human) {
        issues.push(`Column '${d.source_column}' has not been confirmed by human review.`);
      }
      if (d.action === "map") {
        if (!d.canonical_field) {
          issues.push(`Select a canonical field or Ignore with reason for '${d.source_column}'.`);
        } else {
          targetCounts.set(d.canonical_field, (targetCounts.get(d.canonical_field) ?? 0) + 1);
        }
      } else if (d.ignore_reason.trim().length < 3) {
        issues.push(`Provide an explicit ignore reason (>= 3 chars) for '${d.source_column}'.`);
      }
    }

    for (const [target, count] of targetCounts.entries()) {
      if (count > 1) {
        issues.push(`Canonical target '${target}' is selected ${count} times.`);
      }
    }
    return issues;
  }, [drafts]);

  function updateDraft(col: string, patch: Partial<RowDraft>) {
    setDrafts((prev) => prev.map((d) => (d.source_column === col ? { ...d, ...patch } : d)));
  }

  function confirmHighConfidenceRows() {
    setDrafts((prev) =>
      prev.map((d) =>
        !d.is_ambiguous && d.confidence === "high" && d.canonical_field
          ? { ...d, confirmed_by_human: true }
          : d
      )
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!isAdmin || isApproved || validationIssues.length > 0) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const res = await confirmBatchMapping(token, organizationId, batch.id, {
        preserve_unmapped_in_raw_payload: preserveUnmapped,
        save_as_template_name: saveTemplateName.trim() || null,
        columns: drafts.map((d) => ({
          source_column: d.source_column,
          action: d.action,
          canonical_field: d.action === "map" ? d.canonical_field : null,
          ignore_reason: d.action === "ignore" ? d.ignore_reason.trim() : null,
          confirmed_by_human: d.confirmed_by_human,
        })),
      });
      setNotice(
        res.template
          ? `Mapping confirmed & saved as template '${res.template.name}' v${res.template.version}.`
          : `Mapping confirmed for batch ${res.batch.id.slice(0, 8)}.`
      );
      setSaveTemplateName("");
      onMappingConfirmed(res.batch, res.template);
      const tpls = await listMappingTemplates(token, organizationId);
      setTemplates(tpls);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save confirmed mapping");
    } finally {
      setSaving(false);
    }
  }

  if (!hasInspectedTabular) {
    return null;
  }

  return (
    <section
      aria-labelledby="schema-mapping-heading"
      className="rounded-md border border-slate-200 bg-white p-4 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <h2 id="schema-mapping-heading" className="text-sm font-semibold text-slate-900">
            Screen 5 — Configurable Schema Mapping ({batch.source_domain})
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">
            Suggestions never auto-approve. Ambiguous or unmatched fields require explicit human
            selection; ignored columns require a written reason.
          </p>
        </div>
        {batch.mapping_confirmed_at && (
          <span className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-xs text-emerald-900">
            mapped · {new Date(batch.mapping_confirmed_at).toLocaleString()}
          </span>
        )}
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

      {!isAdmin ? (
        batch.mapping_snapshot ? (
          <div className="text-xs text-slate-700">
            Confirmed mapping snapshot ({batch.mapping_snapshot.columns.length} columns; preserve
            unmapped in <span className="font-mono">raw_payload</span>:{" "}
            <span className="font-mono">
              {String(batch.mapping_snapshot.preserve_unmapped_in_raw_payload)}
            </span>
            ). Only <span className="font-mono">org_admin</span> users can modify schema mappings.
          </div>
        ) : (
          <p className="text-xs text-slate-600">
            Awaiting <span className="font-mono">org_admin</span> schema mapping confirmation.
          </p>
        )
      ) : loading ? (
        <p className="text-xs text-slate-600">Generating deterministic mapping suggestions...</p>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3 rounded border border-slate-200 bg-slate-50 p-3">
            <div className="flex flex-wrap items-end gap-2">
              <div>
                <label htmlFor="mapping-template-select" className="block text-xs font-medium text-slate-700">
                  Load Versioned Mapping Template
                </label>
                <select
                  id="mapping-template-select"
                  value={selectedTemplateId}
                  onChange={(e) => setSelectedTemplateId(e.target.value)}
                  className="mt-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">-- Deterministic Aliases Only --</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} (v{t.version} · {t.source_domain})
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                onClick={() => void loadSuggestions(selectedTemplateId || undefined)}
                className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Apply Template
              </button>
            </div>

            <button
              type="button"
              onClick={confirmHighConfidenceRows}
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              Confirm Exact High-Confidence Matches
            </button>
          </div>

          {suggestionsData && suggestionsData.non_tabular_files_count > 0 && (
            <p className="text-xs text-slate-600">
              Note: {suggestionsData.non_tabular_files_count} PDF/DOCX document(s) in this batch
              retain page-level provenance and do not require tabular column mapping.
            </p>
          )}

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <caption className="visually-hidden">Source columns to canonical schema mapping</caption>
              <thead>
                <tr className="border-b border-slate-200 uppercase text-slate-500">
                  <th scope="col" className="py-2 pr-3 font-medium">Source Column</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Type &amp; Samples</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Suggestion Rationale</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Decision</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Target Canonical Field / Reason</th>
                  <th scope="col" className="py-2 font-medium">Human Confirm</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {drafts.map((row) => (
                  <tr key={row.source_column} className={row.is_ambiguous ? "bg-amber-50/40" : ""}>
                    <td className="py-2 pr-3 align-top font-mono font-semibold text-slate-900">
                      {row.source_column}
                    </td>
                    <td className="py-2 pr-3 align-top">
                      <div className="font-mono text-slate-700">{row.inferred_type}</div>
                      <div className="mt-0.5 max-w-[180px] truncate font-mono text-[11px] text-slate-500">
                        {row.sample_values.slice(0, 2).join(" | ") || "—"}
                      </div>
                    </td>
                    <td className="py-2 pr-3 align-top">
                      <span
                        className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[11px] ${confidenceBadgeClass(
                          row.confidence
                        )}`}
                      >
                        {row.confidence}
                        {row.is_ambiguous ? " · review" : ""}
                      </span>
                      <div className="mt-1 max-w-[240px] text-[11px] text-slate-600">
                        {row.reason}
                      </div>
                    </td>
                    <td className="py-2 pr-3 align-top">
                      <select
                        aria-label={`Action for ${row.source_column}`}
                        value={row.action}
                        disabled={isApproved}
                        onChange={(e) =>
                          updateDraft(row.source_column, {
                            action: e.target.value as "map" | "ignore",
                            confirmed_by_human: false,
                          })
                        }
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                      >
                        <option value="map">Map</option>
                        <option value="ignore">Ignore</option>
                      </select>
                    </td>
                    <td className="py-2 pr-3 align-top">
                      {row.action === "map" ? (
                        <select
                          aria-label={`Target canonical field for ${row.source_column}`}
                          value={row.canonical_field}
                          disabled={isApproved}
                          onChange={(e) =>
                            updateDraft(row.source_column, {
                              canonical_field: e.target.value,
                              confirmed_by_human: false,
                            })
                          }
                          className="w-full min-w-[210px] rounded border border-slate-300 bg-white px-2 py-1 font-mono text-xs"
                        >
                          <option value="">-- Select Canonical Field --</option>
                          {canonicalFields.map((cf) => (
                            <option key={cf.name} value={cf.name}>
                              [{cf.group}] {cf.name} — {cf.label}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          type="text"
                          aria-label={`Ignore reason for ${row.source_column}`}
                          placeholder="Required reason for ignoring..."
                          value={row.ignore_reason}
                          disabled={isApproved}
                          onChange={(e) =>
                            updateDraft(row.source_column, {
                              ignore_reason: e.target.value,
                              confirmed_by_human: false,
                            })
                          }
                          className="w-full min-w-[210px] rounded border border-slate-300 px-2 py-1 text-xs"
                        />
                      )}
                    </td>
                    <td className="py-2 align-top">
                      <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
                        <input
                          type="checkbox"
                          checked={row.confirmed_by_human}
                          disabled={isApproved}
                          onChange={(e) =>
                            updateDraft(row.source_column, {
                              confirmed_by_human: e.target.checked,
                            })
                          }
                        />
                        <span>Confirmed</span>
                      </label>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid gap-4 border-t border-slate-100 pt-3 sm:grid-cols-2">
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={preserveUnmapped}
                disabled={isApproved}
                onChange={(e) => setPreserveUnmapped(e.target.checked)}
              />
              <span>
                Preserve unmapped/ignored source columns in immutable{" "}
                <span className="font-mono">raw_payload</span> JSONB
              </span>
            </label>

            <div>
              <label htmlFor="save-template-name" className="block text-xs font-medium text-slate-700">
                Save as Versioned Template (optional — auto-increments version)
              </label>
              <input
                id="save-template-name"
                type="text"
                placeholder="e.g., NHTSA RCL Standard"
                value={saveTemplateName}
                disabled={isApproved}
                onChange={(e) => setSaveTemplateName(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          {validationIssues.length > 0 && (
            <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
              <div className="font-semibold">
                {validationIssues.length} item(s) require explicit human review before saving:
              </div>
              <ul className="mt-1 list-disc pl-5">
                {validationIssues.slice(0, 4).map((msg) => (
                  <li key={msg}>{msg}</li>
                ))}
              </ul>
            </div>
          )}

          <button
            type="submit"
            disabled={isApproved || saving || validationIssues.length > 0}
            className="rounded bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {saving ? "Saving Confirmed Mapping..." : "Confirm & Save Mapping"}
          </button>
        </form>
      )}
    </section>
  );
}
