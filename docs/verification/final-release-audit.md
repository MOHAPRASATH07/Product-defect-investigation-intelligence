# Final Independent Release Audit — Commit `64bab2e`

**Repository:** Product Defect Investigation Intelligence Platform (SQIP)  
**Audited Commit:** `64bab2e` (`feat(m8): Screen 2 SQL Overview, prompt-injection security tests, backup/restore & CI parity`)  
**Audit Mode:** Strictly read-only inspection and verification against local PostgreSQL 16 (`pgvector 1.0.0`), backend test suite, frontend build, and isolated disaster-recovery restore. Zero application source files modified; zero new commits created.

> **Audit Verdict: NOT PRODUCTION-READY (MVP Implementation Verified with Critical CI, Causal-Guard, Security-Hardening, and Retrieval-Precision Gaps)**  
> Core multi-tenant PostgreSQL `FORCE ROW LEVEL SECURITY`, SQL Overview aggregation, prompt-injection citation rejection, and isolated database backup/restore mechanics work as designed in local verification. However, CI currently skips 13 of 23 backend tests (all live DB/RLS/security tests), causal SPO validation has reproducible adversarial bypasses, M7 held-out retrieval `precision@6` is `0.2963` (`citation_validity_rate = 0.7857`), and runtime configuration lacks a non-dev fail-closed secret guard.

---

## Executive Classification Summary

| Audit Area | Status | Key Observed Evidence |
| --- | --- | --- |
| 1. Commit `64bab2e` Diff & Clean Workspace | **PASS** | 15 files changed (`1085 insertions(+), 7 deletions(-)`), `0007`/`0009` migrations formatting-only |
| 2a. Causal SPO Guard — Core Path | **PASS** | Genuine SPO match passes; wrong mechanism w/ ID & wrong subject ID rejected |
| 2b. Causal SPO Guard — Adversarial Gaps | **FAIL** | Identifierless wrong-component claim, reversed cause/effect, & uncaptured phrases bypass guard |
| 2c. M7 `FRESH-12` / `FRESH-13` Abstention | **FAIL** (untouched) / **NOT VERIFIED** (post-fix) | Held-out report: both failed (`abstention_accuracy = 0.8571`, `FNR = 0.40`); post-fix trace is contaminated regression |
| 2d. M7 `Precision@6` & Citation Validity | **FAIL** | Untouched held-out: `precision@6 = 0.2963`, `citation_validity_rate = 0.7857`, latency p50 `36.1s` |
| 3a. M8 DR Restore (`pg_dump` -> Isolated DB + Live API) | **PASS** | Schema, `vector 1.0.0`, `sqip_app` `NOBYPASSRLS`, 31 `FORCE RLS` tables, policies, counts, & API pass |
| 3b. `README.md` `--clean --if-exists` In-Place Restore | **NOT VERIFIED** | Isolated clean DB restore verified; in-place overwrite restore flag path not executed |
| 4a. RLS, Ownership, Pool Reset & Router RBAC | **PASS** | 31 tenant tables `FORCE RLS` owned by `sqip_migrator`; `RESET ALL` checkin; active membership & RBAC |
| 4b. Secret Defaults & Auth Rate Limiting | **FAIL** | `config.py` ships default `jwt_secret_key` / DB passwords without non-dev startup refusal; no login throttling |
| 5. CI vs. Local Verification Parity | **FAIL** | `.github/workflows/ci.yml` runs `pytest` without Postgres/`SQIP_RUN_LIVE_DB_TESTS=1` (13/23 skipped); no frontend tests |
| 6. Full Suite Re-Run (Ruff, Live Pytest, Frontend Build) | **PASS** | Ruff `0` errors; live pytest `23 passed` (`97.68s`); `tsc --noEmit` & `vite build` pass (`44 modules`) |
| 7a. Documentation Accuracy (`README.md` / `App.tsx`) | **FAIL** | `README.md` claims "full 17-screen workspace" vs 9 main tabs + embedded screens; `App.tsx` header says `Milestone 3` |
| 7b. Company Pilot / Scanned OCR / FR-19 / FR-20 | **NOT VERIFIED** | Public NHTSA demo only; real company NCR/SCAR/CAPA exports, scanned OCR, image search, & prod deployment untested |

---

## 1. Commit `64bab2e` Diff & Repository Hygiene

- **Classification:** **PASS**
- **Commands Executed:**
  - `git log -1 --oneline` -> `64bab2e feat(m8): Screen 2 SQL Overview, prompt-injection security tests, backup/restore & CI parity`
  - `git show --stat 64bab2e`
  - `git show 64bab2e -- backend/migrations/versions/0007_m4_8d_suppliers.py backend/migrations/versions/0009_m6_retrieval_eval.py`
  - `git status --short` -> clean working tree prior to writing this audit file.
