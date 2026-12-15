# Milestone 8 Verification — Overview Dashboard, E2E Security & Production Readiness

- **Baseline Commit:** `56e9efd` (Milestone 7 acceptance sign-off)
- **Scope Implemented:**
  - **Screen 2 — Workspace Overview:** [overview schemas](file:///e:/project/Intern/backend/app/schemas/overview.py), [overview service](file:///e:/project/Intern/backend/app/services/overview.py), [overview API](file:///e:/project/Intern/backend/app/api/v1/overview.py), [OverviewPage.tsx](file:///e:/project/Intern/frontend/src/features/overview/OverviewPage.tsx), wired into [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx) (`GET /api/v1/overview`).
  - **Security & Prompt-Injection Tests:** [test_m8_security_and_overview.py](file:///e:/project/Intern/backend/tests/test_m8_security_and_overview.py).
  - **CI, Runbook & API Contract Updates:** [ci.yml](file:///e:/project/Intern/.github/workflows/ci.yml), [README.md](file:///e:/project/Intern/README.md), [api-contract.md](file:///e:/project/Intern/docs/api-contract.md).

---

## 1. Automated & Live Verification Results (Post-Final Edit)

| Verification Area | Command / Mechanism | Result |
| :--- | :--- | :--- |
| **Backend Lint (Ruff)** | `cd backend; .\.venv\Scripts\ruff.exe check app tests migrations scripts` | `All checks passed!` (`0` errors) |
| **Complete Pytest Suite** | `cd backend; $env:SQIP_RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe -v` | **23 passed, 0 failed, 0 skipped** (includes SQL Overview counts, N/A factory CAPA label, engineer-only audit scoping, prompt-injection `[EV-9999]` / fake CAPA rejection, and cross-tenant `403` isolation) |
| **Frontend Production Build** | `cd frontend; npm.cmd run build` (`tsc -b && vite build`) | `44` modules transformed (`362.98 kB` JS bundle, `22.30 kB` CSS), `0` TS/Vite errors |
| **PostgreSQL Backup / Restore** | `pg_dump -U postgres -d sqip -Fc` -> `pg_restore` into scratch DB `sqip_restore_test` (`task-2092`) | Verified exact row restoration (`orgs=192`, `qrs=494`, `evs=551`, `edges=240`, `runs=76`); scratch DB dropped cleanly |
| **Live Browser E2E (`82eb76dc`)** | `browser` verifier on live `http://127.0.0.1:5173/` (`uvicorn` on `8000` + `vite` on `5173`) | Verified Screen 2 Overview (`464` quality records, `17` campaigns, `551` evidence items, `240` graph edges, `76` AI runs, `Not Applicable / No Verified Records`), `View all` -> Quality Records (`464`), Investigations (`8`), Evidence Graph `<svg role="img">` (`640 x 508.95`), Historical Search `E6` (`23V236000`, `10` results), `Ask Assistant` navigation to Screen 14, and `beta.admin` `0`-record isolation |

---

## 2. Final Scope Status Against PRD

- **MVP Functional Requirements (`FR-01`–`FR-18`) & All 17 UI Screens:** Implemented, wired, and verified against live PostgreSQL + `pgvector` + local Ollama.
- **Explicitly Deferred Post-MVP Roadmap (`docs/phase-1-prd.md`):**
  - `FR-19`: Image-based defect search (deferred unless justified by an authorized industrial defect image dataset).
  - `FR-20`: Live ERP/QMS integrations (company onboarding uses configurable CSV/XLSX/TSV/PDF/DOCX import templates today).
