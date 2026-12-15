import type {
  ApproveImportBatchRequest,
  ApproveImportBatchResponse,
  AuditEventResponse,
  AuthTokenResponse,
  CanonicalFieldDef,
  ConfirmBatchMappingRequest,
  ConfirmMappingResponse,
  DocumentPagesResponse,
  HealthStatus,
  ImportBatchDetail,
  ImportBatchSummary,
  MappingSuggestionsResponse,
  MappingTemplateResponse,
  MemberResponse,
  MeResponse,
  OrganizationResponse,
  QualityRecordDetail,
  QualityRecordsPageResponse,
  RecallCampaignDetail,
  RecallCampaignsPageResponse,
  Role,
  UploadResponse,
  ValidationIssueResponse,
  ValidationIssuesPageResponse,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit & { token?: string | null; organizationId?: string | null } = {}
): Promise<T> {
  const { token, organizationId, headers, ...rest } = options;
  const reqHeaders = new Headers(headers);
  reqHeaders.set("Accept", "application/json");
  if (rest.body && !reqHeaders.has("Content-Type")) {
    reqHeaders.set("Content-Type", "application/json");
  }
  if (token) {
    reqHeaders.set("Authorization", `Bearer ${token}`);
  }
  if (organizationId) {
    reqHeaders.set("X-Organization-Id", organizationId);
  }

  const response = await fetch(`/api/v1${path}`, { ...rest, headers: reqHeaders });
  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `Request failed with status ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return parsed as T;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/v1/health", {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  const payload = (await response.json()) as HealthStatus;
  if (!response.ok && payload.status !== "degraded") {
    throw new ApiError(response.status, `Unexpected health status ${response.status}`);
  }
  return payload;
}

export function login(email: string, password: string): Promise<AuthTokenResponse> {
  return request<AuthTokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function register(
  email: string,
  password: string,
  fullName: string
): Promise<AuthTokenResponse> {
  return request<AuthTokenResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name: fullName }),
  });
}

export function fetchMe(token: string): Promise<MeResponse> {
  return request<MeResponse>("/me", { token });
}

export function createOrganization(
  token: string,
  payload: { name: string; slug: string; is_test_tenant: boolean; retention_days: number }
): Promise<OrganizationResponse> {
  return request<OrganizationResponse>("/organizations", {
    method: "POST",
    token,
    body: JSON.stringify(payload),
  });
}

export function fetchCurrentOrganization(
  token: string,
  organizationId: string
): Promise<OrganizationResponse> {
  return request<OrganizationResponse>("/organizations/current", { token, organizationId });
}

export function updateOrganizationSettings(
  token: string,
  organizationId: string,
  payload: { name?: string; retention_days?: number }
): Promise<OrganizationResponse> {
  return request<OrganizationResponse>("/organizations/current/settings", {
    method: "PATCH",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function fetchMembers(token: string, organizationId: string): Promise<MemberResponse[]> {
  return request<MemberResponse[]>("/members", { token, organizationId });
}

export function addMember(
  token: string,
  organizationId: string,
  payload: { email: string; full_name?: string; password?: string; role: Role }
): Promise<MemberResponse> {
  return request<MemberResponse>("/members", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function updateMember(
  token: string,
  organizationId: string,
  memberId: string,
  payload: { role?: Role; status?: "active" | "inactive" }
): Promise<MemberResponse> {
  return request<MemberResponse>(`/members/${memberId}`, {
    method: "PATCH",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function fetchAuditEvents(
  token: string,
  organizationId: string
): Promise<AuditEventResponse[]> {
  return request<AuditEventResponse[]>("/audit-events", { token, organizationId });
}

export async function uploadOnboardingFile(
  token: string,
  organizationId: string,
  payload: { file: File; batchId?: string; sourceDomain: string; sourceUrl?: string }
): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", payload.file);
  form.append("source_domain", payload.sourceDomain);
  if (payload.batchId) {
    form.append("batch_id", payload.batchId);
  }
  if (payload.sourceUrl) {
    form.append("source_url", payload.sourceUrl);
  }

  const response = await fetch("/api/v1/uploads", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "X-Organization-Id": organizationId,
      Accept: "application/json",
    },
    body: form,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }
  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `Upload failed with status ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return parsed as UploadResponse;
}

