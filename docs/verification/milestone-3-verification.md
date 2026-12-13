# Milestone 3 Verification Log

**Scope:** Quality Records Explorer (`Screens 8 & 9`), Recall Campaigns & Remedies View, Human Correction Layer, and Curated Genuine NHTSA Onboarding (strictly before Evidence Graph / Hybrid Retrieval / RAG).

**Status:** Passed (Curated genuine NHTSA dataset — 464 structured records + 16 Part 573 PDFs — onboarded idempotently through the real SQIP pipeline into `public-nhtsa-demo`; Ruff clean; 15/15 live Pytest tests passing; frontend Vite build clean; live HTTP `uvicorn` verification passed).

---

## 1. Delivered Components (Milestone 3)

- **TSV Quote Handling Discovery & Fix ([inspection.py](file:///e:/project/Intern/backend/app/services/inspection.py), [validation.py](file:///e:/project/Intern/backend/app/services/validation.py))**
  - Testing against genuine NHTSA `FLAT_RCL_POST_2010.zip` uncovered unescaped `"` inch/quote characters inside defect narratives causing Python's default `csv.reader(..., delimiter="\t")` to swallow lines across rows (`184` parsed rows instead of `245`). Added shared `build_delimited_reader` using `csv.QUOTE_NONE` for raw `.tsv` files, yielding all `245` recall rows cleanly with exact `29` columns each.
  - Updated `approve_import_batch` (`services/validation.py`) to classify `nhtsa_investigation` rows cleanly and fall back to `report_received_date` / `opened_date` when `incident_date` is absent.
- **Quality Records & Recall Campaigns Backend ([schemas/records.py](file:///e:/project/Intern/backend/app/schemas/records.py), [services/records.py](file:///e:/project/Intern/backend/app/services/records.py), [api/v1/records.py](file:///e:/project/Intern/backend/app/api/v1/records.py))**
  - [`list_quality_records`](file:///e:/project/Intern/backend/app/services/records.py#L111) (`GET /api/v1/quality-records`): Filterable paginated list across `q`, `record_type`, `date_status`, `status`, `campno`, `batch_id`, and date ranges (`counts_by_type`).
  - [`get_quality_record_detail`](file:///e:/project/Intern/backend/app/services/records.py#L211) (`GET /api/v1/quality-records/{record_id}`): Returns immutable `defect_description` alongside `corrected_description`, separated `manufacturer` vs. `supplier_status="Unknown / Not Present in Source"`, separated `recall_remedy` vs. `internal_capa_status="Unknown / Not Present in Source"`, full `provenance.raw_payload`, linked Part 573 PDFs (`linked_documents`), and `edit_history`.
  - [`update_quality_record`](file:///e:/project/Intern/backend/app/services/records.py#L311) (`PATCH /api/v1/quality-records/{record_id}`): Records human annotations in `corrected_description` + `status` without ever mutating `defect_description`, writing `quality_record.corrected` audit events.
  - [`list_recall_campaigns`](file:///e:/project/Intern/backend/app/services/records.py#L361) & [`get_recall_campaign_detail`](file:///e:/project/Intern/backend/app/services/records.py#L444) (`GET /api/v1/recall-campaigns`, `GET /api/v1/recall-campaigns/{campaign_id}`).
- **Reproducible Curated Genuine NHTSA Onboarding ([onboard_curated_nhtsa.py](file:///e:/project/Intern/backend/scripts/onboard_curated_nhtsa.py))**
  - Extracts real rows verbatim from `FLAT_RCL_POST_2010.zip` (`245` rows across 14 campaigns including `23V236000`, `22V796000`, `10V610000`, `22V176000`), `FLAT_INV.zip` (`139` rows across curated investigations including `PE22004`, `PE21019`, `AQ08001`), `COMPLAINTS_RECEIVED_2025-2026.zip` (`80` rows), and all `16` curated PDFs under `data/public_sources/nhtsa/pdfs/`.
  - Onboards into workspace `public-nhtsa-demo` (`"NHTSA Public Defect Demo"`, separate from `test-org-alpha`/`test-org-beta`) strictly through the real SQIP pipeline (`upload -> inspect -> map -> validate -> approve`). Idempotent on repeated execution (`already_approved` / `already_inspected`).
- **Frontend Screens 8 & 9 ([QualityRecordsPage.tsx](file:///e:/project/Intern/frontend/src/features/records/QualityRecordsPage.tsx), [RecordDetailPanel.tsx](file:///e:/project/Intern/frontend/src/features/records/RecordDetailPanel.tsx), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx))**
  - Searchable/filterable explorer (`Quality Records` & `Recall Campaigns` views), immutable-vs-corrected side-by-side detail editor, raw `raw_payload` JSONB table, inline extracted Part 573 PDF page previewer, and audit edit history.

---

## 2. Commands Executed & Observed Results

### A. Curated Genuine NHTSA Onboarding & Idempotency

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\python.exe scripts\onboard_curated_nhtsa.py --reset
.\.venv\Scripts\python.exe scripts\onboard_curated_nhtsa.py
```

Observed results:
- `recalls_batch`: `245` rows extracted -> `245` accepted, `14` campaigns, `11` manufacturers, `13` components, `16` parts; validation preserved `30` `inconsistent_date_range` (`BGMAN > ENDMAN`), `414` `missing_date`, and `136` `unusual_source_value` (`22V796000` prose PN) warnings.
- `investigations_batch`: `139` rows -> `139` accepted across `9` linked campaigns.
- `complaints_batch`: `80` rows -> `80` accepted (`80` clean valid rows).
- `part573_pdfs_batch`: `16` PDFs inspected (`status="inspected"`).
- Second immediate execution returned `already_approved` / `already_inspected` across all 4 batches with zero duplicates.

### B. Ruff Lint & Full Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests migrations scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v tests
```

Observed results:
- Ruff: `All checks passed!`
- Pytest (**`15 passed, 1 warning in 43.26s`**, `0` failed, `0` skipped), including [test_quality_records_and_recalls.py](file:///e:/project/Intern/backend/tests/test_quality_records_and_recalls.py) verifying search/filter, linked Part 573 PDFs, immutable `defect_description` vs. human `corrected_description`, audit history, recall campaign `date_range_warning`, and Beta cross-tenant `404` isolation.

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed results:
- `tsc -b && vite build` exited with code `0` (`37 modules transformed`, `dist/assets/index-CiOZV9Tz.js 245.22 kB`, built in `2.52s`).

### D. Live HTTP Verification Against `public-nhtsa-demo` & `test-org-beta`

- `GET /api/v1/quality-records` (as `alpha.engineer` in `public-nhtsa-demo`): `total=464` (`recall_item: 245`, `nhtsa_investigation: 139`, `complaint: 80`).
- `GET /api/v1/quality-records/{id}` for `23V236000`: `manufacturer="Kia America, Inc."`, `supplier_status="Unknown / Not Present in Source"`, `internal_capa_status="Unknown / Not Present in Source"`, `linked_documents=['23V236000_RCLRPT-23V236-7712.PDF', '23V236000_RMISC-23V236-8289.pdf']`.
- `GET /api/v1/recall-campaigns?date_range_warning=true`: returned `['10V610000']`.
- Cross-tenant checks (`beta.admin`): `404 Not Found` on Alpha/Demo record ID; `403 Forbidden` with `public-nhtsa-demo` header.

---

## 3. Next Milestone (Not Started Yet)

- **Milestone 4 / 5:** 8D Investigation Workspace (`Screens 10, 11, 15`), hypothesis vs. manager-confirmed root cause gates, candidate supplier confirmation, followed by **Evidence Graph** (`Screen 13`) and **Hybrid Retrieval + Grounded RAG** (`Screen 14`).
