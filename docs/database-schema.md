# Database Schema Specification (PostgreSQL 16 + pgvector + FORCE RLS)

**Rules Enforced by Schema:**
1. UUID primary keys (`uuid`) on all application entities.
2. Every organization-owned table stores `organization_id UUID NOT NULL REFERENCES organizations(id)` so PostgreSQL `FORCE ROW LEVEL SECURITY` policies are flat, indexed, and non-recursive.
3. Separate DB roles: `sqip_migrator` (table owner, runs Alembic) and `sqip_app` (`NOSUPERUSER NOBYPASSRLS`, used by FastAPI runtime).
4. Separate `manufacturers`, `suppliers`, `components`, `part_numbers`, and `part_revisions`.
5. Separate `recall_remedies` (public NHTSA `CORRECTIVE_ACTION`) from `corrective_actions` (company CAPA) and `verifications`.
6. Raw source values and user-corrected values remain distinguishable via `source_provenance` and audit history.

---

## 1. Core Tenant & Identity Tables

| Table | Key Columns | Constraints & Notes |
| :--- | :--- | :--- |
| `organizations` | `id (PK)`, `name`, `slug (UNIQUE)`, `is_test_tenant (BOOL)`, `retention_days`, `created_at` | `is_test_tenant` clearly marks isolated security-QA orgs |
| `users` | `id (PK)`, `email (UNIQUE)`, `password_hash`, `full_name`, `is_active`, `created_at` | Global user identity |
| `memberships` | `id (PK)`, `organization_id (FK)`, `user_id (FK)`, `role`, `status`, `created_at` | `UNIQUE(organization_id, user_id)`; role in `org_admin`, `quality_manager`, `quality_engineer` |
| `workflow_templates` | `id (PK)`, `organization_id (FK)`, `name`, `config_json`, `version`, `is_active` | Configurable 8D stage requirements & approvals |

---

## 2. Ingestion, Provenance & Mapping Tables

| Table | Key Columns | Constraints & Notes |
| :--- | :--- | :--- |
| `documents` | `id (PK)`, `organization_id (FK)`, `original_filename`, `storage_key (UNIQUE)`, `mime_type`, `document_type`, `byte_size`, `sha256`, `source_url`, `retrieved_at`, `created_by` | Private storage path; never trust client filename |
| `document_pages` | `id (PK)`, `organization_id (FK)`, `document_id (FK)`, `page_number`, `extracted_text`, `extraction_method` (`docling`/`ocr`), `confidence`, `tables_json` | `UNIQUE(document_id, page_number)` |
| `import_batches` | `id (PK)`, `organization_id (FK)`, `source_domain` (`nhtsa`/`company_export`/etc.), `status`, `mapping_template_id (FK)`, `idempotency_key`, `created_by`, `approved_by`, `approved_at`, `created_at` | `UNIQUE(organization_id, idempotency_key)` |
| `import_files` | `id (PK)`, `organization_id (FK)`, `batch_id (FK)`, `document_id (FK)`, `processing_status`, `row_count`, `encoding_detected` | Tracks per-file parsing state |
| `mapping_templates` | `id (PK)`, `organization_id (FK)`, `name`, `version`, `mapping_json`, `created_by`, `created_at` | `UNIQUE(organization_id, name, version)` |
| `validation_issues` | `id (PK)`, `organization_id (FK)`, `batch_id (FK)`, `import_file_id (FK)`, `source_row`, `source_record_key`, `field_name`, `issue_type`, `severity` (`error`/`warning`), `raw_value`, `parsed_value`, `evidence_excerpt`, `classification`, `confidence` (`high`/`medium`/`low`), `human_reviewed (BOOL)`, `reviewed_by (FK NULL)`, `reviewed_at`, `message` | Immutable `raw_value`; `issue_type` distinguishes `invalid_date`, `inconsistent_date_range`, `missing_date`, `unusual_source_value`, `column_mismatch` |
| `processing_jobs` | `id (PK)`, `organization_id (FK)`, `batch_id (FK)`, `job_type`, `status`, `attempts`, `error_detail`, `started_at`, `finished_at` | Supports failure inspection & retry |
| `source_provenance` | `id (PK)`, `organization_id (FK)`, `batch_id (FK)`, `document_id (FK)`, `source_row`, `source_record_key`, `raw_payload (JSONB)`, `imported_at` | Preserves unmapped columns & exact raw row values |

