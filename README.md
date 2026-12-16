# Product Defect Investigation Intelligence Platform (SQIP)

An evidence-traceable platform for importing, connecting, searching, and investigating historical product-defect records—built on genuine NHTSA public records for demonstration/benchmarking and designed for configurable multi-organization onboarding of authorized company supplier-quality records.

## Core Principles

- **Zero Synthetic Business Data:** No fabricated suppliers, incidents, root causes, CAPAs, or verification outcomes. Missing company-specific fields remain `Unknown` / `Not Present in Source`.
- **Two-Role PostgreSQL RLS & Runtime Hardening:** `sqip_migrator` owns tables and runs Alembic migrations; `sqip_app` (`NOSUPERUSER NOBYPASSRLS`) runs application queries under `FORCE ROW LEVEL SECURITY` and transaction-scoped `SET LOCAL app.current_organization_id`. Non-development deployments (`APP_ENV` outside `development`/`dev`/`test`) fail closed if strong secrets or runtime credentials are omitted or left as placeholders.
- **Incremental Milestones & Scope Honesty:** Built per [`docs/phase-4-engineering.md`](docs/phase-4-engineering.md). Currently demonstrated on curated public NHTSA records; internal factory CAPA effectiveness and customer-specific workflows remain unverified until authorized company data is onboarded (**not production-ready**).

## Documentation

- [`docs/phase-0-data-feasibility.md`](docs/phase-0-data-feasibility.md) — Public data provenance, profiling, anomalies, and relationship evidence
- [`docs/phase-1-prd.md`](docs/phase-1-prd.md) — Revised PRD
- [`docs/phase-2-ui-ux.md`](docs/phase-2-ui-ux.md) — Workflows, RBAC, 17 screens, wireframes, WCAG 2.2 AA
- [`docs/phase-3-architecture.md`](docs/phase-3-architecture.md) — Modular monolith technical architecture
- [`docs/database-schema.md`](docs/database-schema.md) — PostgreSQL + `pgvector` + `FORCE ROW LEVEL SECURITY` schema
- [`docs/api-contract.md`](docs/api-contract.md) — `/api/v1` REST API contract
- [`docs/security.md`](docs/security.md) — Multi-tenant isolation, OWASP upload rules, and prompt-injection defense
- [`docs/evaluation-methodology.md`](docs/evaluation-methodology.md) — Retrieval (`E1`–`E6` + ColBERT) & citation evaluation plan
- [`docs/phase-4-engineering.md`](docs/phase-4-engineering.md) — Milestone plan and test strategy

## Local Setup (Milestone 0 — Foundation)

### 1. Prerequisites
- Python 3.12+, Node.js 20+, and **Docker Desktop** running.

### 2. Environment Configuration
```powershell
Copy-Item .env.example .env
```
Edit `.env` to set strong local passwords if desired (keep `POSTGRES_DB=sqip` and matching credentials across `MIGRATOR_DATABASE_URL` and `DATABASE_URL`).

### 3. Start PostgreSQL 16 + pgvector
```powershell
docker compose up -d
docker compose logs -f postgres
```
Stop containers safely without losing data:
```powershell
docker compose down
```
Backup & restore local database:
```powershell
docker exec sqip-postgres pg_dump -U postgres -d sqip -Fc > sqip_backup.dump
docker exec -i sqip-postgres pg_restore -U postgres -d sqip --clean --if-exists < sqip_backup.dump
```

### 4. Backend Setup, Migrations & Tests
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
cd backend
alembic upgrade head
$env:SQIP_RUN_LIVE_DB_TESTS="1"; $env:SQIP_REQUIRE_LIVE_DB_TESTS="1"; pytest -v
uvicorn app.main:app --reload --port 8000
```

### 5. Seed Test Tenants, Onboard Curated Public NHTSA Data & Benchmarks
```powershell
cd backend
.\.venv\Scripts\python.exe scripts/seed_dev_tenants.py
.\.venv\Scripts\python.exe scripts/onboard_curated_nhtsa.py
.\.venv\Scripts\python.exe scripts/run_nhtsa_benchmarks.py
# Requires Ollama running locally with gemma3:latest or llama3.2:latest:
.\.venv\Scripts\python.exe -u scripts/run_m7_rag_eval.py --gt evaluation/ground_truth/nhtsa_eval_questions.json --split held_out_test --out evaluation/reports/m7_regression_eval.json
```

### 6. Frontend Setup, Tests & Build
```powershell
cd frontend
npm install
npm run typecheck
npm run test
npm run build
npm run dev
```

Open `http://localhost:5173` to access the consolidated React workspace (**9 primary navigation views**: Overview, Quality Records, Investigations (8D with embedded Effectiveness Verification), Evidence Graph, Historical Search, Investigation Assistant, Data Onboarding, Team & Settings, and Audit History — plus Authentication, Workspace Creation, and System Health).

### 7. Capability Boundaries & Verification Reports
- **Verified (Public NHTSA Demo):** Auth/RBAC + rate limiting, PostgreSQL `FORCE RLS` tenant isolation, schema-mapped CSV/XLSX/text-PDF onboarding, SQL Overview metrics, provenance-tracked Evidence Graph, hybrid+rerank search, and citation-guarded RAG investigation summaries.
- **Not Yet Verified / Out of MVP Scope:** Real company factory NCR/SCAR/CAPA exports, scanned-PDF Tesseract OCR execution, defect-image retrieval (`FR-19`), and production hosted deployment hardening (`FR-20`). Not production-ready.
- [`docs/verification/`](docs/verification/) contains verification logs, [`final-release-audit.md`](docs/verification/final-release-audit.md), and [`remediation-report.md`](docs/verification/remediation-report.md).
