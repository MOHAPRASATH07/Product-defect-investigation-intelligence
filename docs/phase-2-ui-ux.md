# Phase 2 — Product Workflows and UI/UX Specification (Revised & Frozen)

**Product:** Product Defect Investigation Intelligence Platform (SQIP)  
**Design Standard:** Enterprise engineering software (high-clarity tables, split-pane document/evidence inspection, restrained neutral palette, WCAG 2.2 AA). Zero toy chatbot aesthetics or fabricated KPI placeholders.

---

## 2.1 Application Sitemap (9 Primary Navigation Sections, 17 Screens)

1. **Authentication** (`Screen 1`)
2. **Overview** (`Screen 2`) — metrics computed strictly via SQL aggregations (`Unknown` shown honestly where data is absent)
3. **Data Onboarding**
   - Upload (`Screen 3`)
   - File Inspection (`Screen 4`)
   - Schema Mapping (`Screen 5`)
   - Validation Report (`Screen 6`)
   - Import Approval & History (`Screen 7`)
4. **Quality & Defect Records**
   - Records List (`Screen 8`)
   - Record Detail with Source Provenance & Edit Diff (`Screen 9`)
5. **Investigations**
   - Investigation Creation (`Screen 10`)
   - Investigation 8D Workspace (`Screen 11`)
   - Corrective-Action / Recall-Remedy Effectiveness (`Screen 15`)
6. **Historical Incident Search** (`Screen 12`) — works standalone without an LLM
7. **Evidence Graph View** (`Screen 13`) — provenance-backed entity/campaign graph
8. **Investigation Intelligence Assistant** (`Screen 14`) — integrated into workspace and dedicated view
9. **Administration**
   - Team & Organization Settings (`Screen 16`)
   - Audit History (`Screen 17`)

---

## 2.2 Role–Permission Matrix (Backend-Enforced)

| Function | Organization Admin | Quality Manager | Quality Engineer |
| :--- | :--- | :--- | :--- |
| View overview & records | Yes | Yes | Yes |
| Upload files & inspect batches | Yes | Configurable | Configurable |
| Create / edit schema mappings | Yes | No | No |
| Approve import batches | Yes | Configurable | No |
| Create investigations | Configurable | Yes | Yes |
| Assign investigation owners | Configurable | Yes | No |
| Record hypotheses & evidence | Configurable | Yes | Yes |
| Confirm candidate supplier/graph links | Configurable | Yes | Yes |
| Approve root-cause conclusion (D4) | Configurable | Yes | No |
| Approve investigation closure / CAPA verification (D6/D8) | Configurable | Yes | No |
| Manage team members & workflow templates | Yes | No | No |
| View full audit history | Yes | Configurable | Own activity only |

---

## 2.3 Four Core User-Flow Diagrams

### Flow 1 — Data Onboarding & Validation
```text
[Upload File] -> [Magic-Byte & Size Check] -> [Private Storage + Batch Created]
      │
      ▼
[Inspect Structure / Docling PDF Preview] -> [Suggest Mappings] -> [Admin Confirms Mapping]
      │
      ▼
[Run Deterministic Validator]
  ├── Errors/Warnings Found -> [Inspect Row / Download Error CSV / Return to Mapping]
  └── Valid / Acknowledged Warnings -> [Idempotent Import Approval] -> [Transactional Commit + Provenance]
```

### Flow 2 — Investigation & Evidence Workflow (8D + Public Recall Remedy Distinction)
```text
[Select Incident / Recall] -> [Create Investigation] -> [D1-D3: Team, Problem, Containment]
      │
      ▼
[D4: Record Root-Cause Hypothesis (Status: HYPOTHESIS)] -> [Manager Reviews Evidence]
      ├── Insufficient Evidence -> [Remains HYPOTHESIS / Unknown]
      └── Verified Evidence -> [Manager Approves CONFIRMED_ROOT_CAUSE]
      │
      ▼
[D5-D8: Record Action / Link Recall Remedy] -> [Verification Status: UNKNOWN until Verification Evidence Uploaded]
```

