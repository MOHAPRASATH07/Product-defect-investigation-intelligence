# REST API Contract (`/api/v1`)

**Conventions:**
- All endpoints (except `/api/v1/auth/login` and `/api/v1/health`) require a valid JWT (`Authorization: Bearer <token>`) and active organization membership (`X-Organization-Id: <uuid>` or token-scoped org).
- All responses use Pydantic v2 schemas; errors return a consistent envelope: `{"error": {"code": "...", "message": "...", "details": {...}}}`.
- Backend enforces RBAC matrix (`org_admin`, `quality_manager`, `quality_engineer`) and sets PostgreSQL `SET LOCAL app.current_organization_id` per transaction.

---

## 1. Auth, Workspace & Team Endpoints

| Method | Endpoint | Purpose | Auth / Role |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | DB connectivity & migration version check | Public |
| `GET` | `/api/v1/overview` | SQL-aggregated tenant metrics, CAPA N/A status & recent activity (Screen 2) | Org Member |
| `POST` | `/api/v1/auth/login` | Authenticate user & list accessible orgs | Public |
| `GET` | `/api/v1/me` | Current user profile & memberships | Authenticated |
| `POST` | `/api/v1/organizations` | Create organization workspace | Authenticated |
| `GET` | `/api/v1/organizations/current` | Current workspace config & stats | Org Member |
| `PATCH` | `/api/v1/organizations/current/settings` | Update retention, workflow & required fields | `org_admin` |
| `GET` | `/api/v1/members` | List workspace members | `org_admin`, `quality_manager` |
| `POST` | `/api/v1/members` | Invite/add user with role | `org_admin` |
| `PATCH` | `/api/v1/members/{member_id}` | Change role or deactivate member | `org_admin` |

---

## 2. Data Onboarding, Mapping, Validation & Import Endpoints

| Method | Endpoint | Purpose | Auth / Role |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/uploads` | Multipart file upload (magic-byte + size validated) → creates `import_batch` | `org_admin` (configurable) |
| `GET` | `/api/v1/import-batches` | List import batches with status & counts | Org Member |
| `GET` | `/api/v1/import-batches/{id}` | Inspect batch files, inspection summary, and processing jobs | Org Member |
| `POST` | `/api/v1/import-batches/{id}/inspect` | Trigger/re-run file & PDF inspection (Docling/OCR/CSV profiler) | `org_admin` |
| `GET` | `/api/v1/import-batches/{id}/mapping-suggestions` | Deterministic + optional AI canonical mapping suggestions | `org_admin` |
| `POST` | `/api/v1/import-batches/{id}/mapping` | Confirm mapping & optionally save versioned `mapping_template` | `org_admin` |
| `POST` | `/api/v1/import-batches/{id}/validate` | Run deterministic validator (`invalid_date`, `inconsistent_date_range`, etc.) | `org_admin` |
| `GET` | `/api/v1/import-batches/{id}/validation-issues` | Paginated validation errors & warnings + CSV export | Org Member |
| `POST` | `/api/v1/import-batches/{id}/approve` | **Idempotent** transactional import approval (`Idempotency-Key` header) | `org_admin` (configurable) |
| `POST` | `/api/v1/import-batches/{id}/retry` | Retry failed processing job safely | `org_admin` |
| `GET` | `/api/v1/documents/{id}/download` | Authorized private file download (audited) | Org Member |
| `GET` | `/api/v1/documents/{id}/pages` | Extracted PDF/DOCX pages & table metadata | Org Member |

---

## 3. Quality Records, Recall Campaigns, Manufacturers, Suppliers & Parts

| Method | Endpoint | Purpose | Auth / Role |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/quality-records` | Filterable list (`manufacturer`, `supplier`, `part`, `date_range`, `status`, `batch_id`, `q`) | Org Member |
| `GET` | `/api/v1/quality-records/{id}` | Record detail with raw vs. corrected fields & provenance | Org Member |
| `PATCH` | `/api/v1/quality-records/{id}` | Record human correction (preserves imported source text untouched) | `quality_engineer`, `quality_manager` |
| `GET` | `/api/v1/recall-campaigns` | Search/filter imported recall campaigns & `recall_remedies` | Org Member |
| `GET` | `/api/v1/recall-campaigns/{id}` | Recall detail, affected parts, linked investigations, and PDFs | Org Member |
| `GET` | `/api/v1/suppliers/candidates` | List text-extracted candidate suppliers awaiting human confirmation | `quality_engineer`, `quality_manager` |
| `POST` | `/api/v1/suppliers/candidates/{id}/confirm` | Confirm or reject a candidate supplier entity & link | `quality_engineer`, `quality_manager` |

---

## 4. Investigations, Hypotheses, Corrective Actions & Verification

| Method | Endpoint | Purpose | Auth / Role |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/investigations` | Create investigation (8D workspace) | `quality_engineer`, `quality_manager` |
| `GET` | `/api/v1/investigations` | Filterable investigations list | Org Member |
| `GET` | `/api/v1/investigations/{id}` | Investigation detail, linked incidents/recalls, hypotheses, actions | Org Member |
| `POST` | `/api/v1/investigations/{id}/stage-transition` | Advance 8D stage (enforces manager approval gates for D4/D8) | Role-checked |
| `POST` | `/api/v1/investigations/{id}/hypotheses` | Add root-cause hypothesis (`status=hypothesis`) | `quality_engineer`, `quality_manager` |
| `POST` | `/api/v1/investigations/{id}/hypotheses/{hyp_id}/approve` | Confirm root cause (`quality_manager` only) | `quality_manager` |
| `POST` | `/api/v1/investigations/{id}/actions` | Add containment / internal CAPA / SCAR action | `quality_engineer`, `quality_manager` |
| `POST` | `/api/v1/actions/{id}/verifications` | Record effectiveness verification + supporting document (`quality_manager` approval) | `quality_manager` |

---

## 5. Hybrid Search, Graph, Evidence Assistant, Audit & Evaluation

| Method | Endpoint | Purpose | Auth / Role |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/search` | Search modes: `exact`, `keyword`, `dense`, `hybrid`, `hybrid_graph`, `hybrid_graph_rerank` | Org Member |
| `GET` | `/api/v1/graph/{entity_type}/{id}` | Bounded neighborhood traversal (`depth <= 2`, edge type & verification filters) | Org Member |
| `POST` | `/api/v1/assistant/query` | Evidence-grounded RAG query returning validated `[EV-*]` citations or abstention | Org Member |
| `GET` | `/api/v1/assistant/runs` | List tenant-isolated `model_runs` telemetry | Org Member |
| `POST` | `/api/v1/assistant/evaluate` | Run grounded RAG evaluation benchmark (`E7_RAG`) | `org_admin`, `quality_manager` |
| `GET` | `/api/v1/audit-events` | Filterable audit log (`org_admin` full; `quality_engineer` own activity) | Role-checked |
| `GET` | `/api/v1/evaluations` | List stored retrieval/extraction benchmark runs (`E1`–`E6`) | Org Member |
