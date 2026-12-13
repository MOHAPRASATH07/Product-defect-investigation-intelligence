# Phase 3 — Technical Architecture and Data Design (Revised & Frozen)

**Product:** Product Defect Investigation Intelligence Platform (SQIP)  
**Architecture Style:** Modular Monolith (single FastAPI backend + single React/TypeScript frontend + PostgreSQL/pgvector)

---

## 3.1 Architecture Objective & Infrastructure Decisions

- **Modular Monolith first:** Clear module boundaries across 21 backend domains without microservice network/deployment overhead.
- **PostgreSQL + pgvector first:** Handles relational records, recursive graph traversal (CTEs), full-text search, and vector similarity inside one transactional ACID database. Neo4j and Pinecone are omitted unless benchmarks prove PostgreSQL insufficient.
- **Defer Redis initially:** Run synchronous or lightweight in-process/DB-backed job states (`processing_jobs`) first; introduce Redis + worker container only when actual background ingestion/embedding throughput requires a separate queue.
- **Replaceable AI providers & 4–6 GB VRAM budget:** Abstract `EmbeddingProvider`, `RerankerProvider`, and `LLMProvider` behind clean Python protocols so smaller local models, external APIs, or Colab benchmark runs can be swapped without rewriting core services.

---

## 3.2 High-Level Component Architecture

```text
+-------------------------------------------------------------------------+
| FRONTEND: React + TypeScript + Tailwind CSS (Desktop-First, WCAG 2.2 AA)|
| Auth · Overview · Onboarding/Mapping · Records · Investigations · Graph |
+------------------------------------+------------------------------------+
                                     | HTTPS / REST JSON (/api/v1/*)
                                     ▼
+-------------------------------------------------------------------------+
| BACKEND: Python 3.12 + FastAPI + Pydantic v2 (Modular Monolith)         |
|  Business Modules: auth, organizations, members, uploads, ingestion,    |
|    mapping, validation, imports, manufacturers, suppliers, components,  |
|    parts, quality_records, recall_campaigns, investigations,            |
|    root_causes, recall_remedies, corrective_actions, verification,      |
|    audit, evaluation                                                    |
|  AI / Graph Modules: knowledge_graph, retrieval (SQL/BM25/Dense/ColBERT |
|    /RRF/Reranker), assistant (Evidence Pack + Citation Verifier)        |
+-------------------+----------------------------------+------------------+
                    |                                  |
                    ▼                                  ▼
+--------------------------------------+  +-------------------------------+
| PostgreSQL 16 + pgvector             |  | Private File Storage          |
|  • Migration role (owns schema)      |  |  storage/{org_id}/{batch_id}/ |
|  • Runtime role (NOBYPASSRLS +       |  |  Original files + SHA-256     |
|    FORCE ROW LEVEL SECURITY)         |  |  Never publicly served        |
+--------------------------------------+  +-------------------------------+
```

---

## 3.3 Pinned Technology Stack (Verified at Implementation)

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| Frontend | React + TypeScript + Vite + Tailwind CSS | Strict typed UI, dense tables, accessible components |
| Backend | Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic | Typed APIs, versioned migrations, clean AI/NLP integration |
| Database | PostgreSQL 16 + `pgvector` (Docker Compose locally) | Relational integrity, RLS, FTS, recursive CTE graph, vector search |
| Document Parsing | Docling + OCR fallback (Tesseract / PaddleOCR) | Structured PDF/DOCX extraction + scanned-page support |
| Retrieval & Reranking | PostgreSQL FTS / BM25 + BGE-M3 (dense; ColBERT evaluated in ablation) + BGE reranker v2 M3 | Measured ablation across `E1`–`E6` |
| Graph Analysis | PostgreSQL recursive CTEs + NetworkX (offline analysis) | Provenance-backed multi-hop queries without a second DB |
| Testing & CI | Pytest + Playwright + Ruff/ESLint + GitHub Actions | Unit, integration, RLS security, and E2E verification |

---

## 3.4 Entity & Graph Model (Revised After Phase 0 Corrections)

