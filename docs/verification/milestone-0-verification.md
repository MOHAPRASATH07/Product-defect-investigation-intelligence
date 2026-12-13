# Milestone 0 — Engineering Verification Log

**Verified Date (Local):** 2026-12-13  
**Scope:** Infrastructure, PostgreSQL 16 + `pgvector`, two-role `FORCE ROW LEVEL SECURITY` separation, Alembic migration, `/api/v1/health` live connectivity & outage recovery, and React/TypeScript frontend build.

---

## 1. Environment & Container Verification

- **Docker Engine:** `29.7.2`
- **Container:** `sqip-postgres` (`pgvector/pgvector:pg16`), status `Up ... (healthy)`, port `5432`.
- **Secrets Policy:** `.env` exists locally and is excluded by `.gitignore`; `.env.example` contains placeholder templates only. Zero credentials hardcoded in Python or TypeScript source.

---

## 2. Database Roles, Extensions, Ownership & RLS Inspection

Observed directly from `sqip-postgres` via `SessionLocal` (`sqip_app`):

- **Roles (`pg_roles`):**
  - `sqip_migrator`: `rolsuper=false`, `rolcreatedb=false`, `rolcreaterole=false`, `rolbypassrls=false` (schema/table owner, used solely by Alembic via `MIGRATOR_DATABASE_URL`).
  - `sqip_app`: `rolsuper=false`, `rolcreatedb=false`, `rolcreaterole=false`, `rolbypassrls=false` (runtime app role via `DATABASE_URL`, owns zero protected tables).
- **Extensions (`pg_extension`):** `vector` (`1.0.0`), `pgcrypto` (`1.3`), `plpgsql` (`1.0`).
- **Table Security (`pg_class` on `organizations`):**
  - `owner`: `sqip_migrator`
  - `relrowsecurity`: `true`
  - `relforcerowsecurity`: `true`
- **Policy (`pg_policies` on `organizations`):**
  - `organizations_tenant_isolation` (`cmd = ALL`):  
    `USING (id = NULLIF(current_setting('app.current_organization_id'::text, true), ''::text)::uuid)`

---

## 3. Bug Discovered & Fixed During Live DB Testing

- **Bug:** On first live test run (`SQIP_RUN_LIVE_DB_TESTS=1 pytest`), checking out a pooled connection after `_reset_session_on_checkin` executed `RESET ALL;` failed with:  
  `psycopg.ProgrammingError: can't change 'autocommit' now: connection in transaction status INTRANS`
- **Root Cause:** In `psycopg` v3, running `RESET ALL;` on a non-autocommit DBAPI connection after SQLAlchemy's `pool_reset_on_return="rollback"` opened a new implicit transaction (`INTRANS`), causing `pool_pre_ping` on the next checkout to fail when setting `autocommit = True`.
- **Fix ([`backend/app/db/session.py`](../../backend/app/db/session.py)):** Added `dbapi_connection.rollback()` immediately after `cursor.execute("RESET ALL;")` in `_reset_session_on_checkin`, returning pooled connections cleanly to `IDLE`.
- **Regression Test Added ([`backend/tests/test_foundation.py`](../../backend/tests/test_foundation.py)):** Sets `app.current_organization_id` in one session, commits/returns connection to pool, re-checks `/api/v1/health`, and verifies `NULLIF(current_setting('app.current_organization_id', true), '')` is `NULL` on the next session.

---

## 4. Executed Verification Commands & Results

| Check | Command | Observed Result |
| :--- | :--- | :--- |
| Alembic Migration | `alembic upgrade head` | Applied `0001_milestone0_foundation` cleanly as `sqip_migrator` |
| Backend Lint | `ruff check app tests migrations` | `All checks passed!` |
| Backend Unit + Live DB Tests | `SQIP_RUN_LIVE_DB_TESTS=1 pytest -v tests` | **3 passed, 0 skipped** (`test_app_boots_and_openapi_registered`, `test_health_degraded_when_db_unavailable`, `test_live_postgres_pgvector_roles_and_health`) |
| Live HTTP + Outage / Recovery | `uvicorn` on `:8000` + `docker compose stop postgres` + `docker compose start postgres` | Initial `GET /api/v1/health` -> `200 ok` (`sqip_app`, `pgvector 1.0.0`, `0001_milestone0_foundation`); Postgres stopped -> `503 degraded` (`database_connected: false`); Postgres restarted -> `200 ok` |
| Frontend Build | `npm run build` (`tsc -b && vite build`) | Built cleanly (`dist/` generated in `2.29s`) |

---

## 5. Remaining Limitations at Milestone 0 Exit

- Authentication, JWT issuance, `users`, `memberships`, and multi-user RBAC are not yet implemented (scheduled for **Milestone 1**).
- Labeled test-tenant identities (`test_org_alpha`, `test_org_beta`) are not yet seeded (scheduled for **Milestone 1** via an idempotent seed script).
