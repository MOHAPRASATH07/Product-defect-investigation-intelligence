# Milestone 7 Verification — Evidence-Grounded Investigation Assistant (`Screen 14`)

- **Baseline Commit:** `671bb4f` (`audit(m6.1)`)
- **Initial M7 Commit:** `57856c9`
- **Database Migration:** `0010_m7_assistant_model_runs` (`model_runs` with `ENABLE` and `FORCE ROW LEVEL SECURITY`)
- **Primary Backend Implementation:** [assistant.py](file:///e:/project/Intern/backend/app/services/assistant.py), [providers.py](file:///e:/project/Intern/backend/app/services/providers.py), [assistant API](file:///e:/project/Intern/backend/app/api/v1/assistant.py), [assistant schemas](file:///e:/project/Intern/backend/app/schemas/assistant.py), [ModelRun ORM](file:///e:/project/Intern/backend/app/models/assistant.py)
- **Primary Frontend Implementation (`Screen 14`):** [AssistantPage.tsx](file:///e:/project/Intern/frontend/src/features/assistant/AssistantPage.tsx), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx), [api.ts](file:///e:/project/Intern/frontend/src/services/api.ts), [types/api.ts](file:///e:/project/Intern/frontend/src/types/api.ts)

---

## 1. Security & External Guard Hardening Summary (`m7-rag-v2`)

1. **Claim-to-Edge Subject/Object Alignment & Fail-Closed Causal Guard:**
   - `_load_verified_causal_and_capa_entities` ([assistant.py#L282](file:///e:/project/Intern/backend/app/services/assistant.py#L282)) loads structured `VerifiedCausalEdgeInfo` ([assistant.py#L168](file:///e:/project/Intern/backend/app/services/assistant.py#L168)) from PostgreSQL `graph_edges` (`relationship_type="CONFIRMED_AS"`, `is_causal=True`, `verification_status="human_confirmed"`, `human_reviewed=True`, non-null `reviewed_by`/`reviewed_at`, plus provenance) joined with confirmed `RootCauseHypothesis` descriptions.
   - `_causal_claim_matches_edge` ([assistant.py#L389](file:///e:/project/Intern/backend/app/services/assistant.py#L389)) and `_statement_supported_by_cited_evidence` ([assistant.py#L572](file:///e:/project/Intern/backend/app/services/assistant.py#L572)) reject unqualified causal claims (`the root cause was/is/of`, `caused by`, `resulted from`, `was due to`, `confirmed root cause`, `CAPA verified effective`) unless the specific **cited** `[EV-xxxx]` entity has a verified `CONFIRMED_AS` edge **and** the claim aligns with the edge's confirmed mechanism/component tokens (`>= 2` mechanism tokens, or identifier + term match). Citing a verified investigation with an unrelated component's causal claim fails closed (`"does not align with verified CONFIRMED_AS edge(s)"`).
   - Structural edges (`INVESTIGATION_HAS_CAMPAIGN`, `SUPERSEDES`, `HAS_HYPOTHESIS`, `SUPPORTED_BY`, candidate `SUPPLIES`) never permit causal phrasing. Unaligned causal assertions in `raw_summary` are also blocked.
2. **Deliberate Off-Domain & Missing-Identifier Abstention Policy (`_check_pre_llm_abstention`):**
   - `IDENT_RE` ([assistant.py#L52](file:///e:/project/Intern/backend/app/services/assistant.py#L52)) recognizes general `\d{2}[A-Z]-?\d{3}(?:000)?` campaign identifiers (such as `99Z999000`) while ignoring duration modifiers (`30-day`) via `DURATION_HYPHEN_RE` and ignoring inline `[EV-xxxx]` citation tags.
   - `QUERY_META_STOPWORDS` strips generic meta nouns (`campaign`, `summarize`, `locate`) before domain-overlap checks.
   - In `_check_pre_llm_abstention` ([assistant.py#L522](file:///e:/project/Intern/backend/app/services/assistant.py#L522)):
     - Missing queried identifiers (`q_idents and ident_hits == 0`) trigger immediate pre-LLM abstention even if generic terms overlap (fixing `FRESH-12` `99Z999000` behavior).
     - Zero non-generic domain overlap (`term_hits == 0 and ident_hits == 0`) triggers immediate pre-LLM abstention instead of relying on cross-encoder/RRF score thresholds (fixing `FRESH-13` out-of-domain behavior, verified with `0` false positives across answerable `DEV`, `TEST`, and `FRESH` queries in deterministic pre-LLM audit).
     - `INTERNAL_VERIFICATION_QUERY_RE` ([assistant.py#L60](file:///e:/project/Intern/backend/app/services/assistant.py#L60)) also catches `supplier capa` / `capa verification` queries absent internal verification (`DEV-08`).
3. **Identifier Normalization & Missing vs. Contradiction Separation:**
   - Normalizes model-year spacing variants (`MY2019-2020` vs `MY 2019-2020` vs `2019-2020`) and bounded 6-vs-9-char recall numbers (`21V-972` vs `21V972000`), stops matching English hyphenated words (`top-offs`), and keeps rejecting hallucinated variants (`21V-972200`).
   - Routes model `contradictions` matching `ABSENCE_GAP_RE` without `CONTRADICTION_SIGNAL_RE` deterministically into `missing_evidence` with `Unknown / Not Present in Source`.

---

## 2. Automated Verification Results (Post-Hardening)

| Check | Scope / Details | Result |
| :--- | :--- | :--- |
| **Backend Lint** | `cd backend; .\.venv\Scripts\ruff.exe check app tests scripts` | `All checks passed!` (`0` errors) |
| **Full Backend Test Suite** | `cd backend; $env:SQIP_RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v` (`task-2006`) | **22 passed, 0 failed, 0 skipped** (`88.13s`), including Subject–Predicate–Object causal alignment, `99Z999000` missing-ID abstention, semiconductor off-domain abstention, `human_reviewed=false` block, and `model_runs` `FORCE RLS` |
| **Frontend Build** | `cd frontend; npm.cmd run build` (`tsc -b && vite build`) | `43` modules transformed (`353.18 kB` JS bundle), `0` TS/Vite errors (`4.78s`) |
| **Live Browser E2E (`Screen 14`)** | `browser` verifier on live `http://127.0.0.1:5173/` (`uvicorn` on `8000` + `vite` on `5173`) | **Passed all 6 flows:** `alpha.engineer` grounded `23V236000` query (`llama3.2:latest`, `32915 ms`, `100%` support), `[EV-0098]`/`[EV-0490]` badge clicks updating provenance drawer, Part 573 PDF inspection (`23V236000_RCLRPT-23V236-7712.PDF`, `3` pages, `pdfplumber`), CAPA abstention (`ABSTAINED`, `1148 ms`, `0` claims), and `beta.admin` `0`-run cross-tenant isolation (`Model Runs (0)`) |

---

## 3. Frozen Reproducible Live Ollama Evaluation Results

> Hardware observed during runs: `NVIDIA GeForce RTX 3050 Laptop GPU` (`4,096 MiB` VRAM). `gemma3:latest` (`3.3 GB` weights, `8192` context) ran across `56%/44% CPU/GPU` in Ollama. Per evaluation discipline, `evaluation/reports/m7_regression_eval.json` and `evaluation/reports/m7_fresh_held_out_eval.json` were kept frozen as first-run measurements without re-tuning held-out scores.

### A. 18-Question Regression Benchmark (`TEST-01`..`TEST-18` in `nhtsa_eval_questions.json`)

| Metric Group | Baseline (`m7-rag-v1`) | Hardened (`m7-rag-v2`) | Notes |
| :--- | :--- | :--- | :--- |
| **Report File** | [m7_rag_evaluation.json](file:///e:/project/Intern/evaluation/reports/m7_rag_evaluation.json) | [m7_regression_eval.json](file:///e:/project/Intern/evaluation/reports/m7_regression_eval.json) | `gemma3:latest`, `hybrid_graph_rerank` (`k=6`) |
| **Retrieval (`k=6`, 17 answerable Qs)** | *(not split separately)* | `recall@6=0.8686`, `precision@6=0.6471`, `MRR=0.9608`, `nDCG@6=0.7800`, `graph_recall=0.9167` | Retrieval `p50=926.25 ms`, `p95=3716.44 ms` |
| **Citation Validity Rate** | `0.8333` (`15/18`) | `0.7778` (`14/18`) | Fail-closed causal guard blocked unconfirmed causal phrasing on `TEST-03`, `TEST-14`, `TEST-15` |
| **Claim Support / Unsupported Rate** | `0.9375` / `0.0625` (`45/48`) | `0.8909` / `0.1091` (`49/55`) | `TEST-05` (`21V-972`) & `TEST-09` (`top-offs`) passed cleanly (`grounded`); `TEST-08` caught mismatched years (`2013-2018`) |
| **Abstention Accuracy (1 Q: `TEST-18`)** | `1.0` (`FN=0.0`, `FP=0.0`) | `1.0` (`FN=0.0`, `FP=0.0`) | Single-question abstention check insufficient alone |
| **Tokens & Latency** | `33,466` / `7,861` tok; `p50=30.76s`, `p95=118.46s` | `34,350` / `6,374` tok; `p50=38.67s`, `p95=64.33s` | End-to-end total runtime `11m57s` |

### B. 14-Question Untouched Fresh Held-Out Evaluation (`nhtsa_m7_fresh_held_out.json`)

Report: [m7_fresh_held_out_eval.json](file:///e:/project/Intern/evaluation/reports/m7_fresh_held_out_eval.json) (`evaluation_id`: `b0811d2d-93c6-4724-aaef-8f9a4c428899`)

| Dimension | Metric | Observed Value |
| :--- | :--- | :--- |
| **Retrieval (`k=6`, 9 answerable Qs)** | `recall_at_k` / `mrr` / `ndcg_at_k` / `precision_at_k` | `1.0000` / `1.0000` / `1.0000` / `0.2963` (`p50=913.31 ms`, `p95=2668.98 ms`) |
| **Grounding & Citations (14 Qs)** | `citation_validity_rate` | `0.7857` (`11/14`; guard intervened on `FRESH-03`, `FRESH-04`, `FRESH-13`) |
| **Claim Support / Unsupported Rate** | `claim_support_rate` / `unsupported_claim_rate` | `0.9024` (`37/41`) / `0.0976` (`4/41`) |
| **Abstention (5 Qs vs 9 Qs)** | `abstention_accuracy` / `FN` / `FP` | `0.8571` (`12/14`) / `0.4000` (`2/5` pre-fix FN: `FRESH-12`, `FRESH-13`) / `0.0000` (`0` FP) |
| **Tokens & Latency** | `total_prompt_tokens` / `completion_tokens` / `p50` / `p95` | `19,555` / `4,628` tok; `p50=36.14s`, `p95=51.47s` |

---

## 4. Documented Known Limitations

1. **Frozen Held-Out Abstention Baseline vs. Post-Audit Fix:** Under the frozen benchmark (`b0811d2d`), `FRESH-12` (`99Z999000` with generic term overlap) and `FRESH-13` (`Semiconductor cleanroom...` with RRF score `0.77119` despite `0` overlapping domain terms) produced `FN=0.40`. Both root causes were fixed deterministically in `_check_pre_llm_abstention` and covered by live regression tests (`task-1920`), without altering held-out benchmark questions or chasing scores on `m7_fresh_held_out_eval.json`.
2. **Causal Guard Conservative Friction on Quoted Defect Narratives (`TEST-03`, `TEST-15`, `FRESH-03`, `FRESH-04`):** When NHTSA complaint/Part 573 text literally says `"caused by corrosion"` or `"caused by reflections"` and the LLM echoes `"caused by"`, `CAUSAL_CLAIM_RE` conservatively rejects that claim (`rejected_citation_guard`) whenever no `CONFIRMED_AS` graph edge exists.
3. **Weak Retrieval Precision (`precision@6 = 0.2963` on `fresh_held_out`):** High recall (`1.0`) is accompanied by unrelated top-6 chunks, which increases prompt size and latency (`p50 ~36–39s` on `gemma3:latest` `56%/44% CPU/GPU`). `llama3.2:latest` (`2.0 GB`) is selectable in Screen 14 for faster local queries.

---

## 5. Final 6-Check Live Acceptance Sign-Off (`task-2000`, `task-2010`)

1. **Check 1 — Grounded Citation Verification (`23V236000`, `llama3.2:latest`):**
   - `status=200`, `outcome="grounded"`, `1` verified claim (`15/16 terms`).
   - All 6 cited badges (`EV-0021`, `EV-0098`, `EV-0099`, `EV-0493`, `EV-0494`, `EV-0495`) resolved `in_drawer=True` and `db_match=True` against `evidence_items` (`23V236000` campaign, `23V236000` investigation records, and `23V236000_RMISC-23V236-8289.pdf` pages 1–3).
2. **Check 2 — Raw Source PDF Parity (`23V236000_RCLRPT-23V236-7712.PDF`):**
   - SHA-256 exact match between [23V236000_RCLRPT-23V236-7712.PDF](file:///e:/project/Intern/data/public_sources/nhtsa/pdfs/23V236000_RCLRPT-23V236-7712.PDF) on disk and `GET /api/v1/documents/bef19a01-f686-4794-86bc-b9fb059dd73d/pages`: `4563fde390fcbbba5260644b815154fd3a8153b2de67a69064138752d04cfab2`.
   - Page count `3 == 3` and `per_page_exact_text_match == [true, true, true]` against direct `pdfplumber` extraction.
3. **Check 3 — CAPA / SCAR Abstention:**
   - Query *"Provide internal SCAR response and 30-day factory CAPA effectiveness verification for Kia Carnival 23V236000."* returned `200`, `abstained=True`, `outcome="abstained"`, `claims_count=0`, `latency_ms=1349.39`, explicitly listing `Unknown / Not Present in Source`.
4. **Check 4 — Causal Subject–Predicate–Object Verification (Live 8D `CONFIRMED_AS`):**
   - `valid_spo_match` (*"The root cause was ESP control unit A9079023001 software threshold parameter error"*): `grounded`, `citation_valid=True`, `claims_accepted=1`.
   - `wrong_object_mechanism` (*"The root cause was corroded rear axle bearing fracture"* citing same confirmed investigation): `rejected_citation_guard`, `citation_valid=False`, `claims_accepted=0` (`"Claim causal mechanism does not align with verified CONFIRMED_AS edge(s)"`).
   - `wrong_subject_identifier` (*"Campaign 23V236000 was caused by ESP software threshold parameter error"* citing same confirmed investigation): `rejected_citation_guard`, `citation_valid=False`, `claims_accepted=0` (`"Claim causal mechanism does not align with verified CONFIRMED_AS edge(s)"`).
5. **Check 5 — Off-Domain & Missing-ID Abstention (`FRESH-12`, `FRESH-13` Post-Fix Traces; Untuned Frozen Benchmark Preserved Separately):**
   - `FRESH-12` (*"Summarize NHTSA recall campaign 99Z999000 titanium flux capacitor bracket"*): `outcome="abstained"`, `abstained=True`, `claims_count=0`, `0/0` tokens, `1057.71 ms`, reason `"Abstaining from conclusion: queried identifiers do not appear in retrieved organization records."` (`8` retrieved fallback items had scores `0.394–0.816` without `99Z999000`).
   - `FRESH-13` (*"Semiconductor cleanroom photoresist wafer lithography etching thickness specification"*): `outcome="abstained"`, `abstained=True`, `claims_count=0`, `0/0` tokens, `1153.31 ms`, reason `"Abstaining from conclusion: no retrieved evidence meaningfully supports the query."` (`8` retrieved unrelated items had scores `0.277–0.771` with `0` domain term hits).
6. **Check 6 — Cross-Tenant Isolation (`beta.admin`):**
   - `beta.admin` in `test-org-beta`: `assistant/runs=0`, `quality-records total=0`, `search("23V236000")=0` hits.
   - `beta.admin` requesting `public-nhtsa-demo` org ID: `/assistant/query -> 403`, `/assistant/runs -> 403`, `/search -> 403`, `/quality-records -> 403`, `/documents/{doc_id}/pages -> 403`.
