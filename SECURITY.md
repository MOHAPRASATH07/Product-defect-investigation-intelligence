# Security Architecture & Reporting

## 1. Multi-Tenant Data Isolation (`FORCE ROW LEVEL SECURITY`)
- **Two-Role PostgreSQL Split:** `sqip_migrator` owns schema objects and runs Alembic migrations (`backend/migrations/`). The FastAPI application runs strictly as `sqip_app` (`NOSUPERUSER NOBYPASSRLS`).
- **Transaction-Local Tenant Context:** Every workspace-scoped request validates active membership against PostgreSQL (`backend/app/api/deps.py`) before executing `SET LOCAL app.current_organization_id` (`backend/app/db/session.py`). Connection check-in enforces `RESET ALL; rollback()` to prevent pooled GUC leakage.

## 2. Authentication, Secrets & Upload Defense
- **Fail-Closed Non-Development Config (`backend/app/core/config.py`):** Outside `development`/`dev`/`test`, startup fails closed if `JWT_SECRET_KEY` (< 32 chars or placeholder), `DATABASE_URL`, or `MIGRATOR_DATABASE_URL` contain placeholder credentials or if runtime `DATABASE_URL` connects as `sqip_migrator`/`postgres`.
- **Auth Rate Limiting (`backend/app/core/rate_limit.py`, `backend/app/api/v1/auth.py`):** Sliding-window `HTTP 429` + `Retry-After` throttling protects `/api/v1/auth/login` and `/api/v1/auth/register` keyed on direct peer `request.client.host`.
- **Untrusted File Uploads (`backend/app/services/uploads.py`):** Magic-byte inspection, ZIP decompression caps, PDF page limits, private tenant-scoped storage paths, and SHA-256 checksums.

## 3. AI Guardrails
- **Prompt-Injection & Causal Safety (`backend/app/services/assistant.py`):** Source records are treated strictly as untrusted data. All LLM JSON outputs are externally verified against `[EV-xxxx]` codes in the retrieved drawer, identifier membership, lexical overlap, and subject-predicate-object directionality against human-confirmed `CONFIRMED_AS` provenance.

## 4. Reporting a Vulnerability
Do not open a public GitHub issue with exploit details or credentials. Contact the repository maintainer privately via GitHub security advisories or direct repository contact and allow time for remediation before disclosure.
