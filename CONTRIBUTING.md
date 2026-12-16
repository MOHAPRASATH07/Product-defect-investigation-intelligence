# Contributing to SQIP

Thank you for your interest in the Product Defect Investigation Intelligence Platform (SQIP).

## Core Policy: Zero Synthetic Business Data
- Never fabricate suppliers, factory nonconformance records, root causes, CAPA outcomes, or effectiveness verification records.
- Missing industrial fields in public demonstration records must remain `Unknown` or `Not Present in Source`.
- Test fixtures (`test_org_alpha`, `test_org_beta`, malformed row copies) must be explicitly labeled as test identities or controlled source copies and excluded from benchmark claims.

## Local Development Workflow
1. Copy `.env.example` to `.env` (never commit `.env`, database dumps, or raw NHTSA archives).
2. Start PostgreSQL 16 + `pgvector`: `docker compose up -d`
3. Run migrations: `cd backend && alembic upgrade head`
4. Verify all checks before submitting a PR:
   - Backend lint: `cd backend && ruff check app tests migrations scripts`
   - Backend full live suite (no skips): `cd backend && SQIP_RUN_LIVE_DB_TESTS=1 SQIP_REQUIRE_LIVE_DB_TESTS=1 pytest -v`
   - Frontend checks: `cd frontend && npm run typecheck && npm run test && npm run build`
   - Playwright E2E (with backend + frontend running): `cd frontend && npm run test:e2e`
