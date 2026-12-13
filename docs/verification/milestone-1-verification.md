# Milestone 1 — Authentication, RBAC & Multi-Tenancy Verification Log

**Verified Date (Local):** 2026-12-13  
**Git Status at Verification:** Milestone 0 committed (`7ead3ce`); Milestone 1 changes remain uncommitted in working tree pending manual review & commit.  
**Honest Scope Note:** Passing these 5 test functions demonstrates that the specific tested authentication, RBAC, membership revocation, audit, and `FORCE ROW LEVEL SECURITY` cases behave as designed; it does not constitute proof that all possible security surfaces are immune without ongoing code review and manual testing.

---

## 1. Security Hardening & Bugs Fixed During Milestone 1

1. **Post-commit `db.refresh()` under `SET LOCAL` + `FORCE ROW LEVEL SECURITY`:**
   - Flush (`db.flush()`) and build Pydantic response snapshots inside the active transaction before `db.commit()`, rather than calling `db.refresh()` after commit when `SET LOCAL` has cleared.
2. **Idempotent seed script under `FORCE ROW LEVEL SECURITY` + Production Safety Guard:**
   - [`backend/scripts/seed_dev_tenants.py`](../../backend/scripts/seed_dev_tenants.py) binds `set_user_context` / `set_tenant_context` cleanly and refuses execution (`exit 1`) unless `APP_ENV` is `development` or `test`.
3. **RBAC Denial Auditing & Security Logging ([`backend/app/api/deps.py`](../../backend/app/api/deps.py)):**
   - `require_roles` records `authz.permission_denied` in tenant-scoped `audit_events` when an authenticated member attempts a privileged endpoint.
   - `get_current_user` and `get_org_context` emit `sqip.security` warnings on invalid/expired tokens, inactive accounts, and cross-tenant workspace attempts without leaking protected record data.
4. **Live Membership Revocation Check:**
   - `get_org_context` queries active `Membership` on every workspace-scoped request before setting `SET LOCAL app.current_organization_id`, so deactivating a member immediately blocks further workspace access (`403`) even with an unexpired JWT.

---

## 2. Executed Verification Commands & Results

| Check | Command | Observed Result |
| :--- | :--- | :--- |
| Alembic Migration | `alembic upgrade head` | Applied `0002_milestone1_auth_rbac_rls` (`users`, `memberships`, `workflow_templates`, `audit_events` + `FORCE ROW LEVEL SECURITY`) |
| Backend Lint | `ruff check app tests migrations scripts` | `All checks passed!` (`0` errors) |
| Backend Tests (Live PostgreSQL) | `SQIP_RUN_LIVE_DB_TESTS=1 pytest -v tests` | **5 passed, 0 skipped** (expired/malformed/wrong-signature/missing JWT -> `401`; RBAC `403` + `authz.permission_denied` audit; revoked membership with unexpired JWT -> `403` & removed from `/me`; cross-tenant header UUID spoofing -> `403`; direct `sqip_app` SQL `SELECT`/`UPDATE`/`DELETE` -> `0` rows & `INSERT` -> `InsufficientPrivilege`; unset GUC fail-closed -> `0` rows; seed idempotency) |
| Production Seed Guard | `APP_ENV=production python scripts/seed_dev_tenants.py` | Refused to run (`exit 1`) |
| Secret & Ignore Check | `git check-ignore -v .env backend\.venv frontend\node_modules data\public_sources\nhtsa\raw\FLAT_INV.zip` | All ignored cleanly by `.gitignore` |
| Frontend Build | `npm run build` (`tsc -b && vite build`) | Built cleanly (`31 modules`, `2.89s`) |

---

## 3. Pre-Milestone 2 Manual Checklist (User Verification Required)

- [ ] Inspect `git status --short` and `git diff` across all modified/untracked Milestone 1 files.
- [ ] Commit Milestone 1 locally and confirm with `git log -3 --oneline`.
- [ ] Manually verify Alpha/Beta login, role-restricted UI/API calls, expired/revoked access, and `.env` / `.gitignore` exclusions.
- [ ] Confirm Milestone 2 boundaries (organization-isolated private storage, magic-byte content checks, size/page/timeout bounds, untrusted document isolation, SHA-256 provenance) before starting Milestone 2.
