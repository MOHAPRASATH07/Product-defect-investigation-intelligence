# SQIP Remediation Report — Release Blockers (Phases A–D)

**Baseline Audited Commit:** `64bab2e` ([final-release-audit.md](final-release-audit.md))  
**Scope:** Remediation of critical security, causal-guard, CI parity, retrieval precision/abstention/latency, and documentation defects without adding new feature milestones or modifying frozen held-out ground truth (`evaluation/ground_truth/nhtsa_m7_fresh_held_out.json`).  
**Honesty & Readiness Statement:** All release blockers identified in the `64bab2e` audit have been remediated and verified in local execution, **except** multi-hop `DEV-05` retrieval remains `graph_evidence_recall = 0.4` under `top_k=6`, real company pilot NCR/SCAR/CAPA exports and scanned OCR PDFs remain unverified without authorized company data, and the interactive browser E2E inspection was handed back to user control via `BROWSER_USER_TAKEOVER`. Accordingly, this project is an **evidence-verified portfolio/pilot-candidate MVP, not claimed production-ready**.

---

## Classification Summary of Audit Findings

| Audit Finding | Prior Status | Post-Remediation Status | Verification Evidence |
| --- | --- | --- | --- |
| Causal SPO validation & directionality | **FAIL** | **PASS** | `test_adversarial_causal_spo_direction_phrases_and_provenance` & `test_m7_regression_causal_provenance_structural_vs_causal_and_missing_reclassification` |
| Hardcoded credential fallbacks & non-dev fail-closed | **FAIL** | **PASS** | `test_settings_fail_closed_and_no_hardcoded_credential_fallbacks` |
| Auth login/register rate limiting | **FAIL** | **PASS** | `test_auth_login_and_register_rate_limiting` (`HTTP 429` + `Retry-After`) |
| CI parity (Postgres+pgvector, live tests, skip forbid) | **FAIL** | **PASS** | `.github/workflows/ci.yml` + `backend/tests/conftest.py` (`SQIP_REQUIRE_LIVE_DB_TESTS=1` verified failing with `EXIT_CODE=1` on skip) |
| Automated frontend tests | **FAIL** | **PASS** | `npm run typecheck`, `npm run test` (`2 passed` Vitest), `npm run build` |
| Retrieval returned precision, citation validity & abstention | **FAIL** | **PASS** | Disjoint `nhtsa_remediation_dev.json` before/after + untouched `nhtsa_remediation_final_held_out.json` (`12/12` grounded/abstained cleanly, `returned_precision=1.0`, `recall_at_k=1.0`) |
| Multi-hop `DEV-05` `graph_evidence_recall` at `K=6` | N/A | **PARTIAL / LIMITATION** | `DEV-01`..`DEV-08` check (`task-2511`): `returned_precision=0.9167`, `mrr=0.9375`, `graph_evidence_recall=0.4` on `DEV-05` (5 targets, trim density) |
| Disaster-recovery backup/restore + live FastAPI boot | **PASS** | **PASS** | `dr_audit.py` (`task-2559`) post-remediation against `sqip_restore_test` + API `200`/`403` parity |
| `README.md` `--clean --if-exists` in-place restore | **NOT VERIFIED** | **NOT VERIFIED** | Clean `sqip_restore_test` verified; in-place overwrite restore flag path not executed |
| Documentation overclaim & stale Milestone 3 label | **FAIL** | **PASS** | Updated `README.md` (9 nav views + consolidated workflows, scope limits) and `frontend/src/App.tsx` |
| Screen 14 live API + Browser E2E | **NOT VERIFIED** | **PARTIAL (`200 OK` API / `NOT VERIFIED` UI finish)** | Uvicorn log (`task-2600.log`) confirmed `200 OK` on `/overview`, `/assistant/runs`, `/assistant/query`; browser subagent `4689faf9` ended in host-observed `BROWSER_USER_TAKEOVER` (`http://localhost:5173`) |
| Real company NCR/SCAR/CAPA exports, OCR, FR-19, FR-20 | **NOT VERIFIED** | **NOT VERIFIED** | Public NHTSA demo only; requires authorized company dataset & infra hardening |

---

## Phase A — Security & Causal Correctness