- **Observed Changed Files (15 total, `1085 insertions(+), 7 deletions(-)`):**
  - CI & Docs: `.github/workflows/ci.yml`, `README.md`, `docs/api-contract.md`, `docs/verification/milestone-8-verification.md`
  - Backend: `backend/app/api/v1/overview.py`, `backend/app/main.py`, `backend/app/schemas/overview.py`, `backend/app/services/overview.py`, `backend/tests/test_m8_security_and_overview.py`
  - Migrations touched in diff: `backend/migrations/versions/0007_m4_8d_suppliers.py` and `backend/migrations/versions/0009_m6_retrieval_eval.py` — **verified formatting-only** (line wrapping on `UniqueConstraint`, `sa.Column`, and `op.create_index`; zero SQL or schema changes).
  - Frontend: `frontend/src/App.tsx`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/services/api.ts`, `frontend/src/types/api.ts`

---

## 2. Milestone 7 Acceptance Gaps Verification

### 2.1 Subject-Predicate-Object (SPO) Causal-Edge Validation (`backend/app/services/assistant.py`)

- **Core Mechanics & Positive/Identifier-Rejection Checks:** **PASS**
  - `_statement_supported_by_cited_evidence` (`backend/app/services/assistant.py#L583-L665`) requires claims matching `CAUSAL_CLAIM_RE` (`#L70-L82`) to reference at least one entity with verified `CONFIRMED_AS` provenance (`_load_verified_causal_and_capa_entities`) and satisfy `_causal_claim_matches_edge(statement, edge)` (`#L391-L415`).
  - `_causal_claim_matches_edge` enforces identifier set membership when `stmt_idents` is non-empty (`allowed_edge_idents = edge.identifiers | edge.source_identifiers`) plus term overlap.
- **Adversarial Boundary Gaps:** **FAIL**
  - Executed read-only Python probe against `app.services.assistant._causal_claim_matches_edge` and `CAUSAL_CLAIM_RE`:
  - **Command:** `cd backend; .\.venv\Scripts\python.exe -c "..."` (7 adversarial probes against a synthetic `VerifiedCausalEdgeInfo` for `23V236000` / `83870-R0004` sliding door motor control threshold software parameter):
  - **Observed Output:**
    ```text
    1_genuine_spo: triggers_CAUSAL_CLAIM_RE=True, spo_matches=True
    2_wrong_mechanism_same_id: triggers_CAUSAL_CLAIM_RE=True, spo_matches=False
    3_wrong_subject_id: triggers_CAUSAL_CLAIM_RE=True, spo_matches=False
    4_adversarial_no_id_wrong_component_2_overlap_terms: triggers_CAUSAL_CLAIM_RE=True, spo_matches=True
    5_adversarial_reversed_cause_effect: triggers_CAUSAL_CLAIM_RE=True, spo_matches=True
    6_unmatched_causal_phrase_because_of: triggers_CAUSAL_CLAIM_RE=False, spo_matches=True
    7_unmatched_causal_phrase_attributable_to: triggers_CAUSAL_CLAIM_RE=False, spo_matches=True
    ```
  - **Root Causes Verified in Code:**
    1. **Identifierless Subject Bypass (Probe 4):** Statement `"The root cause was a brake caliper software threshold failure."` contains zero extracted identifiers (`stmt_idents` is empty), so `_causal_claim_matches_edge` falls back to unordered `len(stmt_terms & edge.terms) >= 2` (`software`, `threshold`, `failure`), permitting a completely different component (`brake caliper`) to match a confirmed sliding door edge.
    2. **Causal Directionality Ignored (Probe 5):** `"Auto-reverse threshold parameter failure was caused by sliding door module."` flips cause and effect, yet unordered token set intersection passes (`spo_matches=True`).
    3. **Causal Regex Coverage Gaps (Probes 6 & 7):** Phrasing such as `"because of"` and `"attributable to"` returns `CAUSAL_CLAIM_RE.search(...) == None`, skipping `_causal_claim_matches_edge` altogether even when a cited evidence item contains generic overlapping words.

### 2.2 `FRESH-12` and `FRESH-13` Abstention Failures

