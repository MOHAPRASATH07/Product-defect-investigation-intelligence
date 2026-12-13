import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  getRecallCampaignDetail,
  listQualityRecords,
  listRecallCampaigns,
} from "../../services/api";
import type {
  QualityRecordsPageResponse,
  RecallCampaignDetail,
  RecallCampaignsPageResponse,
  Role,
} from "../../types/api";
import { RecordDetailPanel } from "./RecordDetailPanel";

interface QualityRecordsPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function QualityRecordsPage({
  token,
  organizationId,
  currentUserRole,
}: QualityRecordsPageProps) {
  const [viewMode, setViewMode] = useState<"records" | "recalls">("records");
  const [queryInput, setQueryInput] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [recordType, setRecordType] = useState("");
  const [dateStatus, setDateStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [recordsPage, setRecordsPage] = useState<QualityRecordsPageResponse | null>(null);
  const [selectedRecordId, setSelectedRecordId] = useState<string | null>(null);

  const [recallsPage, setRecallsPage] = useState<RecallCampaignsPageResponse | null>(null);
  const [selectedCampaign, setSelectedCampaign] = useState<RecallCampaignDetail | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (viewMode === "records") {
        const res = await listQualityRecords(token, organizationId, {
          q: appliedQuery || undefined,
          recordType: recordType || undefined,
          dateStatus: dateStatus || undefined,
          limit,
          offset,
        });
        setRecordsPage(res);
      } else {
        const res = await listRecallCampaigns(token, organizationId, {
          q: appliedQuery || undefined,
          limit,
          offset,
        });
        setRecallsPage(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load imported quality data");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId, viewMode, appliedQuery, recordType, dateStatus, offset]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    setSelectedRecordId(null);
    setSelectedCampaign(null);
    setOffset(0);
  }, [organizationId]);

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    setOffset(0);
    setAppliedQuery(queryInput.trim());
  }

  async function handleSelectCampaign(campaignId: string) {
    setError(null);
    try {
      const detail = await getRecallCampaignDetail(token, organizationId, campaignId);
      setSelectedCampaign(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load recall campaign detail");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            Quality Records &amp; Recall Campaigns Explorer
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Browse provenance-linked defect records, NHTSA investigations, complaints, and recall
            remedies without conflating OEMs with suppliers or remedies with factory CAPA.
          </p>
        </div>

        <div className="flex rounded border border-slate-300 bg-white p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => {
              setViewMode("records");
              setOffset(0);
            }}
            className={`rounded px-3 py-1.5 ${
              viewMode === "records" ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Quality Records
          </button>
          <button
            type="button"
            onClick={() => {
              setViewMode("recalls");
              setOffset(0);
            }}
            className={`rounded px-3 py-1.5 ${
              viewMode === "recalls" ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Recall Campaigns
          </button>
        </div>
      </div>

      {viewMode === "records" && recordsPage && (
        <div className="flex flex-wrap gap-2 text-xs">
          <span className="rounded border border-slate-200 bg-white px-2.5 py-1 font-mono">
            Total Matching: <strong>{recordsPage.total}</strong>
          </span>
          {Object.entries(recordsPage.counts_by_type).map(([rtype, cnt]) => (
            <span key={rtype} className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono">
              {rtype}: <strong>{cnt}</strong>
            </span>
          ))}
        </div>
      )}

      <form
        onSubmit={handleSearchSubmit}
        className="flex flex-wrap items-end gap-3 rounded-md border border-slate-200 bg-white p-4"
      >
        <div className="flex-1 min-w-[220px]">
          <label htmlFor="records-search-q" className="block text-xs font-medium text-slate-700">
            Keyword, Campaign (`CAMPNO`), Action ID, Part #, or Manufacturer
          </label>
          <input
            id="records-search-q"
            type="search"
            placeholder="e.g., 23V236000, PE22004, Kia, 83870-R0004, sliding door..."
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>

        {viewMode === "records" && (
          <>
            <div>
              <label htmlFor="records-type-filter" className="block text-xs font-medium text-slate-700">
                Record Type
              </label>
              <select
                id="records-type-filter"
                value={recordType}
                onChange={(e) => {
                  setRecordType(e.target.value);
                  setOffset(0);
                }}
                className="mt-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="">All Types</option>
                <option value="recall_item">recall_item</option>
                <option value="nhtsa_investigation">nhtsa_investigation</option>
                <option value="complaint">complaint</option>
                <option value="ncr">ncr</option>
              </select>
            </div>
            <div>
              <label htmlFor="records-date-filter" className="block text-xs font-medium text-slate-700">
                Date Status
              </label>
              <select
                id="records-date-filter"
                value={dateStatus}
                onChange={(e) => {
                  setDateStatus(e.target.value);
                  setOffset(0);
                }}
                className="mt-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="">All</option>
                <option value="valid">valid</option>
                <option value="inconsistent_date_range">inconsistent_date_range</option>
                <option value="missing_date">missing_date</option>
              </select>
            </div>
          </>
        )}

        <button
          type="submit"
          className="rounded bg-slate-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-slate-800"
        >
          Search
        </button>
      </form>

      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
          {error}
        </div>
      )}

      {viewMode === "records" ? (
        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
          {loading ? (
            <p className="text-sm text-slate-600">Loading quality records...</p>
          ) : !recordsPage || recordsPage.items.length === 0 ? (
            <p className="text-sm text-slate-600">
              No imported quality records match these filters in the current workspace. Switch to{" "}
              <strong>NHTSA Public Defect Demo</strong> in the Workspace selector or approve an
              import batch in <strong>Data Onboarding</strong>.
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="visually-hidden">Imported quality records</caption>
                  <thead>
                    <tr className="border-b border-slate-200 uppercase text-slate-500">
                      <th scope="col" className="py-2 pr-3 font-medium">Reference</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Type</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Filing Manufacturer</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Component / Part #</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Campaign</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Defect Summary</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Date</th>
                      <th scope="col" className="py-2 font-medium">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {recordsPage.items.map((item) => {
                      const active = selectedRecordId === item.id;
                      return (
                        <tr key={item.id} className={active ? "bg-slate-50" : ""}>
                          <td className="py-2 pr-3 font-mono font-semibold text-slate-900">
                            {item.external_reference ?? item.id.slice(0, 8)}
                          </td>
                          <td className="py-2 pr-3 font-mono text-slate-700">{item.record_type}</td>
                          <td className="py-2 pr-3 text-slate-800">
                            {item.manufacturer_name ?? "—"}
                          </td>
                          <td className="py-2 pr-3">
                            <div className="text-slate-800">{item.component_name ?? "—"}</div>
                            {item.part_number_raw && (
                              <div className="max-w-[160px] truncate font-mono text-[11px] text-slate-600">
                                {item.part_number_raw}
                                {item.is_anomalous_part_string ? " [!]" : ""}
                              </div>
                            )}
                          </td>
                          <td className="py-2 pr-3 font-mono">
                            {item.campno ?? "—"}
                            {item.date_range_warning && (
                              <span className="ml-1 rounded bg-amber-100 px-1 text-[10px] text-amber-950">
                                date!
                              </span>
                            )}
                          </td>
                          <td className="py-2 pr-3 max-w-[260px] text-slate-700">
                            {item.has_human_correction && (
                              <span className="mr-1 rounded bg-indigo-100 px-1 py-0.5 font-mono text-[10px] text-indigo-900">
                                edited
                              </span>
                            )}
                            {item.defect_description_preview ?? "—"}
                          </td>
                          <td className="py-2 pr-3 font-mono tabular-nums text-slate-600">
                            {item.incident_date ?? "—"}
                          </td>
                          <td className="py-2">
                            <button
                              type="button"
                              onClick={() => setSelectedRecordId(item.id)}
                              className={`rounded border px-2.5 py-1 text-xs font-medium ${
                                active
                                  ? "border-slate-900 bg-slate-900 text-white"
                                  : "border-slate-300 text-slate-700 hover:bg-slate-100"
                              }`}
                            >
                              Inspect
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex items-center justify-between pt-2 text-xs text-slate-600">
                <span>
                  Showing {offset + 1}–{Math.min(offset + limit, recordsPage.total)} of{" "}
                  {recordsPage.total}
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={offset === 0}
                    onClick={() => setOffset((o) => Math.max(0, o - limit))}
                    className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={offset + limit >= recordsPage.total}
                    onClick={() => setOffset((o) => o + limit)}
                    className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      ) : (
        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
          {loading ? (
            <p className="text-sm text-slate-600">Loading recall campaigns...</p>
          ) : !recallsPage || recallsPage.items.length === 0 ? (
            <p className="text-sm text-slate-600">No recall campaigns imported in this workspace.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <caption className="visually-hidden">Imported recall campaigns and remedies</caption>
                <thead>
                  <tr className="border-b border-slate-200 uppercase text-slate-500">
                    <th scope="col" className="py-2 pr-3 font-medium">CAMPNO</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Filing Manufacturer</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Affected Units</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Mfg Window</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Linked Rows</th>
                    <th scope="col" className="py-2 pr-3 font-medium">Public Remedy</th>
                    <th scope="col" className="py-2 font-medium">Open</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {recallsPage.items.map((c) => (
                    <tr key={c.id}>
                      <td className="py-2 pr-3 font-mono font-semibold">{c.campno}</td>
                      <td className="py-2 pr-3">{c.manufacturer_name ?? "—"}</td>
                      <td className="py-2 pr-3 font-mono tabular-nums">
                        {c.potential_units_affected?.toLocaleString() ?? "—"}
                      </td>
                      <td className="py-2 pr-3 font-mono">
                        {c.mfg_begin_date ?? "?"} → {c.mfg_end_date ?? "?"}
                        {c.date_range_warning && (
                          <span className="ml-1 rounded bg-amber-100 px-1 text-[10px] text-amber-950">
                            inverted
                          </span>
                        )}
                      </td>
                      <td className="py-2 pr-3 font-mono tabular-nums">{c.linked_records_count}</td>
                      <td className="py-2 pr-3 max-w-[260px] truncate text-slate-700">
                        {c.remedy_summary ?? "—"}
                      </td>
                      <td className="py-2">
                        <button
                          type="button"
                          onClick={() => void handleSelectCampaign(c.id)}
                          className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {selectedRecordId && viewMode === "records" && (
        <RecordDetailPanel
          token={token}
          organizationId={organizationId}
          currentUserRole={currentUserRole}
          recordId={selectedRecordId}
          onRecordUpdated={() => void loadData()}
        />
      )}

      {selectedCampaign && viewMode === "recalls" && (
        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-900">
            Campaign <span className="font-mono">{selectedCampaign.campaign.campno}</span> —{" "}
            {selectedCampaign.manufacturer?.name ?? "Unknown OEM"}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded border border-slate-200 bg-slate-50 p-3">
              <div className="font-semibold text-slate-800">Defect Summary</div>
              <p className="mt-1 whitespace-pre-wrap text-slate-700">
                {selectedCampaign.campaign.defect_summary ?? "—"}
              </p>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-3">
              <div className="font-semibold text-slate-800">
                Public Recall Remedy (Not Internal CAPA)
              </div>
              <p className="mt-1 whitespace-pre-wrap text-slate-700">
                {selectedCampaign.remedy?.remedy_summary ?? "Unknown / Not Present in Source"}
              </p>
            </div>
          </div>
          <div className="text-slate-600 font-mono">
            Upstream Supplier: {selectedCampaign.supplier_status} · Internal CAPA:{" "}
            {selectedCampaign.internal_capa_status} · Linked PDFs:{" "}
            {selectedCampaign.linked_documents.map((d) => d.original_filename).join(", ") || "None"}
          </div>
        </section>
      )}
    </div>
  );
}
