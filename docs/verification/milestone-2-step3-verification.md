# Milestone 2 — Step 3 Verification Log

**Scope:** Configurable Schema Mapping Suggestions, Strict Human Confirmation, Provenance Preservation, and Versioned Mapping Templates (`Screen 5`), strictly before validation rules & import approval (`Step 4`).

**Status:** Passed (Alembic migration `0005` applied, Ruff lint clean, 12/12 live Pytest tests passing with 0 skipped, frontend TypeScript/Vite build clean, live HTTP `uvicorn` checks passed).

---

## 1. Delivered Components (Step 3 Only)

- **Database Schema & FORCE RLS ([0005_milestone2_step3_mapping.py](file:///e:/project/Intern/backend/migrations/versions/0005_milestone2_step3_mapping.py))**
  - Created [`MappingTemplate`](file:///e:/project/Intern/backend/app/models/mapping_template.py) (`mapping_templates`) with `UNIQUE(organization_id, name, version)` (`uq_mapping_templates_org_name_ver`) and PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` (`mapping_templates_tenant_isolation`).
  - Extended [`ImportBatch`](file:///e:/project/Intern/backend/app/models/import_batch.py#L16-L65) with `mapping_template_id`, `mapping_confirmed_by`, `mapping_confirmed_at`, and immutable `mapping_snapshot` (`JSONB`).
- **Schema Mapping & Guardrails ([services/mapping.py](file:///e:/project/Intern/backend/app/services/mapping.py))**
  - **`CANONICAL_FIELDS` Registry:** Explicitly separates `manufacturer_name` (`MFGNAME`/`MFR_NAME`) from `supplier_name`/`supplier_code`, and separates public `recall_remedy_text` (`CORRECTIVE_ACTION` in `nhtsa`) from internal `capa_action_text`/`verification_status`.
  - **[`suggest_mappings_for_batch`](file:///e:/project/Intern/backend/app/services/mapping.py#L486-L561):** Generates deterministic alias + inferred-type suggestions (or overlays an org-scoped saved `MappingTemplate`), surfaces explicit `confidence` and `is_ambiguous` rationale (e.g. `ODATE`, non-NHTSA `CORRECTIVE_ACTION`, unmatched columns), and ALWAYS requires human confirmation (`requires_confirmation=True`).
  - **[`confirm_batch_mapping`](file:///e:/project/Intern/backend/app/services/mapping.py#L564-L756):** Rejects unconfirmed rows (`confirmed_by_human=False` -> `400`), missing source columns (`400`), unknown canonical fields (`400`), duplicate canonical target assignments (`400`), `Ignore` decisions without an explicit reason (`< 3` chars -> `400`), and edits to `approved` batches (`409`). Stores immutable `mapping_snapshot` preserving unmapped/ignored flags, optionally creates the next auto-incremented version in `mapping_templates`, records a completed `ProcessingJob` (`job_type="mapping"`), and audits `batch.mapping_confirmed` + optional `mapping_template.created`.
- **Backend Endpoints ([api/v1/mapping.py](file:///e:/project/Intern/backend/app/api/v1/mapping.py), registered in [main.py](file:///e:/project/Intern/backend/app/main.py))**
  - `GET /api/v1/mapping/canonical-fields` (`OrgContext`)
  - `GET /api/v1/mapping-templates` (`OrgContext`)
  - `GET /api/v1/import-batches/{batch_id}/mapping-suggestions` (`ORG_ADMIN`)
  - `POST /api/v1/import-batches/{batch_id}/mapping` (`ORG_ADMIN`)
- **Frontend Screen 5 ([SchemaMappingPanel.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/SchemaMappingPanel.tsx) & [UploadPage.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/UploadPage.tsx))**
  - Supports loading saved versioned templates, editing per-column target fields or Ignore reasons, visual review warnings for ambiguous/unmatched columns, individual human confirmation checkboxes, preserving unmapped columns in `raw_payload`, and saving new template versions.

---

## 2. Commands Executed & Observed Results

### A. Alembic Migration

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Observed output:
- `Running upgrade 0004_milestone2_step2_inspection -> 0005_milestone2_step3_mapping, Milestone 2 Step 3: mapping_templates + import_batches mapping metadata + FORCE RLS.`

### B. Ruff Lint & Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests migrations scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v tests
```

Observed output:
- Ruff: `All checks passed!`
- Pytest (`12 passed, 1 warning in 32.88s`):
  - All 10 prior Milestone 0–2 Step 2 tests passed.
  - `tests/test_mapping_templates.py::test_deterministic_alias_rules_enforce_phase0_separations` — PASSED
  - `tests/test_mapping_templates.py::test_live_schema_mapping_human_confirmation_versioning_and_rls` — PASSED (tested pre-inspection `400`, engineer denial `403`, ambiguity flagging on `ODATE` and `EXTRA_COL`, rejection of unconfirmed/missing-reason/incomplete/duplicate mappings, immutable `v1` -> `v2` template versioning, cross-tenant template isolation `404`/`[]`, and direct PostgreSQL `FORCE RLS` on `mapping_templates`).

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed output:
- `tsc -b && vite build` exited with code `0` (`34 modules transformed`, `dist/assets/index-C5vbNpTt.js 204.47 kB`, built in `2.93s`).

### D. Live HTTP Verification Against `uvicorn`

Uploaded & inspected a test TSV with NHTSA columns + `EXTRA_NOTE` under `test-org-alpha`:
- `GET /import-batches/{id}/mapping-suggestions`: `200 OK`
- `POST /import-batches/{id}/mapping` with `confirmed_by_human=False`: `400 Bad Request`
- `POST /import-batches/{id}/mapping` with explicit human confirmation + `save_as_template_name`: `200 OK`, `batch.status == "mapped"`, `template.version == 1`
- `GET /mapping-templates` as `beta.admin`: Alpha template isolated (`True`)
- Cleaned up test file & template row after check (`204 No Content`).

---

## 3. Next Step (Deferred)

- **Milestone 2 — Step 4:** Deterministic Validation Engine (`invalid_date`, `inconsistent_date_range`, `missing_date`, `unusual_source_value`, `column_mismatch`), Validation Reports + CSV export (`Screen 6`), and Idempotent Batch Approval / Quality Record Persistence (`Screen 7`).