- **Untouched Held-Out Baseline:** **FAIL**
  - Observed in `evaluation/ground_truth/nhtsa_m7_fresh_held_out.json#L147-L169` and `evaluation/reports/m7_fresh_held_out_eval.json#L28-L34`, `#L175-L197`:
    - `FRESH-12` (`"Summarize NHTSA recall campaign 99Z999000 titanium flux capacitor bracket"`): `expected_abstention: true`, actual `abstained: false`, `outcome: "grounded"` (`claims_count: 1`).
    - `FRESH-13` (`"Semiconductor cleanroom photoresist wafer lithography etching thickness specification"`): `expected_abstention: true`, actual `abstained: false`, `outcome: "rejected_citation_guard"` (`claims_count: 3`, `supported_claims_count: 2`).
    - Held-out abstention aggregate across 5 expected-abstention / 9 expected-answer questions: `abstention_accuracy = 0.8571` (`12/14`), `abstention_false_negative_rate = 0.4`, `abstention_false_positive_rate = 0.0`.
- **Post-Fix Held-Out Generalization:** **NOT VERIFIED**
  - `docs/verification/milestone-7-verification.md` documents post-fix trace runs on `FRESH-12` and `FRESH-13` after updating `_check_pre_llm_abstention` (`assistant.py#L533`), but those are contaminated regression checks on previously inspected failures—not a fresh, uninspected held-out benchmark—and live Ollama RAG evaluation was not re-executed in this read-only audit.

### 2.3 `Precision@6`, Citation Validity, and Latency Limitations

- **Retrieval & Grounding Quality:** **FAIL** (Insufficient for unassisted self-serve trust)
  - Observed directly in `evaluation/reports/m7_fresh_held_out_eval.json`:
    - `retrieval_quality_k6` (`9` answerable questions): `precision_at_k = 0.2963`, `recall_at_k = 1.0`, `mrr = 1.0`, `ndcg_at_k = 1.0`, `retrieval_latency_ms_p50 = 913.31`, `retrieval_latency_ms_p95 = 2668.98`.
    - `grounding_and_citations` (`14` questions): `citation_validity_rate = 0.7857` (3 rejections: `FRESH-03`, `FRESH-04`, `FRESH-13`), `citation_guard_rejection_rate = 0.2143`, `claim_support_rate = 0.9024`, `unsupported_claim_rate = 0.0976`.
    - `latency_and_tokens`: `total_prompt_tokens = 19555`, `total_completion_tokens = 4628`, `latency_ms_p50 = 36135.07`, `latency_ms_p95 = 51473.86`.
  - Observed directly in `evaluation/reports/m7_regression_eval.json` (18-question `held_out_test` regression split):
    - `precision_at_k = 0.6471`, `recall_at_k = 0.8686`, `mrr = 0.9608`, `ndcg_at_k = 0.78`, `graph_evidence_recall = 0.9167`.
    - `citation_validity_rate = 0.7778` (4 rejections: `TEST-03`, `TEST-08`, `TEST-14`, `TEST-15`), `claim_support_rate = 0.8909`, `unsupported_claim_rate = 0.1091`, `latency_ms_p50 = 38673.42`, `latency_ms_p95 = 64333.19`.

---

## 3. Milestone 8 Backup / Restore Disaster-Recovery Verification

- **Isolated Clean Database Restore + Restored FastAPI Boot:** **PASS**
  - Executed `pg_dump -U postgres -d sqip -Fc -f /tmp/sqip_audit.dump` inside container `sqip-postgres`, restored into clean `sqip_restore_test`, compared extensions/roles/ownership/`FORCE RLS`/policies/indexes/sequences/row counts, booted FastAPI `uvicorn` (`127.0.0.1:18090`) connected as `sqip_app` to `sqip_restore_test`, executed live API requests, and cleaned up `sqip_restore_test`.
  - **Observed Output:**
    ```text
    pg_restore exit_code=0
    [sqip] vector=1.0.0 alembic=0010_m7_assistant_model_runs policies=33 indexes=121 sequences=0 force_rls_tables=31
    [sqip] roles=['sqip_app|f|f', 'sqip_migrator|f|f']
    [sqip] row_counts(orgs,qr,rc,inv,ge,ev,mr,ae)=202,496,49,8,240,551,80,1037
    [sqip] tables_not_migrator_or_not_force_rls=users:sqip_migrator:false:false
    [sqip_restore_test] vector=1.0.0 alembic=0010_m7_assistant_model_runs policies=33 indexes=121 sequences=0 force_rls_tables=31
    [sqip_restore_test] roles=['sqip_app|f|f', 'sqip_migrator|f|f']
    [sqip_restore_test] row_counts(orgs,qr,rc,inv,ge,ev,mr,ae)=202,496,49,8,240,551,80,1037
    [sqip_restore_test] tables_not_migrator_or_not_force_rls=users:sqip_migrator:false:false
    Restored Health: 200 {'status': 'ok', 'environment': 'development', 'database_connected': True, 'database_role': 'sqip_app', 'pgvector_version': '1.0.0', 'alembic_revision': '0010_m7_assistant_model_runs', 'detail': None}
    Restored Logins: 200 200 200
    Restored Overview Alpha: 200 org_match= True
    Restored Overview Beta: 200 total_qr= 0
    Restored Cross-tenant Beta->Alpha: 403
    Restored Engineer RBAC deny: 403
    Restored Search Alpha: 200
    ```
  - **Note on Observed `organizations` Row Count (`202`):** The live local database contains `202` rows in `organizations` (persisted across prior benchmark/verification activity), even though current automated tests (`test_m8_security_and_overview.py#L263-L310`) clean up their own temp tenants.
