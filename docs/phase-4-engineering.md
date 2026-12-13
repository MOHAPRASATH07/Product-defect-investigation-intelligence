# Phase 4 — Engineering and Delivery Specification (Revised & Frozen)

**Development Rule:** Implement one milestone at a time in strict sequence. Complete, test, and verify each milestone before starting the next. Never generate the whole app in one shot.

---

## 4.1 Repository Contract

```text
supplier-quality-intelligence/ (workspace root: e:\project\Intern)
├── frontend/                  # React + TypeScript + Vite + Tailwind CSS
│   ├── src/
│   │   ├── app/               # Router, auth/org context, providers
│   │   ├── components/        # Reusable accessible UI primitives (tables, badges, drawers)
│   │   ├── layouts/           # Desktop-first workspace shell
│   │   ├── features/          # auth, overview, onboarding, quality-records, investigations,
│   │   │                      # evidence-graph, search, assistant, admin, audit
│   │   ├── services/          # Typed REST client (/api/v1)
│   │   └── types/             # Shared API & domain TypeScript interfaces
│   └── tests/                 # Playwright E2E + component tests
├── backend/
│   ├── app/
│   │   ├── api/               # Versioned /api/v1 routers
│   │   ├── core/              # Settings, JWT/security, RBAC, logging
│   │   ├── db/                # SQLAlchemy session, RLS context helper, base
│   │   ├── models/            # ORM models matching docs/database-schema.md
│   │   ├── schemas/           # Pydantic v2 contracts
│   │   ├── repositories/      # Tenant-scoped data access
│   │   ├── services/          # auth, organizations, members, uploads, ingestion,
│   │   │                      # mapping, validation, imports, entities, quality_records,
│   │   │                      # investigations, knowledge_graph, retrieval, assistant,
│   │   │                      # audit, evaluation
│   │   └── main.py
│   ├── migrations/            # Alembic migrations (run by sqip_migrator role)
│   └── tests/                 # Pytest unit, integration, security/RLS, failure tests
├── evaluation/                # Ground-truth questions, E1-E6 runner, ColBERT ablation, reports
├── data/
│   ├── public_sources/        # Verified NHTSA datasets, PDF manifests, Phase 0 profiles
│   └── test_fixtures/         # Only approved modified copies of genuine files (never synthetic business data)
├── docs/                      # Phase 0-4, schema, API, security, evaluation specs
├── scripts/                   # Reproducible audit, seed-import, and benchmark scripts
├── docker-compose.yml         # PostgreSQL 16 + pgvector (+ Redis added only when needed)
└── .github/workflows/         # CI: Ruff, Pytest, TypeScript check, build
```

*Create module directories incrementally as each milestone reaches them; do not create empty placeholder stubs ahead of their milestone.*

---

## 4.2 Incremental Milestones & Exit Gates

