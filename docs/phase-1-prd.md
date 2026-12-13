# Phase 1 — Product Requirements Document (Revised & Frozen)

**Product Name:** Product Defect Investigation Intelligence Platform (SQIP — Configurable Defect & Supplier Quality Investigation Platform)  
**Version:** 1.1 (Revised after Phase 0 Public Data Feasibility & Relationship Verification)  
**Primary Positioning:** An evidence-traceable investigation platform for importing, connecting, searching, and investigating historical product-defect records—built with genuine public NHTSA records for demonstration/benchmarking and configurable multi-organization onboarding for authorized company supplier-quality records.

---

## 1.1 Product Overview

| Field | Definition |
| :--- | :--- |
| **Product** | Product Defect Investigation Intelligence Platform (SQIP) |
| **Category** | Enterprise-grade defect investigation, quality-record onboarding, and evidence-traceable AI software |
| **Primary Users** | Quality Engineers, Quality Managers, Organization Admins |
| **Deployment Model** | Multi-organization web application (strict tenant isolation + PostgreSQL RLS) |
| **Primary Interface** | Desktop-first responsive web application |
| **Public Demo Data** | NHTSA ODI Investigations (`FLAT_INV`), Post-2010 Recalls (`FLAT_RCL_POST_2010`), Recent Complaints (`COMPLAINTS_RECEIVED_2025-2026`), and genuine Part 573 / Chronology / Remedy PDFs |
| **Future Enterprise Data** | Authorized company exports (NCR, SCAR, incoming inspection, CAPA, effectiveness verification) via configurable schema mapping |
| **AI Purpose** | Schema mapping assistance, document/PDF extraction, entity candidate extraction, embeddings/hybrid/ColBERT/reranking retrieval, and evidence-grounded cited synthesis |
| **Human Responsibility** | Confirm schema mappings, approve imports, confirm candidate supplier/entity merges, confirm root causes, and approve corrective-action verification/closure |

---

## 1.2 Problem Statement & Hypotheses

Manufacturing and product safety teams deal with defect data scattered across flat exports, spreadsheets, PDF reports, and disconnected systems:

1. Source exports use inconsistent column names, date conventions, and multi-value fields.
2. Unstructured defect narratives and Part 573 / engineering PDFs remain disconnected from structured part and campaign records.
3. Engineers reconstruct incident history manually across complaints, investigations, recalls, and prior campaigns.
4. Similar defect descriptions do not imply identical root causes.
5. Recall remedies or corrective actions may be documented without effectiveness verification or recurrence tracking.
6. Pure vector search misses exact part numbers, campaign IDs, and revisions; pure keyword search misses differently worded defect descriptions.

---

## 1.3 Product Objectives

Enable an authorized organization to:

1. Import heterogeneous quality and defect files (CSV, TSV, XLSX, PDF, DOCX) without a hardcoded vendor format.
2. Map source fields into a canonical internal schema with human confirmation and versioned templates.
3. Validate incoming records without silently altering or discarding anomalous values (distinguishing `invalid_date`, `inconsistent_date_range`, `missing_date`, and `unusual_source_value`).
4. Maintain distinct, provenance-backed entities: `manufacturer`, `supplier` (only when evidence supports it), `component`, `part_number` / `part_revision`, `incident`, `investigation`, `recall_remedy`, and (when company data exists) `internal_capa` / `verification`.
5. Retrieve historical records using exact metadata filters, BM25/FTS, dense vectors, optional ColBERT multi-vector retrieval, bounded graph expansion, and cross-encoder reranking.
6. Distinguish documented recall remedies (`recall_remedy`) from internal factory CAPA and verified effectiveness—preserving unverified outcomes strictly as `Unknown / Not Present in Source`.
7. Produce structured AI investigation summaries where every factual claim cites a verified evidence ID, contradicting evidence is surfaced, and insufficient evidence triggers explicit abstention.

---

## 1.4 Target Users & Configurable Roles

| Role | Responsibility | Primary Need |
| :--- | :--- | :--- |
| **Organization Admin** | Workspace setup, member roles, workflow templates, mapping & import governance | Safe onboarding, tenant control, auditability |
| **Quality Engineer** | Investigates defects, inspects PDFs/records, links evidence, runs hybrid search & RAG | Fast historical evidence reconstruction with exact citations |
| **Quality Manager** | Reviews investigations, approves root-cause conclusions, approves closure & verification | Enforce human-in-the-loop governance and recurrence visibility |

---

## 1.5 Core Problems Mapped to Product Solutions

| Problem | Product Solution |
| :--- | :--- |
| Different spreadsheets/exports have different columns | Deterministic + AI-assisted schema mapping with mandatory human confirmation |
| Real files contain malformed rows, bad date ranges, and mojibake | Validation report isolating row/field errors while preserving raw source values |
| PDF reports and structured rows live separately | Docling + OCR extraction storing page/excerpt coordinates linked by provenance |
| Keyword search misses paraphrased defect symptoms | Dense semantic embeddings alongside full-text/BM25 retrieval |
| Vector search ignores exact part numbers or campaign IDs | Metadata-first SQL filtering + exact-match lexical boosting |
| Similar symptoms have different causes or superseded remedies | Typed provenance-backed evidence graph (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `RELATED_TO`, `RECURRED_AS`) |
| Unverified remedies look like proven fixes | Separate `recall_remedy` vs. `internal_capa` vs. `verification_status` (`Unknown` when absent) |
| LLMs hallucinate citations or causes | Structured evidence packaging, post-generation citation ID verifier, and mandatory abstention |
| Multi-org data leakage risk | Backend RBAC + PostgreSQL `FORCE ROW LEVEL SECURITY` via dedicated non-owner runtime role |

