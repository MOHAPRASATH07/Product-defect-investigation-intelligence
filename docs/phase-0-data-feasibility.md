# Phase 0 — Public Data Feasibility, Relationship Verification, and Revised Product Positioning

**Project:** Product Defect & Supplier Quality Investigation Intelligence Platform (SQIP)  
**Audit Date (UTC):** 2026-12-12  
**Audit Scripts:** [`scripts/phase0_audit.py`](../scripts/phase0_audit.py) · [`scripts/phase0_verify_relationships.py`](../scripts/phase0_verify_relationships.py)  
**Verified Outputs:** [`data/public_sources/nhtsa/phase0_profile.json`](../data/public_sources/nhtsa/phase0_profile.json) · [`data/public_sources/nhtsa/phase0_relationship_evidence.json`](../data/public_sources/nhtsa/phase0_relationship_evidence.json)

---

## 1. Revised Product Positioning (Phase 0 Verdict)

- **Core Public Demonstration Positioning:** **Product Defect Investigation Intelligence Platform** — evidence-traceable retrieval, graph relationship traversal, and grounded investigation across genuine historical defect, investigation, and recall records.
- **Configurable Company Onboarding Capability:** The multi-organization ingestion, schema-mapping, validation, 8D investigation, and CAPA verification architecture remains fully designed for **authorized company supplier-quality records** (NCR, SCAR, incoming inspection, CAPA) when available, while **never pretending NHTSA public records are factory supplier CAPAs**.
- **Strict Zero-Synthetic-Data Policy:** Zero fabricated suppliers, parts, incidents, root causes, CAPAs, or verification results. Fields absent from genuine sources remain `Unknown` / `Not Present in Source`.

---

## 2. Five Mandatory Corrections Applied from Phase 0 Audit

1. **Separate `manufacturer`, `component`, `part_number`, and `supplier`:**
   - Filing `MFGNAME` / `MFR_NAME` (e.g., `NEW FLYER INDUSTRIES LTD`, `PACE AMERICAN, INC.`) is the vehicle/product manufacturer, **not** automatically the component supplier.
   - Upstream suppliers (e.g., `AMERICAN SEATING` in `10V090000`, `TREDIT TIRE & WHEEL CO.` in `AQ08001`) are only extracted as **candidate supplier entities** when explicitly named in evidence text and remain unverified until human-confirmed.
2. **Represent `CORRECTIVE_ACTION` as `recall_remedy`, never factory `CAPA`:**
   - NHTSA's `CORRECTIVE_ACTION` describes the public recall remedy (e.g., dealer software update or cable replacement). It does **not** prove internal root-cause approval, supplier SCAR closure, or effectiveness verification.
3. **Verify `CAMPNO` Overlap Cardinality & Semantics (`INVESTIGATION_HAS_CAMPAIGN`):**
   - Across `886` overlapping `CAMPNO`s, **`15` campaigns link to multiple investigations** and **`268` investigations link to multiple campaigns** (a genuine **many-to-many** graph relationship).
   - Map `INV ↔ RCL` links as `INVESTIGATION_HAS_CAMPAIGN` with provenance, never automatically as causal proof.
4. **Distinguish `SUPERSEDES`, `RECURRED_AS`, and `RELATED_TO`:**
   - Explicit expansion/replacement language (e.g., `10E057000` superseded by `12E-015`; `11E015000` expanding `10E-057`) maps to `SUPERSEDES` / `EXPANDS` with source excerpt provenance.
   - Association language (e.g., `11V359000` associated with `10V-340`) maps to `RELATED_TO`, **not** `RECURRED_AS`.
   - `RECURRED_AS` is reserved strictly for evidence proving the underlying defect reappeared after a prior remedy.
5. **Keep NHTSA as Core Benchmark; Keep openFDA MAUDE Out of Core Benchmark:**
   - openFDA Device Recall Enforcement (`CC0 1.0`, `40,740` records) and MAUDE (`27,115,485` events) belong to medical-device regulation with distinct semantics and FDA disclaimers against causal/rate inference. Keep openFDA solely as a **future cross-domain schema-mapping experiment**, never mixed into the core NHTSA retrieval benchmark.

---

## 3. Verified Dataset Source Inventory

