# Product Defect Investigation Intelligence Platform (SQIP)

An evidence-traceable, multi-tenant web platform for importing, normalizing, connecting, searching, and investigating historical product-defect records—demonstrated on genuine public NHTSA records and architected for configurable onboarding of authorized organization quality exports.

> [!NOTE]
> **Status & Scope Honesty:** Core MVP workflows, multi-tenant PostgreSQL `FORCE ROW LEVEL SECURITY` isolation, automated test suites, Playwright browser journeys, and in-place disaster-recovery checks are implemented and locally verified. Because real factory NCR/SCAR/CAPA exports, scanned-PDF OCR execution, defect-image search (`FR-19`), and hosted production hardening (`FR-20`) depend on authorized customer data/infrastructure, this repository is **an evidence-verified portfolio MVP, not claimed production-ready**.

---

## 1. Problem & Solution

Manufacturing and safety-quality evidence is commonly scattered across inconsistent spreadsheets, investigation reports, and Part 573 PDF notices. Keyword search alone misses linked recall campaigns, silently drops missing provenance, or relies on LLM summaries that invent causes.

**SQIP** connects the full workflow inside a single traceable platform:

- **Configurable Data Onboarding:** Inspects CSV/XLSX/PDF files via magic-byte validation, maps varying company column headers using versioned templates, runs deterministic validation rules without mutating raw source values, and executes idempotent approval imports.
- **Provenance-Tracked Evidence Graph:** Materializes traceable links (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `RELATED_TO`, unconfirmed `SUPPLIES` candidates, and strictly human-reviewed `CONFIRMED_AS` causal links) backed by source record IDs, source fields, and evidence excerpts.
- **Hybrid + Graph Retrieval & Reranking:** Combines PostgreSQL full-text search (BM25-style ranking), `pgvector` semantic similarity, Reciprocal Rank Fusion (RRF), bounded graph expansion, and cross-encoder reranking.
- **External Citation & Causal SPO Guard:** Every AI synthesis call (local Ollama) passes through a deterministic post-generation guard that validates `[EV-xxxx]` citations, normalizes source identifiers (`MY 2019-2020`), rejects unsupported causal claims unless backed by human-confirmed `CONFIRMED_AS` subject-predicate-object provenance, exposes conflicting records, and abstains cleanly when evidence is missing.

---

## 2. System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript Workspace\n(9 Primary Views, Vite)"] -->|"JWT + X-Organization-Id"| API["FastAPI Modular Monolith\n(/api/v1, RBAC, Rate Limiter)"]
    API -->|"sqip_app (NOBYPASSRLS)\nSET LOCAL organization_id"| PG[("PostgreSQL 16 + pgvector\n31 FORCE RLS Tables")]
    API -->|"SHA-256 Org-Isolated Files"| FS[("Private Local Storage\n(CSV, XLSX, Part 573 PDFs)")]
    API -->|"E6 Hybrid + Graph + Cross-Encoder"| RET["Retrieval & Ranking Engine"]
    RET --> PG
    API -->|"Bounded Context + Prompt v4"| LLM["Local Ollama\n(gemma3:latest)"]
    LLM -->|"Raw JSON Draft"| GUARD["Deterministic Citation &\nCausal SPO Guard"]
    GUARD -->|"Verified Claims / Abstention"| API