export function listImportBatches(
  token: string,
  organizationId: string
): Promise<ImportBatchSummary[]> {
  return request<ImportBatchSummary[]>("/import-batches", { token, organizationId });
}

export function getImportBatch(
  token: string,
  organizationId: string,
  batchId: string
): Promise<ImportBatchDetail> {
  return request<ImportBatchDetail>(`/import-batches/${batchId}`, { token, organizationId });
}

export function removeUploadedFile(
  token: string,
  organizationId: string,
  batchId: string,
  fileId: string
): Promise<void> {
  return request<void>(`/import-batches/${batchId}/files/${fileId}`, {
    method: "DELETE",
    token,
    organizationId,
  });
}

export async function downloadDocumentBlob(
  token: string,
  organizationId: string,
  documentId: string,
  filename: string
): Promise<void> {
  const response = await fetch(`/api/v1/documents/${documentId}/download`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      "X-Organization-Id": organizationId,
    },
  });
  if (!response.ok) {
    throw new ApiError(response.status, `Download denied or unavailable (${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function inspectImportBatch(
  token: string,
  organizationId: string,
  batchId: string
): Promise<ImportBatchDetail> {
  return request<ImportBatchDetail>(`/import-batches/${batchId}/inspect`, {
    method: "POST",
    token,
    organizationId,
  });
}

export function getDocumentPages(
  token: string,
  organizationId: string,
  documentId: string
): Promise<DocumentPagesResponse> {
  return request<DocumentPagesResponse>(`/documents/${documentId}/pages`, {
    token,
    organizationId,
  });
}

export function listCanonicalFields(
  token: string,
  organizationId: string
): Promise<CanonicalFieldDef[]> {
  return request<CanonicalFieldDef[]>("/mapping/canonical-fields", {
    token,
    organizationId,
  });
}

export function listMappingTemplates(
  token: string,
  organizationId: string
): Promise<MappingTemplateResponse[]> {
  return request<MappingTemplateResponse[]>("/mapping-templates", {
    token,
    organizationId,
  });
}

export function getMappingSuggestions(
  token: string,
  organizationId: string,
  batchId: string,
  templateId?: string
): Promise<MappingSuggestionsResponse> {
  const qs = templateId ? `?template_id=${encodeURIComponent(templateId)}` : "";
  return request<MappingSuggestionsResponse>(
    `/import-batches/${batchId}/mapping-suggestions${qs}`,
    { token, organizationId }
  );
}

export function confirmBatchMapping(
  token: string,
  organizationId: string,
  batchId: string,
  payload: ConfirmBatchMappingRequest
): Promise<ConfirmMappingResponse> {
  return request<ConfirmMappingResponse>(`/import-batches/${batchId}/mapping`, {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function validateImportBatch(
  token: string,
  organizationId: string,
  batchId: string
): Promise<ImportBatchDetail> {
  return request<ImportBatchDetail>(`/import-batches/${batchId}/validate`, {
    method: "POST",
    token,
    organizationId,
  });
}

export function getValidationIssues(
  token: string,
  organizationId: string,
  batchId: string,
  opts?: { severity?: string; issueType?: string; limit?: number; offset?: number }
): Promise<ValidationIssuesPageResponse> {
  const params = new URLSearchParams();
  if (opts?.severity) params.set("severity", opts.severity);
  if (opts?.issueType) params.set("issue_type", opts.issueType);
  if (opts?.limit !== undefined) params.set("limit", String(opts.limit));
  if (opts?.offset !== undefined) params.set("offset", String(opts.offset));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return request<ValidationIssuesPageResponse>(
    `/import-batches/${batchId}/validation-issues${qs}`,
    { token, organizationId }
  );
}

export async function downloadValidationCsv(
  token: string,
  organizationId: string,
  batchId: string
): Promise<void> {
  const response = await fetch(
    `/api/v1/import-batches/${batchId}/validation-issues?export=csv`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        "X-Organization-Id": organizationId,
      },
    }
  );
  if (!response.ok) {
    throw new ApiError(response.status, `CSV export failed (${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = `validation-issues-${batchId}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function reviewValidationIssue(
  token: string,
  organizationId: string,
  batchId: string,
  issueId: string,
  humanReviewed: boolean
): Promise<ValidationIssueResponse> {
  return request<ValidationIssueResponse>(
    `/import-batches/${batchId}/validation-issues/${issueId}/review`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify({ human_reviewed: humanReviewed }),
    }
  );
}

export function approveImportBatch(
  token: string,
  organizationId: string,
  batchId: string,
  idempotencyKey: string,
  payload: ApproveImportBatchRequest
): Promise<ApproveImportBatchResponse> {
  return request<ApproveImportBatchResponse>(`/import-batches/${batchId}/approve`, {
    method: "POST",
    token,
    organizationId,
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });
}

export function retryImportBatch(
  token: string,
  organizationId: string,
  batchId: string
): Promise<ImportBatchDetail> {
  return request<ImportBatchDetail>(`/import-batches/${batchId}/retry`, {
    method: "POST",
    token,
    organizationId,
  });
}

export function listQualityRecords(
  token: string,
  organizationId: string,
  opts?: {
    q?: string;
    recordType?: string;
    dateStatus?: string;
    status?: string;
    campno?: string;
    limit?: number;
    offset?: number;
  }
): Promise<QualityRecordsPageResponse> {
  const params = new URLSearchParams();
  if (opts?.q) params.set("q", opts.q);
  if (opts?.recordType) params.set("record_type", opts.recordType);
  if (opts?.dateStatus) params.set("date_status", opts.dateStatus);
  if (opts?.status) params.set("status", opts.status);
  if (opts?.campno) params.set("campno", opts.campno);
  if (opts?.limit !== undefined) params.set("limit", String(opts.limit));
  if (opts?.offset !== undefined) params.set("offset", String(opts.offset));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return request<QualityRecordsPageResponse>(`/quality-records${qs}`, { token, organizationId });
}

export function getQualityRecordDetail(
  token: string,
  organizationId: string,
  recordId: string
): Promise<QualityRecordDetail> {
  return request<QualityRecordDetail>(`/quality-records/${recordId}`, { token, organizationId });
}

export function updateQualityRecord(
  token: string,
  organizationId: string,
  recordId: string,
  payload: { corrected_description?: string | null; status?: string }
): Promise<QualityRecordDetail> {
  return request<QualityRecordDetail>(`/quality-records/${recordId}`, {
    method: "PATCH",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function listRecallCampaigns(
  token: string,
  organizationId: string,
  opts?: { q?: string; dateRangeWarning?: boolean; limit?: number; offset?: number }
): Promise<RecallCampaignsPageResponse> {
  const params = new URLSearchParams();
  if (opts?.q) params.set("q", opts.q);
  if (opts?.dateRangeWarning !== undefined) {
    params.set("date_range_warning", String(opts.dateRangeWarning));
  }
  if (opts?.limit !== undefined) params.set("limit", String(opts.limit));
  if (opts?.offset !== undefined) params.set("offset", String(opts.offset));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return request<RecallCampaignsPageResponse>(`/recall-campaigns${qs}`, { token, organizationId });
}

export function getRecallCampaignDetail(
  token: string,
  organizationId: string,
  campaignId: string
): Promise<RecallCampaignDetail> {
  return request<RecallCampaignDetail>(`/recall-campaigns/${campaignId}`, {
    token,
    organizationId,
  });
}

export function listCandidateSuppliers(
  token: string,
  organizationId: string,
  verificationStatus?: string
): Promise<import("../types/api").CandidateSupplierResponse[]> {
  const qs = verificationStatus
    ? `?verification_status=${encodeURIComponent(verificationStatus)}`
    : "";
  return request<import("../types/api").CandidateSupplierResponse[]>(
    `/suppliers/candidates${qs}`,
    { token, organizationId }
  );
}

export function confirmCandidateSupplier(
  token: string,
  organizationId: string,
  supplierId: string,
  payload: { decision: "verified" | "rejected"; review_notes?: string }
): Promise<import("../types/api").CandidateSupplierResponse> {
  return request<import("../types/api").CandidateSupplierResponse>(
    `/suppliers/candidates/${supplierId}/confirm`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function listInvestigations(
  token: string,
  organizationId: string,
  opts?: {
    q?: string;
    sourceType?: string;
    stage?: string;
    status?: string;
    limit?: number;
    offset?: number;
  }
): Promise<import("../types/api").InvestigationsPageResponse> {
  const params = new URLSearchParams();
  if (opts?.q) params.set("q", opts.q);
  if (opts?.sourceType) params.set("source_type", opts.sourceType);
  if (opts?.stage) params.set("stage", opts.stage);
  if (opts?.status) params.set("status", opts.status);
  if (opts?.limit !== undefined) params.set("limit", String(opts.limit));
  if (opts?.offset !== undefined) params.set("offset", String(opts.offset));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return request<import("../types/api").InvestigationsPageResponse>(`/investigations${qs}`, {
    token,
    organizationId,
  });
}

export function createInvestigation(
  token: string,
  organizationId: string,
  payload: {
    title: string;
    problem_description?: string;
    containment_notes?: string;
    priority?: "low" | "medium" | "high" | "critical";
    due_date?: string;
    recall_campaign_id?: string;
    quality_record_ids?: string[];
  }
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>("/investigations", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function getInvestigationDetail(
  token: string,
  organizationId: string,
  investigationId: string
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>(
    `/investigations/${investigationId}`,
    { token, organizationId }
  );
}

export function transitionInvestigationStage(
  token: string,
  organizationId: string,
  investigationId: string,
  payload: {
    target_stage: import("../types/api").InvestigationStage;
    containment_notes?: string;
    notes?: string;
  }
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>(
    `/investigations/${investigationId}/stage-transition`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function addRootCauseHypothesis(
  token: string,
  organizationId: string,
  investigationId: string,
  payload: {
    description: string;
    evidence_summary?: string;
    supporting_document_id?: string;
    confidence?: "high" | "medium" | "low";
  }
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>(
    `/investigations/${investigationId}/hypotheses`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function approveRootCauseHypothesis(
  token: string,
  organizationId: string,
  investigationId: string,
  hypothesisId: string,
  payload: { decision: "confirmed" | "rejected"; review_notes?: string }
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>(
    `/investigations/${investigationId}/hypotheses/${hypothesisId}/approve`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function addCorrectiveAction(
  token: string,
  organizationId: string,
  investigationId: string,
  payload: {
    root_cause_id?: string;
    action_type?: "containment" | "internal_capa" | "scar";
    description: string;
    action_status?: "planned" | "in_progress" | "implemented";
    due_date?: string;
  }
): Promise<import("../types/api").InvestigationDetail> {
  return request<import("../types/api").InvestigationDetail>(
    `/investigations/${investigationId}/actions`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function addActionVerification(
  token: string,
  organizationId: string,
  actionId: string,
  payload: {
    method: string;
    verification_status:
      | "unknown_insufficient_evidence"
      | "verified_effective"
      | "verification_failed"
      | "recurrence_observed";
    verification_result: string;
    observation_period_days?: number;
    evidence_document_id?: string;
    evidence_notes?: string;
  }
): Promise<import("../types/api").VerificationResponse> {
  return request<import("../types/api").VerificationResponse>(
    `/actions/${actionId}/verifications`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function addActionRecurrence(
  token: string,
  organizationId: string,
  actionId: string,
  payload: {
    evidence_excerpt: string;
    quality_record_id?: string;
    related_recall_id?: string;
  }
): Promise<import("../types/api").RecurrenceEventResponse> {
  return request<import("../types/api").RecurrenceEventResponse>(
    `/actions/${actionId}/recurrences`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function listGraphAnchors(
  token: string,
  organizationId: string
): Promise<import("../types/api").GraphAnchorsResponse> {
  return request<import("../types/api").GraphAnchorsResponse>("/graph/anchors", {
    token,
    organizationId,
  });
}

export function getGraphNeighborhood(
  token: string,
  organizationId: string,
  entityType: string,
  entityId: string,
  opts?: {
    depth?: 1 | 2;
    maxNodes?: number;
    relationshipTypes?: string[];
    includeCandidates?: boolean;
  }
): Promise<import("../types/api").GraphNeighborhoodResponse> {
  const params = new URLSearchParams();
  if (opts?.depth !== undefined) params.set("depth", String(opts.depth));
  if (opts?.maxNodes !== undefined) params.set("max_nodes", String(opts.maxNodes));
  if (opts?.includeCandidates !== undefined) {
    params.set("include_candidates", String(opts.includeCandidates));
  }
  if (opts?.relationshipTypes) {
    for (const rel of opts.relationshipTypes) {
      params.append("relationship_types", rel);
    }
  }
  const qs = params.toString() ? `?${params.toString()}` : "";
  return request<import("../types/api").GraphNeighborhoodResponse>(
    `/graph/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}${qs}`,
    { token, organizationId }
  );
}

export function rebuildOrganizationGraph(
  token: string,
  organizationId: string
): Promise<import("../types/api").GraphRebuildResponse> {
  return request<import("../types/api").GraphRebuildResponse>("/graph/rebuild", {
    method: "POST",
    token,
    organizationId,
  });
}

export function confirmGraphEdge(
  token: string,
  organizationId: string,
  edgeId: string,
  payload: { decision: "human_confirmed" | "rejected"; review_notes?: string }
): Promise<import("../types/api").GraphEdgeResponse> {
  return request<import("../types/api").GraphEdgeResponse>(
    `/graph/edges/${encodeURIComponent(edgeId)}/confirm`,
    {
      method: "POST",
      token,
      organizationId,
      body: JSON.stringify(payload),
    }
  );
}

export function indexSearchCorpus(
  token: string,
  organizationId: string
): Promise<import("../types/api").IndexCorpusResponse> {
  return request<import("../types/api").IndexCorpusResponse>("/search/index", {
    method: "POST",
    token,
    organizationId,
  });
}

export function searchEvidence(
  token: string,
  organizationId: string,
  payload: {
    query: string;
    mode: import("../types/api").SearchMode;
    top_k?: number;
    filters?: {
      manufacturer?: string;
      part_number?: string;
      campno?: string;
      source_type?: string;
      date_from?: string;
      date_to?: string;
    };
    include_graph_paths?: boolean;
  }
): Promise<import("../types/api").SearchResponse> {
  return request<import("../types/api").SearchResponse>("/search", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function listRetrievalEvaluations(
  token: string,
  organizationId: string
): Promise<import("../types/api").EvaluationDashboardResponse> {
  return request<import("../types/api").EvaluationDashboardResponse>("/evaluations", {
    token,
    organizationId,
  });
}

export function runRetrievalBenchmarks(
  token: string,
  organizationId: string,
  payload: {
    split: "dev_tuning" | "held_out_test" | "all";
    top_k?: number;
    include_colbert?: boolean;
  }
): Promise<import("../types/api").RetrievalEvaluationResponse[]> {
  return request<import("../types/api").RetrievalEvaluationResponse[]>("/evaluations/run", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
  });
}

export function queryAssistant(
  token: string,
  organizationId: string,
  payload: import("../types/api").AssistantQueryRequest,
  signal?: AbortSignal
): Promise<import("../types/api").AssistantQueryResponse> {
  return request<import("../types/api").AssistantQueryResponse>("/assistant/query", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
    signal,
  });
}

export function listAssistantRuns(
  token: string,
  organizationId: string,
  limit = 50
): Promise<import("../types/api").ModelRunSummary[]> {
  return request<import("../types/api").ModelRunSummary[]>(`/assistant/runs?limit=${limit}`, {
    token,
    organizationId,
  });
}

export function evaluateAssistant(
  token: string,
  organizationId: string,
  payload: import("../types/api").AssistantEvaluateRequest,
  signal?: AbortSignal
): Promise<import("../types/api").AssistantEvaluateResponse> {
  return request<import("../types/api").AssistantEvaluateResponse>("/assistant/evaluate", {
    method: "POST",
    token,
    organizationId,
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchOverview(
  token: string,
  organizationId: string
): Promise<import("../types/api").OverviewResponse> {
  return request<import("../types/api").OverviewResponse>("/overview", {
    token,
    organizationId,
  });
}






