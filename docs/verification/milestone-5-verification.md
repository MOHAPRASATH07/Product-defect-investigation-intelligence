# Milestone 5 Verification Log

**Scope:** Provenance-Backed Evidence Graph (`graph_edges`), Explicit Verification Rules & Causal Distinctions, Bounded Recursive CTE Traversal API, Candidate Graph Edge Review, and `Screen 13` Evidence Graph Explorer (strictly before Hybrid Retrieval Benchmarks / Ollama RAG).

**Status:** Passed (Alembic revision `0008_m5_evidence_graph` applied; `onboard_curated_nhtsa.py` materialized `240` verified/candidate graph edges across `public-nhtsa-demo` idempotently; Ruff clean; `17/17` live Pytest tests passing with `0` skipped; frontend `tsc -b && vite build` clean; live HTTP `uvicorn` verification passed).

---

## 1. Delivered Components (Milestone 5)

- **Graph Schema & `FORCE ROW LEVEL SECURITY` ([0008_m5_evidence_graph.py](file:///e:/project/Intern/backend/migrations/versions/0008_m5_evidence_graph.py), [graph.py](file:///e:/project/Intern/backend/app/models/graph.py))**
  - Added tenant-scoped `graph_edges` table under PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` (`graph_edges_tenant_isolation`), preserving `source_field`, `source_url_or_file`, `verification_status` (`structurally_linked_not_causal`, `official_source_document_link`, `human_confirmed`, `candidate`), `verification_rule`, `is_causal`, `human_reviewed`, `reviewed_by`, `reviewed_at`, `evidence_excerpt`, and `provenance_id`, with unique constraint `uq_graph_edges_org_triple`.
- **NHTSA Action ID Grouping & Graph Builder ([services/investigations.py](file:///e:/project/Intern/backend/app/services/investigations.py), [services/graph.py](file:///e:/project/Intern/backend/app/services/graph.py), [api/v1/graph.py](file:///e:/project/Intern/backend/app/api/v1/graph.py), [schemas/graph.py](file:///e:/project/Intern/backend/app/schemas/graph.py), [main.py](file:///e:/project/Intern/backend/app/main.py))**
  - Updated [`sync_nhtsa_investigations_from_records`](file:///e:/project/Intern/backend/app/services/investigations.py#L183) to group NHTSA investigations cleanly by `NHTSA_ACTION_NUMBER` (`PE22004`, `RQ22003`, `RQ22004`, `PE22001`, `PE21019`, `PE22006`, `PE23001`, `AQ08001`).
  - [`rebuild_organization_graph`](file:///e:/project/Intern/backend/app/services/graph.py#L148): Deterministically and idempotently materializes `INVESTIGATION_HAS_CAMPAIGN` (`is_causal=false`), `HAS_INCIDENT`, `HAS_RECALL_REMEDY`, `SUPPORTED_BY` (SHA-256 linked Part 573 PDFs), `SUPERSEDES` (e.g. `11E015000` -> `10E057000` from explicit recall expansion text), `RELATED_TO` (distinct non-causal recall associations), `MANUFACTURES`, `AFFECTS_COMPONENT`, `AFFECTS_PART`, `SUPPLIES` (strictly `candidate` until confirmed from explicit `SUPPLIED BY` text), `HAS_HYPOTHESIS` vs. `CONFIRMED_AS` (`is_causal=true` strictly when manager-confirmed), `ADDRESSES`, `VERIFIED_BY`, and `RECURRED_AS`.
  - [`get_graph_neighborhood`](file:///e:/project/Intern/backend/app/services/graph.py#L909) (`GET /api/v1/graph/{entity_type}/{entity_id}`): Bounded PostgreSQL `WITH RECURSIVE` CTE traversal (`depth <= 2`, `max_nodes <= 80`, cycle prevention via visited path array, relationship-type & `include_candidates` filters).
  - [`list_graph_anchors`](file:///e:/project/Intern/backend/app/services/graph.py#L1120) (`GET /api/v1/graph/anchors`), `POST /api/v1/graph/rebuild` (`Role.ORG_ADMIN`, `Role.QUALITY_MANAGER`), and [`confirm_graph_edge`](file:///e:/project/Intern/backend/app/services/graph.py#L1208) (`POST /api/v1/graph/edges/{edge_id}/confirm` for `Role.QUALITY_ENGINEER`, `Role.QUALITY_MANAGER`).
- **Frontend `Screen 13` ([EvidenceGraphPage.tsx](file:///e:/project/Intern/frontend/src/features/graph/EvidenceGraphPage.tsx), [types/api.ts](file:///e:/project/Intern/frontend/src/types/api.ts), [services/api.ts](file:///e:/project/Intern/frontend/src/services/api.ts), [App.tsx](file:///e:/project/Intern/frontend/src/App.tsx))**
  - Added **Evidence Graph** primary nav view with anchor dropdown, hop depth selector (`1 hop` / `2 hops`), relationship type toggles, `include_candidates` filter, interactive SVG hop-ring graph, accessible provenance edge table, inline Part 573 PDF previewer, pivot navigation, and candidate edge confirmation/rejection controls.

---

## 2. Commands Executed & Observed Results

### A. Migration & Curated NHTSA Graph Materialization (Idempotent)

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\onboard_curated_nhtsa.py
```

Observed results:
- `alembic upgrade head`: upgraded `0007_m4_8d_suppliers -> 0008_m5_evidence_graph`.
- `onboard_curated_nhtsa.py`: materialized `240` graph edges across `public-nhtsa-demo` (`HAS_INCIDENT: 139`, `AFFECTS_COMPONENT: 24`, `SUPPORTED_BY: 18`, `MANUFACTURES: 17`, `AFFECTS_PART: 16`, `HAS_RECALL_REMEDY: 14`, `INVESTIGATION_HAS_CAMPAIGN: 9`, `SUPPLIES: 2`, `SUPERSEDES: 1`). Repeated execution created `0` new edges (`edges_created: 0`, `total_edges: 240`).

### B. Ruff Lint & Full Live Pytest Suite

```powershell
cd e:\project\Intern\backend
.\.venv\Scripts\ruff.exe check app tests scripts
$env:SQIP_RUN_LIVE_DB_TESTS="1"
.\.venv\Scripts\pytest.exe -v
```

Observed results:
- Ruff: `All checks passed!`
- Pytest: **`17 passed, 1 warning in 73.02s`** (`0` failed, `0` skipped), including [test_evidence_graph_and_rls.py](file:///e:/project/Intern/backend/tests/test_evidence_graph_and_rls.py) verifying idempotent graph rebuilds (`403` for engineer), bounded recursive CTE traversal (`depth=3` rejected `422`), `PE22004 -> 23V236000` (`structurally_linked_not_causal`, `is_causal=False`), `SUPPORTED_BY` SHA-256 PDF link, `11E015000 -> SUPERSEDES -> 10E057000`, `11V359000 -> RELATED_TO -> 10V340000`, `CONFIRMED_AS` causal root cause link, `include_candidates=false` filtering & engineer confirmation of candidate supplier `AMERICAN SEATING`, cross-tenant `404` isolation, and PostgreSQL `FORCE ROW LEVEL SECURITY` (`0` rows returned for `org_b` under `sqip_app`).

### C. Frontend Production Build

```powershell
cd e:\project\Intern\frontend
npm.cmd run build
```

Observed results:
- `tsc -b && vite build` exited `0` (`41 modules transformed`, `dist/assets/index-DVsiFh3j.js 310.80 kB`, built in `5.75s`).

### D. Live HTTP Verification (`uvicorn` against `public-nhtsa-demo` & `test-org-beta`)

- `GET /api/v1/health`: `database_connected=true`, `database_role="sqip_app"`, `pgvector_version="1.0.0"`, `alembic_revision="0008_m5_evidence_graph"`.
- `GET /api/v1/graph/anchors` (`alpha.engineer` in `public-nhtsa-demo`): `total_edges=240`.
- `GET /api/v1/graph/investigation/{PE22004_id}?depth=2&max_nodes=40`: returned `12` nodes and `11` edges (`HAS_INCIDENT: 2`, `INVESTIGATION_HAS_CAMPAIGN: 1`, `AFFECTS_COMPONENT: 1`, `AFFECTS_PART: 3`, `HAS_RECALL_REMEDY: 1`, `MANUFACTURES: 1`, `SUPPORTED_BY: 2`).
- `GET /api/v1/graph/recall_campaign/{11E015000_id}?depth=1&relationship_types=SUPERSEDES`: returned `[('11E015000', 'SUPERSEDES', '10E057000', False)]`.
- RBAC & Cross-Tenant Isolation: `POST /api/v1/graph/rebuild` returned `403` for `alpha.engineer`; `beta.admin` received `403` using `public-nhtsa-demo` header and `404` using `test-org-beta` header targeting `PE22004`.

---

## 3. Next Milestone (Not Started Yet)

- **Milestone 6 / 7:** Hybrid Retrieval (`BM25` + dense `pgvector` embeddings + `RRF` fusion + reranking + `ColBERT` ablation benchmark on manually reviewed NHTSA ground truth) and Evidence-Grounded RAG with **Ollama** (`Screen 14`).