```

---

## 3. UI Highlights

Captured directly from Chrome during the Playwright E2E run ([`docs/verification/final-e2e-verification.md`](docs/verification/final-e2e-verification.md)):

### Workspace Overview & Metrics
![Workspace Overview](docs/screenshots/01-overview.png)

### Data Onboarding, Schema Mapping & Validation Report
![Data Onboarding and Validation](docs/screenshots/02-onboarding-validation.png)

### Provenance-Tracked Evidence Graph Explorer
![Evidence Graph Explorer](docs/screenshots/03-evidence-graph.png)

### Historical Search & Retrieval Benchmarks
![Historical Search](docs/screenshots/04-historical-search.png)

### Investigation Intelligence Assistant (Live Citation & Causal Guard)
![Investigation Intelligence Assistant](docs/screenshots/05-investigation-assistant.png)

---

## 4. Core Principles & Data Sources

1. **Zero Synthetic Business Data:** No fabricated suppliers, defects, root causes, CAPAs, or verification outcomes. Missing factory CAPA/effectiveness fields remain `Unknown` / `Not Present in Source`.
2. **Public NHTSA Demonstration Records:** Populated from genuine NHTSA archives (`FLAT_INV.zip`, `FLAT_RCL_POST_2010.zip`, `COMPLAINTS_RECEIVED_2025-2026.zip`) and 16 SHA-256-verified Part 573 recall PDFs documented in [`docs/phase-0-data-feasibility.md`](docs/phase-0-data-feasibility.md).
3. **Separated Entities:** Vehicle manufacturers, components, part numbers, and upstream suppliers are distinct entity types (`SUPPLIES` remains an unconfirmed candidate unless explicitly proven in source documents); NHTSA `recall_remedy` is never conflated with factory CAPA effectiveness.
4. **Isolated Security Test Identities Only:** `seed_dev_tenants.py` creates clearly labeled test users (`alpha.*@test-tenant.local`, `beta.admin@test-tenant.local`) strictly for RBAC and cross-tenant isolation testing.

---

## 5. Evaluation Summary (Local Ollama `gemma3:latest`, `hybrid_graph_rerank`)

All benchmark splits below are strictly disjoint ([`evaluation/ground_truth/`](evaluation/ground_truth/)) and measured automatically (`run_m7_rag_eval.py`). These are **preliminary domain benchmarks on small sample sizes (`n = 10` to `n = 14`), not guarantees of universal reliability**.

| Metric | Historical Baseline (`n = 14`, `m7-rag-v2`) | Disjoint Dev Before (`n = 10`, `m7-rag-v2`) | Disjoint Dev After (`n = 10`, `m7-rag-v4`) | **Untouched Final Held-Out (`n = 12`, `m7-rag-v4`)** |
| :--- | :---: | :---: | :---: | :---: |
| Fixed-`K=6` `precision_at_k` | `0.2963` | `0.2857` | `0.2857` | **`0.3750`** |
| `returned_precision` (`avg_returned_k`) | N/A | `0.2857` (`6.00`) | `0.8333` (`2.14`) | **`1.0000`** (`2.25`) |
| `recall_at_k` / `mrr` | `1.0000` / `1.0000` | `1.0000` / `0.9286` | `1.0000` / `0.9286` | **`1.0000`** / **`1.0000`** |
| `citation_validity_rate` | `0.7857` | `0.6000` | `1.0000` (`10/10`) | **`1.0000`** (`12/12`) |
| `claim_support_rate` | `0.9024` | `0.7353` | `1.0000` (`17/17`) | **`1.0000`** (`18/18`) |
| `abstention_accuracy` | `0.8571` | `0.9000` | `1.0000` (`3/3` abs) | **`1.0000`** (`4/4` abs, `0` false positives) |
| End-to-End `latency_ms_p50` | `36,135 ms` | `43,362 ms` | `22,552 ms` | **`21,549 ms`** |

- **Measured Retrieval Limitation:** On the separate M6 retrieval-only dev split (`task-2511`), multi-hop question `DEV-05` (`5` target nodes) achieved `graph_evidence_recall = 0.4` under `top_k = 6`, showing a recall trade-off when restricting context depth on broad multi-entity graphs.

---

## 6. Local Setup

### Prerequisites
- Python `3.12+`, Node.js `20+`, and **Docker Desktop** running.
- Local **Ollama** (`http://localhost:11434`) with `gemma3:latest` (optional `llama3.2:latest`) for Investigation Assistant inference.

### Step 1: Environment Configuration
```powershell
Copy-Item .env.example .env
```
Update local credentials in `.env` (`POSTGRES_DB=sqip`, `MIGRATOR_DATABASE_URL` for `sqip_migrator`, `DATABASE_URL` for `sqip_app`, and `JWT_SECRET_KEY`). Outside `development`/`dev`/`test`, `APP_ENV` fails closed if secrets are short, default placeholders, or use `sqip_migrator`/`postgres` at runtime.

### Step 2: Start PostgreSQL 16 + `pgvector`
```powershell
docker compose up -d
docker compose logs -f postgres
```

