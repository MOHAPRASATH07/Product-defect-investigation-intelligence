# Milestone 6 Verification Log

**Scope:** Replaceable Embedding/Reranker Providers, Hybrid Retrieval (`exact`, `keyword` FTS, `dense` `pgvector`, `RRF`, bounded `graph` expansion, cross-encoder reranking), Manually Grounded NHTSA Evaluation Benchmarks (`E1`–`E6` + `E_COLBERT`), `Screen 12` Historical Search & Evaluation Dashboard (strictly before Ollama LLM answer generation in Milestone 7). Also includes Milestone 5 focused code-review hardening (`605be36`).

**Status:** Passed (Alembic revision `0009_m6_retrieval_eval` applied; `public-nhtsa-demo` indexed with `551` evidence items, `1,126` chunks, and `1,126` `BAAI/bge-small-en-v1.5` embeddings; reproducible `E1`–`E6` + `E_COLBERT` benchmark completed on `10` disjoint `held_out_test` queries; Ruff clean; `18/18` live Pytest tests passing; frontend `tsc -b && vite build` clean; live HTTP `uvicorn` verification passed).

---

## 1. Delivered Components (Milestone 6 & M5 Review Hardening)

- **Milestone 5 Code-Review Hardening (`605be36`, [services/graph.py](file:///e:/project/Intern/backend/app/services/graph.py), [test_evidence_graph_and_rls.py](file:///e:/project/Intern/backend/tests/test_evidence_graph_and_rls.py))**
  - Anchored internal 8D edges (`CONFIRMED_AS`, `HAS_HYPOTHESIS`, `ADDRESSES`, `VERIFIED_BY`, `RECURRED_AS`) to immutable `AuditEvent` IDs (`audit_event:<uuid>`) plus `reviewed_by`, `reviewed_at`, and `review_notes` when import `provenance_id` is absent.
  - Blocked `POST /api/v1/graph/edges/{id}/confirm` (`403 Forbidden`) on `HAS_HYPOTHESIS` / `CONFIRMED_AS` edges so Quality Engineers cannot bypass the Quality Manager root-cause approval gate.
- **Retrieval Schema & `FORCE ROW LEVEL SECURITY` ([0009_m6_retrieval_eval.py](file:///e:/project/Intern/backend/migrations/versions/0009_m6_retrieval_eval.py), [retrieval.py (model)](file:///e:/project/Intern/backend/app/models/retrieval.py))**
  - Added 4 tenant-scoped tables under PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY`: `evidence_items` (persisted `TSVECTOR` + GIN index), `document_chunks` (persisted `TSVECTOR` + GIN index), `document_embeddings` (`pgvector` `Vector(384)`), and `retrieval_evaluations`.
- **Replaceable Model Providers & Hybrid Search ([providers.py](file:///e:/project/Intern/backend/app/services/providers.py), [services/retrieval.py](file:///e:/project/Intern/backend/app/services/retrieval.py), [api/v1/retrieval.py](file:///e:/project/Intern/backend/app/api/v1/retrieval.py), [schemas/retrieval.py](file:///e:/project/Intern/backend/app/schemas/retrieval.py), [main.py](file:///e:/project/Intern/backend/app/main.py))**
  - `EmbeddingProvider` (`FastEmbedDenseProvider` `BAAI/bge-small-en-v1.5` 384-d + offline `DeterministicHashEmbeddingProvider`), `RerankerProvider` (`FastEmbedCrossEncoderProvider` `Xenova/ms-marco-MiniLM-L-6-v2` + `DeterministicOverlapReranker`), and `ColbertProvider` (`FastEmbedColbertProvider` `answerdotai/answerai-colbert-small-v1`).
  - [`index_organization_corpus`](file:///e:/project/Intern/backend/app/services/retrieval.py#L81): Idempotently indexes `investigation`, `recall_campaign`, `quality_record`, and `document_page` records into `[EV-xxxx]` items, chunks, and `document_embeddings`.
  - [`search_organization_evidence`](file:///e:/project/Intern/backend/app/services/retrieval.py#L744): Supports metadata pre-filters (`manufacturer`, `part_number`, `campno`, `source_type`, `date_from`, `date_to`) and selectable ablation modes (`exact`, `keyword`, `dense`, `hybrid`, `hybrid_graph`, `hybrid_graph_rerank`).
- **Ground-Truth Dataset & Evaluation Runner ([nhtsa_eval_questions.json](file:///e:/project/Intern/evaluation/ground_truth/nhtsa_eval_questions.json), [evaluation.py](file:///e:/project/Intern/backend/app/services/evaluation.py), [run_nhtsa_benchmarks.py](file:///e:/project/Intern/backend/scripts/run_nhtsa_benchmarks.py))**
  - Manually authored `13` NHTSA evaluation questions (`3` `dev_tuning`, `10` `held_out_test`) partitioned by disjoint `(CAMPNO, NHTSA_ACTION_NUMBER)` clusters covering all 6 hard categories (`exact_identifier`, `technical_terminology`, `multi_record_investigation`, `multi_hop_graph_traversal`, `missing_or_contradictory_evidence`, `insufficient_evidence_abstention`).
  - [`run_retrieval_benchmarks`](file:///e:/project/Intern/backend/app/services/evaluation.py#L149) computes `Precision@K`, `Recall@K`, `MRR`, `NDCG@K`, `Graph Evidence Recall`, and `p50`/`p95` latency (`ms`), storing reproducible results in `retrieval_evaluations` and [m6_retrieval_benchmark.json](file:///e:/project/Intern/evaluation/reports/m6_retrieval_benchmark.json).
- **Frontend `Screen 12` & Benchmarks UI ([HistoricalSearchPage.tsx](file:///e:/project/Intern/frontend/src/features/search/HistoricalSearchPage.tsx), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx))**
  - Selectable `E1`–`E6` search modes, metadata filters, `[EV-xxxx]` match signal badges, connected graph path provenance, inline Part 573 PDF page highlighter, and `E1`–`E6` + ColBERT ablation runner table.

---

## 2. Measured Held-Out NHTSA Ablation Results (`K=5`, `public-nhtsa-demo`, 10 Disjoint Test Queries)

Command run:
```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\python.exe scripts\run_nhtsa_benchmarks.py
```

| Exp | Configuration | Precision@5 | Recall@5 | MRR | NDCG@5 | Graph Evidence Recall | p50 (ms) | p95 (ms) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `E1` | Exact SQL (`exact`) | `0.4400` | `0.4750` | `0.6000` | `0.3996` | `0.3750` | `34.19` | `72.40` |
| `E2` | Keyword FTS (`keyword`) | `0.6400` | `0.4833` | `0.6750` | `0.4535` | `0.7500` | `36.67` | `43.41` |
| `E3` | Dense `BAAI/bge-small-en-v1.5` | `0.6600` | `0.7500` | `0.9000` | `0.6160` | `0.7500` | `56.87` | `846.49` |
| `E4` | Hybrid (`exact + keyword + dense` RRF) | `0.6400` | `0.5833` | `0.7333` | `0.5210` | `0.7500` | `75.02` | `87.06` |
| `E5` | Hybrid + Graph Expansion (`hybrid_graph`) | `0.6400` | `0.6333` | `0.7333` | `0.5574` | **`1.0000`** | `76.52` | `107.87` |
| `E6` | Hybrid + Graph + `Xenova/ms-marco-MiniLM-L-6-v2` | **`0.8200`** | `0.6900` | **`1.0000`** | **`0.7039`** | `0.7500` | `1561.26` | `1859.67` |
| `E_COLBERT` | Late-Interaction `answerai-colbert-small-v1` | `0.6800` | `0.4750` | `0.9000` | `0.5106` | `0.3750` | `384.70` | `423.46` |

Key empirical observations:
1. **Graph expansion (`E5` vs. `E4`)** raised `Graph Evidence Recall` from `0.7500` to **`1.0000`** (`+0.25`) and `Recall@5` from `0.5833` to `0.6333` at `+1.5 ms` median latency overhead (`75.02 -> 76.52 ms`), recovering `10E057000` via `SUPERSEDES` (`11E015000 -> 10E057000`) and linked Part 573 PDFs.
2. **Cross-encoder reranking (`E6`)** reached `Precision@5 = 0.8200`, `MRR = 1.0000` (rank-1 hit on every test query), and `NDCG@5 = 0.7039`, at `1561.26 ms` CPU p50 latency, while down-ranking indirect graph nodes that lack overlapping query keywords (`0.7500` Graph Evidence Recall).
3. **ColBERT (`E_COLBERT`)** scored lower than both dense (`E3`) and cross-encoder (`E6`) across `Recall@5` (`0.4750`), `NDCG@5` (`0.5106`), and `Graph Evidence Recall` (`0.3750`), providing measured evidence **against** adding multi-vector index complexity in Milestone 7.

---

## 3. Verification Commands Executed & Observed Results

- **Corpus Indexing ([onboard_curated_nhtsa.py](file:///e:/project/Intern/backend/scripts/onboard_curated_nhtsa.py)):**
  - `evidence_items_created=551`, `chunks_created=1126`, `embeddings_created=1126` (`BAAI/bge-small-en-v1.5`), zero errors.
- **Ruff (`.\.venv\Scripts\ruff.exe check app tests scripts`):** `All checks passed!`
- **Full Live PostgreSQL Pytest (`$env:SQIP_RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v`):**
  - **`18 passed, 1 warning in 507.36s`** (`0` failed, `0` skipped), including [test_hybrid_retrieval_and_eval.py](file:///e:/project/Intern/backend/tests/test_hybrid_retrieval_and_eval.py) verifying idempotent indexing, `E1`–`E6` search modes, `11E015000 -> 10E057000` graph recovery, `evaluations/run` persistence, cross-tenant `test-org-beta` isolation, and `sqip_app` `FORCE ROW LEVEL SECURITY` (`0` rows across all 4 M6 tables).
- **Frontend Production Build (`npm.cmd run build`):**
  - `tsc -b && vite build` exited `0` (`42 modules transformed`, `dist/assets/index-DA8HLmGT.js 327.02 kB`, built in `2.03s`).
- **Live HTTP `uvicorn` Check (`127.0.0.1:18060`):**
  - Semantic paraphrase query returned `EV-0007` (`PE22004` / `23V236000`) at Rank #1 using `BAAI/bge-small-en-v1.5` + `Xenova/ms-marco-MiniLM-L-6-v2`.
  - `GET /api/v1/evaluations` returned `total_runs=7` and `corpus_stats={'evidence_items': 551, 'document_chunks': 1126, 'document_embeddings': 1126}`.
  - Cross-tenant checks (`beta.admin` in `test-org-beta`): `0` search hits, `0` eval runs, `403` when targeting `public-nhtsa-demo`.

---

## 4. Next Milestone (Not Started Yet)

- **Milestone 7 — Evidence-Grounded Investigation Assistant (Ollama RAG, Citation Verifier, & Abstention Engine, `Screen 14`)**: Grounded structured JSON generation using local **Ollama** (`gemma3:latest` / `llama3.2:latest` within 4 GB RTX 3050 VRAM), strict `[EV-xxxx]` citation verifier, contradiction/missing-evidence callouts, and hard abstention when factory CAPA/root-cause evidence is absent.
