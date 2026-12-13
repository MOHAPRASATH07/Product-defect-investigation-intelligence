# Milestone 2 — Step 2 Verification Log

**Scope:** File Inspection, Bounded Tabular Profiling, and PDF/DOCX Page & Table Extraction (`Screen 4`), strictly before configurable schema mapping (`Step 3`) and validation/approval (`Step 4`).

**Status:** Passed (Alembic migration `0004` applied, Ruff lint clean, 10/10 live Pytest tests passing with 0 skipped, frontend TypeScript/Vite build clean, live HTTP inspection & cross-tenant verification passed on genuine Phase 0 NHTSA PDFs).

---

## 1. Delivered Components (Step 2 Only)

- **Database Schema & RLS ([0004_milestone2_step2_inspection.py](file:///e:/project/Intern/backend/migrations/versions/0004_milestone2_step2_inspection.py))**
  - Added `import_files.inspection_summary` (`JSONB`) for tabular/document structural metrics and warnings.
  - Added `document_pages` ([DocumentPage](file:///e:/project/Intern/backend/app/models/document_page.py)) with `UNIQUE(document_id, page_number)` (`uq_document_pages_doc_page`), `extracted_text`, `extraction_method`, `confidence`, `tables_json`, `warnings_json`, `char_count`, `image_count`, and PostgreSQL `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` (`document_pages_tenant_isolation`).
- **Bounded Parsing & Inspection Service ([services/inspection.py](file:///e:/project/Intern/backend/app/services/inspection.py))**
  - **CSV/TSV/XLSX Profiler ([`inspect_tabular_file`](file:///e:/project/Intern/backend/app/services/inspection.py#L120-L173)):** Detects encoding (`utf-8-sig`, `utf-8`, `cp1252` fallback, or `xlsx-xml`), delimiter (`csv.Sniffer` / `\t`), XLSX sheet names, header names, empty columns, duplicate headers, deterministic column type inference (`integer`, `number`, `date_yyyymmdd`, `date_iso`, `boolean`, `mixed`, `empty`), 5 raw sample rows, and row-width mismatch counts/previews bounded by `Settings.max_tabular_inspect_rows` (`200,000`).
  - **PDF & DOCX Extractor ([`_extract_pdf_pages`](file:///e:/project/Intern/backend/app/services/inspection.py#L343-L398), [`_extract_docx_pages`](file:///e:/project/Intern/backend/app/services/inspection.py#L401-L454)):** Uses `pdfplumber` (with `pypdf` per-page fallback) for PDFs bounded by `Settings.max_pdf_pages` (`200`), and `python-docx` for DOCX paragraphs and tables. Strips `\x00` bytes before PostgreSQL storage. When a PDF page has `< 40` extracted characters and no Tesseract binary is present on host (`tesseract` unavailable), explicitly marks `extraction_method="pdfplumber_low_text"`, `confidence="low"`, and warning `"scanned_or_low_text_page_ocr_unavailable"` instead of failing silently.
  - **Batch Runner ([`inspect_import_batch`](file:///e:/project/Intern/backend/app/services/inspection.py#L477-L570)):** Idempotently re-runs inspection inside a `ProcessingJob` (`job_type="inspect"`), replaces prior `DocumentPage` rows cleanly for re-inspections, preserves failure status (`inspection_failed`) on errors, and writes `batch.inspected` audit events.
- **API Routes ([api/v1/uploads.py](file:///e:/project/Intern/backend/app/api/v1/uploads.py))**
  - `POST /api/v1/import-batches/{batch_id}/inspect` (`ORG_ADMIN` required; blocked if batch is `approved` (`409`) or empty (`400`)).
  - `GET /api/v1/documents/{document_id}/pages` (`OrgContext`; returns extracted `document_pages` ordered by `page_number`).
- **Frontend Screen 4 ([FileInspectionPanel.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/FileInspectionPanel.tsx) & [UploadPage.tsx](file:///e:/project/Intern/frontend/src/features/onboarding/UploadPage.tsx))**
  - Added **Inspect Batch Files** trigger (`org_admin`) and per-file **Inspect Details** viewer displaying tabular profiles/warnings/mismatches alongside an accessible per-page PDF/DOCX text and detected-table inspector.

---

## 2. Commands Executed & Observed Results

### A. Alembic Migration

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Observed output:
- `Running upgrade 0003_milestone2_uploads_batches -> 0004_milestone2_step2_inspection, Milestone 2 Step 2: document_pages + import_files.inspection_summary + FORCE RLS.`

### B. Ruff Lint & Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests migrations scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v tests
```

Observed output:
- Ruff: `All checks passed!`
- Pytest (`10 passed, 1 warning in 27.86s`):
  - All 7 prior Milestone 0–2 Step 1 tests passed.
  - `tests/test_inspection_extraction.py::test_tabular_profiler_detects_encoding_headers_mismatches_and_xlsx` — PASSED
  - `tests/test_inspection_extraction.py::test_docx_extraction_extracts_paragraphs_and_tables` — PASSED
  - `tests/test_inspection_extraction.py::test_live_batch_inspection_genuine_pdf_idempotency_and_rls` — PASSED (tested against genuine `23V236000_RCLRPT-23V236-7712.PDF` + TSV upload, `403` for engineer trigger, `200` for admin inspect, `200` for engineer reading extracted pages, idempotent re-inspection `attempts == 2`, `403`/`404` cross-tenant checks, and direct PostgreSQL `FORCE RLS` queries on `document_pages`).

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed output:
- `tsc -b && vite build` exited with code `0` (`33 modules transformed`, `dist/assets/index-Cw-gqjzg.js 192.49 kB`, built in `3.11s`).

### D. Live HTTP Verification Against `uvicorn`

Uploaded genuine Phase 0 NHTSA PDFs `23V236000_RCLRPT-23V236-7712.PDF` and `23V236000_RMISC-23V236-8289.pdf` into a batch as `alpha.admin@test-tenant.local`:
- `alpha.engineer` calling `POST /api/v1/import-batches/{batch_id}/inspect`: `403 Forbidden`.
- `alpha.admin` calling `POST /api/v1/import-batches/{batch_id}/inspect`: `200 OK`, `batch.status == "inspected"`:
  - `23V236000_RCLRPT-23V236-7712.PDF`: `3` pages, `4510` chars extracted, `14` tables detected, method `['pdfplumber']`.
  - `23V236000_RMISC-23V236-8289.pdf`: `3` pages, `5492` chars extracted, `3` tables detected, method `['pdfplumber']`.
- `alpha.engineer` calling `GET /api/v1/documents/{doc_id}/pages`: `200 OK` (`total_pages: 3` on each).
- `beta.admin` calling `GET /api/v1/documents/{doc_id}/pages`: `404 Not Found`.
- Deleted both test files afterward (`204 No Content`).

---

## 3. Known Limitations & Remaining Milestone 2 Steps

- **OCR Fallback Dependency:** `tesseract` is not installed on this Windows machine (`tesseract_not_found`), so scanned image-only PDF pages will be explicitly flagged with `confidence="low"` and warning `scanned_or_low_text_page_ocr_unavailable` until Tesseract OCR or Docling OCR workers are provisioned.
- **Step 3 (Next):** Configurable schema mapping suggestions & versioned `mapping_templates` (`Screen 5`).
- **Step 4:** Deterministic validation engine (`invalid_date`, `inconsistent_date_range`, `column_mismatch`, etc.), validation report export (`Screen 6`), and idempotent batch import approval (`Screen 7`).