### Step 3: Backend Migrations, Seed & Curated NHTSA Onboarding
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
cd backend
alembic upgrade head
.\.venv\Scripts\python.exe scripts/seed_dev_tenants.py
.\.venv\Scripts\python.exe scripts/onboard_curated_nhtsa.py
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### Step 4: Frontend Dev Server
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Default development login accounts (when seeded locally via `seed_dev_tenants.py`) include `alpha.admin@test-tenant.local` and `beta.admin@test-tenant.local` (check `.env` / `SQIP_TEST_USER_PASSWORD`).

---

## 7. Verification, Testing & Disaster Recovery

| Layer | Command |
| :--- | :--- |
| **Backend Lint** | `cd backend; .\.venv\Scripts\ruff.exe check app tests migrations scripts` |
| **Backend Live DB + Security Suite** | `cd backend; $env:SQIP_RUN_LIVE_DB_TESTS="1"; $env:SQIP_REQUIRE_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v` |
| **Frontend Typecheck, Unit & Build** | `cd frontend; npm.cmd run typecheck; npm.cmd run test; npm.cmd run build` |
| **Playwright E2E Journeys** | `cd frontend; npx.cmd playwright test --reporter=list` (requires backend `:8000` & frontend `:5173` running) |
| **GitHub Actions CI** | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs `pgvector/pgvector:pg16`, initializes `sqip_migrator`/`sqip_app`, forbids skipped live tests (`SQIP_REQUIRE_LIVE_DB_TESTS=1`), and runs backend + frontend suites. |

### Backup & In-Place Restore
```powershell
docker exec sqip-postgres pg_dump -U postgres -d sqip -Fc > sqip_backup.dump
docker exec -i sqip-postgres pg_restore -U postgres -d sqip --clean --if-exists < sqip_backup.dump
```
Both isolated and in-place `--clean --if-exists` restores were verified against populated databases (`vector=1.0.0`, `policies=33`, `force_rls=31`, `indexes=121`, zero cross-tenant leakage, and clean FastAPI runtime execution) in [`docs/verification/in-place-restore-verification.md`](docs/verification/in-place-restore-verification.md).

---

## 8. Security Architecture & Known Limitations

- **Two-Role PostgreSQL RLS:** `sqip_migrator` owns all schema objects; `sqip_app` (`NOSUPERUSER NOBYPASSRLS`) executes runtime requests inside transaction-scoped `SET LOCAL app.current_organization_id` under `FORCE ROW LEVEL SECURITY` (`31` tables), returning pooled connections with clean `ROLLBACK`.
- **Auth Hardening & Prompt-Injection Defense:** Login/register endpoints enforce sliding-window IP & account rate limiting (`429` + `Retry-After`). Source defect text and uploaded documents are parsed via size/magic-byte bounded inspection and treated strictly as untrusted context. See [`SECURITY.md`](SECURITY.md) and [`docs/security.md`](docs/security.md).
- **Known Limitations:**
  - Real company factory exports (NCR, SCAR, 8D/CAPA verification) remain unverified until authorized customer records are onboarded.
  - Scanned PDFs currently flag `ocr_recommended` readiness rather than bundling Tesseract runtime binaries.
  - Median local Ollama latency (~21.5s on CPU/consumer GPU) reflects local single-node `gemma3:latest` inference.

---

## 9. Documentation Index & License

- **Specs:** [`docs/phase-0-data-feasibility.md`](docs/phase-0-data-feasibility.md) · [`docs/phase-1-prd.md`](docs/phase-1-prd.md) · [`docs/phase-2-ui-ux.md`](docs/phase-2-ui-ux.md) · [`docs/phase-3-architecture.md`](docs/phase-3-architecture.md) · [`docs/database-schema.md`](docs/database-schema.md) · [`docs/api-contract.md`](docs/api-contract.md) · [`docs/evaluation-methodology.md`](docs/evaluation-methodology.md) · [`docs/phase-4-engineering.md`](docs/phase-4-engineering.md)
- **Verification Reports:** [`docs/verification/final-release-audit.md`](docs/verification/final-release-audit.md) · [`docs/verification/remediation-report.md`](docs/verification/remediation-report.md) · [`docs/verification/in-place-restore-verification.md`](docs/verification/in-place-restore-verification.md) · [`docs/verification/final-e2e-verification.md`](docs/verification/final-e2e-verification.md)
- **Community & Governance:** [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`SECURITY.md`](SECURITY.md) · [`LICENSE`](LICENSE) (MIT License; public NHTSA records remain U.S. DOT public source material).
