# Final End-to-End Browser Verification (Playwright)

- **Status:** `PASS`
- **Date:** 2026-12-16
- **Spec File:** [`frontend/tests/e2e-journeys.spec.ts`](../../frontend/tests/e2e-journeys.spec.ts)
- **Config File:** [`frontend/playwright.config.ts`](../../frontend/playwright.config.ts)
- **Target Stack:** Live FastAPI (`uvicorn app.main:app` on `127.0.0.1:8000`) + PostgreSQL 16 (`pgvector`, `FORCE ROW LEVEL SECURITY`) + Vite React dev server (`127.0.0.1:5173`) + local Ollama (`gemma3:latest`) + Google Chrome via Playwright (`--reporter=list`).

## 1. Execution Command & Result

```powershell
cd frontend
$env:SQIP_CAPTURE_SCREENSHOTS = "1"
npx.cmd playwright test --reporter=list
```

Observed output (`task-2766`, exit code `0`):

- `ok 1 e2e-journeys.spec.ts:8:3 › SQIP End-to-End Release Journeys (1-4 + Investigation Assistant) › Journeys 1-3: Auth, Overview, Onboarding, Quality Records, 8D, Graph, Search & Assistant (52.5s)`
- `ok 2 e2e-journeys.spec.ts:145:3 › SQIP End-to-End Release Journeys (1-4 + Investigation Assistant) › Journey 4: Cross-tenant isolation verified for Beta Admin (1.5s)`
- Summary: **`2 passed (59.0s)`**

## 2. Verified Journeys & Assertions

| Journey | Verified UI Behavior |
| :--- | :--- |
| **Journey 1 — Auth & Workspace Overview** | Logged in as `alpha.admin@test-tenant.local`, selected `NHTSA Public Defect Demo`, confirmed SQL-backed Overview rendered (`Not Applicable / No Verified Records` for NHTSA missing CAPA state), and verified zero internal `Screen N` / `Milestone 3` labels remain. |
| **Journey 2 — Quality Records, Onboarding & 8D** | Opened `Quality Records`, clicked `Inspect` to render `Quality Record Detail:`. Opened `Data Onboarding`, clicked `View Files` to inspect `File Inspection:`, `Schema Mapping`, `Data Validation Report`, and `Import Approval & Job History`. Opened `Investigations (8D)` and verified form accessibility. |
| **Journey 3 — Evidence Graph, Search & Assistant** | Opened `Evidence Graph Explorer`, clicked `Load Full Graph`. Opened `Historical Search & Retrieval Benchmarks`, executed query `23V236000` (`Search Evidence`). Opened `Investigation Intelligence Assistant`, ran `Factory CAPA Abstention Check` (verified abstention + `Unknown / Not Present in Source`), then ran `23V236000 Kia Carnival Sliding Door` against live `gemma3:latest` (verified `[EV-0007]` evidence drawer, telemetry strip, external causal/citation guard enforcement, and `Model Runs` tab). |
| **Journey 4 — Cross-Tenant Isolation** | Signed in fresh as `beta.admin@test-tenant.local`, confirmed workspace switcher contains `Test Tenant Beta (Security QA)` only (never `NHTSA Public Defect Demo` or `Test Tenant Alpha`), confirmed Overview shows zero quality records, and confirmed `Model Runs` never leaks `23V236000`. |

## 3. Captured Portfolio Screenshots

All 5 genuine UI screenshots were captured during the passing Playwright run under [`docs/screenshots/`](../screenshots/):

1. [`docs/screenshots/01-overview.png`](../screenshots/01-overview.png) — Workspace Overview (`NHTSA Public Defect Demo`)
2. [`docs/screenshots/02-onboarding-validation.png`](../screenshots/02-onboarding-validation.png) — Data Onboarding, Schema Mapping & Validation Report
3. [`docs/screenshots/03-evidence-graph.png`](../screenshots/03-evidence-graph.png) — Provenance-Tracked Evidence Graph Explorer
4. [`docs/screenshots/04-historical-search.png`](../screenshots/04-historical-search.png) — Historical Search & Retrieval Benchmarks
5. [`docs/screenshots/05-investigation-assistant.png`](../screenshots/05-investigation-assistant.png) — Investigation Intelligence Assistant (showing live `gemma3:latest` synthesis checked by the External Citation & Causal Guard against `[EV-0007]`)