### Distinct Core Entities (No Conflation)
- **`manufacturers`:** Vehicle/equipment OEM filing reports (`MFGNAME` / `MFR_NAME`). Never assumed to be upstream component suppliers.
- **`suppliers`:** Upstream component suppliers. In public NHTSA data, created **only** as `candidate` when explicitly cited in source text (e.g., `TREDIT TIRE & WHEEL CO.`), requiring human confirmation before becoming `verified`.
- **`components` & `part_numbers` / `part_revisions`:** Component taxonomy (`COMPNAME`) and specific part numbers (`MFR_COMP_PTNO`), preserving multi-value or dirty source strings separately from normalized tokens.
- **`quality_records` (Incidents):** Consumer complaints, field defect notices, or company NCRs.
- **`investigations`:** Grouped by `NHTSA_ACTION_NUMBER` or internal ID; separate `hypothesis` vs. `confirmed_root_cause` states.
- **`recall_campaigns` & `recall_remedies`:** Public safety recalls (`CAMPNO`) and `CORRECTIVE_ACTION` text—kept strictly separate from internal factory `corrective_actions` (CAPA) and `verifications`.

### Typed Graph Edges (`graph_edges`)
Every edge MUST store: `organization_id`, `source_type`, `source_id`, `relationship_type`, `target_type`, `target_id`, `source_field`, `source_url_or_file`, `verification_status` (`verified` | `candidate`), `evidence_excerpt`, and `provenance_id`.

Allowed relationship types:
- `MANUFACTURES` (Manufacturer → Product/Vehicle)
- `SUPPLIES` (Supplier → Component/Part — **verified or candidate only with source citation**)
- `AFFECTS_COMPONENT` / `AFFECTS_PART` / `HAS_REVISION`
- `HAS_INCIDENT`
- `INVESTIGATION_HAS_CAMPAIGN` (Many-to-many Investigation ↔ Recall Campaign via `CAMPNO`)
- `HAS_RECALL_REMEDY` (Recall Campaign → Public Recall Remedy)
- `HAS_HYPOTHESIS` / `CONFIRMED_AS` (Investigation → Hypothesis / Confirmed Root Cause)
- `ADDRESSES` / `VERIFIED_BY` (Internal CAPA → Verification — `Unknown` in public demo)
- `SUPPORTED_BY` (Entity/Claim → Document / PDF Page / Excerpt)
- `SUPERSEDES` (Explicit recall replacement/expansion, e.g., `11E015000` → `10E057000`)
- `RECURRED_AS` (Reserved strictly for evidence proving defect recurrence after remedy)
- `RELATED_TO` (Documented association without proven supersession or recurrence, e.g., `11V359000` → `10V-340`)

---

## 3.5 Ingestion, Mapping, Validation & Retrieval Pipelines

1. **Ingestion (`uploads` + `ingestion`):** OWASP validation (allowlisted `.csv/.tsv/.xlsx/.pdf/.docx`, magic-byte check, size cap, UUID storage key) → SHA-256 hash → UTF-8 with `cp1252` fallback for TSV/CSV → Docling + OCR fallback for PDF/DOCX storing page-level coordinates.
2. **Configurable Schema Mapping (`mapping`):** Detects headers + 5 real sample values + inferred types → deterministic alias matching + optional embedding/LLM hint → admin edits/confirms → saves versioned `mapping_templates` scoped to `organization_id`. Unmapped columns are retained in `raw_payload` JSONB.
3. **Validation Engine (`validation`):** Evaluates mapped rows deterministically without silent conversion, categorizing anomalies into:
   - `missing_required`
   - `invalid_date` (unparseable/impossible calendar date)
   - `inconsistent_date_range` (warning: e.g., `BGMAN > ENDMAN`, 234 real NHTSA rows)
   - `missing_date` (blank or `9999` sentinel)
   - `unusual_source_value` (e.g., prose in `MFR_COMP_PTNO`, column mismatch like `RECORD_ID=229132`)
4. **Hybrid Retrieval (`retrieval`):**
   - **Stage 1:** Tenant RLS + exact metadata SQL pre-filter (`manufacturer`, `part_number`, `campno`, `date_range`, `status`).
   - **Stage 2:** Parallel PostgreSQL full-text/BM25 + `pgvector` dense search (plus optional ColBERT late-interaction scoring during `evaluation`).
   - **Stage 3:** Reciprocal Rank Fusion (RRF).
   - **Stage 4:** Bounded recursive CTE graph expansion (`max_depth <= 2`, `max_nodes <= 40`).
   - **Stage 5:** Cross-encoder reranking (`BGE reranker v2 M3`).
   - **Stage 6–7:** Evidence package (`[EV-xxxx]`) → LLM structured JSON → deterministic citation ID verifier + abstention check.