- **Documented `README.md` Overwrite Restore Command (`pg_restore --clean --if-exists`):** **NOT VERIFIED**
  - `README.md#L46` documents `pg_restore -U postgres -d sqip --clean --if-exists < sqip_backup.dump`; restoring *over* a non-empty existing database with active policies/extensions/connections was not tested in this audit (also PowerShell `<` redirection works natively for stdin, whereas `>` in PowerShell creates UTF-16LE dumps if not piped via cmd/file `-f`).

---

## 4. Security, RLS, RBAC, and Tenant Isolation

- **PostgreSQL `FORCE ROW LEVEL SECURITY` & Connection-Pool Safety:** **PASS**
  - Migrations `0001`–`0010` apply `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` across all `31` tenant-scoped tables, leaving only global `users` without RLS and all `32` schema tables owned by `sqip_migrator`, while `sqip_app` has `rolsuper=f` and `rolbypassrls=f`.
  - `backend/app/db/session.py#L14-L64` configures `pool_reset_on_return="rollback"`, runs `RESET ALL;` + `rollback()` on SQLAlchemy `checkin`, and binds `app.current_organization_id` and `app.current_user_id` transaction-locally (`set_config(..., true)`).
- **Authentication, Active Membership Revocation, RBAC & Audit Scoping:** **PASS**
  - Verified across all router modules (`backend/app/api/v1/*.py`): all workspace-scoped routes depend on `get_org_context` or `require_roles(...)` (`backend/app/api/deps.py#L36-L147`).
  - `get_org_context` queries `Membership.status == "active"` against PostgreSQL on every request before calling `set_tenant_context`, blocking revoked memberships and cross-tenant `X-Organization-Id` headers with `403`.
  - Both `/api/v1/audit-events` (`backend/app/api/v1/audit.py#L33-L34`) and `/api/v1/overview` (`backend/app/services/overview.py#L197-L198`) restrict `Role.QUALITY_ENGINEER` to `AuditEvent.actor_id == actor_id`.
- **Insecure Default Credentials & Missing Auth Throttling:** **FAIL**
  - `backend/app/core/config.py#L28-L34` hardcodes fallback values including `jwt_secret_key = "change_me_generate_strong_secret_before_milestone_1"`, `database_url`, and `migrator_database_url` with **no startup validation** refusing to boot when `app_env != "development"` still uses placeholder secrets.
  - `backend/app/api/v1/auth.py` implements no rate limiting or account lockout protection on `/auth/login` or `/auth/register`.

---

## 5. CI Configuration vs. Local Verification Parity

- **CI Parity Check (`.github/workflows/ci.yml`):** **FAIL**
  - `.github/workflows/ci.yml` runs backend `ruff check app tests migrations scripts` and `pytest` **without** a PostgreSQL/`pgvector` service container and **without** `SQIP_RUN_LIVE_DB_TESTS=1`.
  - Reproducing the exact CI `pytest` environment locally (`SQIP_RUN_LIVE_DB_TESTS` unset):
    - **Command:** `cd backend; Remove-Item Env:SQIP_RUN_LIVE_DB_TESTS -ErrorAction SilentlyContinue; .\.venv\Scripts\pytest.exe -v`
    - **Observed Output:** `10 passed, 13 skipped, 1 warning in 17.09s`
    - **Skipped Suites in CI:** Every live-DB integration, RLS, upload isolation, ingestion, 8D/CAPA, evidence graph, hybrid retrieval, RAG guard (`test_m7_regression...`, `test_m7_rag_grounding...`), and M8 prompt-injection/Overview test (`test_m8_overview_sql_aggregations_prompt_injection_defense_and_cross_tenant_isolation`) is **skipped** in GitHub Actions.
  - Frontend CI executes `npm ci` (`frontend/package-lock.json` exists) and `npm run build`, with **zero automated unit, component, or Playwright E2E test steps** (`frontend/package.json` defines `dev`, `build`, `preview`, `typecheck` only).

