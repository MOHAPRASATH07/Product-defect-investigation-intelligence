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

export interface ManufacturerBrief {
  id: string;
  name: string;
  external_reference: string | null;
}

export interface ComponentBrief {
  id: string;
  name: string;
  component_code: string | null;
}

export interface PartBrief {
  id: string;
  part_number_raw: string;
  part_number_normalized: string | null;
  is_anomalous_part_string: boolean;
  description: string | null;
}

export interface RecallRemedyBrief {
  id: string;
  remedy_summary: string;
  owner_notification_date: string | null;
}

export interface RecallCampaignBrief {
  id: string;
  campno: string;
  mfg_campno: string | null;
  influenced_by: string | null;
  potential_units_affected: number | null;
  report_received_date: string | null;
  mfg_begin_date: string | null;
  mfg_end_date: string | null;
  date_range_warning: boolean;
  defect_summary: string | null;
  consequence_summary: string | null;
  notes: string | null;
  do_not_drive: string | null;
  park_outside: string | null;
}

export interface ProvenanceDetail {
  provenance_id: string;
  batch_id: string;
  import_file_id: string;
  document_id: string;
  original_filename: string;
  document_sha256: string;
  source_url: string | null;
  source_row: number;
  source_record_key: string | null;
  imported_at: string;
  raw_payload: Record<string, unknown>;
}

export interface QualityRecordSummary {
  id: string;
  record_type: string;
  external_reference: string | null;
  status: string;
  date_status: string;
  incident_date: string | null;
  manufacturer_name: string | null;
  component_name: string | null;
  part_number_raw: string | null;
  is_anomalous_part_string: boolean;
  recall_campaign_id: string | null;
  campno: string | null;
  date_range_warning: boolean;
  defect_description_preview: string | null;
  has_human_correction: boolean;
  source_filename: string;
  batch_id: string;
  source_row: number;
  updated_at: string;
}

export interface QualityRecordsPageResponse {
  total: number;
  limit: number;
  offset: number;
  counts_by_type: Record<string, number>;
  items: QualityRecordSummary[];
}

export interface QualityRecordDetail {
  id: string;
  organization_id: string;
  record_type: string;
  external_reference: string | null;
  status: string;
  date_status: string;
  incident_date: string | null;
  severity_flags: Record<string, unknown>;
  defect_description: string | null;
  corrected_description: string | null;
  manufacturer: ManufacturerBrief | null;
  supplier_status: string;
  component: ComponentBrief | null;
  part: PartBrief | null;
  recall_campaign: RecallCampaignBrief | null;
  recall_remedy: RecallRemedyBrief | null;
  internal_capa_status: string;
  provenance: ProvenanceDetail;
  linked_documents: DocumentSummary[];
  edit_history: AuditEventResponse[];
  created_at: string;
  updated_at: string;
}

export interface RecallCampaignSummary {
  id: string;
  campno: string;
  mfg_campno: string | null;
  manufacturer_name: string | null;
  influenced_by: string | null;
  potential_units_affected: number | null;
  report_received_date: string | null;
  mfg_begin_date: string | null;
  mfg_end_date: string | null;
  date_range_warning: boolean;
  remedy_summary: string | null;
  linked_records_count: number;
}

export interface RecallCampaignsPageResponse {
  total: number;
  limit: number;
  offset: number;
  items: RecallCampaignSummary[];
}

export interface RecallCampaignDetail {
  campaign: RecallCampaignBrief;
  manufacturer: ManufacturerBrief | null;
  supplier_status: string;
  remedy: RecallRemedyBrief | null;
  internal_capa_status: string;
  linked_records: QualityRecordSummary[];
  linked_documents: DocumentSummary[];
}

export type InvestigationStage = "D1" | "D2" | "D3" | "D4" | "D5" | "D6" | "D7" | "D8";

export interface CandidateSupplierResponse {
  id: string;
  organization_id: string;
  external_reference: string | null;
  name: string;
  verification_status: string;
  source_excerpt: string | null;
  source_record_key: string | null;
  provenance_id: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  created_at: string;
}

export interface RootCauseHypothesisResponse {
  id: string;
  investigation_id: string;
  description: string;
  evidence_summary: string | null;
  supporting_document_id: string | null;
  status: string;
  confidence: string;
  proposed_by: string | null;
  reviewer_id: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  created_at: string;
}

export interface VerificationResponse {
  id: string;
  corrective_action_id: string;
  method: string;
  verification_status: string;
  verification_result: string;
  observation_period_days: number | null;
  verified_by: string | null;
  verified_at: string;
  evidence_document_id: string | null;
  evidence_notes: string | null;
  is_effective: boolean;
  created_at: string;
}

