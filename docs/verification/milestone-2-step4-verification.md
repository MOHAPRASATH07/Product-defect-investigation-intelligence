# Milestone 2 — Step 4 Verification Log

**Scope:** Deterministic Validation Engine, Validation Reports + CSV Export (`Screen 6`), and Idempotent Transactional Batch Approval / Provenance Persistence (`Screen 7`).

**Status:** Passed (Alembic migration `0006` applied, Ruff lint clean, 14/14 live Pytest tests passing with 0 skipped, frontend TypeScript/Vite build clean, live HTTP `uvicorn` end-to-end checks passed).

---

## 1. Delivered Components (Step 4)

- **Database Schema & FORCE RLS ([0006_milestone2_step4_validation_approval.py](file:///e:/project/Intern/backend/migrations/versions/0006_milestone2_step4_validation_approval.py))**
  - Added `import_batches.validation_summary` and `import_batches.approval_summary` (`JSONB`).
  - Created [`ValidationIssue`](file:///e:/project/Intern/backend/app/models/validation_issue.py) (`validation_issues`) preserving immutable `raw_value`, `parsed_value`, `evidence_excerpt`, `classification`, `confidence`, and human review state (`human_reviewed`, `reviewed_by`, `reviewed_at`).
  - Created [`SourceProvenance`](file:///e:/project/Intern/backend/app/models/imported_records.py#L24-L70) (`UNIQUE(organization_id, batch_id, import_file_id, source_row)`), separated [`Manufacturer`](file:///e:/project/Intern/backend/app/models/imported_records.py#L73-L106), [`Component`](file:///e:/project/Intern/backend/app/models/imported_records.py#L109-L133), [`Part`](file:///e:/project/Intern/backend/app/models/imported_records.py#L136-L172) (`is_anomalous_part_string`), [`RecallCampaign`](file:///e:/project/Intern/backend/app/models/imported_records.py#L175-L222) (`date_range_warning`), [`RecallRemedy`](file:///e:/project/Intern/backend/app/models/imported_records.py#L225-L259) (strictly separate from factory CAPA), and [`QualityRecord`](file:///e:/project/Intern/backend/app/models/imported_records.py#L262-L326) (`UNIQUE(organization_id, provenance_id)`).
  - Enabled `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on all 8 tables (`*_tenant_isolation`).
- **Validation & Idempotent Approval Service ([services/validation.py](file:///e:/project/Intern/backend/app/services/validation.py))**
  - [`validate_import_batch`](file:///e:/project/Intern/backend/app/services/validation.py#L208): Non-mutating row validation over mapped tabular files classifying `column_mismatch` (`error`), `missing_required` (`error`), `invalid_date` (`error`), `missing_date` (`warning`, including NHTSA `9999`/`99999999`), `inconsistent_date_range` (`warning`, e.g., `BGMAN > ENDMAN`), `unusual_source_value` (`warning`, e.g., prose in `part_number_raw` or non-integer counts), and `duplicate_candidate` (`warning`).
  - [`approve_import_batch`](file:///e:/project/Intern/backend/app/services/validation.py#L712): Guarded by `Idempotency-Key` + `batch.status == "approved"` check (returns `already_approved=True` with zero duplicate writes on retries; returns `409` if another batch reuses a key). Requires explicit `acknowledge_warnings=True` when warnings exist and `exclude_error_rows=True` when errors exist. Commits `SourceProvenance` (preserving unmapped/ignored columns in `raw_payload` JSONB) + master/defect entities inside a single database transaction.
  - [`retry_failed_batch`](file:///e:/project/Intern/backend/app/services/validation.py#L971): Safely resets `validation_failed -> mapped` or `inspection_failed -> uploaded` with audit logging.
- **Backend Endpoints ([api/v1/validation.py](file:///e:/project/Intern/backend/app/api/v1/validation.py), registered in [main.py](file:///e:/project/Intern/backend/app/main.py))**
  - `POST /api/v1/import-batches/{batch_id}/validate` (`ORG_ADMIN`)
  - `GET /api/v1/import-batches/{batch_id}/validation-issues` (`OrgContext`, paginated JSON + CSV formula-safe `?export=csv` download with `X-Content-Type-Options: nosniff`)
  - `POST /api/v1/import-batches/{batch_id}/validation-issues/{issue_id}/review` (`ORG_ADMIN`, `QUALITY_MANAGER`)
  - `POST /api/v1/import-batches/{batch_id}/approve` (`ORG_ADMIN`, `Idempotency-Key` header)
  - `POST /api/v1/import-batches/{batch_id}/retry` (`ORG_ADMIN`)
- **Frontend Screens 6 & 7 ([ValidationApprovalPanel.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/ValidationApprovalPanel.tsx) & [UploadPage.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/UploadPage.tsx))**
  - Renders validation metrics, severity filter, issue table with raw values & review checkboxes, CSV error/warning export, duplicate policy + `Idempotency-Key` approval controls, and processing jobs history.

---

## 2. Commands Executed & Observed Results

### A. Alembic Migration

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Observed output:
- `Running upgrade 0005_milestone2_step3_mapping -> 0006_m2_step4_validation_import, Milestone 2 Step 4: validation_issues, source_provenance, separated entities, FORCE RLS.`

### B. Ruff Lint & Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests migrations scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v tests
```

Observed output:
- Ruff: `All checks passed!`
- Pytest (`14 passed, 1 warning in 25.52s`):
  - All 12 prior Milestone 0–2 Step 3 tests passed.
  - `tests/test_validation_and_approval.py::test_date_classification_and_prose_part_detection` — PASSED
  - `tests/test_validation_and_approval.py::test_live_validation_csv_export_idempotent_approval_and_rls` — PASSED (tested engineer `403`, anomaly detection matching Phase 0 findings — `column_mismatch`, `invalid_date`, `inconsistent_date_range`, prose `unusual_source_value`, `retry` reset, CSV export with `nosniff`, blocking approval until warnings acknowledged & error rows excluded, `already_approved=True` idempotency, raw unmapped preservation `raw_payload->>'UNMAPPED_TAG'`, `is_anomalous_part_string=true`, `date_range_warning=true`, and PostgreSQL `FORCE RLS` across all 8 tables).

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed output:
- `tsc -b && vite build` exited with code `0` (`35 modules transformed`, `dist/assets/index-oSaoeP02.js 219.56 kB`, built in `2.43s`).

### D. Live HTTP End-to-End Verification Against `uvicorn`

Ran `upload -> inspect -> map -> validate -> csv export -> approve (x2) -> cross-tenant check` on `test-org-alpha` vs `test-org-beta`:
- `VALIDATE_SUMMARY`: `total_rows=3`, `valid_rows=1`, `warning_rows=1`, `error_rows=1` (`inconsistent_date_range: 1`, `unusual_source_value: 1`, `column_mismatch: 1`).
- `CSV_EXPORT`: `200 OK`, `X-Content-Type-Options: nosniff`.
- First approve with `Idempotency-Key`: `200 OK`, `already_approved: False`, `records_accepted: 2`, `records_excluded: 1`.
- Second approve with same `Idempotency-Key`: `200 OK`, `already_approved: True` (zero duplicates).
- Beta cross-tenant `GET /validation-issues`: `404 Not Found`.

---

## 3. Milestone 2 Completion Summary & Next Milestone

With Steps 1–4 complete, the entire **Data Onboarding Pipeline** (`Upload -> Inspect -> Map -> Validate -> Approve -> Provenance-Linked Import`, Screens 3–7) is verified and operational.

- **Next Recommended Milestone:** Quality Records Explorer (`Screens 8 & 9`), Investigation Creation & 8D Workspace (`Screens 10 & 11`), or genuine NHTSA curated subset ingestion script using this validated import pipeline.