| Dataset | Owner / Source | Official URL | License / Terms | Verified Availability & SHA-256 | Role in SQIP |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **NHTSA Defect Investigations (`FLAT_INV.zip`)** | U.S. DOT / NHTSA ODI | `https://static.nhtsa.gov/odi/ffdd/inv/FLAT_INV.zip` (`INV.txt`) | Public Domain (`17 U.S.C. § 105`) | **HTTP 200** (`2026-12-11`), `4.11 MB`, SHA-256 `3d321c18c77c...` | Core public investigations (`154,518` rows; `5,363` unique `NHTSA_ACTION_NUMBER`s) |
| **NHTSA Recalls Post-2010 (`FLAT_RCL_POST_2010.zip`)** | U.S. DOT / NHTSA ODI | `https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip` (`RCL.txt`) | Public Domain (`17 U.S.C. § 105`) | **HTTP 200** (`2026-12-11`), `14.42 MB`, SHA-256 `e164b05679a8...` | Core public recalls (`249,117` rows; `10,018` unique `MFR_COMP_PTNO`; `recall_remedy`) |
| **NHTSA Complaints 2025–2026 (`COMPLAINTS_RECEIVED_2025-2026.zip`)** | U.S. DOT / NHTSA ODI | `https://static.nhtsa.gov/odi/ffdd/cmpl/COMPLAINTS_RECEIVED_2025-2026.zip` (`CMPL.txt`) | Public Domain (`17 U.S.C. § 105`) | **HTTP 200** (`2026-12-11`), `44.36 MB`, SHA-256 `b66104b730f9...` | Core incident narratives (`224,041` rows; `CDESCR` 100% present) |
| **NHTSA Recalls JSON API** | U.S. DOT / NHTSA | `https://api.nhtsa.gov/recalls/recallsByVehicle` | Public Domain | **Live verified (`200 OK`)** | Spot verification & metadata lookup |
| **openFDA Device Enforcement / MAUDE** | U.S. FDA (`open.fda.gov`) | `https://api.fda.gov/device/enforcement.json` | **CC0 1.0 Universal** | **Live verified** (`40,740` recalls; `27,115,485` events) | Future cross-domain onboarding test only (excluded from core benchmark) |
| **NHTSA TSB Bulk (`FLAT_TSBS.zip`)** | NHTSA ODI | `https://static.nhtsa.gov/odi/ffdd/tsbs/FLAT_TSBS.zip` | NHTSA Public Domain | **HTTP 404** (`2026-12-12`) | Excluded |
| **Public OEM Supplier Quality Manuals** | BorgWarner / Motherson SMS / MAHLE | Public corporate PDFs | Public corporate documentation | Publicly hosted | Workflow/clause reference only — never incident data |

---

## 4. Verified Relationship Evidence Table (Executed on Real Archives)

Executed via `python scripts/phase0_verify_relationships.py`:

### 4.1 Investigation ↔ Recall Campaign Cardinality (`CAMPNO` Overlap)

- **Total overlapping `CAMPNO`s:** `886`
- **Campaigns linked to >1 investigation:** `15`
- **Investigations linked to >1 campaign:** `268` (confirms **many-to-many** `INVESTIGATION_HAS_CAMPAIGN` edge model)

| `CAMPNO` | `NHTSA_ACTION_NUMBER` | Filing Manufacturer (`MFGNAME`) | Affected Vehicle / Component | Part Number (`MFR_COMP_PTNO`) | Verified Semantic Alignment | Proposed Edge |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `23V236000` | `PE22004` (`2022-04-10` → `2023-06-13`) | `Kia America, Inc.` | `KIA CARNIVAL` / `STRUCTURE:BODY:DOOR` | `83870-R0004` | Both describe Power Sliding Door auto-reverse failure; ODI-influenced recall (`SC266`) updates PSD module software. | `INVESTIGATION_HAS_CAMPAIGN` |
| `23V210000` | `RQ22003` (`2022-08-08` → `2023-05-26`) | `Hyundai Motor America` | `GENESIS GV70 / G90` / `SEAT BELTS` | `89880-T4500` | Recall Query on seat belt pretensioner rupture (`12` recall rows across models); remedy adds cap. | `INVESTIGATION_HAS_CAMPAIGN` |
| `23V162000` | `RQ22004` (`2022-08-08` → `2023-03-24`) | `Ford Motor Company` | `FORD FUSION` / `SERVICE BRAKES...HOSES` | `DG9C-2078-A` | Both cover front brake jounce hose rupture & fluid leak on MY 2013–2018 Fusion/MKZ (`23S12`). | `INVESTIGATION_HAS_CAMPAIGN` |
| `22V867000` | `PE22001` (`2022-02-07` → `2022-12-19`) | `Honda (American Honda Motor Co.)` | `HONDA RIDGELINE` / `BACK OVER PREVENTION` | `32109-T6Z-A000` | Both cover tailgate wiring harness breakage causing rear-view camera failure (`6RW`). | `INVESTIGATION_HAS_CAMPAIGN` |
| `22V796000` | `PE21019` (`2021-08-02` → `2022-05-27`) | `Daimler Vans USA, LLC` | `MERCEDES-BENZ SPRINTER` / `PARK PAWL` | `"Error in software parameters specified by MBAG to supplier"` | Both cover Sprinter rollaway in park (`128` recall rows). Note: `MFR_COMP_PTNO` contains prose instead of a part code! | `INVESTIGATION_HAS_CAMPAIGN` (flag dirty part-number field) |
| `22V709000` | `PE22006` (`2022-07-22` → `2022-11-21`) | `General Motors, LLC` | `CADILLAC XT5` / `BACK OVER PREVENTION` | `"84966435, 84704472, 84704495"` | Both cover Surround Vision rear-view camera failure (`N222378380`). Note: multi-value comma-separated part numbers! | `INVESTIGATION_HAS_CAMPAIGN` (split multi-PN carefully) |

