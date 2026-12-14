"""Milestone 5 tests: Evidence Graph provenance, CTE traversal, filtering, review, & RLS."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.services.investigations import (
    extract_candidate_suppliers_from_sources,
    sync_nhtsa_investigations_from_records,
)


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 5",
)
def test_m5_evidence_graph_provenance_cte_traversal_filters_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m5_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    app_engine = create_engine(settings.database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"m5.alpha.{suffix}@test-tenant.local"
    eng_email = f"m5.eng.{suffix}@test-tenant.local"
    mgr_email = f"m5.mgr.{suffix}@test-tenant.local"
    beta_email = f"m5.beta.{suffix}@test-tenant.local"
    beta_eng_email = f"m5.beta.eng.{suffix}@test-tenant.local"
    pw = "M5TestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, mgr_email, beta_email, beta_eng_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "M5 Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "M5 Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={"name": f"M5 Alpha {suffix}", "slug": f"m5-a-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={"name": f"M5 Beta {suffix}", "slug": f"m5-b-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_b_id)

        for email, name, role in (
            (eng_email, "M5 Engineer", Role.QUALITY_ENGINEER.value),
            (mgr_email, "M5 Manager", Role.QUALITY_MANAGER.value),
        ):
            assert (
                client.post(
                    "/api/v1/members",
                    headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                    json={"email": email, "full_name": name, "password": pw, "role": role},
                ).status_code
                == 201
            )
        assert (
            client.post(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
                json={
                    "email": beta_eng_email,
                    "full_name": "M5 Beta Engineer",
                    "password": pw,
                    "role": Role.QUALITY_ENGINEER.value,
                },
            ).status_code
            == 201
        )

        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]
        mgr_tok = client.post(
            "/api/v1/auth/login", json={"email": mgr_email, "password": pw}
        ).json()["access_token"]
        beta_eng_tok = client.post(
            "/api/v1/auth/login", json={"email": beta_eng_email, "password": pw}
        ).json()["access_token"]

        # Upload & inspect genuine Part 573 PDF for 23V236000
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
        pdf_batch_id = up_pdf.json()["batch"]["id"]
        assert (
            client.post(
                f"/api/v1/import-batches/{pdf_batch_id}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        # Onboard genuine NHTSA recall patterns: SUPERSEDES, RELATED_TO, SUPPLIED BY, 23V236000
        rcl_tsv = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tNOTES\n"
            b"149001\t23V236000\tKIA AMERICA, INC.\tSTRUCTURE:BODY:DOOR\t83870-R0004\t"
            b"20210104\t20230222\t"
            b"DEALERS WILL UPDATE POWER SLIDING DOOR CONTROL MODULE SOFTWARE.\t"
            b"POWER SLIDING DOOR AUTO-REVERSE FEATURE MAY NOT ACTIVATE.\t"
            b"KIA CAMPAIGN SC266.\n"
            b"10001\t10E057000\tARVINMERITOR, INC\tSERVICE BRAKES\tC11AA-OLD\t"
            b"20100101\t20101001\tINSPECT REAR AXLE TIE RODS.\t"
            b"REAR AXLE TIE ROD CLAMP HARDWARE.\t"
            b"PRIOR CAMPAIGN 10E057000.\n"
            b"10002\t11E015000\tMERITOR, INC\tSERVICE BRAKES\tC11AA-NEW\t"
            b"20101002\t20110301\tREPLACE REAR AXLE TIE ROD CLAMPS.\t"
            b"REAR AXLE TIE ROD EXPANSION.\t"
            b"THIS RECALL CAMPAIGN IS AN EXPANSION OF A PREVIOUS CAMPAIGN, 10E-057.\n"
            b"10003\t10V340000\tDAIMLER TRUCKS NORTH AMERICA\tSTEERING\tDT-10V340\t"
            b"20090601\t20100601\tINSPECT STEERING GEAR BOX.\t"
            b"STEERING GEAR MOUNTING BOLTS.\t"
            b"INITIAL CAMPAIGN 10V340000.\n"
            b"10004\t11V359000\tDAIMLER TRUCKS NORTH AMERICA\tSTEERING\tDT-11V359\t"
            b"20100701\t20110501\tINSPECT STEERING DRAG LINK.\t"
            b"STEERING DRAG LINK HARDWARE.\t"
            b"THIS RECALL IS ASSOCIATED WITH A PREVIOUS RECALL, CAMPAIGN NUMBER 10V-340.\n"
            b"82058\t10V090000\tNAVISTAR, INC.\tSEATS\tS3B/S3C\t"
            b"20080723\t20100112\t"
            b"DEALERS WILL INSPECT AND REPLACE THE RECLINER MECHANISM.\t"
            b"SCHOOL BUSES EQUIPPED WITH S3B/S3C DRIVER SEATS SUPPLIED BY AMERICAN SEATING. "
            b"THE LOCKING PAWL MAY FAIL TO ENGAGE.\tCAMPAIGN 10V090000.\n"
        )
        _import_tsv(
            client,
            alpha_tok,
            org_a_id,
            "m5_rcl.tsv",
            rcl_tsv,
            [
                ("RECORD_ID", "source_record_id"),
                ("CAMPNO", "campaign_number"),
                ("MFGNAME", "manufacturer_name"),
                ("COMPNAME", "component_name"),
                ("MFR_COMP_PTNO", "part_number_raw"),
                ("BGMAN", "mfg_begin_date"),
                ("ENDMAN", "mfg_end_date"),
                ("CORRECTIVE_ACTION", "recall_remedy_text"),
                ("DESC_DEFECT", "defect_description"),
                ("NOTES", "notes"),
            ],
            f"m5-rcl-{suffix}",
        )

        # Import genuine NHTSA investigation tuple PE22004 -> CAMPNO 23V236000
        inv_tsv = (
            b"NHTSA_ACTION_NUMBER\tMAKE\tMODEL\tYEAR\tCOMPNAME\tMFR_NAME\tODATE\tCDATE\t"
            b"CAMPNO\tSUBJECT\tSUMMARY\n"
            b"PE22004\tKIA\tCARNIVAL\t2022\tSTRUCTURE:BODY:DOOR\tKia America, Inc.\t"
            b"20220410\t20230613\t23V236000\tPower Sliding Door Auto Reverse Failure\t"
            b"ODI opened PE22-004 after complaints alleging PSD auto-reverse failed.\n"
        )
        _import_tsv(
            client,
            alpha_tok,
            org_a_id,
            "m5_inv.tsv",
            inv_tsv,
            [
                ("NHTSA_ACTION_NUMBER", "investigation_number"),
                ("CAMPNO", "campaign_number"),
                ("MFR_NAME", "manufacturer_name"),
                ("COMPNAME", "component_name"),
                ("ODATE", "opened_date"),
                ("SUBJECT", "notes"),
                ("SUMMARY", "defect_description"),
            ],
            f"m5-inv-{suffix}",
        )

        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_a_id))
            sync_nhtsa_investigations_from_records(db, organization_id=uuid.UUID(org_a_id))
            extract_candidate_suppliers_from_sources(db, organization_id=uuid.UUID(org_a_id))
            db.commit()

        # Verify PE22004 grouped by NHTSA_ACTION_NUMBER & confirm root cause for CONFIRMED_AS
        invs_list = client.get(
            "/api/v1/investigations?q=PE22004",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()["items"]
        assert len(invs_list) == 1
        pe22004_id = invs_list[0]["id"]
        assert invs_list[0]["external_reference"] == "PE22004"

        hyp = client.post(
            f"/api/v1/investigations/{pe22004_id}/hypotheses",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "description": "PSD controller closing force threshold calibration fault.",
                "evidence_summary": "Matched PE22004 / 23V236000 narrative.",
                "confidence": "high",
            },
        ).json()["hypotheses"][0]
        assert (
            client.post(
                f"/api/v1/investigations/{pe22004_id}/hypotheses/{hyp['id']}/approve",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
                json={"decision": "confirmed", "review_notes": "Verified against Part 573 filing."},
            ).status_code
            == 200
        )

        # 1. Engineer blocked from graph rebuild (403); Manager succeeds & repeat is idempotent
        assert (
            client.post(
                "/api/v1/graph/rebuild",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        reb1 = client.post(
            "/api/v1/graph/rebuild",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
        )
        assert reb1.status_code == 200
        assert reb1.json()["edges_created"] > 0

        reb2 = client.post(
            "/api/v1/graph/rebuild",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert reb2.status_code == 200
        assert reb2.json()["edges_created"] == 0

        # 2. Traverse PE22004 depth=2 via bounded recursive CTE
        g_pe = client.get(
            f"/api/v1/graph/investigation/{pe22004_id}?depth=2&max_nodes=40",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert g_pe.status_code == 200
        body_pe = g_pe.json()
        assert body_pe["anchor"]["label"] == "PE22004"

        edge_triples = {
            (e["source_label"], e["relationship_type"], e["target_label"]): e
            for e in body_pe["edges"]
        }
        assert ("PE22004", "INVESTIGATION_HAS_CAMPAIGN", "23V236000") in edge_triples
        inv_camp_edge = edge_triples[("PE22004", "INVESTIGATION_HAS_CAMPAIGN", "23V236000")]
        assert inv_camp_edge["verification_status"] == "structurally_linked_not_causal"
        assert inv_camp_edge["is_causal"] is False

        assert (
            "23V236000",
            "SUPPORTED_BY",
            "23V236000_RCLRPT-23V236-7712.PDF",
        ) in edge_triples
        assert (
            edge_triples[("23V236000", "SUPPORTED_BY", "23V236000_RCLRPT-23V236-7712.PDF")][
                "verification_status"
            ]
            == "official_source_document_link"
        )
        assert ("23V236000", "AFFECTS_PART", "83870-R0004") in edge_triples
        assert "CONFIRMED_AS" in body_pe["edge_counts_by_type"]
        confirmed_edge = next(
            e for e in body_pe["edges"] if e["relationship_type"] == "CONFIRMED_AS"
        )
        assert confirmed_edge["is_causal"] is True
        assert str(confirmed_edge["source_url_or_file"]).startswith("audit_event:")
        assert confirmed_edge["reviewed_by"] is not None
        assert confirmed_edge["reviewed_at"] is not None

        # Engineer cannot bypass Manager root-cause approval via /graph/edges/{id}/confirm
        assert (
            client.post(
                f"/api/v1/graph/edges/{confirmed_edge['id']}/confirm",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={"decision": "human_confirmed"},
            ).status_code
            == 403
        )

        # Depth > 2 must be rejected (bounded <= 2)
        assert (
            client.get(
                f"/api/v1/graph/investigation/{pe22004_id}?depth=3",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 422
        )

        # 3. Verify SUPERSEDES vs RELATED_TO distinction across campaigns
        anchors = client.get(
            "/api/v1/graph/anchors",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()["anchors"]
        camp_11e = next(
            a
            for a in anchors
            if a["entity_type"] == "recall_campaign" and a["label"] == "11E015000"
        )
        g_11e = client.get(
            f"/api/v1/graph/recall_campaign/{camp_11e['entity_id']}?depth=1&relationship_types=SUPERSEDES",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert len(g_11e["edges"]) == 1
        assert g_11e["edges"][0]["source_label"] == "11E015000"
        assert g_11e["edges"][0]["target_label"] == "10E057000"
        assert g_11e["edges"][0]["relationship_type"] == "SUPERSEDES"
        assert g_11e["edges"][0]["is_causal"] is False

        camp_11v = next(
            a
            for a in anchors
            if a["entity_type"] == "recall_campaign" and a["label"] == "11V359000"
        )
        g_11v = client.get(
            f"/api/v1/graph/recall_campaign/{camp_11v['entity_id']}?depth=1&relationship_types=RELATED_TO",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert len(g_11v["edges"]) == 1
        assert g_11v["edges"][0]["target_label"] == "10V340000"
        assert g_11v["edges"][0]["relationship_type"] == "RELATED_TO"

        # 4. Candidate supplier SUPPLIES edge filtering & confirmation
        sup_anchor = next(
            a
            for a in anchors
            if a["entity_type"] == "supplier" and a["label"] == "AMERICAN SEATING"
        )
        g_sup_excl = client.get(
            f"/api/v1/graph/supplier/{sup_anchor['entity_id']}?depth=1&include_candidates=false",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert g_sup_excl["edges"] == []

        g_sup_incl = client.get(
            f"/api/v1/graph/supplier/{sup_anchor['entity_id']}?depth=1&include_candidates=true",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert len(g_sup_incl["edges"]) == 1
        sup_edge = g_sup_incl["edges"][0]
        assert sup_edge["relationship_type"] == "SUPPLIES"
        assert sup_edge["verification_status"] == "candidate"

        assert (
            client.post(
                f"/api/v1/graph/edges/{sup_edge['id']}/confirm",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"decision": "human_confirmed"},
            ).status_code
            == 403
        )
        conf_edge = client.post(
            f"/api/v1/graph/edges/{sup_edge['id']}/confirm",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "decision": "human_confirmed",
                "review_notes": "Confirmed SUPPLIED BY wording in 10V090000.",
            },
        )
        assert conf_edge.status_code == 200
        assert conf_edge.json()["verification_status"] == "human_confirmed"
        assert conf_edge.json()["human_reviewed"] is True

        # 5. Cross-tenant isolation & PostgreSQL FORCE RLS on graph_edges
        assert (
            client.get(
                f"/api/v1/graph/investigation/{pe22004_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/graph/edges/{sup_edge['id']}/confirm",
                headers={"Authorization": f"Bearer {beta_eng_tok}", "X-Organization-Id": org_b_id},
                json={"decision": "rejected"},
            ).status_code
            == 404
        )

        with app_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_b_id},
            )
            assert conn.execute(text("SELECT count(*) FROM graph_edges")).scalar_one() == 0
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": oid},
                )
                for tbl in (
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
    col_mappings: list[tuple[str, str]],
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
    mapped_dict = dict(col_mappings)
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