| Milestone | Scope | Verification Gate (Must Pass Before Proceeding) |
| :--- | :--- | :--- |
| **Milestone 0 — Foundation** | `docker-compose.yml` (`pgvector`), `sqip_migrator` + `sqip_app` roles, Alembic initial migration, FastAPI `/api/v1/health`, React/Vite/Tailwind shell, CI lint/test workflow | Backend & frontend start locally; `alembic upgrade head` succeeds; `/api/v1/health` confirms DB + `pgvector` |
| **Milestone 1 — Auth, RBAC & Multi-Tenancy** | Login, JWT, org switching, membership & role matrix, protected routes, `FORCE ROW LEVEL SECURITY` policies | Pytest cross-tenant isolation suite (`test_org_alpha` vs `test_org_beta`) passes 100% fail-closed |
| **Milestone 2 — Data Onboarding & Document Extraction** | OWASP upload, private storage, batch inspection, UTF-8/`cp1252` TSV/CSV/XLSX parser, Docling + OCR extraction on the 16 curated Part 573 PDFs | Real NHTSA TSV + curated PDFs upload, store privately with SHA-256, and extract pages accurately |
| **Milestone 3 — Mapping & Validation** | Canonical schema, deterministic + optional AI mapping suggestions, versioned mapping templates, row validator (`invalid_date`, `inconsistent_date_range`, `missing_date`, `unusual_source_value`), CSV error export | Validator catches `RECORD_ID=229132` (36 cols), `BGMAN > ENDMAN` warnings (`10V610000`), and `22V796000` prose PN without silent conversion |
| **Milestone 4 — Idempotent Import & Entity Records** | Transactional idempotent batch approval, grouped investigation import (`NHTSA_ACTION_NUMBER`), separated `manufacturer` / `component` / `part` / `recall_remedy` / `candidate supplier` tables, record list & detail | Repeated approval of same batch creates zero duplicates; genuine NHTSA subset imports cleanly with provenance |
| **Milestone 5 — 8D Investigation & Effectiveness Workflow** | Create 8D investigation, stage transitions, `hypothesis` vs. `confirmed_root_cause` manager gate, recall-remedy vs. internal CAPA tracking (`unknown` verification preserved), audit events | Unauthorized role transitions blocked; unverified actions strictly display `unknown_insufficient_evidence` |
| **Milestone 6 — Evidence Graph** | Record-level provenance `graph_edges` (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `RELATED_TO`, `SUPPORTED_BY`, candidate `SUPPLIES`), recursive CTE traversal API, filtered interactive graph UI | Verified 886-overlap samples & recall-expansion chains traverse cleanly with source excerpts |
| **Milestone 7 — Retrieval Benchmarks (`E1`–`E6` + ColBERT)** | Exact metadata, PostgreSQL FTS/BM25, dense `pgvector`, RRF hybrid, graph expansion, BGE reranker, ColBERT ablation on manually reviewed NHTSA ground truth | Reproducible benchmark table saved in `evaluation/reports/` with latency & VRAM telemetry |
| **Milestone 8 — Evidence-Grounded AI Assistant** | Structured `[EV-*]` evidence package, LLM JSON schema, backend citation ID verifier, contradiction & abstention handling, prompt-injection tests | 100% cited IDs verified against package; abstains when factory CAPA/evidence is absent |
| **Milestone 9 — E2E, Security Hardening & Demo** | Playwright Journeys 1–4, failure/recovery tests, production config, backup/restore verification, complete walkthrough documentation | All test suites pass; another engineer can clone, migrate, ingest public data, and run cleanly |

---

## 4.3 Testing Strategy (Strict Zero-Synthetic-Business-Data Rules)

1. **Unit Tests (`pytest`):** Normalization, UTF-8/`cp1252` decoding, mapping scorer, date classification (`invalid_date` vs. `inconsistent_date_range`), duplicate/idempotency logic, RBAC rules, RRF fusion, citation ID verifier, 8D state machine.
2. **Integration Tests (`pytest` + real PostgreSQL/pgvector):** Auth + `FORCE ROW LEVEL SECURITY` under `sqip_app`, OWASP upload rejection, Docling PDF extraction, transactional batch approval, recursive CTE graph traversal.
3. **End-to-End Tests (`Playwright`):**
   - Journey 1: Upload genuine NHTSA sample → inspect → map → validate → approve → inspect records.
   - Journey 2: Open investigation → hypothesis → manager review gate → recall remedy / action status.
   - Journey 3: Hybrid search → metadata filters → graph expansion → inspect PDF page source.
   - Journey 4: Cross-tenant isolation (`test_org_alpha` denied access to `test_org_beta` records, files, vectors, graph).
4. **Error & Security Inputs:** Use real dirty NHTSA rows (`RECORD_ID=229132`, `RECORD_ID=81716`, `22V796000`) plus explicitly labeled, minimal modified copies of genuine files stored under `data/test_fixtures/` only after approval (excluded from benchmarks and demo).
