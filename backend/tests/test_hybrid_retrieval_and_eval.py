"""Milestone 6 tests: Hybrid Retrieval (E1-E6), Indexing, Benchmarks, & FORCE RLS."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.main import app
from app.services.providers import get_embedding_provider, get_reranker_provider


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 6",
)
def test_m6_hybrid_retrieval_graph_expansion_rerank_eval_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m6_storage"))
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "reranker_provider", "overlap")
    get_embedding_provider.cache_clear()
    get_reranker_provider.cache_clear()

    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    app_engine = create_engine(settings.database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"m6.alpha.{suffix}@test-tenant.local"
    eng_email = f"m6.eng.{suffix}@test-tenant.local"
    mgr_email = f"m6.mgr.{suffix}@test-tenant.local"
    beta_email = f"m6.beta.{suffix}@test-tenant.local"
    pw = "M6TestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, mgr_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "M6 Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "M6 Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={"name": f"M6 Alpha {suffix}", "slug": f"m6-a-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={"name": f"M6 Beta {suffix}", "slug": f"m6-b-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_b_id)

        for email, name, role in (
            (eng_email, "M6 Engineer", Role.QUALITY_ENGINEER.value),
            (mgr_email, "M6 Manager", Role.QUALITY_MANAGER.value),
        ):
            assert (
                client.post(
                    "/api/v1/members",
                    headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                    json={"email": email, "full_name": name, "password": pw, "role": role},
                ).status_code
                == 201
            )

        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]
        mgr_tok = client.post(
            "/api/v1/auth/login", json={"email": mgr_email, "password": pw}
        ).json()["access_token"]

        # 1. Upload & inspect genuine Part 573 PDF for 23V236000 + curated recall TSV
        real_pdf = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "public_sources"
            / "nhtsa"
            / "pdfs"
            / "23V236000_RCLRPT-23V236-7712.PDF"
        )
        assert real_pdf.exists()
        up_pdf = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": (real_pdf.name, real_pdf.read_bytes(), "application/pdf")},
        )
        assert up_pdf.status_code == 201
        assert (
            client.post(
                f"/api/v1/import-batches/{up_pdf.json()['batch']['id']}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        rcl_tsv = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tNOTES\n"
            b"149001\t23V236000\tKIA AMERICA, INC.\tSTRUCTURE:BODY:DOOR\t83870-R0004\t"
            b"20210104\t20230222\t"
            b"DEALERS WILL UPDATE POWER SLIDING DOOR CONTROL MODULE SOFTWARE.\t"
            b"POWER SLIDING DOOR AUTO-REVERSE FEATURE MAY NOT ACTIVATE.\tSC266\n"
            b"10001\t10E057000\tARVINMERITOR, INC\tSERVICE BRAKES\tC11AA-OLD\t"
            b"20100101\t20101001\tINSPECT REAR AXLE TIE RODS.\t"
            b"REAR AXLE TIE ROD CLAMP HARDWARE.\tPRIOR CAMPAIGN 10E057000.\n"
            b"10002\t11E015000\tMERITOR, INC\tSERVICE BRAKES\tC11AA-NEW\t"
            b"20101002\t20110301\tREPLACE REAR AXLE TIE ROD CLAMPS. "
            b"THIS RECALL CAMPAIGN IS AN EXPANSION OF A PREVIOUS CAMPAIGN, 10E-057.\t"
            b"REAR AXLE TIE ROD EXPANSION.\tC11AA\n"
            b"247292\t23V162000\tFORD MOTOR COMPANY\tSERVICE BRAKES\tDG9C-2078-A\t"
            b"20130101\t20180501\tDEALERS WILL REPLACE FRONT BRAKE JOUNCE HOSES.\t"
            b"FRONT BRAKE HOSE MAY RUPTURE AND LEAK BRAKE FLUID.\t23S12\n"
        )
        _import_tsv(
            client,
            alpha_tok,
            org_a_id,
            "m6_rcl.tsv",
            rcl_tsv,
            {
                "RECORD_ID": "source_record_id",
                "CAMPNO": "campaign_number",
                "MFGNAME": "manufacturer_name",
                "COMPNAME": "component_name",
                "MFR_COMP_PTNO": "part_number_raw",
                "BGMAN": "mfg_begin_date",
                "ENDMAN": "mfg_end_date",
                "CORRECTIVE_ACTION": "recall_remedy_text",
                "DESC_DEFECT": "defect_description",
                "NOTES": "notes",
            },
            f"m6-rcl-{suffix}",
        )

        # Build graph edges & index corpus idempotently
        assert (
            client.post(
                "/api/v1/graph/rebuild",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/search/index",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        idx1 = client.post(
            "/api/v1/search/index",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
        )
        assert idx1.status_code == 200
        idx1_json = idx1.json()
        assert idx1_json["total_evidence_items"] > 0
        assert idx1_json["embeddings_created"] == idx1_json["total_chunks"]

        idx2 = client.post(
            "/api/v1/search/index",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert idx2.status_code == 200
        assert idx2.json()["evidence_items_created"] == 0
        assert idx2.json()["embeddings_created"] == 0

        # 2. Verify E1-E6 search modes + filters + graph expansion paths
        r_exact = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "DG9C-2078-A", "mode": "exact", "top_k": 5},
        )
        assert r_exact.status_code == 200
        assert any(it["part_number"] == "DG9C-2078-A" for it in r_exact.json()["results"])

        r_kw = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "brake fluid leak jounce hose", "mode": "keyword", "top_k": 5},
        )
        assert r_kw.status_code == 200
        assert any(it["campno"] == "23V162000" for it in r_kw.json()["results"])

        r_dense = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "sliding door auto reverse", "mode": "dense", "top_k": 5},
        )
        assert r_dense.status_code == 200
        assert len(r_dense.json()["results"]) > 0

        r_graph = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "11E015000", "mode": "hybrid_graph", "top_k": 10},
        )
        assert r_graph.status_code == 200
        campnos = {it["campno"] for it in r_graph.json()["results"]}
        assert "11E015000" in campnos
        assert "10E057000" in campnos  # Recovered via SUPERSEDES graph expansion!

        r_rerank = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "query": "23V236000 sliding door",
                "mode": "hybrid_graph_rerank",
                "top_k": 5,
                "filters": {"campno": "23V236000"},
            },
        )
        assert r_rerank.status_code == 200
        assert all(
            it["campno"] == "23V236000" for it in r_rerank.json()["results"]
        )

        # 3. Benchmark runner E1-E6 persists metrics under RLS
        bench = client.post(
            "/api/v1/evaluations/run",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={"split": "held_out_test", "top_k": 5, "include_colbert": False},
        )
        assert bench.status_code == 200
        codes = [r["experiment_code"] for r in bench.json()]
        assert codes == ["E1", "E2", "E3", "E4", "E5", "E6"]

        dash = client.get(
            "/api/v1/evaluations",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert dash.status_code == 200
        assert dash.json()["total_runs"] == 6
        assert dash.json()["corpus_stats"]["evidence_items"] == idx1_json["total_evidence_items"]

        # 4. Cross-tenant isolation & PostgreSQL FORCE RLS on all 4 M6 tables
        b_search = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            json={"query": "23V236000", "mode": "hybrid_graph_rerank", "top_k": 10},
        )
        assert b_search.status_code == 200
        assert b_search.json()["results"] == []

        b_eval = client.get(
            "/api/v1/evaluations",
            headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
        )
        assert b_eval.status_code == 200
        assert b_eval.json()["total_runs"] == 0

        with app_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_b_id},
            )
            for tbl in (
                "evidence_items",
                "document_chunks",
                "document_embeddings",
                "retrieval_evaluations",
            ):
                assert conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one() == 0
    finally:
        get_embedding_provider.cache_clear()
        get_reranker_provider.cache_clear()
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": oid},
                )
                for tbl in (
                    "retrieval_evaluations",
                    "document_embeddings",
                    "document_chunks",
                    "evidence_items",
                    "graph_edges",
                    "recurrence_events",
                    "verifications",
                    "corrective_actions",
                    "root_cause_hypotheses",
                    "investigation_records",
                    "investigations",
                    "suppliers",
                    "quality_records",
                    "recall_remedies",
                    "recall_campaigns",
                    "parts",
                    "components",
                    "manufacturers",
                    "source_provenance",
                    "validation_issues",
                    "document_pages",
                    "import_files",
                    "processing_jobs",
                    "import_batches",
                    "mapping_templates",
                    "documents",
                    "audit_events",
                    "memberships",
                ):
                    conn.execute(
                        text(f"DELETE FROM {tbl} WHERE organization_id = :oid"),
                        {"oid": oid},
                    )
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
        app_engine.dispose()


def _import_tsv(
    client: TestClient,
    token: str,
    org_id: str,
    filename: str,
    payload: bytes,
    mapped_dict: dict[str, str],
    idem_key: str,
) -> None:
    up = client.post(
        "/api/v1/uploads",
        headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        data={"source_domain": "nhtsa"},
        files={"file": (filename, payload, "text/tab-separated-values")},
    )
    assert up.status_code == 201
    batch_id = up.json()["batch"]["id"]
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/inspect",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        ).status_code
        == 200
    )
    headers = payload.decode("utf-8").splitlines()[0].split("\t")
    cols = [
        {
            "source_column": src,
            "action": "map" if src in mapped_dict else "ignore",
            "canonical_field": mapped_dict.get(src),
            "ignore_reason": None if src in mapped_dict else "Preserved in raw_payload",
            "confirmed_by_human": True,
        }
        for src in headers
    ]
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/mapping",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
            json={"preserve_unmapped_in_raw_payload": True, "columns": cols},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/validate",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/approve",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Organization-Id": org_id,
                "Idempotency-Key": idem_key,
            },
            json={"acknowledge_warnings": True, "exclude_error_rows": True},
        ).status_code
        == 200
    )