### Flow 3 — Hybrid Historical Search & Graph Expansion
```text
[Query + Exact Filters (Mfr, Part#, Camp#, Date)]
      │
      ├──► [SQL Metadata + FTS/BM25] ──┐
      └──► [pgvector / ColBERT] ───────┼──► [RRF Fusion] -> [Bounded Graph Expansion] -> [Reranker]
                                                                    │
                                                                    ▼
                                              [Ranked Results + Source Page/Row Links]
```

### Flow 4 — Evidence-Grounded AI Assistant & Abstention
```text
[Engineer Question + Scope Filters] -> [Retrieve Authorized Evidence Package (EV-001..EV-N)]
      │
      ├── No Sufficient Evidence -> [Explicit Abstention Response + Links to Closest Records]
      └── Evidence Found -> [LLM Structured JSON (Summary, Claims, Contradictions, Hypotheses, Unknowns)]
                                 │
                                 ▼
                   [Backend Citation ID Verifier] -> [Invalid ID Rejected/Retried] -> [Split-Pane Cited View]
```

---

## 2.4 Screen Specifications & Six Core Wireframes

### Screen 1 — Authentication
- Email/password sign-in, organization workspace selector (when multi-org), active-membership check, strict route protection. Clearly flags test-tenant workspaces in non-production environments.

### Screen 2 — Overview
- Live SQL counts: Open investigations, Pending approvals, Overdue actions, Recent incidents, Recent import batches, Unresolved validation warnings, Recent audit events.
- Any metric without underlying data (e.g., verified factory CAPA rate in NHTSA demo) explicitly shows `Not Applicable / No Verified Records`.

### Screen 3 — Data Onboarding: Upload (Core Wireframe 1)
```text
+-----------------------------------------------------------------------+
| DATA ONBOARDING / UPLOAD                          Org: [NHTSA Demo v] |
+-----------------------------------------------------------------------+
| [ Drop CSV, TSV, XLSX, PDF, DOCX here or Browse ]  Max: 100 MB        |
| Security: Server verifies file signature; original stored privately.  |
+-----------------------------------------------------------------------+
| ACTIVE & RECENT IMPORT BATCHES                                        |
| Batch ID   | File               | Format | Status     | Rows   | Act  |
| IMP-0012   | FLAT_RCL_POST...   | TSV    | Validated  | 249117 | Open |
| IMP-0013   | RCLRPT-23V236.PDF  | PDF    | Extracted  | 4 pgs  | Open |
+-----------------------------------------------------------------------+
```

### Screen 4 — File Inspection
- **Tabular (CSV/TSV/XLSX):** Filename, encoding detected (`UTF-8` / `cp1252`), sheet names, header names, total row count, sample rows, detected data types, empty columns, duplicate headers, column-mismatch row alerts.
- **Document (PDF/DOCX):** Original PDF page preview, Docling/OCR extracted text per page, detected tables, extraction confidence/warnings, SHA-256 provenance badge.

### Screen 5 — Schema Mapping (Core Wireframe 2)
```text
+-----------------------------------------------------------------------+
| SCHEMA MAPPING — Batch IMP-0012            Template: [NHTSA RCL v1 v] |
+-----------------------------------------------------------------------+
| Source Field   | Sample Values        | Type   | Target Canonical Field|
| CAMPNO         | 23V236000, 23V210000 | string | [campaign_number   v] |
| MFGNAME        | Kia America, Inc.    | string | [manufacturer_name v] |
| MFR_COMP_PTNO  | 83870-R0004, Error.. | string | [part_number_raw   v] |
| CORRECTIVE_ACT | Dealers will upd...  | text   | [recall_remedy_txt v] |
| BGMAN          | 20040901             | date   | [mfg_start_date    v] |
+-----------------------------------------------------------------------+
| [x] Preserve unmapped columns in raw_payload   [ Save & Validate -> ] |
+-----------------------------------------------------------------------+
```
- Ambiguous mappings cannot be auto-approved; `Ignore` requires an explicit reason; unmapped columns are preserved in `source_provenance` JSONB.