---

## 1.6 End-to-End Core Workflow

1. Organization admin creates/selects workspace (or isolated test-tenant identity for security QA).
2. Admin uploads CSV, TSV, XLSX, PDF, or DOCX files.
3. System validates magic bytes/size, stores privately, and inspects structure/pages.
4. System suggests canonical schema mappings; admin edits and confirms a versioned mapping template.
5. System validates rows and produces an inspectable validation report.
6. Admin reviews and idempotently approves import; records and provenance links commit transactionally.
7. Engineer searches historical incidents/investigations via metadata, keyword, semantic, and graph filters.
8. Engineer inspects source PDF pages, excerpts, and graph relationships side-by-side.
9. Engineer opens/updates an 8D investigation, records hypotheses (kept distinct from confirmed causes), and logs actions or recall remedies.
10. Authorized manager reviews evidence and approves root-cause confirmation or closure (only when supporting verification evidence exists).

---

## 1.7 Functional Requirements

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| FR-01 | User authentication and multi-organization workspace switching | Must |
| FR-02 | Configurable role-based permissions enforced in backend | Must |
| FR-03 | Secure CSV/TSV, XLSX, PDF, and DOCX upload | Must |
| FR-04 | File inspection, table/page extraction, and OCR fallback | Must |
| FR-05 | Deterministic + AI-assisted schema mapping suggestions | Must |
| FR-06 | Human mapping confirmation and versioned templates | Must |
| FR-07 | Row-level data validation distinguishing error vs. warning vs. missing | Must |
| FR-08 | Idempotent import approval, batch history, and safe retry | Must |
| FR-09 | Quality record, recall campaign, and investigation management | Must |
| FR-10 | Distinct `manufacturer`, `supplier`, `component`, `part_number`, and `part_revision` links | Must |
| FR-11 | 8D-style investigation and corrective-action / recall-remedy workflow | Must |
| FR-12 | Exact metadata and PostgreSQL full-text / BM25 keyword search | Must |
| FR-13 | Dense vector search (`pgvector`), hybrid fusion, and ColBERT comparison | Must |
| FR-14 | Provenance-backed evidence graph and bounded graph expansion | Must |
| FR-15 | Evidence-grounded AI investigation assistant with citation validation & abstention | Must |
| FR-16 | Effectiveness verification and recurrence status (`Unknown` when absent) | Must |
| FR-17 | Append-only audit history for uploads, mappings, approvals, edits, and AI queries | Must |
| FR-18 | Evaluation dashboard / CLI comparing `E1`–`E6` + ColBERT baselines | Should |
| FR-19 | Image-based defect search | Out of MVP (only if justified by data later) |
| FR-20 | Direct ERP/QMS connectors | Out of MVP (later) |

---

## 1.8 Non-Functional Requirements

- **Security:** Every tenant record is organization-scoped; backend RBAC + PostgreSQL `FORCE ROW LEVEL SECURITY` (non-owner `NOBYPASSRLS` runtime role); private file storage; AI retrieval pre-filtered by tenant; uploaded text treated as untrusted input against prompt injection.
- **Reliability:** Idempotent import approvals; inspectable job failures and retries; transactional DB writes; SHA-256 checksums on original uploaded files.
- **Traceability:** Every imported record, graph edge, and AI claim retains exact source provenance (`batch_id`, `file`, `line/row/page`, `excerpt`).
- **Maintainability:** Modular monolith separating API routes, business services, repositories, ingestion/NLP, and retrieval/LLM providers behind replaceable interfaces; pinned dependencies; versioned Alembic migrations; automated CI tests.

---

## 1.9 Product Boundaries & Strict Data Rule

**The MVP will NOT:**
- Fabricate synthetic suppliers, parts, incidents, NCRs, SCARs, CAPAs, or verification outcomes.
- Map NHTSA `MFGNAME` automatically to `supplier` or NHTSA `CORRECTIVE_ACTION` to verified factory `CAPA`.
- Allow AI to approve imports, confirm root causes, or mark corrective actions effective.
- Mix FDA MAUDE medical device data into the core NHTSA retrieval benchmark.
- Replace SAP, Oracle, MES, or a full certified QMS.

**Clarification on Test Tenant Identities:** Creating two isolated test organizations and test user accounts solely for automated cross-tenant security verification is permitted and required, provided they are clearly labeled as test accounts, populated only with genuine public NHTSA records (or approved modified copies of genuine files for error testing), and excluded from retrieval/AI benchmark claims.

---

## 1.10 Engineering Acceptance Targets

*Targets below are engineering acceptance goals to be measured against manually reviewed NHTSA ground truth:*

| Area | Acceptance Measure |
| :--- | :--- |
| Import | Zero duplicate records on repeated approval of the same batch |
| Mapping | Deterministic + AI suggestion field accuracy measured against manually verified mappings |
| Validation | 100% detection of known dirty NHTSA anomalies (e.g., `RECORD_ID=229132` column mismatch, `BGMAN > ENDMAN` range warnings) without silent drops |
| Search & Reranking | Recall@5, Precision@5, MRR, and NDCG@5 measured across `E1`–`E6` + ColBERT ablation |
| Graph | Graph evidence recall and edge-provenance accuracy on multi-hop investigation questions |
| Citations & Abstention | 100% of returned `[EV-*]` citation IDs validated against retrieved package; abstention tested on insufficient-evidence queries |
| Security | 100% cross-tenant DB, vector, graph, and file access tests fail safely (`403`/`404`) |
| Workflow | Unauthorized stage approvals and unverified CAPA success claims blocked by backend |