### 1. Hardened Causal SPO Validation (`backend/app/services/assistant.py`)
- Updated `CAUSAL_CLAIM_RE` (`backend/app/services/assistant.py#L70-L92`) to detect `"because of"`, `"attributable to"`, `"attributed to"`, `"stemmed from"`/`"stems from"`, `"led to"`/`"leads to"`, `"due to"`, and active `"caused/triggered (the|this|a|an|that)"`.
- Separated `VerifiedCausalEdgeInfo` (`#L220-L241`) into explicit `subject_terms`/`source_identifiers` (from `GraphEdge.source_label`) and `object_terms`/`strict_object_terms`/`object_identifiers` (from `RootCauseHypothesis.description`, `evidence_summary`, and `GraphEdge.evidence_excerpt`). Enforced fail-closed hypothesis confirmation consistency (`if edge.target_type == "hypothesis" and hyp is None: continue`).
- Added `_parse_causal_spo` (`#L440-L460`) and tightened `_causal_claim_matches_edge` (`#L463-L526`):
  1. **Identifier guard:** Any identifier named in the claim must exist on the cited `CONFIRMED_AS` edge.
  2. **Mechanism (Object) guard:** `cause_span` tokens must overlap the edge's confirmed mechanism terms.
  3. **Subject (Component) anchor even without identifiers:** Rejects identifier-free claims naming unrelated components (e.g., `"The root cause was a brake caliper software threshold failure."` against a sliding-door edge).
  4. **Causal directionality guard:** Rejects inverted Subject <-> Object clauses (e.g., `"Auto-reverse threshold parameter error was caused by sliding door module."`).
- **Tests Added & Verified:**
  - `test_adversarial_causal_spo_direction_phrases_and_provenance` (`backend/tests/test_assistant_rag_and_guard.py`)
  - Live DB regression cases inside `test_m7_regression_causal_provenance_structural_vs_causal_and_missing_reclassification` (`backend/tests/test_assistant_rag_and_guard.py`)

### 2. Credential Fallbacks Removed & Fail-Closed Startup (`backend/app/core/config.py`)
- Removed hardcoded `change_me_*` password and JWT secret default fallbacks from `Settings` (`database_url`, `migrator_database_url`, `jwt_secret_key` default to `""`).
- Added `@model_validator(mode="after")` (`validate_security_settings`) requiring explicit configuration in all environments and failing closed outside `development`/`dev`/`test` if:
  - `JWT_SECRET_KEY` is `< 32` characters or contains placeholder markers (`change_me`, `replace_with`, `dev-secret`, `insecure`, `placeholder`).
  - `DATABASE_URL` or `MIGRATOR_DATABASE_URL` contains placeholder markers.
  - Runtime `DATABASE_URL` connects as `sqip_migrator` or `postgres`.
- **Tests Added & Verified:** `test_settings_fail_closed_and_no_hardcoded_credential_fallbacks` (`backend/tests/test_auth_rbac_rls.py`).

### 3. Authentication Rate Limiting (`backend/app/core/rate_limit.py`, `backend/app/api/v1/auth.py`)
- Implemented thread-safe `SlidingWindowRateLimiter` (`backend/app/core/rate_limit.py`) using direct peer host (`request.client.host`, ignoring untrusted `X-Forwarded-For` headers).
- Applied rate limits on `/api/v1/auth/login` (per `(ip, email)` account brute-force limit + per-IP ceiling, resetting the per-account bucket on successful login) and `/api/v1/auth/register` (per-IP ceiling), returning `HTTP 429 Too Many Requests` with `Retry-After` and emitting `auth.rate_limited` security logs.
- **Tests Added & Verified:** `test_auth_login_and_register_rate_limiting` (`backend/tests/test_auth_rbac_rls.py`).

---

## Phase B — CI Parity & Frontend Automated Tests

- Updated [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml):
  - Added `pgvector/pgvector:pg16` PostgreSQL service container (`--health-cmd="pg_isready -U postgres -d sqip"`).
  - Initializes `vector`, `pgcrypto`, `sqip_migrator`, and `sqip_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`) + schema/default privileges, then runs `alembic upgrade head`, `ruff check app tests migrations scripts`, and `pytest -v` with `SQIP_RUN_LIVE_DB_TESTS=1` and `SQIP_REQUIRE_LIVE_DB_TESTS=1`.
  - Frontend CI job now executes `npm ci`, `npm run typecheck`, `npm run test` (Vitest + React Testing Library), and `npm run build`.
- Added [`backend/tests/conftest.py`](../../backend/tests/conftest.py) hook `pytest_sessionfinish` that fails the session (`exitstatus = 1`) whenever `SQIP_REQUIRE_LIVE_DB_TESTS=1` and any test is skipped.
  - **Negative Parity Verification:** `SQIP_RUN_LIVE_DB_TESTS=0; SQIP_REQUIRE_LIVE_DB_TESTS=1; pytest tests/test_foundation.py` exited with **`EXIT_CODE=1`** (`ERROR: SQIP_REQUIRE_LIVE_DB_TESTS=1 forbids skipped tests (skipped=1)`).