export interface RecurrenceEventResponse {
  id: string;
  related_action_id: string | null;
  related_recall_id: string | null;
  quality_record_id: string | null;
  observed_at: string;
  evidence_excerpt: string;
  recorded_by: string | null;
  created_at: string;
}

export interface CorrectiveActionResponse {
  id: string;
  investigation_id: string;
  root_cause_id: string | null;
  action_type: string;
  description: string;
  action_status: string;
  implementation_status: string;
  due_date: string | null;
  implemented_at: string | null;
  created_at: string;
  verifications: VerificationResponse[];
  recurrences: RecurrenceEventResponse[];
}

export interface InvestigationSummary {
  id: string;
  external_reference: string | null;
  title: string;
  source_type: string;
  current_stage: InvestigationStage;
  status: string;
  priority: string;
  opened_date: string | null;
  closed_date: string | null;
  campno: string | null;
  linked_records_count: number;
  confirmed_root_causes_count: number;
  actions_count: number;
  updated_at: string;
}

export interface InvestigationsPageResponse {
  total: number;
  limit: number;
  offset: number;
  items: InvestigationSummary[];
}

export interface InvestigationDetail {
  id: string;
  organization_id: string;
  external_reference: string | null;
  title: string;
  summary: string | null;
  problem_description: string | null;
  containment_notes: string | null;
  source_type: string;
  current_stage: InvestigationStage;
  status: string;
  priority: string;
  opened_date: string | null;
  closed_date: string | null;
  due_date: string | null;
  recall_campaign: RecallCampaignBrief | null;
  recall_remedy: RecallRemedyBrief | null;
  linked_records: QualityRecordSummary[];
  linked_documents: DocumentSummary[];
  hypotheses: RootCauseHypothesisResponse[];
  actions: CorrectiveActionResponse[];
  created_at: string;
  updated_at: string;
}

export interface GraphNodeResponse {
  node_key: string;
  entity_type: string;
  entity_id: string;
  label: string;
  subtitle: string | null;
  verification_status: string;
  is_anchor: boolean;
  hop_distance: number;
  metadata: Record<string, string | number | boolean | null>;
}

export interface GraphEdgeResponse {
  id: string;
  source_type: string;
  source_id: string;
  source_label: string | null;
  relationship_type: string;
  target_type: string;
  target_id: string;
  target_label: string | null;
  source_field: string;
  source_url_or_file: string | null;
  verification_status: string;
  verification_rule: string;
  is_causal: boolean;
  human_reviewed: boolean;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  evidence_excerpt: string | null;
  provenance_id: string | null;
  created_method: string;
  created_at: string;
}

export interface GraphNeighborhoodResponse {
  anchor: GraphNodeResponse;
  depth: number;
  max_nodes: number;
  truncated: boolean;
  nodes: GraphNodeResponse[];
  edges: GraphEdgeResponse[];
  edge_counts_by_type: Record<string, number>;
}

export interface GraphAnchorSummary {
  entity_type: string;
  entity_id: string;
  label: string;
  subtitle: string | null;
  verification_status: string;
}

export interface GraphAnchorsResponse {
  total_edges: number;
  edge_counts_by_type: Record<string, number>;
  anchors: GraphAnchorSummary[];
}

export interface GraphRebuildResponse {
  edges_created: number;
  edges_updated: number;
  total_edges: number;
  edge_counts_by_type: Record<string, number>;
}

export type SearchMode =
  | "exact"
  | "keyword"
  | "dense"
  | "hybrid"
  | "hybrid_graph"
  | "hybrid_graph_rerank";

export interface SearchGraphPath {
  source_label: string | null;
  relationship_type: string;
  target_label: string | null;
  verification_status: string;
  is_causal: boolean;
  evidence_excerpt: string | null;
}

export interface SearchResultItem {
  evidence_item_id: string;
  evidence_code: string;
  source_type: string;
  source_id: string;
  document_id: string | null;
  page_number: number | null;
  source_row: number | null;
  external_reference: string | null;
  campno: string | null;
  manufacturer_name: string | null;
  part_number: string | null;
  component_name: string | null;
  incident_date: string | null;
  score: number;
  match_signals: string[];
  snippet: string;
  graph_paths: SearchGraphPath[];
  metadata: Record<string, unknown>;
}

export interface SearchResponse {
  query: string;
  mode: SearchMode;
  latency_ms: number;
  embedding_model: string | null;
  reranker_model: string | null;
  total_candidates_considered: number;
  results: SearchResultItem[];
}

export interface IndexCorpusResponse {
  evidence_items_created: number;
  evidence_items_updated: number;
  chunks_created: number;
  embeddings_created: number;
  embedding_model: string;
  total_evidence_items: number;
  total_chunks: number;
  total_embeddings: number;
}

