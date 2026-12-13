export type Role = "org_admin" | "quality_manager" | "quality_engineer";

export interface HealthStatus {
  status: string;
  environment: string;
  database_connected: boolean;
  database_role: string | null;
  pgvector_version: string | null;
  alembic_revision: string | null;
  detail: string | null;
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface MembershipSummary {
  membership_id: string;
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  is_test_tenant: boolean;
  role: Role;
  status: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: UserSummary;
  memberships: MembershipSummary[];
}

export interface MeResponse {
  user: UserSummary;
  memberships: MembershipSummary[];
}

export interface OrganizationResponse {
  id: string;
  name: string;
  slug: string;
  is_test_tenant: boolean;
  retention_days: number;
  created_at: string;
  current_user_role: Role | null;
}

export interface MemberResponse {
  id: string;
  organization_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  status: string;
  created_at: string;
}

export interface AuditEventResponse {
  id: string;
  organization_id: string;
  actor_id: string | null;
  actor_email: string | null;
  event_type: string;
  resource_type: string;
  resource_id: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  organization_id: string;
  original_filename: string;
  mime_type: string;
  document_type: string;
  byte_size: number;
  sha256: string;
  source_url: string | null;
  created_at: string;
}

export interface TabularColumnProfile {
  index: number;
  name: string;
  is_empty_header: boolean;
  inferred_type: string;
  sampled_rows: number;
  non_empty_in_sample: number;
  sample_values: string[];
}

export interface TabularMismatchSample {
  row_number: number;
  expected_columns: number;
  actual_columns: number;
  raw_preview: string[];
}

export interface TabularInspectionSummary {
  kind: "tabular";
  format: string;
  encoding_detected: string;
  delimiter: string | null;
  sheet_names: string[];
  active_sheet: string | null;
  header_names: string[];
  column_count: number;
  row_count: number;
  empty_columns: number[];
  duplicate_headers: string[];
  column_profiles: TabularColumnProfile[];
  sample_rows: string[][];
  column_mismatch_count: number;
  column_mismatch_samples: TabularMismatchSample[];
  truncated_at_row_limit: boolean;
  warnings: string[];
}

export interface DocumentInspectionSummary {
  kind: "document";
  format: string;
  page_count: number;
  pages_inspected: number;
  extraction_methods: string[];
  total_tables_detected: number;
  total_chars_extracted: number;
  low_confidence_pages: number[];
  truncated_at_page_limit: boolean;
  warnings: string[];
}

export interface InspectionErrorSummary {
  kind: "error";
  error: string;
}

export type InspectionSummary =
  | TabularInspectionSummary
  | DocumentInspectionSummary
  | InspectionErrorSummary;

export interface ExtractedTablePayload {
  table_index: number;
  headers: string[];
  rows: string[][];
  total_rows: number;
}

export interface DocumentPageSummary {
  id: string;
  document_id: string;
  page_number: number;
  extracted_text: string;
  extraction_method: string;
  confidence: string;
  tables_json: ExtractedTablePayload[];
  warnings_json: string[];
  char_count: number;
  image_count: number;
  created_at: string;
}

export interface DocumentPagesResponse {
  document: DocumentSummary;
  total_pages: number;
  pages: DocumentPageSummary[];
}

export interface ImportFileSummary {
  id: string;
  batch_id: string;
  document_id: string;
  processing_status: string;
  row_count: number | null;
  encoding_detected: string | null;
  inspection_summary: InspectionSummary | null;
  created_at: string;
  document: DocumentSummary;
}

export interface ProcessingJobSummary {
  id: string;
  batch_id: string;
  job_type: string;
  status: string;
  attempts: number;
  error_detail: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface ImportBatchSummary {
  id: string;
  organization_id: string;
  source_domain: string;
  status: string;
  created_by: string | null;
  created_at: string;
  file_count: number;
}

export interface MappingSnapshotColumn {
  source_column: string;
  action: "map" | "ignore";
  canonical_field: string | null;
  ignore_reason: string | null;
  confirmed_by_human: boolean;
}

export interface MappingSnapshot {
  preserve_unmapped_in_raw_payload: boolean;
  source_domain: string;
  confirmed_by: string;
  confirmed_at: string;
  columns: MappingSnapshotColumn[];
}

export interface ValidationSummary {
  total_rows: number;
  valid_rows: number;
  warning_rows: number;
  warning_only_rows: number;
  error_rows: number;
  duplicate_candidates: number;
  issues_by_type: Record<string, number>;
  validated_at: string;
}

export interface ApprovalSummary {
  total_rows: number;
  records_accepted: number;
  records_excluded: number;
  duplicate_policy: string;
  warnings_acknowledged: boolean;
  error_rows_excluded: boolean;
  manufacturers_created: number;
  components_created: number;
  parts_created: number;
  recall_campaigns_linked: number;
  approved_at: string;
}

export interface ImportBatchDetail {
  id: string;
  organization_id: string;
  source_domain: string;
  status: string;
  created_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  mapping_template_id: string | null;
  mapping_confirmed_by: string | null;
  mapping_confirmed_at: string | null;
  mapping_snapshot: MappingSnapshot | null;
  validation_summary: ValidationSummary | null;
  approval_summary: ApprovalSummary | null;
  created_at: string;
  files: ImportFileSummary[];
  jobs: ProcessingJobSummary[];
}

export interface UploadResponse {
  batch: ImportBatchDetail;
  uploaded_file: ImportFileSummary;
}

export interface CanonicalFieldDef {
  name: string;
  label: string;
  group: string;
  expected_type: string;
  description: string;
}

export interface MappingSuggestionItem {
  source_column: string;
  inferred_type: string;
  sample_values: string[];
  suggested_field: string | null;
  confidence: "high" | "medium" | "low" | "unmatched";
  reason: string;
  is_ambiguous: boolean;
  requires_confirmation: boolean;
  suggested_action: "map" | "ignore";
}

export interface FileMappingSuggestions {
  import_file_id: string;
  document_id: string;
  original_filename: string;
  row_count: number | null;
  encoding_detected: string | null;
  suggestions: MappingSuggestionItem[];
}

export interface MappingSuggestionsResponse {
  batch_id: string;
  source_domain: string;
  applied_template_id: string | null;
  applied_template_name: string | null;
  applied_template_version: number | null;
  tabular_files: FileMappingSuggestions[];
  non_tabular_files_count: number;
}

export interface ColumnMappingDecision {
  source_column: string;
  action: "map" | "ignore";
  canonical_field?: string | null;
  ignore_reason?: string | null;
  confirmed_by_human: boolean;
}

export interface ConfirmBatchMappingRequest {
  preserve_unmapped_in_raw_payload: boolean;
  save_as_template_name?: string | null;
  columns: ColumnMappingDecision[];
}

export interface MappingTemplateResponse {
  id: string;
  organization_id: string;
  name: string;
  version: number;
  source_domain: string;
  mapping_json: MappingSnapshot;
  created_by: string | null;
  created_at: string;
}

export interface ConfirmMappingResponse {
  batch: ImportBatchDetail;
  template: MappingTemplateResponse | null;
}

export interface ValidationIssueResponse {
  id: string;
  organization_id: string;
  batch_id: string;
  import_file_id: string;
  source_row: number;
  source_record_key: string | null;
  field_name: string;
  issue_type: string;
  severity: string;
  raw_value: string | null;
  parsed_value: string | null;
  evidence_excerpt: string | null;
  classification: string;
  confidence: string;
  human_reviewed: boolean;
  reviewed_by: string | null;
  reviewed_at: string | null;
  message: string;
  created_at: string;
}

export interface ValidationIssuesPageResponse {
  batch_id: string;
  summary: ValidationSummary | null;
  total: number;
  limit: number;
  offset: number;
  issues: ValidationIssueResponse[];
}

export interface ApproveImportBatchRequest {
  acknowledge_warnings: boolean;
  exclude_error_rows: boolean;
  duplicate_policy?: "upsert_by_key" | "skip_duplicates";
  notes?: string | null;
}

export interface ApproveImportBatchResponse {
  batch: ImportBatchDetail;
  already_approved: boolean;
}