---

## 3. Master Entities (Separated After Phase 0)

| Table | Key Columns | Constraints & Notes |
| :--- | :--- | :--- |
| `manufacturers` | `id (PK)`, `organization_id (FK)`, `external_reference`, `name`, `normalized_name`, `provenance_id (FK)` | Vehicle/equipment manufacturer (`MFGNAME`); distinct from upstream supplier |
| `suppliers` | `id (PK)`, `organization_id (FK)`, `external_reference`, `name`, `normalized_name`, `verification_status` (`verified`/`candidate`), `provenance_id (FK)` | Public text extractions enter only as `candidate` |
| `components` | `id (PK)`, `organization_id (FK)`, `component_code`, `name`, `description` | Normalized component taxonomy (`COMPNAME`) |
| `parts` | `id (PK)`, `organization_id (FK)`, `manufacturer_id (FK NULL)`, `supplier_id (FK NULL)`, `part_number_raw`, `part_number_normalized`, `is_anomalous_part_string (BOOL)`, `description`, `provenance_id (FK)` | Captures dirty `MFR_COMP_PTNO` safely |
| `part_revisions` | `id (PK)`, `organization_id (FK)`, `part_id (FK)`, `revision_code`, `make`, `model`, `model_year`, `effective_from`, `effective_to` | Revisions never merged silently |
| `entity_aliases` | `id (PK)`, `organization_id (FK)`, `entity_type`, `alias_value`, `canonical_entity_id`, `confidence`, `confirmed_by`, `confirmed_at` | Supports human-confirmed entity resolution |

---

## 4. Defect, Investigation, Recall Remedy, CAPA & Graph Tables

