import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  downloadDocumentBlob,
  getImportBatch,
  inspectImportBatch,
  listImportBatches,
  removeUploadedFile,
  uploadOnboardingFile,
} from "../../services/api";
import type { ImportBatchDetail, ImportBatchSummary, Role } from "../../types/api";
import { FileInspectionPanel } from "./FileInspectionPanel";
import { SchemaMappingPanel } from "./SchemaMappingPanel";
import { ValidationApprovalPanel } from "./ValidationApprovalPanel";

interface UploadPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function UploadPage({ token, organizationId, currentUserRole }: UploadPageProps) {
  const [batches, setBatches] = useState<ImportBatchSummary[]>([]);
  const [selectedBatch, setSelectedBatch] = useState<ImportBatchDetail | null>(null);
  const [selectedFileId, setSelectedFileId] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [sourceDomain, setSourceDomain] = useState("nhtsa");
  const [sourceUrl, setSourceUrl] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [inspecting, setInspecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const isAdmin = currentUserRole === "org_admin";

  const loadBatches = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await listImportBatches(token, organizationId);
      setBatches(list);
      if (list.length > 0) {
        const detail = await getImportBatch(token, organizationId, list[0].id);
        setSelectedBatch(detail);
        setSelectedFileId(detail.files[0]?.id ?? null);
      } else {
        setSelectedBatch(null);
        setSelectedFileId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load import batches");
    } finally {
      setLoading(false);
    }
  }, [token, organizationId]);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  async function handleSelectBatch(batchId: string) {
    setError(null);
    try {
      const detail = await getImportBatch(token, organizationId, batchId);
      setSelectedBatch(detail);
      setSelectedFileId(detail.files[0]?.id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inspect batch");
    }
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!selectedFile || !isAdmin) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await uploadOnboardingFile(token, organizationId, {
        file: selectedFile,
        sourceDomain,
        sourceUrl: sourceUrl.trim() || undefined,
      });
      setSelectedBatch(res.batch);
      setSelectedFileId(res.uploaded_file.id);
      setSelectedFile(null);
      setSourceUrl("");
      setNotice(
        `Stored ${res.uploaded_file.document.original_filename} privately (SHA-256: ${res.uploaded_file.document.sha256.slice(0, 12)}...).`
      );
      const list = await listImportBatches(token, organizationId);
      setBatches(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleInspectBatch(batchId: string) {
    setInspecting(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await inspectImportBatch(token, organizationId, batchId);
      setSelectedBatch(updated);
      setSelectedFileId((prev) =>
        updated.files.some((f) => f.id === prev) ? prev : (updated.files[0]?.id ?? null)
      );
      setNotice(`Inspection completed for batch ${updated.id.slice(0, 8)} (status: ${updated.status}).`);
      const list = await listImportBatches(token, organizationId);
      setBatches(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Batch inspection failed");
    } finally {
      setInspecting(false);
    }
  }

  async function handleRemoveFile(batchId: string, fileId: string) {
    setError(null);
    setNotice(null);
    try {
      await removeUploadedFile(token, organizationId, batchId, fileId);
      setNotice("File removed from unapproved batch and deleted from private storage.");
      await loadBatches();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove file");
    }
  }

  async function handleDownload(documentId: string, filename: string) {
    setError(null);
    try {
      await downloadDocumentBlob(token, organizationId, documentId, filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    }
  }

  const inspectedFile =
    selectedBatch?.files.find((f) => f.id === selectedFileId) ?? selectedBatch?.files[0] ?? null;

  return (
    <div className="space-y-6">
      <div>
        <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
          Data Onboarding — Secure File Upload
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Accepted formats: <span className="font-mono text-xs">.csv, .tsv, .xlsx, .pdf, .docx</span>{" "}
          (max 100 MB). Server validates content signatures, computes SHA-256 provenance, and isolates
          originals per workspace.
        </p>
      </div>

      {notice && (
        <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
          {error}
        </div>
      )}

      <section className="rounded-md border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">Upload Source File</h2>
        {!isAdmin ? (
          <p className="mt-2 text-sm text-slate-600">
            Only <span className="font-mono text-xs">org_admin</span> users can upload new source
            batches in the default role configuration.
          </p>
        ) : (
          <form onSubmit={handleUpload} className="mt-3 space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="upload-file" className="block text-xs font-medium text-slate-700">
                  Source File
                </label>
                <input
                  id="upload-file"
                  type="file"
                  required
                  accept=".csv,.tsv,.xlsx,.pdf,.docx"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                  className="mt-1 block w-full text-sm text-slate-700 file:mr-3 file:rounded file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-800 hover:file:bg-slate-100"
                />
              </div>
              <div>
                <label htmlFor="upload-domain" className="block text-xs font-medium text-slate-700">
                  Source Domain
                </label>
                <select
                  id="upload-domain"
                  value={sourceDomain}
                  onChange={(e) => setSourceDomain(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-3 py-1.5 text-sm"
                >
                  <option value="nhtsa">nhtsa (Public Defect/Recall Source)</option>
                  <option value="company_export">company_export (Authorized QMS/ERP)</option>
                  <option value="other">other</option>
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="upload-source-url" className="block text-xs font-medium text-slate-700">
                Provenance Source URL (optional, e.g., static.nhtsa.gov URL)
              </label>
              <input
                id="upload-source-url"
                type="url"
                placeholder="https://static.nhtsa.gov/odi/..."
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-3 py-1.5 font-mono text-xs"
              />
            </div>

            <button
              type="submit"
              disabled={!selectedFile || uploading}
              className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {uploading ? "Validating Signature & Uploading..." : "Upload & Create Batch"}
            </button>
          </form>
        )}
      </section>

      <section className="rounded-md border border-slate-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">Import Batches</h2>
          <button
            type="button"
            onClick={() => void loadBatches()}
            disabled={loading}
            className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            Refresh
          </button>
        </div>

        {loading ? (
          <p className="mt-3 text-sm text-slate-600">Loading batches...</p>
        ) : batches.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">
            No uploaded batches in this workspace yet. Upload a genuine CSV, TSV, XLSX, PDF, or DOCX
            file above.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <caption className="visually-hidden">Organization import batches</caption>
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                  <th scope="col" className="py-2 pr-4 font-medium">Batch ID</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Domain</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Status</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Files</th>
                  <th scope="col" className="py-2 font-medium">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {batches.map((b) => (
                  <tr key={b.id}>
                    <td className="py-2 pr-4 font-mono text-xs text-slate-800">{b.id.slice(0, 8)}</td>
                    <td className="py-2 pr-4 font-mono text-xs text-slate-700">{b.source_domain}</td>
                    <td className="py-2 pr-4">
                      <span className="inline-block rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-800">
                        {b.status}
                      </span>
                    </td>
                    <td className="py-2 pr-4 font-mono text-xs tabular-nums">{b.file_count}</td>
                    <td className="py-2">
                      <button
                        type="button"
                        onClick={() => void handleSelectBatch(b.id)}
                        className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                      >
                        View Files
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedBatch && (
        <section className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              Batch Files — <span className="font-mono text-xs">{selectedBatch.id}</span>
            </h2>
            {isAdmin && selectedBatch.status !== "approved" && selectedBatch.files.length > 0 && (
              <button
                type="button"
                disabled={inspecting}
                onClick={() => void handleInspectBatch(selectedBatch.id)}
                className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {inspecting ? "Inspecting Structure & Pages..." : "Inspect Batch Files"}
              </button>
            )}
          </div>
          {selectedBatch.files.length === 0 ? (
            <p className="text-sm text-slate-600">No files remain in this batch.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <caption className="visually-hidden">Stored files in selected batch</caption>
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                    <th scope="col" className="py-2 pr-4 font-medium">Filename</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Verified Type</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Size</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Status</th>
                    <th scope="col" className="py-2 pr-4 font-medium">SHA-256</th>
                    <th scope="col" className="py-2 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {selectedBatch.files.map((f) => {
                    const activeFile = inspectedFile?.id === f.id;
                    return (
                      <tr key={f.id}>
                        <td className="py-2 pr-4 font-medium text-slate-900">
                          {f.document.original_filename}
                        </td>
                        <td className="py-2 pr-4 font-mono text-xs text-slate-700">
                          {f.document.document_type} ({f.document.mime_type})
                        </td>
                        <td className="py-2 pr-4 font-mono text-xs tabular-nums text-slate-700">
                          {formatBytes(f.document.byte_size)}
                        </td>
                        <td className="py-2 pr-4 font-mono text-xs text-slate-700">
                          {f.processing_status}
                          {f.row_count !== null ? ` (${f.row_count})` : ""}
                        </td>
                        <td className="py-2 pr-4 font-mono text-xs text-slate-600">
                          {f.document.sha256.slice(0, 16)}...
                        </td>
                        <td className="py-2 flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedFileId(f.id)}
                            className={`rounded border px-2.5 py-1 text-xs font-medium ${
                              activeFile
                                ? "border-slate-900 bg-slate-900 text-white"
                                : "border-slate-300 text-slate-700 hover:bg-slate-100"
                            }`}
                          >
                            Inspect Details
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void handleDownload(f.document.id, f.document.original_filename)
                            }
                            className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                          >
                            Download Original
                          </button>
                          {isAdmin && selectedBatch.status !== "approved" && (
                            <button
                              type="button"
                              onClick={() => void handleRemoveFile(selectedBatch.id, f.id)}
                              className="rounded border border-rose-200 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                            >
                              Remove
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {selectedBatch && inspectedFile && (
        <FileInspectionPanel
          token={token}
          organizationId={organizationId}
          file={inspectedFile}
        />
      )}

      {selectedBatch && (
        <SchemaMappingPanel
          token={token}
          organizationId={organizationId}
          currentUserRole={currentUserRole}
          batch={selectedBatch}
          onMappingConfirmed={(updated) => {
            setSelectedBatch(updated);
            setBatches((prev) =>
              prev.map((b) => (b.id === updated.id ? { ...b, status: updated.status } : b))
            );
          }}
        />
      )}

      {selectedBatch && (
        <ValidationApprovalPanel
          token={token}
          organizationId={organizationId}
          currentUserRole={currentUserRole}
          batch={selectedBatch}
          onBatchUpdated={(updated) => {
            setSelectedBatch(updated);
            setBatches((prev) =>
              prev.map((b) => (b.id === updated.id ? { ...b, status: updated.status } : b))
            );
          }}
        />
      )}
    </div>
  );
}
