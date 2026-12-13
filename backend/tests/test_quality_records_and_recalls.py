"""Milestone 3 tests: Quality Records Explorer, Recall Campaigns, human corrections, & RLS."""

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


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 3",
)
def test_quality_records_explorer_provenance_linked_pdf_human_edit_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m3_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"qr.alpha.{suffix}@test-tenant.local"
    eng_email = f"qr.eng.{suffix}@test-tenant.local"
    beta_email = f"qr.beta.{suffix}@test-tenant.local"
    pw = "RecordsTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "QR Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "QR Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"QR Alpha {suffix}",
                "slug": f"qr-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"QR Beta {suffix}",
                "slug": f"qr-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "QR Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]

        # 1. Upload & inspect genuine Part 573 PDF for 23V236000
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

        # 2. Upload, inspect, map, validate, approve NHTSA recall TSV for 23V236000 & 10V610000
        tsv_bytes = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tSOURCE_NOTE\n"
            b"101\t23V236000\tKia America, Inc.\tSTRUCTURE:BODY:DOOR\t83870-R0004\t"
            b"20210101\t20230301\tUpdate PSD latch software\t"
            b"Power sliding door auto-reverse\torig_1\n"
            b"102\t10V610000\tChrysler\tAIR BAGS\tRefer to Appendix A\t"
            b"20220501\t20210101\tReplace module\tAir bag warning\torig_2\n"
        )

        up_tsv = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("curated_check.tsv", tsv_bytes, "text/tab-separated-values")},
        )
        assert up_tsv.status_code == 201
        batch_id = up_tsv.json()["batch"]["id"]
        client.post(
            f"/api/v1/import-batches/{batch_id}/inspect",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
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
        client.post(
            f"/api/v1/import-batches/{batch_id}/mapping",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={"preserve_unmapped_in_raw_payload": True, "columns": cols},
        )
        client.post(
            f"/api/v1/import-batches/{batch_id}/validate",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/approve",
                headers={
                    "Authorization": f"Bearer {alpha_tok}",
                    "X-Organization-Id": org_a_id,
                    "Idempotency-Key": f"m3-{suffix}",
                },
                json={"acknowledge_warnings": True, "exclude_error_rows": True},
            ).status_code
            == 200
        )

        # 3. Engineer browses & filters Quality Records (Screen 8)
        qr_all = client.get(
            "/api/v1/quality-records",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert qr_all.status_code == 200
        assert qr_all.json()["total"] == 2

        qr_kia = client.get(
            "/api/v1/quality-records",
            params={"q": "23V236000"},
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert qr_kia.status_code == 200
        assert qr_kia.json()["total"] == 1
        kia_rec_id = qr_kia.json()["items"][0]["id"]

        # 4. Engineer opens Quality Record Detail (Screen 9)
        detail_resp = client.get(
            f"/api/v1/quality-records/{kia_rec_id}",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["manufacturer"]["name"] == "Kia America, Inc."
        assert detail["supplier_status"] == "Unknown / Not Present in Source"
        assert detail["internal_capa_status"] == "Unknown / Not Present in Source"
        assert detail["recall_remedy"]["remedy_summary"] == "Update PSD latch software"
        assert detail["provenance"]["raw_payload"]["SOURCE_NOTE"] == "orig_1"
        assert len(detail["linked_documents"]) == 1
        assert detail["linked_documents"][0]["original_filename"] == real_pdf.name

        # 5. Engineer adds human correction without overwriting imported defect_description
        patch_resp = client.patch(
            f"/api/v1/quality-records/{kia_rec_id}",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "corrected_description": "Verified Kia Carnival PSD auto-reverse note",
                "status": "under_review",
            },
        )
        assert patch_resp.status_code == 200
        patched = patch_resp.json()
        assert patched["defect_description"] == "Power sliding door auto-reverse"
        assert patched["corrected_description"] == "Verified Kia Carnival PSD auto-reverse note"
        assert patched["status"] == "under_review"
        assert len(patched["edit_history"]) == 1
        assert patched["edit_history"][0]["event_type"] == "quality_record.corrected"

        # 6. Recall Campaigns list & detail
        rc_resp = client.get(
            "/api/v1/recall-campaigns",
            params={"date_range_warning": "true"},
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert rc_resp.status_code == 200
        assert rc_resp.json()["total"] == 1
        assert rc_resp.json()["items"][0]["campno"] == "10V610000"

        rc_kia = client.get(
            "/api/v1/recall-campaigns",
            params={"q": "23V236000"},
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        ).json()["items"][0]["id"]
        rc_detail = client.get(
            f"/api/v1/recall-campaigns/{rc_kia}",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert rc_detail.status_code == 200
        assert len(rc_detail.json()["linked_documents"]) == 1

        # 7. Cross-tenant isolation: Beta sees 0 records and gets 404 on Alpha IDs
        assert (
            client.get(
                "/api/v1/quality-records",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).json()["total"]
            == 0
        )
        assert (
            client.get(
                f"/api/v1/quality-records/{kia_rec_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        assert (
            client.patch(
                f"/api/v1/quality-records/{kia_rec_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
                json={"status": "closed"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/recall-campaigns/{rc_kia}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": oid},
                )
                for tbl in (
                    "quality_records",
                    "recall_remedies",
                    "recall_campaigns",
                    "parts",
                    "components",
                    "manufacturers",
                    "source_provenance",
                ):
                    conn.execute(
                        text(f"DELETE FROM {tbl} WHERE organization_id = :oid"),
                        {"oid": oid},
                    )
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
