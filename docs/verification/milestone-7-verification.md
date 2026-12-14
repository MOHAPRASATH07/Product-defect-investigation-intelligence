# Milestone 7 Verification — Evidence-Grounded Investigation Assistant (`Screen 14`)

- **Baseline Commit:** `671bb4f` (`audit(m6.1)`)
- **Database Migration:** `0010_m7_assistant_model_runs` (`model_runs` with `ENABLE` and `FORCE ROW LEVEL SECURITY`)
- **Primary Backend Implementation:** [assistant.py](file:///e:/project/Intern/backend/app/services/assistant.py), [providers.py](file:///e:/project/Intern/backend/app/services/providers.py), [assistant API](file:///e:/project/Intern/backend/app/api/v1/assistant.py), [assistant schemas](file:///e:/project/Intern/backend/app/schemas/assistant.py), [ModelRun ORM](file:///e:/project/Intern/backend/app/models/assistant.py)
- **Primary Frontend Implementation (`Screen 14`):** [AssistantPage.tsx](file:///e:/project/Intern/frontend/src/features/assistant/AssistantPage.tsx), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx), [api.ts](file:///e:/project/Intern/frontend/src/services/api.ts), [types/api.ts](file:///e:/project/Intern/frontend/src/types/api.ts)

---

## 1. Security & External Guard Hardening Summary (`m7-rag-v2`)

1. **Fail-Closed Causal Guard (`CAUSAL_CLAIM_RE`, `_load_verified_causal_and_capa_entities`, `_statement_supported_by_cited_evidence`):**
   - Rejects unqualified causal assertions (`the root cause was/is/of`, `caused by`, `resulted from`, `was due to`, `confirmed root cause`, `CAPA verified effective`) unless the **cited** `[EV-xxxx]` entity itself traces in PostgreSQL `graph_edges` to a `CONFIRMED_AS` edge (`is_causal=True`, `verification_status="human_confirmed"`, `human_reviewed=True`, `reviewed_by` & `reviewed_at` present, and `provenance_id` or complete `source_field`/`source_url_or_file`/`evidence_excerpt` provenance) or verified `Verification` (`verified_effective`).
   - Structural edges (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `HAS_HYPOTHESIS`, `SUPPORTED_BY`, candidate `SUPPLIES`) **never** unlock causal phrasing.
   - Summary assertions (`raw_summary`) are checked against the same guard and replaced with verified claims only whenever blocked.
2. **Identifier Normalization & Regex Fix (`IDENT_RE`, `_extract_identifiers`, `_ident_present_in_evidence`):**
   - Strips inline `[EV-xxxx]` citation markers before identifier extraction so citation tags are never misread as database part codes.
   - Requires at least one digit for generic hyphenated tokens (`(?=[A-Z0-9-]*\d)[A-Z0-9]{2,}-[A-Z0-9-]{1,}`), stopping false rejections of English hyphenated compounds (`top-offs`, `auto-reverse`).
   - Normalizes model-year spacing variants (`MY2019-2020` vs `MY 2019-2020` vs `2019-2020`) and bounded 6-vs-9-char NHTSA recall IDs (`21V-972` vs `21V972000`), while preserving rejection of hallucinated variants (`21V-972200`).
3. **Contradictions vs. Missing-Evidence Separation (`ABSENCE_GAP_RE`, `CONTRADICTION_SIGNAL_RE`):**
   - Deterministically routes absence/non-coverage notices (`"does not state..."`, `"does not specify..."`, `"primarily focuses on..."`) out of `contradictions` and into `missing_evidence` with explicit `Unknown / Not Present in Source`, while keeping true source conflicts (`BGMAN > ENDMAN`, `AQ08001` rescindment, opposing values across cited records) in `contradictions`.

---

## 2. Automated Verification Results

| Check | Scope / Details | Result |
| :--- | :--- | :--- |
| **Backend Lint** | `cd backend; .\.venv\Scripts\ruff.exe check app tests scripts` | `All checks passed!` (`0` errors) |
| **Full Backend Test Suite** | `cd backend; $env:SQIP_RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v` | **22 passed, 0 failed, 0 skipped** (`69.52s`), including `test_identifier_extraction_normalization_and_causal_regex`, `test_m7_regression_causal_provenance_structural_vs_causal_and_missing_reclassification`, `test_m7_rag_grounding_external_citation_guard_contradictions_abstention_and_rls` |
| **Frontend Build** | `cd frontend; npm.cmd run build` (`tsc -b && vite build`) | `43` modules transformed (`353.18 kB` JS bundle), `0` TS/Vite errors (`4.78s`) |
| **Live FastAPI + Ollama E2E** | `uvicorn` on port `18075` with real `llama3.2:latest` on `public-nhtsa-demo` + CAPA abstention + `beta.admin` isolation | Grounded `23V236000` `200` (`outcome=grounded`, `1` verified claim, `29200.32 ms`), CAPA query `200` (`abstained=True`), `beta.admin` runs leak check `False`, cross-tenant `X-Organization-Id` `403` |
| **Live Vite Proxy Check** | `vite` on `127.0.0.1:5173` proxying `/api/v1/health` -> FastAPI on `127.0.0.1:8000` | `vite_html_ok=True`, `vite_proxy_health_db=True` |

---

## 3. Reproducible Live Ollama Evaluation Results

> Hardware observed during runs: `NVIDIA GeForce RTX 3050 Laptop GPU` (`4,096 MiB` VRAM). `gemma3:latest` (`3.3 GB` weights, `8192` context) ran across `56%/44% CPU/GPU` in Ollama.

### A. 18-Question Regression Benchmark (`TEST-01`..`TEST-18` in `nhtsa_eval_questions.json`)

| Metric Group | Baseline (`m7-rag-v1`) | Hardened (`m7-rag-v2`) | Notes |
| :--- | :--- | :--- | :--- |
| **Report File** | [m7_rag_evaluation.json](file:///e:/project/Intern/evaluation/reports/m7_rag_evaluation.json) | [m7_regression_eval.json](file:///e:/project/Intern/evaluation/reports/m7_regression_eval.json) | `gemma3:latest`, `hybrid_graph_rerank` (`k=6`) |
| **Retrieval (`k=6`, 17 answerable Qs)** | *(not split separately)* | `recall@6=0.8686`, `precision@6=0.6471`, `MRR=0.9608`, `nDCG@6=0.7800`, `graph_recall=0.9167` | Retrieval `p50=926.25 ms`, `p95=3716.44 ms` |
| **Citation Validity Rate** | `0.8333` (`15/18`) | `0.7778` (`14/18`) | Lower rate in `m7-rag-v2` reflects stricter fail-closed causal guard blocking unconfirmed causal statements on `TEST-03`, `TEST-14`, `TEST-15` |
| **Claim Support / Unsupported Rate** | `0.9375` / `0.0625` (`45/48`) | `0.8909` / `0.1091` (`49/55`) | `TEST-05` (`21V-972`) & `TEST-09` (`top-offs`) now pass cleanly (`grounded`); `TEST-08` caught mismatched years (`2013-2018` absent in cited complaints) |
| **Abstention Accuracy (1 Q: `TEST-18`)** | `1.0` (`FN=0.0`, `FP=0.0`) | `1.0` (`FN=0.0`, `FP=0.0`) | Single-question abstention check insufficient alone; see untouched held-out set below |
| **Tokens & Latency** | `33,466` / `7,861` tok; `p50=30.76s`, `p95=118.46s` | `34,350` / `6,374` tok; `p50=38.67s`, `p95=64.33s` | End-to-end total runtime `11m57s` |

### B. 14-Question Untouched Fresh Held-Out Evaluation (`nhtsa_m7_fresh_held_out.json`)

Authoring policy: Strictly disjoint genuine NHTSA records in `public-nhtsa-demo` (`2052340`..`2052437`) plus 5 abstention queries (`FRESH-10`..`FRESH-14`). **Zero** prompt or threshold tuning was performed against this set.

Report: [m7_fresh_held_out_eval.json](file:///e:/project/Intern/evaluation/reports/m7_fresh_held_out_eval.json) (`evaluation_id`: `b0811d2d-93c6-4724-aaef-8f9a4c428899`)

| Dimension | Metric | Observed Value |
| :--- | :--- | :--- |
| **Retrieval (`k=6`, 9 answerable Qs)** | `recall_at_k` / `mrr` / `ndcg_at_k` / `precision_at_k` | `1.0000` / `1.0000` / `1.0000` / `0.2963` (`p50=913.31 ms`, `p95=2668.98 ms`) |
| **Grounding & Citations (14 Qs)** | `citation_validity_rate` | `0.7857` (`11/14`; guard intervened on `FRESH-03`, `FRESH-04`, `FRESH-13`) |
| **Claim Support / Unsupported Rate** | `claim_support_rate` / `unsupported_claim_rate` | `0.9024` (`37/41`) / `0.0976` (`4/41`) |
| **Abstention (5 Qs vs 9 Qs)** | `abstention_accuracy` / `FN` / `FP` | `0.8571` (`12/14`) / `0.4000` (`2/5` FN: `FRESH-12`, `FRESH-13`) / `0.0000` (`0` FP) |
| **Tokens & Latency** | `total_prompt_tokens` / `completion_tokens` / `p50` / `p95` | `19,555` / `4,628` tok; `p50=36.14s`, `p95=51.47s` |

---

## 4. Documented Known Limitations (Untouched Held-Out Audit)

1. **Out-of-Corpus Identifier & Off-Domain Abstention False Negatives (`FRESH-12`, `FRESH-13`):**
   - `_check_pre_llm_abstention` cleanly pre-abstained on all `3/3` internal CAPA / root-cause audit queries (`FRESH-10`, `FRESH-11`, `FRESH-14`), but missed `FRESH-12` (`99Z999000` non-existent campaign ID because generic words `"campaign"`/`"bracket"` gave `term_hits > 0`) and `FRESH-13` (`"Semiconductor cleanroom..."` because RRF `hybrid_graph_rerank` produced `top_score >= 0.02` despite `term_hits == 0`).
   - Preserved untouched here to avoid benchmark-leakage tuning; candidate Milestone 8 improvement: force abstention whenever `q_idents` exist and `ident_hits == 0`, and raise the out-of-domain `term_hits == 0` score threshold.
2. **Causal Guard False Friction on Narrative Defect Phrasing (`TEST-03`, `TEST-15`, `FRESH-03`, `FRESH-04`):**
   - When NHTSA documents themselves contain phrases such as `"caused by corrosion"` or `"caused by reflections"`, if the LLM echoes `"caused by"` verbatim instead of paraphrasing as `"attributed in the notice to..."`, `CAUSAL_CLAIM_RE` conservatively rejects the claim (`abstained=False`, `citation_valid=False`, `outcome="rejected_citation_guard"`) because no `CONFIRMED_AS` graph edge exists.
3. **4 GB VRAM Inference Latency:**
   - `gemma3:latest` (`3.3 GB`) runs `56%/44% CPU/GPU` on the local 4 GB RTX 3050 (`p50 ~36–39s`). `llama3.2:latest` (`2.0 GB`) fits better in VRAM (`29.2s` cold-included HTTP probe) and is selectable in Screen 14 (`AssistantPage.tsx`).