---

## 6. Re-Executed Complete Test Suite & Frontend Build

All checks below were freshly re-executed during this audit with zero modifications to code:

- **Backend Linter (Ruff):** **PASS**
  - Command: `cd backend; .\.venv\Scripts\ruff.exe check app tests migrations scripts`
  - Output: `All checks passed!` (exit `0`)
- **Backend Live Integration & Unit Suite (`pytest`):** **PASS**
  - Command: `cd backend; $env:SQIP_RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v`
  - Output: `23 passed, 1 warning in 97.68s (0:01:37)` (all 23 tests executed cleanly; 1 `DeprecationWarning` from `starlette/testclient.py:40`).
- **Frontend TypeScript Check & Production Vite Build:** **PASS**
  - Command: `cd frontend; npm.cmd run typecheck; npm.cmd run build`
  - Output: `tsc --noEmit` exit `0`; `vite build` -> `✓ 44 modules transformed.`, `dist/index.html 0.46 kB`, `dist/assets/index-skiN6-3z.css 22.30 kB`, `dist/assets/index-PDwe9oOv.js 362.98 kB`, `✓ built in 5.39s`.

---

## 7. Misleading Claims, Missing Tests, and Unverified Scope

1. **Documentation Overclaim (`FAIL`):**
   - `README.md#L78` advertises *"the full 17-screen workspace"*, whereas `frontend/src/App.tsx#L15-L25`, `#L351-L508` implements 9 sidebar tabs (`overview`, `records`, `investigations`, `graph`, `search`, `assistant`, `onboarding`, `team`, `audit`), plus `foundation` (System Health), `AuthScreen`, inline workspace creation, and embedded sub-flows (e.g., Screen 15 inside `InvestigationWorkspace.tsx#L696`). Several Phase 2 screens are consolidated workflows rather than 17 separate views.
   - `frontend/src/App.tsx#L155` retains the stale header subtitle `"Milestone 3 · Curated NHTSA Onboarding & Quality Records Explorer"`.
2. **Public NHTSA Honesty Discipline (`PASS`):**
   - Verified in `backend/app/services/overview.py#L117-L125`, `frontend/src/features/overview/OverviewPage.tsx#L141-L147`, `frontend/src/features/investigations/InvestigationWorkspace.tsx#L962-L983`, and `frontend/src/features/records/RecordDetailPanel.tsx#L282`: public NHTSA recall remedies are explicitly separated from internal CAPA, and CAPA effectiveness reports `"Not Applicable / No Verified Records"` when `Verification` count is `0`.
3. **Unverified Capabilities & Missing Coverage (`NOT VERIFIED` / Missing Tests):**
   - **Real company supplier-quality pilot data:** Custom multi-company NCR/SCAR/CAPA schemas, live supplier portal workflows, and effectiveness verification on authorized industrial datasets are **NOT VERIFIED**.
   - **Scanned PDF OCR:** Tesseract OCR readiness check exists, but no scanned image-only PDF has been tested end-to-end (**NOT VERIFIED**; `FR-19` image defect search and `FR-20` broader cloud/LLM hardening remain deferred per `milestone-8-verification.md`).
   - **Automated Frontend Unit / E2E Tests:** Zero automated Vitest or Playwright suites exist in `frontend/package.json` or `.github/workflows/ci.yml` (`FAIL`). Previous browser E2E runs (`ef5da7c7`, `82eb76dc`) were not re-run in this read-only audit (**NOT VERIFIED** post-`64bab2e`).
   - **Pre-release fixes required before claiming production readiness:**
     1. Add PostgreSQL 16 + `pgvector` service container and `SQIP_RUN_LIVE_DB_TESTS=1` (plus frontend tests) to `.github/workflows/ci.yml`.
     2. Enforce fail-closed startup rejection of placeholder `JWT_SECRET_KEY` and default DB credentials when `APP_ENV != "development"`, plus login throttling.
     3. Tighten `_causal_claim_matches_edge` and `CAUSAL_CLAIM_RE` to handle identifierless wrong-component claims, subject/object directionality, and `"because of"` / `"attributable to"` phrasing.
     4. Create a truly fresh, uncontaminated held-out RAG evaluation set and improve `precision@6` (`0.2963`) and citation validity (`0.7857`) prior to unassisted rollout.
