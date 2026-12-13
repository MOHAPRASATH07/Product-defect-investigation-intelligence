"""Milestone 2 Step 1 tests: OWASP upload signatures, limits, private storage, and tenant RLS."""

from __future__ import annotations

import hashlib
import io
import os
import uuid
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.services.uploads import sanitize_filename, verify_file_signature


def _make_invalid_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("random.txt", "not an office document")
    return buf.getvalue()


def test_upload_signature_and_filename_sanitization(tmp_path: Path) -> None:
    name, ext = sanitize_filename("../../evil/../../report.csv")
    assert name == "report.csv"
    assert ext == ".csv"

    # Spoofed PDF
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"NOT A REAL PDF FILE")
    with pytest.raises(Exception) as exc:
        verify_file_signature(fake_pdf, ".pdf")
    assert exc.value.status_code == 415

    # Binary executable disguised as CSV
    fake_csv = tmp_path / "malware.csv"
    fake_csv.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00")
    with pytest.raises(Exception) as exc2:
        verify_file_signature(fake_csv, ".csv")
    assert exc2.value.status_code == 415

    # ZIP without word/ structure disguised as DOCX
    fake_docx = tmp_path / "fake.docx"
    fake_docx.write_bytes(_make_invalid_zip_bytes())
    with pytest.raises(Exception) as exc3:
        verify_file_signature(fake_docx, ".docx")
    assert exc3.value.status_code == 415


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Step 1",
)
def test_secure_upload_private_storage_and_cross_tenant_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "private_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"u.alpha.{suffix}@test-tenant.local"
    eng_email = f"u.eng.{suffix}@test-tenant.local"
    beta_email = f"u.beta.{suffix}@test-tenant.local"
    pw = "UploadTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "Upload Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "Upload Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"Upload Alpha {suffix}",
                "slug": f"up-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"Upload Beta {suffix}",
                "slug": f"up-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "Upload Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]

        # Real genuine NHTSA Part 573 PDF bytes from Phase 0 curated download
        # (minimal valid PDF header fallback only if offline)
        real_pdf_path = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "public_sources"
            / "nhtsa"
            / "pdfs"
            / "23V236000_RCLRPT-23V236-7712.PDF"
        )
        assert real_pdf_path.exists(), f"Expected genuine Phase 0 PDF at {real_pdf_path}"
        pdf_bytes = real_pdf_path.read_bytes()
        expected_sha = hashlib.sha256(pdf_bytes).hexdigest()

        # 1. Unauthenticated upload rejected (401)
        assert (
            client.post(
                "/api/v1/uploads",
                files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
            ).status_code
            == 401
        )

        # 2. Engineer denied upload (403)
        assert (
            client.post(
                "/api/v1/uploads",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
            ).status_code
            == 403
        )

        # 3. Spoofed MIME / signature rejected (415) even with browser Content-Type=application/pdf
        spoof = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            files={"file": ("spoofed.pdf", b"not actually a pdf", "application/pdf")},
        )
        assert spoof.status_code == 415

        # 4. Oversized upload rejected (413) with zero orphan files
        monkeypatch.setattr(settings, "max_upload_bytes", 1024)
        oversized = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            files={"file": ("23V236000_RCLRPT.pdf", pdf_bytes, "application/pdf")},
        )
        assert oversized.status_code == 413
        assert list((tmp_path / "private_storage").rglob("*.part")) == []
        monkeypatch.setattr(settings, "max_upload_bytes", 100 * 1024 * 1024)

        # 5. Valid genuine NHTSA PDF upload with path-traversal filename sanitized
        up = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            files={"file": ("../../23V236000_RCLRPT-23V236-7712.PDF", pdf_bytes, "text/plain")},
            data={"source_domain": "nhtsa"},
        )
        assert up.status_code == 201, up.text
        body = up.json()
        batch_id = body["batch"]["id"]
        doc = body["uploaded_file"]["document"]
        file_id = body["uploaded_file"]["id"]

        assert doc["original_filename"] == "23V236000_RCLRPT-23V236-7712.PDF"
        assert doc["mime_type"] == "application/pdf"
        assert doc["document_type"] == "pdf"
        assert doc["sha256"] == expected_sha
        assert doc["byte_size"] == len(pdf_bytes)

        stored_files = list((tmp_path / "private_storage" / org_a_id / batch_id).iterdir())
        assert len(stored_files) == 1
        assert stored_files[0].suffix == ".pdf"
        assert stored_files[0].read_bytes() == pdf_bytes

        # 6. Authorized Alpha download returns identical bytes + nosniff header
        dl = client.get(
            f"/api/v1/documents/{doc['id']}/download",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert dl.status_code == 200
        assert dl.headers.get("x-content-type-options") == "nosniff"
        assert dl.content == pdf_bytes

        # 7. Cross-tenant isolation: Beta cannot list, inspect, download, or delete Alpha's files
        assert (
            client.get(
                "/api/v1/import-batches",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).json()
            == []
        )
        assert (
            client.get(
                f"/api/v1/import-batches/{batch_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/documents/{doc['id']}/download",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/import-batches/{batch_id}/files/{file_id}",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )

        # Alpha trying to upload into Beta org header fails with 403
        assert (
            client.post(
                "/api/v1/uploads",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_b_id},
                files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
            ).status_code
            == 403
        )

        # 8. Direct PostgreSQL FORCE RLS on documents, import_batches, import_files, processing_jobs
        with SessionLocal() as db:
            for tbl in ("documents", "import_batches", "import_files", "processing_jobs"):
                assert db.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one() == 0

            set_tenant_context(db, uuid.UUID(org_b_id))
            for tbl in ("documents", "import_batches", "import_files", "processing_jobs"):
                cnt = db.execute(
                    text(f"SELECT count(*) FROM {tbl} WHERE organization_id = :aid"),
                    {"aid": org_a_id},
                ).scalar_one()
                assert cnt == 0

        # 9. Cleanly remove uploaded file via API and confirm private disk cleanup
        del_resp = client.delete(
            f"/api/v1/import-batches/{batch_id}/files/{file_id}",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert del_resp.status_code == 204
        assert not stored_files[0].exists()
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
