# Evaluation Methodology (Genuine NHTSA Ground Truth & Ablation Plan)

**Core Rule:** Do not fabricate benchmark scores, do not generate ground-truth labels with the evaluated LLM without independent human review, and exclude isolated test-tenant security data from retrieval benchmarks.

---

## 1. Evaluation Corpus & Ground Truth Construction

- **Corpus:** Genuine NHTSA ODI records imported into the demo workspace (`FLAT_INV.zip`, `FLAT_RCL_POST_2010.zip`, `COMPLAINTS_RECEIVED_2025-2026.zip`, plus the 16 curated Part 573 / Chronology / Remedy PDFs in `data/public_sources/nhtsa/pdf_manifest.json`).
- **Campaign & Investigation Grouped Split Rule (No Leakage):** Split tuning/prompt-development questions vs. held-out evaluation questions strictly by disjoint `(CAMPNO, NHTSA_ACTION_NUMBER)` clusters. Records belonging to the same campaign or investigation must never appear across both tuning and test question sets.
- **Required Hard Query Coverage:**
  1. `exact_identifier` — campaign ID (`23V236000`), investigation ID (`PE22004`), or component part number (`DG9C-2078-A`).
  2. `technical_terminology` — paraphrased component/symptom queries (e.g., *power sliding door anti-pinch failure* vs. *PSD auto-reverse*).
  3. `multi_record_investigation` — synthesizing multiple linked complaints/models under one investigation.
  4. `multi_hop_graph_traversal` — questions requiring `INVESTIGATION_HAS_CAMPAIGN` + `SUPERSEDES` + `SUPPORTED_BY` PDF page retrieval.
  5. `missing_or_contradictory_evidence` — cases where recalls/remedies exist alongside conflicting or incomplete records.
  6. `insufficient_evidence_abstention` — questions asking for internal factory CAPA verification or unrecorded root causes (must trigger abstention).
- **Question Set Schema (`evaluation/ground_truth/*.json`):**
  Every evaluation question is manually written and reviewed from real records and contains:
  - `question_id`
  - `question_text`
  - `query_category` (`exact_identifier`, `technical_terminology`, `multi_record_investigation`, `multi_hop_graph_traversal`, `missing_or_contradictory_evidence`, `insufficient_evidence_abstention`)
  - `split` (`dev_tuning` | `held_out_test`) — grouped by disjoint campaign/investigation clusters
  - `required_filters` (optional `manufacturer`, `part_number`, `campno`, `date_range`)
  - `expected_record_ids` (relevant `NHTSA_ACTION_NUMBER`, `CAMPNO`, `CMPLID`)
  - `graded_relevance` (`0` = irrelevant, `1` = partially relevant, `2` = highly relevant) for NDCG@K
  - `expected_evidence_ids` (including PDF page citations where applicable)
  - `expected_graph_paths` (e.g., `PE22004 -> 23V236000 -> RCLRPT-23V236-7712.PDF`)
  - `known_limitations` (e.g., internal factory CAPA verification is absent)
  - `reference_facts` (human-reviewed factual points)

---

## 2. Required Retrieval Ablation Matrix

All systems run against the **identical corpus, question set, filters, and Top-K (`K=5`, `K=10`)**:

| Experiment | Configuration | What It Isolates |
| :--- | :--- | :--- |
| `E1` | Exact Metadata SQL Search | Structured part number, campaign ID, manufacturer, date precision |
| `E2` | PostgreSQL Keyword Search (`tsvector` / BM25) | Lexical matching without dense vectors |
| `E3` | Dense Vector Search (`pgvector` + embedding model) | Semantic recall on paraphrased defect symptoms |
| `E4` | Hybrid Retrieval (Metadata + Keyword + Dense via RRF) | Combined exact + semantic effectiveness |
| `E5` | Hybrid + Bounded Graph Expansion (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `SUPPORTED_BY`) | Multi-hop connected evidence recovery |
| `E6` | Hybrid + Graph Expansion + Cross-Encoder Reranker (`BGE reranker v2 M3`) | Final candidate ordering gain (`NDCG@5`, `MRR`) |
| `E_COLBERT` | ColBERT Multi-Vector Comparison (BGE-M3 multi-vector vs. dense+BM25) | Empirical test of whether late-interaction justifies complexity/VRAM |

---

## 3. Metrics Reported

### Retrieval & Graph Metrics
- **Precision@5 / Recall@5**
- **MRR (Mean Reciprocal Rank)**
- **NDCG@5** (using human graded relevance `0/1/2`)
- **Graph Evidence Recall** (fraction of required linked campaigns/documents retrieved on multi-hop questions)

### RAG Generation & Safety Metrics
- **Citation Precision:** Fraction of cited `[EV-*]` references that genuinely support the attached claim (manually audited).
- **Citation Coverage:** Fraction of factual claims carrying valid `[EV-*]` citations.
- **Citation Guard Rejection Rate:** Count of model outputs caught referencing unknown/hallucinated evidence IDs.
- **Abstention Quality:** Correct abstention rate on queries specifically testing missing factory CAPA verification or non-existent defect claims.

### Operational Cost & Latency Metrics (Hardware-Tracked)
- Document extraction time per PDF page (Docling vs. OCR fallback)
- Embedding time per chunk & index storage footprint
- Query latency (`p50` / `p95` ms) for `E1`–`E6`
- Peak GPU VRAM / CPU RAM utilization (benchmarking 4–6 GB VRAM budget vs. Colab/API)
- Token consumption per RAG query

---

## 4. Document Extraction Evaluation (16 Curated Part 573 / Chronology PDFs)

Measure on the 16 curated NHTSA PDFs:
- Text extraction completeness (selectable text vs. scanned pages requiring OCR)
- Table structure preservation rate
- Page-number citation accuracy (`page_number` matching actual PDF page)
