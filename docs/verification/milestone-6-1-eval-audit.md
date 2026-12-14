# Milestone 6.1 — Evaluation Audit & Retrieval Freeze Verification

**Date:** 2026-12-14
**Corpus Organization:** `public-nhtsa-demo` (`92993e6f-a1b7-5b8d-a791-d3d3e64d4d2c`)
**Corpus Snapshot:** `551` `evidence_items` (`corpus_sha256_prefix`: `d7f66e77fe352bc3`)
**Ground Truth File:** `evaluation/ground_truth/nhtsa_eval_questions.json` (`ground_truth_sha256_prefix`: `e3922f851e37b1dd`, 26 manually authored questions: 8 `dev_tuning` + 18 `held_out_test`)

## 1. Root Causes Identified & Fixed

1. **Duplicate Trim Saturation in E6 Reranking:**
   - Per-query inspection showed `FLAT_RCL` campaigns with many vehicle trim rows (e.g., `22V796000` with multiple trim rows) saturated the top-25 rerank candidate pool, crowding out `Investigation`, `RecallCampaign`, and linked Part 573 PDF pages.
   - **Fix (`backend/app/services/retrieval.py`):** Expanded primary fetch pool to `40`, prioritized campaign-diverse ordering (keeping max 1 `quality_record` per `campno` in the primary diverse pool before overflowing duplicates), narrowed rerank pool from `25` to `12`, and tuned `rerank_blend = 0.65 * norm_ce + 0.35 * hybrid_graph_score + graph_bonus(0.22)`.
2. **Disjoint Split Audit (Entity & Document Level):**
   - Expanded ground truth from 13 to 26 genuine NHTSA questions covering all 6 hard categories (`exact_identifier`, `technical_terminology`, `multi_record_investigation`, `multi_hop_graph_traversal`, `missing_or_contradictory_evidence`, `insufficient_evidence_abstention`).
   - Added automated disjointness verification (`backend/tests/test_eval_audit_and_leakage.py`) enforcing zero overlap across `dev_tuning` and `held_out_test` at `(CAMPNO, NHTSA_ACTION_NUMBER, document_filename, part_number, source_record_id)`.
3. **Reproducibility & Latency Parity:**
   - Recorded `git_commit`, `python_version`, `corpus_evidence_items`, `corpus_sha256_prefix`, `ground_truth_sha256_prefix`, `rerank_pool_size=12`, and `deterministic_seed=42` in `RetrievalEvaluation.config_json` (`backend/app/services/evaluation.py`).
   - Standardized all `E1`–`E6` + `E_COLBERT` benchmark runs at `K=5`.

## 2. Frozen Benchmark Results (`held_out_test`, `N=18`, `K=5`)

Source report: `evaluation/reports/m6_retrieval_benchmark.json`

| Experiment | Mode | Precision@5 | Recall@5 | MRR | NDCG@5 | Graph Recall | p50 (ms) | p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `E1` | `exact` | 0.4000 | 0.3935 | 0.5000 | 0.3667 | 0.4722 | 39.20 | 140.94 |
| `E2` | `keyword` | 0.5889 | 0.5093 | 0.6806 | 0.4582 | 0.8333 | 93.12 | 119.08 |
| `E3` | `dense` (`BAAI/bge-small-en-v1.5`) | 0.6000 | 0.7685 | 0.8102 | 0.5831 | 0.5000 | 101.97 | 1563.30 |
| `E4` | `hybrid` | 0.6778 | 0.8574 | 0.7843 | 0.7018 | 0.9167 | 146.42 | 200.99 |
| `E5` | `hybrid_graph` | 0.6889 | 0.8713 | 0.7843 | 0.7112 | **1.0000** | **143.68** | **274.64** |
| `E6` | `hybrid_graph_rerank` (`Xenova/ms-marco-MiniLM-L-6-v2`) | **0.7111** | **0.8759** | **0.9630** | **0.7870** | 0.9167 | 903.19 | 1300.64 |
| `E_COLBERT` | `hybrid_graph_colbert_rerank` (`answerai-colbert-small-v1`) | 0.6333 | 0.7972 | 0.8981 | 0.6649 | 0.6667 | 527.16 | 593.07 |

## 3. Automated Checks Executed

- `ruff.exe check app tests scripts`: **All checks passed!**
- `SQIP_RUN_LIVE_DB_TESTS=1 pytest.exe -v`: **19 passed, 0 failed, 1 starlette deprecation warning** in `73.50s`, including `test_ground_truth_split_is_disjoint_and_covers_all_categories`.

## 4. Retrieval Freeze Decision

- **Default RAG retrieval mode for Milestone 7:** `hybrid_graph_rerank` (`E6`, highest `MRR=0.9630` and `NDCG@5=0.7870`), with optional `hybrid_graph` (`E5`, `p50=143.68ms`, `graph_evidence_recall=1.0000`) selectable in UI/API when low latency or maximum graph expansion recall is preferred.
- **ColBERT verdict:** Benchmarked as ablation (`E_COLBERT`); not promoted to default because `E6` outperforms it across Precision@5 (`0.7111` vs `0.6333`), Recall@5 (`0.8759` vs `0.7972`), MRR (`0.9630` vs `0.8981`), NDCG@5 (`0.7870` vs `0.6649`), and Graph Recall (`0.9167` vs `0.6667`).