### Screen 6 — Validation Report
- Summary counters: Total rows, Valid rows, Warning rows (e.g., `inconsistent_date_range` like `BGMAN > ENDMAN`), Error rows (e.g., column count mismatch `RECORD_ID=229132`), Duplicate candidates, Unresolved entity references.
- Distinguishes explicitly: `invalid_date` · `inconsistent_date_range` · `missing_date` · `unusual_source_value`.
- Actions: Inspect exact row + raw text, Download error CSV, Return to mapping, Acknowledge warnings & proceed to approval.

### Screen 7 — Import Approval & History
- Displays source files + SHA-256, mapping template version, accepted/excluded row counts, duplicate policy, validation warnings acknowledged, approving admin.
- Approval is **idempotent** (`Idempotency-Key` / batch state guard) and transactional.

### Screen 8 & 9 — Quality Records List & Detail
- **List (Screen 8):** Reference ID, Manufacturer / Supplier (if confirmed), Component / Part Number, Defect summary, Incident/Report date, Record type (`complaint` / `recall` / `ncr`), Status, Source batch, Last updated.
- **Detail (Screen 9):** Structured summary + clear visual badge distinguishing **Imported Source Value** vs. **User-Corrected Value**, linked documents/PDF pages, connected investigations/campaigns, and edit history.

### Screen 10 & 11 — Investigation Creation & 8D Workspace (Core Wireframe 3)
```text
+-----------------------------------------------------------------------+
| INVESTIGATION PE22004 — Power Sliding Door Auto Reverse Failure       |
| Status: CLOSED (NHTSA) | Mfr: Kia America, Inc. | Linked: 23V236000   |
+---------------------------------------+-------------------------------+
| [Overview][D1-D3][D4 Causes][D5-D7]   | SOURCE EVIDENCE INSPECTOR     |
| [D8 Closure][Related][Graph][History] | Doc: RCLRPT-23V236-7712.PDF   |
|                                       | Page 2 of 4 | SHA: 9f3a...    |
| D4 HYPOTHESES (Unconfirmed vs Fact)   | +---------------------------+ |
| [HYP-01] Anti-pinch resistance        | | Extracted excerpt & PDF   | |
|   threshold too high -> Status:       | | page preview side-by-side | |
|   HYPOTHESIS (Requires Mgr Review)    | +---------------------------+ |
+---------------------------------------+-------------------------------+
```
- Configurable 8D stages (`D1`–`D8`). Every root-cause entry starts as `HYPOTHESIS` and requires Quality Manager approval + cited evidence to become `CONFIRMED`.

### Screen 12 — Historical Incident Search (Core Wireframe 4)
```text
+-----------------------------------------------------------------------+
| HISTORICAL SEARCH     Mode: [Hybrid (BM25 + Dense + Graph) v]         |
+-----------------------------------------------------------------------+
| Query: [ sliding door auto reverse pinch injury              ] [Search] |
| Filters: Mfr [All v] | Part# [        ] | Camp# [        ] | Date [ ] |
+-----------------------------------------------------------------------+
| 1. [PE22004] Power Sliding Door Auto Reverse Failure     Score: 0.91  |
|    Mfr: Kia America, Inc. | Part: 83870-R0004 | Linked: 23V236000     |
|    Match: Exact component STRUCTURE:BODY:DOOR + semantic match        |
|    Sources: FLAT_INV L142781 · RCLRPT-23V236-7712.PDF (p.1-3)         |
+-----------------------------------------------------------------------+
```
- Works completely without an LLM (`E1`–`E3` and `E4`–`E6` selectable modes for transparency and evaluation).