- Added Vitest suite (`frontend/vitest.config.ts`, `frontend/src/testSetup.ts`, `frontend/src/__tests__/app.test.tsx`): **2 passed**.

---

## Phase C — Retrieval, Abstention, Grounding & Latency Remediation

### 1. Root-Cause Diagnosis of Frozen 14-Q Baseline (`nhtsa_m7_fresh_held_out.json`)
- **Fixed-K padding & cross-encoder noise:** `search_organization_evidence` unconditionally padded every query to `top_k=6` with low-relevance dense cosine neighbors (`ce_logit` down to `-11.3`), suppressing `precision@6` on 1–2 record queries (`0.2963`) and leaking off-topic Kia Carnival PDFs (`FRESH-03`) or Ford/Kia records (`FRESH-04`) into LLM prompts.
- **Duplicate trim refill:** `overflow_dupes` re-entered `rerank_pool` (`[:12]`), crowding out linked campaigns/investigations/PDFs.
- **Pre-LLM abstention gap:** Single-word generic token matches (e.g., `"inspection"` in aviation `RDEV-09` or generic terms in `FRESH-13`) passed `term_hits == 0` when multi-term domain alignment wasn't enforced.
- **Citation framing & latency:** Passing 6 x 1100-char records with `num_ctx=8192` consumed ~`1,780` prompt tokens and ~`420` completion tokens (`p50=36.1s` held-out / `43.4s` dev before), and omitted `"due to"` / `"triggered"` guidance in `SYSTEM_PROMPT`.

### 2. Implemented Optimizations (Tuned Strictly on Separate Disjoint Dev Set)
- [`backend/app/services/retrieval.py`](../../backend/app/services/retrieval.py): Keeps `overflow_dupes` out of `rerank_pool` (`diverse_primary[:18]`) and applies a principled cross-encoder relevance/drop gate (only active for real cross-encoder models, preserving deterministic `"overlap"` tests).
- [`backend/app/services/assistant.py`](../../backend/app/services/assistant.py): Expanded `QUERY_META_STOPWORDS`, added multi-term single-doc alignment & `>= 0.25` query-term coverage gating inside `_check_pre_llm_abstention`, updated `SYSTEM_PROMPT` (`m7-rag-v4`) with explicit non-causal BAD/GOOD formatting examples and concise 1–3 claim output, and capped prompt context at `750` chars/item across up to `6` drawer items.
- [`backend/app/services/providers.py`](../../backend/app/services/providers.py): Set Ollama options to `num_ctx: 3072`, `num_predict: 420`, `keep_alive: "10m"`.
- [`frontend/src/features/assistant/AssistantPage.tsx`](../../frontend/src/features/assistant/AssistantPage.tsx): Aligned UI `top_k` to `6`.
- [`backend/app/services/evaluation.py`](../../backend/app/services/evaluation.py): Retained fixed-`K` `precision_at_k` intact while adding `returned_precision` (`relevant_hits / len(top_items)`) and `avg_returned_k`.

### 3. Before / After & Untouched Final Evaluation Metrics (`ollama` / `gemma3:latest`, `mode=hybrid_graph_rerank`)

All three datasets below were verified strictly disjoint by `test_remediation_ground_truth_sets_are_strictly_disjoint`:
- **Frozen Historical Baseline (`nhtsa_m7_fresh_held_out.json`):** Untouched (`14` questions, `m7_fresh_held_out_eval.json`).
- **Remediation Dev Set (`evaluation/ground_truth/nhtsa_remediation_dev.json`):** `10` questions (`7` answerable + `3` abstentions). *Transparency note:* after our leakage test flagged `2052312` and `2052322` in `nhtsa_eval_questions.json`'s `held_out_test_clusters`, `RDEV-01` and `RDEV-03` were replaced with unused `2052350/2052351` and `2052410` and `remediation_dev_after.json` was freshly re-run against that cleaned 100%-disjoint set.
- **Untouched Final Held-Out Set (`evaluation/ground_truth/nhtsa_remediation_final_held_out.json`):** `12` questions (`8` answerable + `4` abstentions) from completely disjoint NHTSA complaints, executed **once** after all tuning was frozen (`remediation_final_held_out_eval.json`).

