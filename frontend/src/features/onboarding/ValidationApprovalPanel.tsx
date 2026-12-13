import { useCallback, useEffect, useState } from "react";
import {
  approveImportBatch,
  downloadValidationCsv,
  getValidationIssues,
  retryImportBatch,
  reviewValidationIssue,
  validateImportBatch,
} from "../../services/api";
import type {
  ImportBatchDetail,
  Role,
  ValidationIssuesPageResponse,
} from "../../types/api";

interface ValidationApprovalPanelProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
  batch: ImportBatchDetail;
  onBatchUpdated: (updated: ImportBatchDetail) => void;
}

export function ValidationApprovalPanel({
  token,
  organizationId,
  currentUserRole,
  batch,
  onBatchUpdated,
}: ValidationApprovalPanelProps) {
  const isAdmin = currentUserRole === "org_admin";
  const isReviewer = currentUserRole === "org_admin" || currentUserRole === "quality_manager";
  const hasMapping = Boolean(batch.mapping_snapshot);
  const canValidate =
    isAdmin &&
    hasMapping &&
    batch.status !== "approved" &&
    batch.status !== "uploaded" &&
    batch.status !== "inspection_failed";

  const [issuesPage, setIssuesPage] = useState<ValidationIssuesPageResponse | null>(null);
  const [severityFilter, setSeverityFilter] = useState<string>("");
  const [ackWarnings, setAckWarnings] = useState(false);
  const [excludeErrors, setExcludeErrors] = useState(false);
  const [duplicatePolicy, setDuplicatePolicy] = useState<"upsert_by_key" | "skip_duplicates">(
    "upsert_by_key"
  );
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() =>
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${batch.id}-${Date.now()}`
  );
  const [validating, setValidating] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setIdempotencyKey(
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `${batch.id}-${Date.now()}`
    );
    setAckWarnings(false);
    setExcludeErrors(false);
  }, [batch.id]);

  const loadIssues = useCallback(async () => {
    if (!batch.validation_summary) {
      setIssuesPage(null);
      return;
    }
    try {
      const res = await getValidationIssues(token, organizationId, batch.id, {
        severity: severityFilter || undefined,
        limit: 50,
      });
      setIssuesPage(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load validation report");
    }
  }, [token, organizationId, batch.id, batch.validation_summary, severityFilter]);

  useEffect(() => {
    void loadIssues();
  }, [loadIssues]);

  async function handleValidate() {
    setValidating(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await validateImportBatch(token, organizationId, batch.id);
      onBatchUpdated(updated);
      setNotice(
        `Validation completed (${updated.validation_summary?.total_rows ?? 0} rows scanned, ` +
          `${updated.validation_summary?.error_rows ?? 0} errors, ` +
          `${updated.validation_summary?.warning_rows ?? 0} warnings).`
      );
      await loadIssues();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation run failed");
    } finally {
      setValidating(false);
    }
  }

  async function handleRetry() {
    setError(null);
    setNotice(null);
    try {
      const updated = await retryImportBatch(token, organizationId, batch.id);
      onBatchUpdated(updated);
      setNotice(`Batch reset cleanly to '${updated.status}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed");
    }
  }

  async function handleToggleReview(issueId: string, nextReviewed: boolean) {
    setError(null);
    try {
      await reviewValidationIssue(token, organizationId, batch.id, issueId, nextReviewed);
      await loadIssues();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update issue review state");
    }
  }

  async function handleDownloadCsv() {
    setError(null);
    try {
      await downloadValidationCsv(token, organizationId, batch.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV download failed");
    }
  }

  async function handleApprove() {
    setApproving(true);
    setError(null);
    setNotice(null);
    try {
      const res = await approveImportBatch(token, organizationId, batch.id, idempotencyKey, {
        acknowledge_warnings: ackWarnings,
        exclude_error_rows: excludeErrors,
        duplicate_policy: duplicatePolicy,
      });
      onBatchUpdated(res.batch);
      setNotice(
        res.already_approved
          ? "Idempotent retry confirmed: batch was already approved with zero duplicates created."
          : `Import approved & committed (${res.batch.approval_summary?.records_accepted ?? 0} accepted, ${res.batch.approval_summary?.records_excluded ?? 0} excluded).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import approval failed");
    } finally {
      setApproving(false);
    }
  }

  if (!hasMapping && !batch.validation_summary && !batch.approval_summary) {
    return null;
  }

  const vSum = batch.validation_summary;
  const aSum = batch.approval_summary;
  const hasErrors = (vSum?.error_rows ?? 0) > 0;
  const hasWarnings = (vSum?.warning_rows ?? 0) > 0;
  const readyForApprove =
    isAdmin &&
    (batch.status === "validated" || batch.status === "validation_failed") &&
    (!hasErrors || excludeErrors) &&
    (!hasWarnings || ackWarnings);

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="validation-report-heading"
        className="rounded-md border border-slate-200 bg-white p-4 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
          <div>
            <h2 id="validation-report-heading" className="text-sm font-semibold text-slate-900">
              Screen 6 — Deterministic Validation Report
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Raw source dates and anomalous part strings are never overwritten. Anomalies are
              classified as errors (blocking unless excluded) vs. warnings (preserved with audit).
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {canValidate && (
              <button
                type="button"
                disabled={validating}
                onClick={() => void handleValidate()}
                className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {validating ? "Validating Rows..." : "Run Validation"}
              </button>
            )}
            {isAdmin &&
              (batch.status === "validation_failed" || batch.status === "inspection_failed") && (
                <button
                  type="button"
                  onClick={() => void handleRetry()}
                  className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Retry Batch
                </button>
              )}
          </div>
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

        {vSum && (
          <>
            <div className="grid gap-3 sm:grid-cols-5">
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-xs text-slate-500">Total Rows</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums">
                  {vSum.total_rows}
                </div>
              </div>
              <div className="rounded border border-emerald-200 bg-emerald-50 p-3">
                <div className="text-xs text-emerald-800">Clean Valid Rows</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-emerald-950">
                  {vSum.valid_rows}
                </div>
              </div>
              <div className="rounded border border-amber-200 bg-amber-50 p-3">
                <div className="text-xs text-amber-900">Warning Rows</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-amber-950">
                  {vSum.warning_rows}
                </div>
              </div>
              <div className="rounded border border-rose-200 bg-rose-50 p-3">
                <div className="text-xs text-rose-900">Error Rows</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-rose-950">
                  {vSum.error_rows}
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-xs text-slate-500">Duplicate Candidates</div>
                <div className="mt-1 font-mono text-sm font-semibold tabular-nums">
                  {vSum.duplicate_candidates}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <label htmlFor="val-severity-filter" className="text-xs font-medium text-slate-700">
                  Filter Severity
                </label>
                <select
                  id="val-severity-filter"
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
                >
                  <option value="">All ({issuesPage?.total ?? 0})</option>
                  <option value="error">Errors Only</option>
                  <option value="warning">Warnings Only</option>
                </select>
              </div>
              <button
                type="button"
                onClick={() => void handleDownloadCsv()}
                className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Download Issues CSV
              </button>
            </div>

            {issuesPage && issuesPage.issues.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="visually-hidden">Validation errors and warnings</caption>
                  <thead>
                    <tr className="border-b border-slate-200 uppercase text-slate-500">
                      <th scope="col" className="py-2 pr-3 font-medium">Row</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Severity</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Issue Type</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Field</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Immutable Raw Value</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Message &amp; Excerpt</th>
                      <th scope="col" className="py-2 font-medium">Reviewed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {issuesPage.issues.map((issue) => (
                      <tr key={issue.id}>
                        <td className="py-2 pr-3 font-mono tabular-nums">{issue.source_row}</td>
                        <td className="py-2 pr-3">
                          <span
                            className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[11px] ${
                              issue.severity === "error"
                                ? "border-rose-200 bg-rose-50 text-rose-900"
                                : "border-amber-200 bg-amber-50 text-amber-900"
                            }`}
                          >
                            {issue.severity}
                          </span>
                        </td>
                        <td className="py-2 pr-3 font-mono text-slate-800">{issue.issue_type}</td>
                        <td className="py-2 pr-3 font-mono text-slate-700">{issue.field_name}</td>
                        <td className="py-2 pr-3 max-w-[180px] truncate font-mono text-slate-700">
                          {issue.raw_value || "—"}
                        </td>
                        <td className="py-2 pr-3 text-slate-700">
                          <div>{issue.message}</div>
                          {issue.evidence_excerpt && (
                            <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                              Excerpt: {issue.evidence_excerpt.slice(0, 120)}
                            </div>
                          )}
                        </td>
                        <td className="py-2">
                          <input
                            type="checkbox"
                            aria-label={`Mark row ${issue.source_row} issue reviewed`}
                            checked={issue.human_reviewed}
                            disabled={!isReviewer}
                            onChange={(e) => void handleToggleReview(issue.id, e.target.checked)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      {vSum && (
        <section
          aria-labelledby="import-approval-heading"
          className="rounded-md border border-slate-200 bg-white p-4 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div>
              <h2 id="import-approval-heading" className="text-sm font-semibold text-slate-900">
                Screen 7 — Idempotent Import Approval &amp; Job History
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Approval commits provenance-linked records in a single database transaction guarded
                by an Idempotency-Key.
              </p>
            </div>
            {aSum && (
              <span className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 font-mono text-xs text-emerald-900">
                approved · {aSum.records_accepted} accepted / {aSum.records_excluded} excluded
              </span>
            )}
          </div>

          {aSum ? (
            <div className="grid gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-slate-500">Records Accepted</div>
                <div className="mt-1 font-mono text-sm font-semibold">{aSum.records_accepted}</div>
              </div>
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-slate-500">Records Excluded</div>
                <div className="mt-1 font-mono text-sm font-semibold">{aSum.records_excluded}</div>
              </div>
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-slate-500">Manufacturers / Parts</div>
                <div className="mt-1 font-mono text-sm font-semibold">
                  {aSum.manufacturers_created} / {aSum.parts_created}
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-slate-50 p-3">
                <div className="text-slate-500">Recall Campaigns Linked</div>
                <div className="mt-1 font-mono text-sm font-semibold">
                  {aSum.recall_campaigns_linked}
                </div>
              </div>
            </div>
          ) : (
            isAdmin && (
              <div className="space-y-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="dup-policy" className="block font-medium text-slate-700">
                      Duplicate Handling Policy
                    </label>
                    <select
                      id="dup-policy"
                      value={duplicatePolicy}
                      onChange={(e) =>
                        setDuplicatePolicy(
                          e.target.value as "upsert_by_key" | "skip_duplicates"
                        )
                      }
                      className="mt-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    >
                      <option value="upsert_by_key">
                        Preserve row provenance &amp; deduplicate master entities
                      </option>
                      <option value="skip_duplicates">
                        Skip duplicate source_record_id rows within batch
                      </option>
                    </select>
                  </div>
                  <div>
                    <div className="font-medium text-slate-700">Idempotency-Key</div>
                    <div className="mt-1 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-[11px] text-slate-700">
                      {idempotencyKey}
                    </div>
                  </div>
                </div>

                {hasWarnings && (
                  <label className="flex items-center gap-2 text-amber-950">
                    <input
                      type="checkbox"
                      checked={ackWarnings}
                      onChange={(e) => setAckWarnings(e.target.checked)}
                    />
                    <span>
                      Acknowledge {vSum.warning_rows} warning row(s) (preserve anomalies without
                      silently altering source data)
                    </span>
                  </label>
                )}

                {hasErrors && (
                  <label className="flex items-center gap-2 text-rose-950">
                    <input
                      type="checkbox"
                      checked={excludeErrors}
                      onChange={(e) => setExcludeErrors(e.target.checked)}
                    />
                    <span>
                      Explicitly exclude {vSum.error_rows} error row(s) from import (cannot import
                      invalid rows)
                    </span>
                  </label>
                )}

                <button
                  type="button"
                  disabled={!readyForApprove || approving}
                  onClick={() => void handleApprove()}
                  className="rounded bg-emerald-700 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  {approving ? "Approving & Importing..." : "Approve & Commit Import"}
                </button>
              </div>
            )
          )}

          {batch.jobs.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                Processing Jobs History
              </h3>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="visually-hidden">Batch processing jobs history</caption>
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500 uppercase">
                      <th scope="col" className="py-1.5 pr-3 font-medium">Step</th>
                      <th scope="col" className="py-1.5 pr-3 font-medium">Status</th>
                      <th scope="col" className="py-1.5 pr-3 font-medium">Attempts</th>
                      <th scope="col" className="py-1.5 font-medium">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {batch.jobs.map((j) => (
                      <tr key={j.id}>
                        <td className="py-1.5 pr-3 font-mono font-medium">{j.job_type}</td>
                        <td className="py-1.5 pr-3 font-mono">{j.status}</td>
                        <td className="py-1.5 pr-3 font-mono tabular-nums">{j.attempts}</td>
                        <td className="py-1.5 font-mono text-slate-600">{j.error_detail || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
