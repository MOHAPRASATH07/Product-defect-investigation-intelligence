# Milestone 2 — Step 1 Verification Log

**Scope:** Secure File Upload, Content-Signature Verification, Private Tenant-Isolated Storage, and Metadata Persistence (NO parsing, OCR, schema mapping, embeddings, or RAG mixed into Step 1).

**Status:** Passed (Database migration applied, Ruff lint clean, 7/7 live Pytest tests passing with 0 skipped, frontend production build clean, live HTTP `uvicorn` upload/download/cross-tenant verification passed).

---

## 1. Delivered Components (Step 1 Only)

- **Database Migration & Models (`0003_milestone2_uploads_batches`)**
  - Tables: `documents`, `import_batches`, `import_files`, `processing_jobs` in [0003_milestone2_uploads_batches.py](file:///e:/project/Intern/backend/migrations/versions/0003_milestone2_uploads_batches.py)
  - Models: [document.py](file:///e:/project/Intern/backend/app/models/document.py), [import_batch.py](file:///e:/project/Intern/backend/app/models/import_batch.py)
  - All four tables enforce `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` scoped by `current_setting('app.current_organization_id', true)::uuid`, matching Milestone 1's strict `sqip_migrator` vs `sqip_app` (`NOSUPERUSER NOBYPASSRLS`) separation.
- **Upload Security & Private Storage ([services/uploads.py](file:///e:/project/Intern/backend/app/services/uploads.py))**
  - Sanitizes client filenames via `Path(raw_name).name`, strips control characters, rejects path traversal/empty basenames, and stores bytes under UUID-generated filenames (`{organization_id}/{batch_id}/{uuid}{ext}`) checked with `is_relative_to(storage_root)`.
  - Streams uploads to `.part` temporary files while computing SHA-256 and enforcing `Settings.max_upload_bytes` (default `104857600` bytes / 100 MB), cleaning up `.part` files on failure (`413`).
  - Validates file contents (never trusting browser `Content-Type` or extension alone):
    - `.pdf`: requires `%PDF-` header bytes.
    - `.docx` / `.xlsx`: validates ZIP central directory + required OOXML prefixes (`word/` for DOCX, `xl/` for XLSX) and caps total uncompressed size at `Settings.max_zip_uncompressed_bytes` (250 MB decompression bomb guard).
    - `.csv` / `.tsv`: rejects forbidden binary magic headers (`%PDF-`, `PK\x03\x04`, `MZ`, `\x7fELF`, PNG/JPEG/GIF) and requires valid UTF-8 or Windows-1252 text without NUL bytes.
- **API Endpoints ([api/v1/uploads.py](file:///e:/project/Intern/backend/app/api/v1/uploads.py))**
  - `POST /api/v1/uploads` (`ORG_ADMIN` required)
  - `GET /api/v1/import-batches` (`OrgContext`)
  - `GET /api/v1/import-batches/{batch_id}` (`OrgContext`)
  - `DELETE /api/v1/import-batches/{batch_id}/files/{file_id}` (`ORG_ADMIN` required; blocked if batch is `approved`)
  - `GET /api/v1/documents/{document_id}/download` (`OrgContext`; returns `X-Content-Type-Options: nosniff`)
- **Frontend Screen 3 ([UploadPage.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/UploadPage.tsx))**
  - Accessible drag-and-drop & file picker UI wired into the `Data Onboarding` workspace view in [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx).
  - Supports uploading `.csv`, `.tsv`, `.xlsx`, `.pdf`, `.docx`, source-domain selection (`nhtsa`, `company_export`, `other`), optional source URL provenance, batch file listing, authorized downloads, and pre-approval file removal.

---

## 2. Commands Executed & Observed Results

### A. Alembic Migration

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Observed output:
- `Running upgrade 0002_milestone1_auth_rbac_rls -> 0003_milestone2_uploads_batches, Milestone 2 Step 1: documents, import_batches, import_files, processing_jobs + FORCE RLS.`
- Exit code `0`.

### B. Ruff Lint & Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests migrations scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v tests
```

Observed output:
- Ruff: `All checks passed!`
- Pytest (`7 passed, 1 warning in 39.69s`):
  1. `tests/test_auth_rbac_rls.py::test_password_hashing_and_jwt_validation` — PASSED
  2. `tests/test_auth_rbac_rls.py::test_auth_rbac_audit_and_cross_tenant_rls` — PASSED
  3. `tests/test_foundation.py::test_app_boots_and_openapi_registered` — PASSED
  4. `tests/test_foundation.py::test_health_degraded_when_db_unavailable` — PASSED
  5. `tests/test_foundation.py::test_live_postgres_pgvector_roles_and_health` — PASSED
  6. `tests/test_uploads_security.py::test_upload_signature_and_filename_sanitization` — PASSED
  7. `tests/test_uploads_security.py::test_secure_upload_private_storage_and_cross_tenant_isolation` — PASSED (tested against genuine Phase 0 Part 573 PDF `data/public_sources/nhtsa/pdfs/23V236000_RCLRPT-23V236-7712.PDF`, 401/403/415/413 rejection, SHA-256 verification, cross-tenant 404/403 denial, direct PostgreSQL `FORCE RLS` checks across all 4 tables, and file removal cleanup).

*(Note: During verification, `DELETE /import-batches/{batch_id}/files/{file_id}` initially hit two bugs caught and fixed before final tests: FastAPI PEP-563 `-> None` 204 status assertion — fixed by returning `Response(status_code=status.HTTP_204_NO_CONTENT)` with `response_class=Response` — and an `SAWarning` on cascading `import_files` delete ordering — fixed by `db.flush()` after deleting `ImportFile` before deleting `Document`.)*

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed output:
- `tsc -b && vite build` exited with code `0` (`32 modules transformed`, `dist/assets/index-vfRLxQpL.js 178.29 kB`, built in `2.83s`).

### D. Live HTTP Verification Against `uvicorn`

Started `uvicorn app.main:app` against live PostgreSQL with idempotent seeded test tenants (`test-org-alpha`, `test-org-beta`) and exercised:
- Upload of genuine `23V236000_RCLRPT-23V236-7712.PDF` as `alpha.admin@test-tenant.local`: `201 Created`, `sha256` matched disk bytes, stored privately under `storage/{alpha_org}/{batch_id}/`.
- Authorized download as Alpha admin: `200 OK`, `X-Content-Type-Options: nosniff`, downloaded bytes SHA-256 matched source PDF.
- Cross-tenant checks as `beta.admin@test-tenant.local`: `403 Forbidden` with Alpha `X-Organization-Id` header; `404 Not Found` querying Alpha document ID under Beta org context.
- Spoofed PDF upload (`spoofed.pdf` with plain text payload, `Content-Type: application/pdf`): `415 Unsupported Media Type` (`File content does not match PDF signature (%PDF-)`).
- File deletion via `DELETE /api/v1/import-batches/{batch_id}/files/{file_id}`: `204 No Content`, file removed from `storage/` disk.

---

## 3. Out of Scope for Step 1 (Deferred to Subsequent Milestone 2 Steps)

- **Step 2:** CSV/XLSX header, row count, empty/duplicate column inspection & PDF/DOCX text/page/table extraction (`Screen 4`).
- **Step 3:** Configurable schema mapping & templates (`Screen 5`).
- **Step 4:** Data validation rules, anomaly preservation (`BGMAN > ENDMAN`, prose in part numbers), validation reports, and idempotent batch approval (`Screens 6–7`).
