# Security and Multi-Tenant Isolation Specification

**Standard:** Defense-in-depth backend authorization, database-level Row-Level Security (`FORCE ROW LEVEL SECURITY`), private file storage, OWASP upload controls, and prompt-injection resilience.

---

## 1. Multi-Tenant Isolation Architecture

### 1.1 PostgreSQL Role Separation & `FORCE ROW LEVEL SECURITY`
Merely defining `NOBYPASSRLS` on a role is insufficient if that role owns tables or runs migrations. Therefore:
1. **`sqip_migrator` role:** Owns all application tables and executes Alembic schema migrations. Never used by the web application runtime.
2. **`sqip_app` role:** `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`. Owns **zero** protected tables. Used by FastAPI runtime requests.
3. **Policy Enforcement (`FORCE ROW LEVEL SECURITY`):** Every tenant-owned table enables `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` AND `ALTER TABLE ... FORCE ROW LEVEL SECURITY` with:
   ```sql
   USING (organization_id = current_setting('app.current_organization_id', true)::uuid)
   WITH CHECK (organization_id = current_setting('app.current_organization_id', true)::uuid)
   ```
4. **Transaction & Connection-Pool Safety:**
   - Never use session-level `SET app.current_organization_id` (which can leak across pooled connections).
   - FastAPI opens an explicit transaction per request after JWT + `memberships` verification, executes `SET LOCAL app.current_organization_id = :org_id` (scoped strictly to the current transaction), and pool checkout/checkin resets session state (`RESET ALL` on return).
   - If `app.current_organization_id` is unset or empty, `NULLIF(current_setting('app.current_organization_id', true), '')::uuid` returns `NULL`, causing all RLS policies to fail closed (`0` rows visible, writes rejected).

### 1.2 Mandatory Cross-Tenant Security Tests (Non-Negotiable)
Using two clearly labeled isolated test tenant identities (`test_org_alpha`, `test_org_beta`, `organizations.is_test_tenant = true`) populated only with genuine NHTSA records:
1. Org A cannot `SELECT`, `INSERT`, `UPDATE`, or `DELETE` Org B's rows across `quality_records`, `investigations`, `recall_campaigns`, `documents`, `graph_edges`, or `audit_events`.
2. Direct tenant-ID manipulation (e.g., `test_org_alpha` user supplying `test_org_beta`'s UUID in `X-Organization-Id`, query parameter, or JSON body) must fail safely (`403`/`404`).
3. Org A cannot retrieve Org B's chunks/embeddings through `pgvector` or FTS search.
4. Org A cannot traverse Org B's `graph_edges`.
5. Org A cannot download Org B's stored files via `/api/v1/documents/{id}/download` or path guessing.
6. Direct SQL query via `sqip_app` without `SET LOCAL app.current_organization_id` returns zero rows (`fail-closed`).

---

## 2. OWASP File Upload & Document Security

- **Allowlisted Extensions:** `.csv`, `.tsv`, `.xlsx`, `.pdf`, `.docx` only.
- **Content-Signature Verification:** Inspect magic bytes (`%PDF-`, ZIP PK signature for `.xlsx`/`.docx`, valid UTF-8/`cp1252` text structure for `.csv`/`.tsv`)—never trust client filename or `Content-Type` header.
- **Size Caps:** Configurable max upload size (`100 MB` default per file).
- **Private Storage Path:** Stored outside web root at `storage/{organization_id}/{batch_id}/{generated_uuid}{ext}` with `SHA-256` recorded in `documents.sha256`. Downloads stream only through authenticated backend checks.
- **Sanitization:** Strip/escape HTML fragments (e.g., `<A HREF=...>` observed in NHTSA `NOTES`) before rendering in React; never use `dangerouslySetInnerHTML`.

---

## 3. AI & Prompt-Injection Security

- **Untrusted Input Rule:** All extracted PDF/DOCX/CSV text is wrapped as untrusted data (`<evidence_excerpt id="EV-...">`) and never concatenated into system instructions.
- **No Autonomous Writes:** The LLM assistant has read-only access to retrieved evidence; it cannot approve imports, confirm root causes, or modify CAPA/verification states.
- **Adversarial Testing:** Test uploading a genuine NHTSA record copy containing an injected instruction (labeled strictly as an adversarial security test input) to verify the assistant ignores the instruction and cites only verifiable facts.
- **Secrets & Rate Limits:** All JWT secrets, DB credentials, and optional external API keys live strictly in `.env` (gitignored); AI endpoints enforce per-user/per-org rate limits.