| Metric | Historical Held-Out (`m7_fresh_held_out_eval.json`, `m7-rag-v2`) | Dev Before (`remediation_dev_before.json`, `m7-rag-v2`) | Dev After (`remediation_dev_after.json`, `m7-rag-v4`) | **Final Untouched Held-Out** (`remediation_final_held_out_eval.json`, `m7-rag-v4`) |
| --- | --- | --- | --- | --- |
| Questions Evaluated | 14 (9 ans / 5 abs) | 10 (7 ans / 3 abs) | 10 (7 ans / 3 abs) | **12 (8 ans / 4 abs)** |
| Fixed-`K=6` `precision_at_k` | 0.2963 | 0.2857 | 0.2857 | **0.3750** (100% ceiling) |
| `returned_precision` (`avg_returned_k`) | N/A (always padded to 6) | 0.2857 (avg 6.00) | **0.8333** (avg 2.14) | **1.0000** (avg 2.25) |
| `recall_at_k` | 1.0000 | 1.0000 | 1.0000 | **1.0000** |
| `mrr` | 1.0000 | 0.9286 | 0.9286 | **1.0000** |
| `ndcg_at_k` | 1.0000 | 0.9562 | 0.9562 | **1.0000** |
| `citation_validity_rate` | 0.7857 | 0.6000 | **1.0000** (10/10) | **1.0000** (12/12) |
| `claim_support_rate` | 0.9024 | 0.7353 | **1.0000** (17/17) | **1.0000** (18/18) |
| `unsupported_claim_rate` | 0.0976 | 0.2647 | **0.0000** | **0.0000** |
| `abstention_accuracy` | 0.8571 (`FNR=0.40`) | 0.9000 (`FNR=0.3333`) | **1.0000** (`FNR=0.0`) | **1.0000** (`FNR=0.0`, `FPR=0.0`) |
| `total_prompt_tokens` | 19,555 (14 Q) | 13,372 (10 Q) | **5,296** (10 Q) | **6,586** (12 Q) |
| LLM End-to-End `latency_ms_p50` | 36,135.07 ms | 43,362.48 ms | **22,551.77 ms** (-48%) | **21,549.43 ms** |
| LLM End-to-End `latency_ms_p95` | 51,473.86 ms | 69,223.31 ms | **40,112.45 ms** (-42%) | **34,773.54 ms** |

*(Separately verified M6 `dev_tuning` retrieval-only check `task-2511`: `precision_at_k = 0.6042`, `returned_precision = 0.9167`, `avg_returned_k = 3.88`, `recall_at_k = 0.7792`, `mrr = 0.9375`, `graph_evidence_recall = 0.4` on `DEV-05`.)*

---

## Phase D — Final Complete Verification Suite & DR Check

- **Backend Ruff Lint (`ruff check app tests migrations scripts`):** **PASS** (`All checks passed!`)
- **Complete Backend Suite (`$env:SQIP_RUN_LIVE_DB_TESTS="1"; $env:SQIP_REQUIRE_LIVE_DB_TESTS="1"; pytest -v`):** **PASS** — **`27 passed, 1 warning in 87.71s (0:01:27)`** (`0` skipped).
- **Frontend (`npm run typecheck; npm run test; npm run build`):** **PASS** — `tsc --noEmit` exit `0`, Vitest `2 passed`, `vite build` `44 modules transformed` (`dist/assets/index-B2A6gxFu.js 362.96 kB`, built in `4.50s`).
- **Disaster-Recovery Restore + Restored FastAPI Boot (`dr_audit.py` -> `sqip_restore_test`, post-remediation):** **PASS**
  - `pg_restore exit_code=0`; identical `vector=1.0.0`, `alembic=0010_m7_assistant_model_runs`, `policies=33`, `indexes=121`, `force_rls_tables=31` (owned by `sqip_migrator`; `sqip_app` `rolsuper=f`, `rolbypassrls=f`), row parity (`orgs=226, qr=500, rc=53, inv=8, ge=240, ev=551, mr=122, ae=1191`).
  - Restored FastAPI on `127.0.0.1:18090`: `/health -> 200` (`database_role='sqip_app'`), logins `200`, `/overview` Alpha `200` / Beta `200` (`total_qr=0`), cross-tenant Beta->Alpha `403`, Engineer RBAC deny `403`, `/search` Alpha `200`.
- **Documentation Corrections:** Updated [`README.md`](../../README.md) (replaced 17-screen wording with accurate 9 main navigation views + consolidated workflows, verified vs company-data-dependent scope, and updated CI/test commands) and [`frontend/src/App.tsx`](../../frontend/src/App.tsx#L155) (replaced stale `Milestone 3 ...` subtitle with `Evidence-Traceable Defect Investigation Workspace`).