### 4.2 Recall Expansion / Supersession vs. Generic Association Evidence

| Source Record | Manufacturer | Referenced Campaign | Verified Evidence Excerpt | Correct Graph Edge |
| :--- | :--- | :--- | :--- | :--- |
| `FLAT_RCL_POST_2010.txt` L2845 (`10E057000`) | `ARVINMERITOR, INC` | `12E-015` | `"THIS CAMPAIGN HAS BEEN SUPERSEDED BY SAFETY RECALL CAMPAIGN 12E-015."` | `SUPERSEDES` (`12E015000` → `10E057000`) |
| `FLAT_RCL_POST_2010.txt` L5122 (`10E049000`) | `NORCOLD INC.` | `02E-045`, `08E-030`, `09E-026`, `09E-027` | `"THIS RECALL SUPERSEDES RECALL CAMPAIGNS 02E-045, 08E-030, 09E-026, AND 09E-027."` | `SUPERSEDES` |
| `FLAT_RCL_POST_2010.txt` L7101 (`11E015000`) | `MERITOR, INC` | `10E-057` | `"THIS RECALL CAMPAIGN IS AN EXPANSION OF A PREVIOUS CAMPAIGN, 10E-057."` | `SUPERSEDES` / `EXPANDS` |
| `FLAT_RCL_POST_2010.txt` L5700 (`11V359000`) | `DAIMLER TRUCKS NORTH AMERICA` | `10V-340` | `"THIS RECALL IS ASSOCIATED WITH A PREVIOUS RECALL, CAMPAIGN NUMBER 10V-340."` | `RELATED_TO` (not recurrence) |
| Live API (`21V537000`) | `Ford Motor Company` | `16V-245`, `19V-435`, `20V-675` | `"Certain vehicles previously repaired will need to return for the new remedy."` | `SUPERSEDES` + candidate `RECURRED_AS` (subject to document review) |

### 4.3 Manufacturer vs. Upstream Supplier Evidence (`manufacturer != supplier`)

| Source Record | Filing Manufacturer (`MFGNAME` / `MFR_NAME`) | Extracted Upstream Supplier Mention | Evidence Excerpt |
| :--- | :--- | :--- | :--- |
| `FLAT_INV.txt` L1 (`AQ08001`) | `PACE AMERICAN, INC.` | `TREDIT TIRE & WHEEL CO. (TREDIT)` | `"MANUFACTURED WITH DEFECTIVE ALUMINUM WHEELS SUPPLIED BY TREDIT TIRE & WHEEL CO. (TREDIT)"` |
| `FLAT_RCL_POST_2010.txt` L343 (`10V090000`) | `NEW FLYER INDUSTRIES LTD` | `AMERICAN SEATING` (also references equipment recall `09E-065`) | `"EQUIPPED WITH REMOTE RELEASE BELTS SUPPLIED BY AMERICAN SEATING. THESE BELTS ARE THE SUBJECT OF DEFECT REPORT 09E-065."` |
| `FLAT_RCL_POST_2010.txt` L914 (`10V163000`) | `BOMBARDIER RECREATIONAL PRODUCTS INC.` | `KARAVAN` (trailer builder) | `"RECALLING MODEL YEAR 2007-2009 TRAILERS MANUFACTURED BY KARAVAN AND EQUIPPED WITH BRP BRAKES."` |

### 4.4 Real Dirty-Data Anomalies (Zero Synthetic Test Cases Needed)