export interface RetrievalEvaluationResponse {
  id: string;
  organization_id: string;
  run_name: string;
  experiment_code: string;
  split: string;
  config_json: Record<string, unknown>;
  metrics_json: Record<string, unknown>;
  latency_ms_p50: number;
  latency_ms_p95: number;
  created_at: string;
}

export interface EvaluationDashboardResponse {
  total_runs: number;
  corpus_stats: Record<string, number>;
  runs: RetrievalEvaluationResponse[];
}

export type AssistantOutcome = "grounded" | "abstained" | "rejected_citation_guard" | "error";

export interface AssistantQueryRequest {
  query: string;
  retrieval_mode?: SearchMode;
  top_k?: number;
  filters?: {
    manufacturer?: string;
    part_number?: string;
    campno?: string;
    source_type?: string;
    date_from?: string;
    date_to?: string;
  };
  model_name?: string;
}

export interface AssistantClaimItem {
  statement: string;
  evidence_codes: string[];
  claim_kind: "documented_fact" | "hypothesis" | "open_gap";
  supported: boolean;
  support_reason: string;
}

export interface AssistantContradictionItem {
  description: string;
  evidence_codes: string[];
  source: "deterministic_check" | "model_extracted";
}

export interface AssistantQueryResponse {
  run_id: string;
  query: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  retrieval_mode: SearchMode;
  abstained: boolean;
  abstention_reason: string | null;
  citation_valid: boolean;
  outcome: AssistantOutcome;
  summary: string;
  claims: AssistantClaimItem[];
  unsupported_claims_rejected: string[];
  rejected_citation_codes: string[];
  contradictions: AssistantContradictionItem[];
  missing_evidence: string[];
  evidence_drawer: SearchResultItem[];
  claim_support_rate: number;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  created_at: string;
}

export interface ModelRunSummary {
  id: string;
  run_type: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  retrieval_mode: string;
  query_text: string;
  retrieved_evidence_codes: string[];
  rejected_citation_codes: string[];
  unsupported_claims_count: number;
  total_claims_count: number;
  claim_support_rate: number;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  abstained: boolean;
  citation_valid: boolean;
  outcome: string;
  created_at: string;
}

export interface AssistantQuestionEvalResult {
  question_id: string;
  query_category: string;
  abstained: boolean;
  expected_abstention: boolean;
  citation_valid: boolean;
  claims_count: number;
  supported_claims_count: number;
  rejected_citations_count: number;
  latency_ms: number;
  outcome: string;
}

export interface AssistantEvaluateRequest {
  split: "dev_tuning" | "held_out_test" | "all";
  retrieval_mode?: SearchMode;
  model_name?: string;
  run_name?: string;
}

export interface AssistantEvaluateResponse {
  evaluation_id: string;
  run_name: string;
  split: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  retrieval_mode: string;
  questions_evaluated: number;
  citation_validity_rate: number;
  citation_coverage: number;
  claim_support_rate: number;
  unsupported_claim_rate: number;
  citation_guard_rejection_rate: number;
  abstention_accuracy: number;
  abstention_false_negative_rate: number;
  abstention_false_positive_rate: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  latency_ms_p50: number;
  latency_ms_p95: number;
  per_question: AssistantQuestionEvalResult[];
}

export interface OverviewIncidentItem {
  id: string;
  record_type: string;
  external_reference: string | null;
  campno: string | null;
  defect_excerpt: string | null;
  incident_date: string | null;
  date_status: string;
  status: string;
}

export interface OverviewBatchItem {
  id: string;
  source_domain: string;
  status: string;
  created_at: string;
}

export interface OverviewInvestigationItem {
  id: string;
  external_reference: string | null;
  title: string;
  source_type: string;
  current_stage: string;
  status: string;
  priority: string;
  updated_at: string;
}

export interface OverviewAuditItem {
  id: string;
  event_type: string;
  resource_type: string;
  resource_id: string;
  created_at: string;
}

export interface OverviewResponse {
  organization_id: string;
  open_investigations_count: number;
  pending_hypothesis_approvals_count: number;
  overdue_corrective_actions_count: number;
  total_quality_records: number;
  total_recall_campaigns: number;
  total_evidence_items: number;
  total_graph_edges: number;
  total_model_runs: number;
  unresolved_validation_warnings_count: number;
  verified_capa_count: number;
  verified_capa_effectiveness_rate: number | null;
  verified_capa_status_label: string;
  recent_incidents: OverviewIncidentItem[];
  recent_import_batches: OverviewBatchItem[];
  recent_investigations: OverviewInvestigationItem[];
  recent_audit_events: OverviewAuditItem[];
}





