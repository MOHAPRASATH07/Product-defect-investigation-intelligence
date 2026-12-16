# In-Place PostgreSQL Backup & Restore Verification (`--clean --if-exists`)

**Objective:** Verify the exact overwrite-restore command documented in [`README.md`](../../README.md#L46) (`pg_restore -U postgres -d <db> --clean --if-exists`) against an already-populated PostgreSQL database (`sqip_restore_inplace_test`), without touching the live `sqip` database.

## Command Executed
```powershell
cd backend
$env:PYTHONPATH="e:\project\Intern\backend"
.\.venv\Scripts\python.exe "<scratch>\in_place_dr_audit.py"
```

## Observed Results (`task-2679`, `exit_code=0`)

1. **Dump & Initial Populate:**
   - `pg_dump -U postgres -d sqip -Fc -f /tmp/sqip_inplace.dump` -> `exit_code=0`
   - Initial seed restore into `sqip_restore_inplace_test` -> `initial_restore exit_code=0`
2. **In-Place Overwrite (`--clean --if-exists` on populated DB):**
   - `pg_restore -U postgres -d sqip_restore_inplace_test --clean --if-exists /tmp/sqip_inplace.dump` -> **`inplace_restore exit_code=0`** (zero errors or stderr failures).
3. **Database Metadata & Security Parity (`sqip` vs. `sqip_restore_inplace_test`):**
   - `[sqip]`: `vector=1.0.0 alembic=0010_m7_assistant_model_runs policies=33 indexes=121 force_rls=31 roles=['sqip_app|f|f', 'sqip_migrator|f|f'] counts=246,504,57,8,240,551,133,1302`
   - `[sqip_restore_inplace_test]`: `vector=1.0.0 alembic=0010_m7_assistant_model_runs policies=33 indexes=121 force_rls=31 roles=['sqip_app|f|f', 'sqip_migrator|f|f'] counts=246,504,57,8,240,551,133,1302`
4. **Live FastAPI Boot & Security Checks Against Overwritten Database (`127.0.0.1:18091`, role `sqip_app`):**
   - `GET /api/v1/health` -> **`200`** (`status='ok'`, `database_connected=True`, `database_role='sqip_app'`, `pgvector_version='1.0.0'`, `alembic_revision='0010_m7_assistant_model_runs'`)
   - `POST /api/v1/auth/login` (Alpha Admin, Alpha Engineer, Beta Admin) -> **`200`**, **`200`**, **`200`**
   - `GET /api/v1/overview` (Alpha) -> **`200`**; Beta -> **`200`** (`total_quality_records=0`)
   - Cross-tenant `GET /api/v1/overview` (Beta token + Alpha `X-Organization-Id`) -> **`403`**
   - Engineer RBAC `PATCH /api/v1/organizations/current/settings` -> **`403`**
   - `POST /api/v1/search` (Alpha) -> **`200`**
5. **Cleanup:** Dropped `sqip_restore_inplace_test` and removed `/tmp/sqip_inplace.dump`.

## Verdict
**PASS** — `pg_restore --clean --if-exists` cleanly overwrites an already-populated database while preserving `pgvector`, `sqip_migrator` table ownership, non-bypassable `sqip_app` privileges, all `31` `FORCE ROW LEVEL SECURITY` tables, all `33` RLS policies, all `121` indexes, and full FastAPI multi-tenant runtime behavior.
