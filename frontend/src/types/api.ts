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

export interface ImportFileSummary {
  id: string;
  batch_id: string;
  document_id: string;
  processing_status: string;
  row_count: number | null;
  encoding_detected: string | null;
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

export interface ImportBatchDetail {
  id: string;
  organization_id: string;
  source_domain: string;
  status: string;
  created_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
  files: ImportFileSummary[];
  jobs: ProcessingJobSummary[];
}

export interface UploadResponse {
  batch: ImportBatchDetail;
  uploaded_file: ImportFileSummary;
}