- **Column-count mismatch:** `FLAT_RCL_POST_2010.txt` line `147416` (`RECORD_ID=229132`, `CAMPNO=22V176000`) has **36 tab columns instead of 29**.
- **Inverted date ranges (`BGMAN > ENDMAN`):** **`234` recall rows across `76` campaigns** (`32` rows also have `BGMAN > RCDATE`); semantic audit in [`phase0_date_anomalies.json`](../data/public_sources/nhtsa/phase0_date_anomalies.json) confirms valid `YYYYMMDD` syntax (`invalid_calendar_date_rows_observed` tracked separately) and preserves raw `BGMAN`/`ENDMAN`/`RCDATE`, parsed ISO dates, `DESC_DEFECT` evidence excerpts, confidence, and `human_reviewed=false`. While specific sampled rows (e.g., `15V766000`, `10V610000`) show contradictions with `DESC_DEFECT`, not all 234 rows are assumed identical without human review.
- **Non-atomic / non-identifier part-number fields:** `22V796000` stores prose in `MFR_COMP_PTNO`; `22V709000` stores comma-delimited part numbers (`"84966435, 84704472, 84704495"`).
- **Embedded HTML in text & UTF-8 smart punctuation:** `NOTES` contains `<A HREF=...>`, and `COMPLAINTS_RECEIVED_2025-2026.txt` uses UTF-8 smart quotes (`\u2019`).
- **Curated Genuine Part 573 / Chronology / Remedy PDFs & 7-Field Edge Manifest:** [`scripts/phase0_fetch_pdfs_and_checks.py`](../scripts/phase0_fetch_pdfs_and_checks.py) downloaded **`16` genuine PDFs** ([`pdf_manifest.json`](../data/public_sources/nhtsa/pdf_manifest.json)) and verified **`23` record-level edges** ([`verified_graph_edges.json`](../data/public_sources/nhtsa/verified_graph_edges.json)) with SHA-256 hashes, retrieval timestamps, and evidence excerpts.

---

## 5. Canonical Data Model Alignment (Verified Fields vs. Unknowns)

| Canonical Entity | NHTSA Source Mapping | Status in Public Demo |
| :--- | :--- | :--- |
| `manufacturers` | `INV.MFR_NAME`, `RCL.MFGNAME`, `CMPL.MFR_NAME` | Populated from source |
| `suppliers` | **None directly**; extracted only from text (`SUPPLIED BY ...`) as `candidate` until human-confirmed | `Unknown` unless cited & confirmed |
| `components` | `INV.COMPNAME`, `RCL.COMPNAME`, `RCL.MFR_COMP_NAME`, `CMPL.COMPDESC` | Populated from source |
| `part_numbers` / `part_revisions` | `RCL.MFR_COMP_PTNO` (normalized carefully for multi-PN / prose detection) + `MAKETXT`/`MODELTXT`/`YEARTXT` | Populated where present (`69.99%` of recalls) |
| `quality_records` (Incidents) | `CMPL` (`CMPLID`, `ODINO`, `FAILDATE`, `CRASH`, `FIRE`, `INJURED`, `DEATHS`, `CDESCR`) | Populated from source |
| `investigations` | `INV` grouped by `NHTSA_ACTION_NUMBER` (`SUBJECT`, `SUMMARY`, `ODATE`, `CDATE`) | Populated from source (`5,363` unique IDs) |
| `recall_campaigns` & `recall_remedies` | `RCL` grouped by `CAMPNO` (`DESC_DEFECT`, `CONEQUENCE_DEFECT`, `CORRECTIVE_ACTION`, `INFLUENCED_BY`, `POTAFF`) | Populated from source |
| `internal_ncrs` / `scars` / `capas` / `effectiveness_verifications` | **Not present in NHTSA public data** | Strictly `Unknown / Not Present in Source` until authorized company onboarding |

---

## 6. Phase 0 Exit Status

- [x] Official public dataset URLs, HTTP status, licenses, and SHA-256 checksums verified.
- [x] Real field counts, missingness, duplicates, encoding, and dirty-data anomalies profiled via executed scripts.
- [x] `886` investigation-to-recall campaign overlaps, recall-expansion chains, `234` inverted-date anomalies, `16` curated PDFs, and `23` record-level 7-field edges verified against genuine records.
- [x] Five Phase 0 corrections applied to product positioning and entity/graph boundaries.
- [x] Phase 1 revised specifications produced (`phase-1-prd.md` through `phase-4-engineering.md`, `database-schema.md`, `api-contract.md`, `security.md`, `evaluation-methodology.md`).