### Screen 13 — Evidence Graph View (Core Wireframe 5)
```text
+-----------------------------------------------------------------------+
| EVIDENCE GRAPH — Anchor: PE22004        Depth: [2 hops v] [Reset]     |
| Filter Edges: [x] INVESTIGATION_HAS_CAMPAIGN [x] SUPPORTED_BY         |
|               [x] SUPERSEDES [x] RELATED_TO  [ ] Candidate Suppliers  |
+---------------------------------------------------+-------------------+
|                                                   | SELECTED EDGE     |
|  [INV: PE22004] --(INVESTIGATION_HAS_CAMPAIGN)--> | Type: Verified    |
|        [RCL: 23V236000] --(AFFECTS_PART)-->       | Source: FLAT_INV  |
|               [PART: 83870-R0004]                 | Field: CAMPNO     |
|        └──(SUPPORTED_BY)--> [RCLRPT-23V236.PDF]   | Excerpt: "..."    |
+---------------------------------------------------+-------------------+
```
- Every node and edge displays verification status (`Verified` vs. `Candidate`) and opens its underlying source excerpt on click.

### Screen 14 — Investigation Intelligence Assistant (Core Wireframe 6)
```text
+-----------------------------------------------------------------------+
| INVESTIGATION ASSISTANT (Evidence-Grounded RAG — No Auto-Approvals)   |
+---------------------------------------+-------------------------------+
| Question: "What recalls and remedies  | EVIDENCE DRAWER               |
|  linked to PE22004, and is CAPA       | [EV-101] FLAT_INV PE22004     |
|  effectiveness verified?"             | [EV-102] RCL 23V236000        |
|                                       | [EV-103] RCLRPT-23V236 p.2    |
| SUMMARY & CLAIMS                      |                               |
| • PE22004 led to recall 23V236000     | [Click any EV badge to view   |
|   updating PSD module software [EV-102|  original text & PDF page]    |
|                                       |                               |
| CONTRADICTING / MISSING EVIDENCE      |                               |
| • Internal CAPA effectiveness:        |                               |
|   UNKNOWN — NHTSA records show recall |                               |
|   remedy notice only, not factory audit|                              |
+---------------------------------------+-------------------------------+
```
- Strict abstention banner if retrieved evidence is insufficient or if citation verification fails.

### Screen 15 — Corrective-Action & Recall-Remedy Effectiveness
- Separates **Public Recall Remedy** (`recall_remedy`) from **Internal Factory CAPA** (`internal_capa`).
- Separate lifecycle fields: `action_status`, `implementation_status`, `verification_status`, `verification_result`, `observation_period`, `recurrence_status`.
- Status options: `not_implemented`, `implemented_awaiting_verification`, `verified_effective`, `verification_failed`, `recurrence_observed`, `unknown_insufficient_evidence`.

### Screen 16 & 17 — Team/Org Settings & Audit History
- **Screen 16:** Invite members, assign/change roles, deactivate member, configure workflow template, required fields, retention, and mapping templates.
- **Screen 17:** Filterable append-only audit log of uploads, downloads, mapping edits, batch approvals, record edits, stage transitions, role changes, and AI queries (with cited evidence IDs).

---

## 2.5 Cross-Screen States & Accessibility (WCAG 2.2 AA)

- **Mandatory UI States on every screen:** `Loading` (disable duplicate submit), `Empty` (clear explanation + next action), `Validation Error` (exact row/field pointer), `Permission Denied` (safe 403 without leaking record titles), `Processing` (job progress + safe revisit), `Partial Failure` (separate accepted vs. failed counts), `Network Error` (preserve form state + retry), `Success` (link to created record), `AI Uncertainty / Abstention`.
- **WCAG 2.2 AA:** Full keyboard navigation, visible focus rings, explicit `<label>` associations, text + icon status badges (never color-only), accessible `<table>` and `<dialog>` semantics, `tabular-nums` alignment.
