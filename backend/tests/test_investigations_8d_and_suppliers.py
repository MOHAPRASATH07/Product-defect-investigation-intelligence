"""Milestone 4 tests: 8D Investigations, RBAC Gates, CAPA Verification, Suppliers, & RLS."""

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
from app.services.investigations import extract_candidate_suppliers_from_sources


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 4",
)
def test_m4_8d_gates_capa_verification_candidate_suppliers_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m4_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    app_engine = create_engine(settings.database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"m4.alpha.{suffix}@test-tenant.local"
    eng_email = f"m4.eng.{suffix}@test-tenant.local"
    mgr_email = f"m4.mgr.{suffix}@test-tenant.local"
    beta_email = f"m4.beta.{suffix}@test-tenant.local"
    beta_eng_email = f"m4.beta.eng.{suffix}@test-tenant.local"
    pw = "M4TestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, mgr_email, beta_email, beta_eng_email]

    try:
        # 1. Register users & create two isolated test organizations
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "M4 Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "M4 Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"M4 Alpha {suffix}",
                "slug": f"m4-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"M4 Beta {suffix}",
                "slug": f"m4-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        for email, name, role in (
            (eng_email, "M4 Quality Engineer", Role.QUALITY_ENGINEER.value),
            (mgr_email, "M4 Quality Manager", Role.QUALITY_MANAGER.value),
        ):
            r_mem = client.post(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"email": email, "full_name": name, "password": pw, "role": role},
            )
            assert r_mem.status_code == 201

        assert (
            client.post(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
                json={
                    "email": beta_eng_email,
                    "full_name": "M4 Beta Engineer",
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

        # 2. Import genuine NHTSA Part 573 PDF (23V236000) & genuine recall/investigation TSV rows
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
        pdf_doc_id = up_pdf.json()["uploaded_file"]["document_id"]
        assert (
            client.post(
                f"/api/v1/import-batches/{pdf_batch_id}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        # Genuine NHTSA wording from curated recalls 10V090000 & 23V236000
        tsv_content = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tSOURCE_NOTE\n"
            b"82058\t10V090000\tNAVISTAR, INC.\tSEATS\tS3B/S3C\t"
            b"20080723\t20100112\t"
            b"DEALERS WILL INSPECT AND REPLACE THE RECLINER MECHANISM FREE OF CHARGE.\t"
            b"CERTAIN SCHOOL BUSES EQUIPPED WITH S3B/S3C DRIVER SEATS "
            b"SUPPLIED BY AMERICAN SEATING. THE LOCKING PAWL MAY FAIL TO ENGAGE.\t"
            b"NHTSA CAMPAIGN 10V090000\n"
            b"149001\t23V236000\tKIA AMERICA, INC.\tSTRUCTURE:BODY:DOOR\t83870-R0004\t"
            b"20210104\t20230222\t"
            b"DEALERS WILL UPDATE THE POWER SLIDING DOOR CONTROL MODULE SOFTWARE.\t"
            b"THE POWER SLIDING DOOR AUTO-REVERSE FEATURE MAY "
            b"NOT ACTIVATE IMMEDIATELY IN SOME CLOSING CONDITIONS.\t"
            b"REFERS TO PART 573 PDF\n"
        )

        up_tsv = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("m4_nhtsa_sample.tsv", tsv_content, "text/tab-separated-values")},
        )
        assert up_tsv.status_code == 201
        batch_id = up_tsv.json()["batch"]["id"]
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )
        cols = [
            {
                "source_column": "RECORD_ID",
                "action": "map",
                "canonical_field": "source_record_id",
                "confirmed_by_human": True,
            },
            {
                "source_column": "CAMPNO",
                "action": "map",
                "canonical_field": "campaign_number",
                "confirmed_by_human": True,
            },
            {
                "source_column": "MFGNAME",
                "action": "map",
                "canonical_field": "manufacturer_name",
                "confirmed_by_human": True,
            },
            {
                "source_column": "COMPNAME",
                "action": "map",
                "canonical_field": "component_name",
                "confirmed_by_human": True,
            },
            {
                "source_column": "MFR_COMP_PTNO",
                "action": "map",
                "canonical_field": "part_number_raw",
                "confirmed_by_human": True,
            },
            {
                "source_column": "BGMAN",
                "action": "map",
                "canonical_field": "mfg_begin_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "ENDMAN",
                "action": "map",
                "canonical_field": "mfg_end_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "CORRECTIVE_ACTION",
                "action": "map",
                "canonical_field": "recall_remedy_text",
                "confirmed_by_human": True,
            },
            {
                "source_column": "DESC_DEFECT",
                "action": "map",
                "canonical_field": "defect_description",
                "confirmed_by_human": True,
            },
            {
                "source_column": "SOURCE_NOTE",
                "action": "ignore",
                "ignore_reason": "Preserved in raw_payload",
                "confirmed_by_human": True,
            },
        ]
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/mapping",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"preserve_unmapped_in_raw_payload": True, "columns": cols},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/validate",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/approve",
                headers={
                    "Authorization": f"Bearer {alpha_tok}",
                    "X-Organization-Id": org_a_id,
                    "Idempotency-Key": f"m4-approve-{suffix}",
                },
                json={"acknowledge_warnings": True, "exclude_error_rows": True},
            ).status_code
            == 200
        )

        # Extract candidate suppliers from onboarded org_a records
        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_a_id))
            extracted = extract_candidate_suppliers_from_sources(
                db, organization_id=uuid.UUID(org_a_id)
            )
            assert any(s.name == "AMERICAN SEATING" for s in extracted)
            db.commit()

        # 3. Verify Candidate Suppliers Queue & RBAC confirmation
        assert (
            client.get(
                "/api/v1/suppliers/candidates",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        cands = client.get(
            "/api/v1/suppliers/candidates",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert cands.status_code == 200
        american_seating = next(c for c in cands.json() if c["name"] == "AMERICAN SEATING")
        assert american_seating["verification_status"] == "candidate"

        conf_resp = client.post(
            f"/api/v1/suppliers/candidates/{american_seating['id']}/confirm",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "decision": "verified",
                "review_notes": "Confirmed explicit SUPPLIED BY clause in 10V090000.",
            },
        )
        assert conf_resp.status_code == 200
        assert conf_resp.json()["verification_status"] == "verified"

        # 4. Lookup quality record & recall campaign for 23V236000 and create an 8D Investigation
        recs = client.get(
            "/api/v1/quality-records?q=23V236000",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()["items"]
        assert len(recs) == 1
        qr_23v = recs[0]["id"]
        rc_23v = client.get(
            f"/api/v1/quality-records/{qr_23v}",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()["recall_campaign"]["id"]

        inv_resp = client.post(
            "/api/v1/investigations",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "title": "8D Sliding Door Auto-Reverse Investigation (23V236000)",
                "problem_description": "Verify control module calibration per Part 573 filing.",
                "containment_notes": "Dealer stock hold until software reflash check.",
                "priority": "high",
                "recall_campaign_id": rc_23v,
                "quality_record_ids": [qr_23v],
            },
        )
        assert inv_resp.status_code == 201
        inv = inv_resp.json()
        inv_id = inv["id"]
        assert inv["current_stage"] == "D1"
        assert inv["recall_campaign"]["campno"] == "23V236000"
        assert inv["recall_remedy"] is not None
        assert len(inv["linked_documents"]) == 1

        # 5. Hypotheses always start unconfirmed; D4->D5 gate enforces Manager + confirmed cause
        hyp_resp = client.post(
            f"/api/v1/investigations/{inv_id}/hypotheses",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "description": "Control module software timeout threshold too high under load.",
                "evidence_summary": "Consistent with Part 573 RCLRPT-23V236-7712 narrative.",
                "supporting_document_id": pdf_doc_id,
                "confidence": "high",
            },
        )
        assert hyp_resp.status_code == 201
        hyp_id = hyp_resp.json()["hypotheses"][0]["id"]
        assert hyp_resp.json()["hypotheses"][0]["status"] == "hypothesis"

        # Engineer & Org Admin CANNOT approve hypothesis (403)
        for non_mgr_tok in (eng_tok, alpha_tok):
            assert (
                client.post(
                    f"/api/v1/investigations/{inv_id}/hypotheses/{hyp_id}/approve",
                    headers={
                        "Authorization": f"Bearer {non_mgr_tok}",
                        "X-Organization-Id": org_a_id,
                    },
                    json={"decision": "confirmed"},
                ).status_code
                == 403
            )

        # Engineer CAN advance D1 -> D4, but CANNOT advance D4 -> D5 (403)
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={"target_stage": "D4"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={"target_stage": "D5"},
            ).status_code
            == 403
        )

        # Quality Manager CANNOT advance D4 -> D5 BEFORE confirming a root cause (400)
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
                json={"target_stage": "D5"},
            ).status_code
            == 400
        )

        # Quality Manager confirms hypothesis -> advances D4 -> D5
        app_hyp = client.post(
            f"/api/v1/investigations/{inv_id}/hypotheses/{hyp_id}/approve",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={"decision": "confirmed", "review_notes": "Evidence verified against PDF."},
        )
        assert app_hyp.status_code == 200
        assert app_hyp.json()["hypotheses"][0]["status"] == "confirmed"

        d5 = client.post(
            f"/api/v1/investigations/{inv_id}/stage-transition",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={"target_stage": "D5"},
        )
        assert d5.status_code == 200
        assert d5.json()["current_stage"] == "D5"

        # 6. Internal CAPA creation & Screen 15 Effectiveness Verification Gate
        planned_act = client.post(
            f"/api/v1/investigations/{inv_id}/actions",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "root_cause_id": hyp_id,
                "action_type": "internal_capa",
                "description": "Audit line end-of-assembly door reversal checksheet.",
                "action_status": "planned",
            },
        )
        assert planned_act.status_code == 201
        assert (
            planned_act.json()["actions"][0]["implementation_status"]
            == "unknown_insufficient_evidence"
        )

        act_resp = client.post(
            f"/api/v1/investigations/{inv_id}/actions",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "root_cause_id": hyp_id,
                "action_type": "internal_capa",
                "description": "Deploy calibrated auto-reverse firmware revision to assembly line.",
                "action_status": "implemented",
            },
        )
        assert act_resp.status_code == 201
        act = act_resp.json()["actions"][1]
        act_id = act["id"]
        assert act["implementation_status"] == "implemented_awaiting_verification"

        # Engineer CANNOT verify CAPA effectiveness (403)
        assert (
            client.post(
                f"/api/v1/actions/{act_id}/verifications",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={
                    "method": "Bench force-reversal test",
                    "verification_status": "verified_effective",
                    "verification_result": "Passed 50 cycles",
                    "evidence_notes": "Bench log attached",
                },
            ).status_code
            == 403
        )

        # Manager CANNOT mark verified_effective without notes or evidence_document_id (400)
        assert (
            client.post(
                f"/api/v1/actions/{act_id}/verifications",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
                json={
                    "method": "Bench force-reversal test",
                    "verification_status": "verified_effective",
                    "verification_result": "Passed 50 cycles",
                },
            ).status_code
            == 400
        )

        # Manager marks verified_effective WITH evidence_document_id + evidence_notes -> succeeds
        ver_ok = client.post(
            f"/api/v1/actions/{act_id}/verifications",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={
                "method": "Bench force-reversal test + Part 573 audit",
                "verification_status": "verified_effective",
                "verification_result": "All 50 test cycles reversed below threshold.",
                "observation_period_days": 30,
                "evidence_document_id": pdf_doc_id,
                "evidence_notes": "Cross-checked with Part 573 specification section 5.",
            },
        )
        assert ver_ok.status_code == 201
        assert ver_ok.json()["is_effective"] is True

        # Recording a recurrence event updates implementation_status -> recurrence_observed
        rec_ev = client.post(
            f"/api/v1/actions/{act_id}/recurrences",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "evidence_excerpt": "Follow-up field complaint matched closing threshold symptom.",
                "quality_record_id": qr_23v,
            },
        )
        assert rec_ev.status_code == 201
        updated_inv = client.get(
            f"/api/v1/investigations/{inv_id}",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert updated_inv["actions"][1]["implementation_status"] == "recurrence_observed"

        # Quality Manager closes investigation at D8; Engineer cannot close to D8 (403)
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={"target_stage": "D8"},
            ).status_code
            == 403
        )
        d8 = client.post(
            f"/api/v1/investigations/{inv_id}/stage-transition",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={"target_stage": "D8", "notes": "Closed with audit history preserved."},
        )
        assert d8.status_code == 200
        assert d8.json()["status"] == "closed"
        assert d8.json()["closed_date"] is not None

        # 7. Cross-tenant isolation: org_b sees 0 investigations/suppliers and gets 404 on org_a IDs
        assert (
            client.get(
                "/api/v1/investigations",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).json()["total"]
            == 0
        )
        assert (
            client.get(
                f"/api/v1/investigations/{inv_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
                json={"target_stage": "D2"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/stage-transition",
                headers={"Authorization": f"Bearer {beta_eng_tok}", "X-Organization-Id": org_b_id},
                json={"target_stage": "D2"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/suppliers/candidates/{american_seating['id']}/confirm",
                headers={"Authorization": f"Bearer {beta_eng_tok}", "X-Organization-Id": org_b_id},
                json={"decision": "rejected"},
            ).status_code
            == 404
        )

        # Direct PostgreSQL FORCE RLS proof across all 7 Milestone 4 tables using sqip_app
        with app_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_b_id},
            )
            for tbl in (
                "suppliers",
                "investigations",
                "investigation_records",
                "root_cause_hypotheses",
                "corrective_actions",
                "verifications",
                "recurrence_events",
            ):
                cnt = conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()
                assert cnt == 0, f"RLS leak detected in {tbl} for org_b!"
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": oid},
                )
                for tbl in (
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
