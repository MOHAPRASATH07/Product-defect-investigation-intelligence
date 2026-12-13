"""Milestone 2 Step 2 tests: bounded tabular profiling, PDF/DOCX extraction, and RLS."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import openpyxl
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.services.inspection import _extract_docx_pages, inspect_tabular_file


def test_tabular_profiler_detects_encoding_headers_mismatches_and_xlsx(tmp_path: Path) -> None:
    # 1. Delimited file with cp1252 chars, duplicate header, empty header, and row column mismatch
    # Explicitly labeled non-real parser fixture
    csv_path = tmp_path / "dirty_fixture.csv"
    csv_bytes = (
        "CAMPNO,MFGNAME,MFGNAME,,RCVD_DATE,RECALL_COUNT\n"
        "23V236000,Kia America Inc.,Kia America\u2013Inc.,unused,20230406,12\n"
        "23V210000,Hyundai Motor,Hyundai Motor,unused,20230323,5\n"
        "229132_BROKEN_ROW,ONLY_THREE_COLS,extra\n"
    ).encode("cp1252")
    csv_path.write_bytes(csv_bytes)

    encoding, row_count, summary = inspect_tabular_file(csv_path, "csv")
    assert encoding == "cp1252"
    assert row_count == 3
    assert summary["duplicate_headers"] == ["MFGNAME"]
    assert summary["empty_columns"] == [4]
    assert summary["column_mismatch_count"] == 1
    assert summary["column_mismatch_samples"][0]["row_number"] == 4
    assert summary["column_mismatch_samples"][0]["actual_columns"] == 3
    assert summary["column_mismatch_samples"][0]["expected_columns"] == 6

    types_by_name = {p["name"]: p["inferred_type"] for p in summary["column_profiles"]}
    assert types_by_name["RCVD_DATE"] == "date_yyyymmdd"
    assert types_by_name["RECALL_COUNT"] == "integer"

    # 2. XLSX workbook inspection
    xlsx_path = tmp_path / "sample_fixture.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "InspectionSheet"
    ws.append(["PartNo", "Qty", "InspectionDate"])
    ws.append(["83870-R0004", 25, "2023-04-06"])
    wb.create_sheet("Metadata")
    wb.save(xlsx_path)

    x_enc, x_rows, x_summary = inspect_tabular_file(xlsx_path, "xlsx")
    assert x_enc == "xlsx-xml"
    assert x_rows == 1
    assert x_summary["sheet_names"] == ["InspectionSheet", "Metadata"]
    assert x_summary["active_sheet"] == "InspectionSheet"
    assert x_summary["header_names"] == ["PartNo", "Qty", "InspectionDate"]


def test_docx_extraction_extracts_paragraphs_and_tables(tmp_path: Path) -> None:
    docx_path = tmp_path / "procedure_fixture.docx"
    doc = DocxDocument()
    doc.add_paragraph("Supplier Inspection Standard — Fixture Paragraph")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Clause"
    tbl.cell(0, 1).text = "Requirement"
    tbl.cell(1, 0).text = "4.1"
    tbl.cell(1, 1).text = "Verify part revision traceability"
    doc.save(docx_path)

    pages, summary = _extract_docx_pages(docx_path)
    assert len(pages) == 1
    assert summary["total_tables_detected"] == 1
    assert "Supplier Inspection Standard" in pages[0].extracted_text
    assert pages[0].tables_json[0]["headers"] == ["Clause", "Requirement"]


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Step 2",
)
def test_live_batch_inspection_genuine_pdf_idempotency_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "step2_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"insp.alpha.{suffix}@test-tenant.local"
    eng_email = f"insp.eng.{suffix}@test-tenant.local"
    beta_email = f"insp.beta.{suffix}@test-tenant.local"
    pw = "InspectTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "Inspect Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "Inspect Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"Inspect Alpha {suffix}",
                "slug": f"insp-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"Inspect Beta {suffix}",
                "slug": f"insp-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "Inspect Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]

        real_pdf_path = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "public_sources"
            / "nhtsa"
            / "pdfs"
            / "23V236000_RCLRPT-23V236-7712.PDF"
        )
        assert real_pdf_path.exists(), f"Missing genuine NHTSA Part 573 PDF at {real_pdf_path}"
        pdf_bytes = real_pdf_path.read_bytes()

        # Upload genuine PDF + small TSV sample into the same batch
        up_pdf = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": (real_pdf_path.name, pdf_bytes, "application/pdf")},
        )
        assert up_pdf.status_code == 201
        batch_id = up_pdf.json()["batch"]["id"]
        pdf_doc_id = up_pdf.json()["uploaded_file"]["document"]["id"]

        tsv_bytes = b"CAMPNO\tMFGNAME\tBGMAN\n23V236000\tKia America, Inc.\t20210101\n"
        up_tsv = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"batch_id": batch_id, "source_domain": "nhtsa"},
            files={"file": ("sample_23v236.tsv", tsv_bytes, "text/tab-separated-values")},
        )
        assert up_tsv.status_code == 201

        # Engineer cannot trigger batch inspection (403)
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/inspect",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )

        # Admin triggers inspection (200)
        insp = client.post(
            f"/api/v1/import-batches/{batch_id}/inspect",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert insp.status_code == 200, insp.text
        body = insp.json()
        assert body["status"] == "inspected"
        assert len(body["files"]) == 2

        pdf_summary = next(
            f["inspection_summary"] for f in body["files"] if f["document"]["id"] == pdf_doc_id
        )
        assert pdf_summary["kind"] == "document"
        assert pdf_summary["page_count"] >= 1
        assert pdf_summary["total_chars_extracted"] > 100

        tsv_summary = next(
            f["inspection_summary"] for f in body["files"] if f["document"]["id"] != pdf_doc_id
        )
        assert tsv_summary["kind"] == "tabular"
        assert tsv_summary["header_names"] == ["CAMPNO", "MFGNAME", "BGMAN"]
        assert tsv_summary["row_count"] == 1

        # Engineer CAN view extracted PDF pages (read permission)
        pages_resp = client.get(
            f"/api/v1/documents/{pdf_doc_id}/pages",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert pages_resp.status_code == 200
        pages_data = pages_resp.json()
        assert pages_data["total_pages"] == pdf_summary["page_count"]
        combined_text = "\n".join(p["extracted_text"] for p in pages_data["pages"])
        assert "23V" in combined_text or "Kia" in combined_text

        # Idempotent re-inspection replaces cleanly without duplicate page rows
        re_insp = client.post(
            f"/api/v1/import-batches/{batch_id}/inspect",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert re_insp.status_code == 200
        inspect_jobs = [j for j in re_insp.json()["jobs"] if j["job_type"] == "inspect"]
        assert len(inspect_jobs) == 2
        assert inspect_jobs[1]["attempts"] == 2

        # Cross-tenant isolation: Beta denied on inspect & document pages
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/inspect",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/documents/{pdf_doc_id}/pages",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )

        # Direct PostgreSQL FORCE RLS verification on document_pages
        with SessionLocal() as db:
            assert db.execute(text("SELECT count(*) FROM document_pages")).scalar_one() == 0
            set_tenant_context(db, uuid.UUID(org_b_id))
            assert (
                db.execute(
                    text("SELECT count(*) FROM document_pages WHERE organization_id = :aid"),
                    {"aid": org_a_id},
                ).scalar_one()
                == 0
            )
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
