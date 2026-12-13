# Milestone 4 Verification Log

**Scope:** 8D Investigation Workspace (`Screens 10, 11, 15`), Root-Cause Confirmation Gates, CAPA & Effectiveness Verification, Recurrence Logging, and Candidate Supplier Extraction & Confirmation Queue (strictly before Evidence Graph / Hybrid Retrieval / Ollama RAG).

**Status:** Passed (Alembic revision `0007_m4_8d_suppliers` applied; `seed_dev_tenants.py` and `onboard_curated_nhtsa.py` executed idempotently into `public-nhtsa-demo`; Ruff clean; `16/16` live Pytest tests passing with `0` skipped; frontend `tsc -b && vite build` clean; live HTTP `uvicorn` verification passed).

---

## 1. Delivered Components (Milestone 4)

- **Schema & `FORCE ROW LEVEL SECURITY` ([0007_m4_8d_suppliers.py](file:///e:/project/Intern/backend/migrations/versions/0007_m4_8d_suppliers.py), [investigation.py](file:///e:/project/Intern/backend/app/models/investigation.py))**
  - Added 7 tenant-scoped tables under PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY`: `suppliers`, `investigations`, `investigation_records`, `root_cause_hypotheses`, `corrective_actions`, `verifications`, and `recurrence_events`.
  - Separated external NHTSA `recall_remedies` from internal `corrective_actions` (`implementation_status` defaults to `unknown_insufficient_evidence` or `implemented_awaiting_verification`) and separated OEM `manufacturers` from `suppliers` (`candidate` -> `verified` / `rejected`).
- **8D Workflow Gates & Candidate Supplier Service ([schemas/investigations.py](file:///e:/project/Intern/backend/app/schemas/investigations.py), [services/investigations.py](file:///e:/project/Intern/backend/app/services/investigations.py), [api/v1/investigations.py](file:///e:/project/Intern/backend/app/api/v1/investigations.py), [main.py](file:///e:/project/Intern/backend/app/main.py))**
  - [`extract_candidate_suppliers_from_sources`](file:///e:/project/Intern/backend/app/services/investigations.py#L72): Deterministically extracts candidates strictly from explicit `SUPPLIED BY ...` source text (never inventing suppliers from manufacturer names).
  - [`sync_nhtsa_investigations_from_records`](file:///e:/project/Intern/backend/app/services/investigations.py#L183): Groups onboarded `nhtsa_investigation` quality records idempotently into investigation workspaces (`21V972000`–`AQ08001`).
  - [`transition_investigation_stage`](file:///e:/project/Intern/backend/app/services/investigations.py#L635): Enforces Quality Manager RBAC (`Role.QUALITY_MANAGER`) and at least one `confirmed` root-cause hypothesis before advancing past `D4` (`D5`–`D8`).
  - [`approve_hypothesis`](file:///e:/project/Intern/backend/app/services/investigations.py#L750) & [`add_verification`](file:///e:/project/Intern/backend/app/services/investigations.py#L857): Restricted to `Role.QUALITY_MANAGER`; marking `verified_effective` requires `evidence_notes` (>=5 chars) or a tenant-scoped `evidence_document_id`.
  - [`add_recurrence_event`](file:///e:/project/Intern/backend/app/services/investigations.py#L934): Verifies optional tenant ownership of linked records/recalls and transitions the related action's `implementation_status` to `recurrence_observed`.
- **Seed & Curated Onboarding Updates ([seed_dev_tenants.py](file:///e:/project/Intern/backend/scripts/seed_dev_tenants.py), [onboard_curated_nhtsa.py](file:///e:/project/Intern/backend/scripts/onboard_curated_nhtsa.py))**
  - Added `alpha.manager@test-tenant.local` (`Role.QUALITY_MANAGER`) and fixed per-tenant `db.flush()` before switching `app.current_organization_id` across `audit_events` RLS inserts.
  - Granted `alpha.manager@test-tenant.local` active membership in `public-nhtsa-demo` and integrated grouped NHTSA investigation & candidate supplier sync into `onboard_curated_nhtsa.py`.
- **Frontend Screens 10, 11, 15 & Candidate Suppliers ([InvestigationsPage.tsx](file:///e:/project/Intern/frontend/src/features/investigations/InvestigationsPage.tsx), [InvestigationWorkspace.tsx](file:///e:/project/Intern/frontend/src/features/investigations/InvestigationWorkspace.tsx), [CandidateSuppliersPanel.tsx](file:///e:/project/Intern/frontend/src/features/investigations/CandidateSuppliersPanel.tsx), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx))**
  - Filterable investigation explorer, Screen 10 8D creation drawer with recall campaign & quality record selectors, Screen 11 two-column 8D workspace (`D1`–`D8` stepper, D4 hypotheses + manager confirmation, D5–D7 internal CAPA, Screen 15 effectiveness verification, recurrence logging, and side-by-side NHTSA Recall Remedy + Part 573 PDF previewer), and Candidate Suppliers confirmation queue.

---

## 2. Commands Executed & Observed Results

### A. Migration, QA Seed, & Curated NHTSA Onboarding

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\seed_dev_tenants.py
.\.venv\Scripts\python.exe scripts\onboard_curated_nhtsa.py
```

Observed results:
- `alembic upgrade head`: upgraded `0006_m2_step4_validation_import -> 0007_m4_8d_suppliers`.
- `seed_dev_tenants.py` (executed twice consecutively): exited `0` both times (`test-org-alpha` and `test-org-beta`, idempotent with `alpha.manager@test-tenant.local`).
- `onboard_curated_nhtsa.py` (executed twice cleanly after M4 sync fix): `already_approved` across existing curated NHTSA batches (`245` recalls, `139` investigations, `80` complaints, `16` Part 573 PDFs) and populated `10` grouped `nhtsa_investigation` entities plus `2` candidate suppliers (`AMERICAN SEATING` from record `82058`, `TREDIT TIRE & WHEEL CO` from `AQ08001`), returning `created_count: 0` on repeat runs.

### B. Ruff Lint & Full Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v
```

Observed results:
- Ruff: `All checks passed!`
- Pytest: **`16 passed, 1 warning in 44.17s`** (`0` failed, `0` skipped), including [test_investigations_8d_and_suppliers.py](file:///e:/project/Intern/backend/tests/test_investigations_8d_and_suppliers.py) verifying candidate supplier extraction & review, 8D creation, unconfirmed hypothesis default, `403` manager-only gates (`approve_hypothesis`, `D4 -> D5`, `D8`, `add_verification`), `400` gate checks (missing confirmed root cause / missing verification evidence), recurrence logging (`recurrence_observed`), cross-tenant `404`/`403` isolation, and PostgreSQL `FORCE ROW LEVEL SECURITY` (`0` leaked rows across all 7 M4 tables as `sqip_app`).

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed results:
- `tsc -b && vite build` exited `0` (`40 modules transformed`, `dist/assets/index-P38fd3Mx.js 292.91 kB`, built in `3.95s`).

### D. Live HTTP Verification (`uvicorn` against `public-nhtsa-demo` & `test-org-beta`)

- `GET /api/v1/health`: `database_connected=true`, `database_role="sqip_app"`, `pgvector_version="1.0.0"`, `alembic_revision="0007_m4_8d_suppliers"`.
- `GET /api/v1/investigations` (as `alpha.engineer` in `public-nhtsa-demo`): `total=10` (`21V972000`, `22V709000`, `22V796000`, `22V867000`, `23V094000`, `23V162000`, `23V210000`, `23V236000`, `24V031`, `AQ08001`).
- `GET /api/v1/investigations/{23V236000_id}`: `current_stage="D4"`, `2` linked records, `2` linked PDFs (`23V236000_RCLRPT-23V236-7712.PDF`, `23V236000_RMISC-23V236-8289.pdf`).
- `GET /api/v1/suppliers/candidates`: `403` for `alpha.admin`, `200` for `alpha.engineer` returning `[('AMERICAN SEATING', 'candidate', '82058'), ('TREDIT TIRE & WHEEL CO', 'candidate', 'AQ08001')]`.
- `POST /api/v1/investigations/{23V236000_id}/stage-transition` (`D5`): `403` for `alpha.engineer`; `400` for `alpha.manager` (no confirmed root cause).
- Cross-tenant checks (`beta.admin`): `403` with `public-nhtsa-demo` header; `404` with `test-org-beta` header targeting demo investigation ID.

---

## 3. Next Milestone (Not Started Yet)

- **Milestone 5:** Evidence Graph (`graph_edges`, relationship provenance, `NHTSA_ACTION_NUMBER` & superseded campaign links, graph expansion API + `Screen 13` interactive Evidence Graph view).
- **Milestone 6 / 7:** Hybrid Retrieval (`BM25` + dense embeddings + optional `ColBERT` ablation, reranking, evaluation benchmarks) and Evidence-Grounded RAG with **Ollama** (`Screen 14`).