| Table | Key Columns | Constraints & Notes |
| :--- | :--- | :--- |
| `quality_records` | `id (PK)`, `organization_id (FK)`, `record_type` (`complaint`/`ncr`/`defect_report`), `external_reference`, `manufacturer_id (FK NULL)`, `supplier_id (FK NULL)`, `part_revision_id (FK NULL)`, `component_id (FK NULL)`, `defect_description`, `corrected_description`, `incident_date`, `date_status`, `severity_flags (JSONB)`, `status`, `provenance_id (FK)`, `updated_at` | Distinguishes `defect_description` (imported) vs. `corrected_description` (human-edited) |
| `investigations` | `id (PK)`, `organization_id (FK)`, `external_reference` (`NHTSA_ACTION_NUMBER`), `title`, `summary`, `source_type` (`nhtsa_investigation`/`internal_8d`), `current_stage` (`D1`..`D8`), `status`, `opened_date`, `closed_date`, `owner_id (FK NULL)`, `provenance_id (FK)` | Groups multi-row NHTSA investigation tuples cleanly |
| `investigation_records` | `organization_id (FK)`, `investigation_id (FK)`, `quality_record_id (FK)` | `PK(investigation_id, quality_record_id)` |
| `recall_campaigns` | `id (PK)`, `organization_id (FK)`, `campno`, `mfg_campno`, `manufacturer_id (FK)`, `influenced_by`, `potential_units_affected`, `report_received_date`, `mfg_begin_date`, `mfg_end_date`, `date_range_warning (BOOL)`, `defect_summary`, `consequence_summary`, `notes`, `do_not_drive`, `park_outside`, `provenance_id (FK)` | `UNIQUE(organization_id, campno)` |
| `recall_remedies` | `id (PK)`, `organization_id (FK)`, `recall_campaign_id (FK)`, `remedy_summary`, `owner_notification_date`, `provenance_id (FK)` | Strictly public recall remedy (`CORRECTIVE_ACTION`), **not** factory CAPA |
| `root_cause_hypotheses` | `id (PK)`, `organization_id (FK)`, `investigation_id (FK)`, `description`, `status` (`hypothesis`/`confirmed`/`rejected`), `confidence`, `reviewer_id (FK NULL)`, `reviewed_at` | Hypothesis vs. confirmed root cause enforced |
| `corrective_actions` | `id (PK)`, `organization_id (FK)`, `investigation_id (FK)`, `root_cause_id (FK NULL)`, `action_type` (`internal_capa`/`scar`/`containment`), `description`, `owner_id (FK NULL)`, `action_status`, `implementation_status`, `implemented_at` | Company CAPA workflow; unpopulated in NHTSA public demo |
| `verifications` | `id (PK)`, `organization_id (FK)`, `corrective_action_id (FK)`, `method`, `verification_status`, `verification_result`, `observation_period_days`, `verified_by (FK NULL)`, `verified_at`, `evidence_document_id (FK NULL)` | Defaults to `unknown_insufficient_evidence` |
| `recurrence_events` | `id (PK)`, `organization_id (FK)`, `related_action_id (FK NULL)`, `related_recall_id (FK NULL)`, `quality_record_id (FK NULL)`, `observed_at`, `evidence_excerpt` | Only created with explicit evidence |
| `graph_edges` | `id (PK)`, `organization_id (FK)`, `source_type`, `source_id`, `relationship_type`, `target_type`, `target_id`, `source_field`, `source_url_or_file`, `verification_status` (`structurally_linked_not_causal`/`official_source_document_link`/`human_confirmed`/`candidate`), `verification_rule`, `is_causal (BOOL DEFAULT false)`, `human_reviewed (BOOL DEFAULT false)`, `evidence_excerpt`, `provenance_id (FK)`, `created_method`, `created_at` | Captures full provenance, explicit verification rule, causal flag, and human-review status |

---

## 5. Retrieval, AI Evidence, Audit & Evaluation Tables

| Table | Key Columns | Constraints & Notes |
| :--- | :--- | :--- |
| `evidence_items` | `id (PK)`, `organization_id (FK)`, `source_type` (`record`/`document_page`/`investigation`/`recall`), `source_id`, `document_id (FK NULL)`, `page_number (INT NULL)`, `source_row (INT NULL)`, `content`, `tsv (TSVECTOR GENERATED)`, `metadata_json (JSONB)` | Unified citation target (`[EV-...]`) + GIN FTS index |
| `document_chunks` | `id (PK)`, `organization_id (FK)`, `evidence_item_id (FK)`, `chunk_index`, `chunk_text`, `token_count`, `char_start`, `char_end` | Links retrieval chunks directly to `evidence_items` |
| `document_embeddings` | `id (PK)`, `organization_id (FK)`, `chunk_id (FK)`, `model_name`, `embedding (VECTOR)`, `created_at` | Exact cosine search initially; HNSW index added after corpus benchmark |
| `audit_events` | `id (PK)`, `organization_id (FK)`, `actor_id (FK NULL)`, `event_type`, `resource_type`, `resource_id`, `details_json (JSONB)`, `created_at` | Append-only audit log |
| `retrieval_evaluations` | `id (PK)`, `organization_id (FK)`, `run_name`, `experiment_code` (`E1`..`E6`), `config_json`, `metrics_json`, `latency_ms_p50`, `latency_ms_p95`, `created_at` | Reproducible benchmark storage |
| `model_runs` | `id (PK)`, `organization_id (FK)`, `run_type`, `provider`, `model_name`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `abstained (BOOL)`, `citation_valid (BOOL)`, `created_at` | Cost, latency, and citation guard telemetry |
