"""Reproducible, idempotent onboarding of curated genuine NHTSA records & PDFs.

Uses ONLY genuine local Phase 0 NHTSA archives and curated Part 573 PDFs under
`data/public_sources/nhtsa/`, executing the full real SQIP pipeline:
    store_validated_upload -> inspect_import_batch -> confirm_batch_mapping ->
    validate_import_batch -> approve_import_batch

Zero synthetic business records are created. Runs idempotently into workspace
`public-nhtsa-demo` ("NHTSA Public Defect Demo").

Usage:
    cd backend
    .\\.venv\\Scripts\\python.exe scripts/onboard_curated_nhtsa.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import Role, hash_password  # noqa: E402
from app.db.session import SessionLocal, set_tenant_context, set_user_context  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.import_batch import ImportBatch, ImportFile, ProcessingJob  # noqa: E402
from app.models.membership import Membership  # noqa: E402
from app.models.organization import Organization  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.mapping import ColumnMappingDecision, ConfirmBatchMappingRequest  # noqa: E402
from app.schemas.validation import ApproveImportBatchRequest  # noqa: E402
from app.services.graph import rebuild_organization_graph  # noqa: E402
from app.services.inspection import inspect_import_batch  # noqa: E402
from app.services.investigations import (  # noqa: E402
    extract_candidate_suppliers_from_sources,
    sync_nhtsa_investigations_from_records,
)
from app.services.mapping import confirm_batch_mapping, suggest_mappings_for_batch  # noqa: E402
from app.services.retrieval import index_organization_corpus  # noqa: E402
from app.services.uploads import store_validated_upload  # noqa: E402
from app.services.validation import approve_import_batch, validate_import_batch  # noqa: E402
from scripts.phase0_audit import DATASETS  # noqa: E402

NHTSA_DIR = ROOT_DIR / "data" / "public_sources" / "nhtsa"
RAW_DIR = NHTSA_DIR / "raw"
PDF_DIR = NHTSA_DIR / "pdfs"
PDF_MANIFEST_PATH = NHTSA_DIR / "pdf_manifest.json"

DEMO_ORG_SLUG = "public-nhtsa-demo"
DEMO_ORG_NAME = "NHTSA Public Defect Demo"

CURATED_RCL_CAMPNOS = {
    "23V236000",
    "23V210000",
    "23V162000",
    "22V867000",
    "22V796000",
    "22V709000",
    "24V031000",
    "21V537000",
    "19V435000",
    "11E015000",
    "10E057000",
    "10V090000",
    "10V610000",  # genuine BGMAN > ENDMAN inverted date anomaly
    "22V176000",  # genuine RECORD_ID=229132 36-col row + campaign rows
}

CURATED_INV_NUMBERS = {
    "PE22004",
    "RQ22003",
    "RQ22004",
    "PE22001",
    "PE21019",
    "PE22006",
    "PE23001",
    "AQ08001",  # Pace American / Tredit Tire & Wheel Co. mention
}

CMPL_MFR_KEYWORDS = ("KIA", "HYUNDAI", "FORD", "HONDA", "DAIMLER", "MERCEDES")


def _decode_line(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _extract_curated_rcl_tsv() -> bytes:
    zip_path = RAW_DIR / "FLAT_RCL_POST_2010.zip"
    cols = DATASETS["recalls_post_2010"]["columns"]
    out = io.StringIO()
    out.write("\t".join(cols) + "\n")
    kept = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_name = [n for n in zf.namelist() if n.lower().endswith(".txt")][0]
        with zf.open(txt_name, "r") as stream:
            for raw_line in stream:
                line = _decode_line(raw_line).rstrip("\r\n")
                parts = line.split("\t")
                if len(parts) > 1 and parts[1].strip() in CURATED_RCL_CAMPNOS:
                    out.write(line + "\n")
                    kept += 1
    print(f"Extracted {kept} genuine recall rows (including dirty anomalies) from {zip_path.name}")
    return out.getvalue().encode("utf-8")


def _extract_curated_inv_tsv() -> bytes:
    zip_path = RAW_DIR / "FLAT_INV.zip"
    cols = DATASETS["investigations"]["columns"]
    out = io.StringIO()
    out.write("\t".join(cols) + "\n")
    kept = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_name = [n for n in zf.namelist() if n.lower().endswith(".txt")][0]
        with zf.open(txt_name, "r") as stream:
            for raw_line in stream:
                line = _decode_line(raw_line).rstrip("\r\n")
                parts = line.split("\t")
                inv_no = parts[0].strip() if parts else ""
                camp_no = parts[8].strip() if len(parts) > 8 else ""
                if inv_no in CURATED_INV_NUMBERS or camp_no in CURATED_RCL_CAMPNOS:
                    out.write(line + "\n")
                    kept += 1
    print(f"Extracted {kept} genuine investigation rows from {zip_path.name}")
    return out.getvalue().encode("utf-8")


def _extract_curated_cmpl_tsv(max_rows: int = 80) -> bytes:
    zip_path = RAW_DIR / "COMPLAINTS_RECEIVED_2025-2026.zip"
    cols = DATASETS["complaints_2025_2026"]["columns"]
    out = io.StringIO()
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(cols)
    kept = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_name = [n for n in zf.namelist() if n.lower().endswith(".txt")][0]
        with zf.open(txt_name, "r") as stream:
            reader = csv.reader((_decode_line(line) for line in stream), delimiter="\t")
            for row in reader:
                if len(row) < len(cols):
                    continue
                mfr = row[2].strip().upper()
                descr = row[19].strip()
                if descr and any(k in mfr for k in CMPL_MFR_KEYWORDS):
                    writer.writerow(row[: len(cols)])
                    kept += 1
                    if kept >= max_rows:
                        break
    print(f"Extracted {kept} genuine 2025-2026 complaint rows from {zip_path.name}")
    return out.getvalue().encode("utf-8")


def _make_upload_file(filename: str, payload: bytes, content_type: str) -> UploadFile:
    buf = io.BytesIO(payload)
    return UploadFile(filename=filename, file=buf, headers={"content-type": content_type})


DEMO_ORG_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "public-nhtsa-demo.sqip.local")


def _ensure_demo_org_and_users(db: Session) -> tuple[Organization, User]:
    admin_email = "alpha.admin@test-tenant.local"
    admin = db.execute(select(User).where(User.email == admin_email)).scalar_one_or_none()
    if admin is None:
        admin = User(
            email=admin_email,
            password_hash=hash_password("TestTenantPass!2026"),
            full_name="Alpha Test Admin",
            is_active=True,
        )
        db.add(admin)
        db.flush()
    set_user_context(db, admin.id)

    set_tenant_context(db, DEMO_ORG_ID)
    org = db.execute(
        select(Organization).where(Organization.slug == DEMO_ORG_SLUG)
    ).scalar_one_or_none()
    if org is None:
        org = Organization(
            id=DEMO_ORG_ID,
            name=DEMO_ORG_NAME,
            slug=DEMO_ORG_SLUG,
            is_test_tenant=False,
            retention_days=365,
        )
        db.add(org)
        db.flush()
    set_tenant_context(db, org.id)

    for email, role in (
        ("alpha.admin@test-tenant.local", Role.ORG_ADMIN),
        ("alpha.manager@test-tenant.local", Role.QUALITY_MANAGER),
        ("alpha.engineer@test-tenant.local", Role.QUALITY_ENGINEER),
    ):
        u = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if u is None:
            continue
        set_user_context(db, u.id)
        existing_mem = db.execute(
            select(Membership).where(
                Membership.organization_id == org.id,
                Membership.user_id == u.id,
            )
        ).scalar_one_or_none()
        if existing_mem is None:
            db.add(
                Membership(
                    organization_id=org.id,
                    user_id=u.id,
                    role=role.value,
                    status="active",
                )
            )
    db.flush()
    set_user_context(db, admin.id)
    set_tenant_context(db, org.id)
    return org, admin


async def _run_tabular_pipeline(
    db: Session,
    *,
    org: Organization,
    admin: User,
    filename: str,
    payload: bytes,
    idempotency_key: str,
    template_name: str,
    extra_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    existing = db.execute(
        select(ImportBatch).where(
            ImportBatch.organization_id == org.id,
            ImportBatch.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None and existing.status == "approved":
        return {
            "batch_id": str(existing.id),
            "status": "already_approved",
            **(existing.approval_summary or {}),
        }

    batch = ImportBatch(
        id=uuid.uuid4(),
        organization_id=org.id,
        source_domain="nhtsa",
        status="uploaded",
        created_by=admin.id,
    )
    db.add(batch)
    db.flush()

    upload = _make_upload_file(filename, payload, "text/tab-separated-values")
    stored = await store_validated_upload(upload, organization_id=org.id, batch_id=batch.id)
    doc = Document(
        organization_id=org.id,
        original_filename=stored.original_filename,
        storage_key=stored.storage_key,
        mime_type=stored.mime_type,
        document_type=stored.document_type,
        byte_size=stored.byte_size,
        sha256=stored.sha256,
        source_url="https://static.nhtsa.gov/odi/ffdd/",
        created_by=admin.id,
    )
    db.add(doc)
    db.flush()

    db.add(
        ImportFile(
            organization_id=org.id,
            batch_id=batch.id,
            document_id=doc.id,
            processing_status="uploaded",
        )
    )
    db.add(
        ProcessingJob(
            organization_id=org.id,
            batch_id=batch.id,
            job_type="upload",
            status="completed",
            attempts=1,
        )
    )
    db.flush()

    inspect_import_batch(db, batch=batch, actor_id=admin.id)

    sugg_resp = suggest_mappings_for_batch(db, batch=batch)
    decisions: list[ColumnMappingDecision] = []
    seen_targets: set[str] = set()
    overrides = extra_overrides or {}

    for item in sugg_resp.tabular_files[0].suggestions:
        target = overrides.get(item.source_column, item.suggested_field)
        if target and target not in seen_targets:
            seen_targets.add(target)
            decisions.append(
                ColumnMappingDecision(
                    source_column=item.source_column,
                    action="map",
                    canonical_field=target,
                    confirmed_by_human=True,
                )
            )
        else:
            decisions.append(
                ColumnMappingDecision(
                    source_column=item.source_column,
                    action="ignore",
                    ignore_reason="Additional NHTSA source column retained in raw_payload JSONB",
                    confirmed_by_human=True,
                )
            )

    confirm_batch_mapping(
        db,
        batch=batch,
        actor_id=admin.id,
        req=ConfirmBatchMappingRequest(
            preserve_unmapped_in_raw_payload=True,
            save_as_template_name=template_name,
            columns=decisions,
        ),
    )
    validate_import_batch(db, batch=batch, actor_id=admin.id)
    approved_batch, _ = approve_import_batch(
        db,
        batch=batch,
        actor_id=admin.id,
        idempotency_key=idempotency_key,
        req=ApproveImportBatchRequest(
            acknowledge_warnings=True,
            exclude_error_rows=True,
            duplicate_policy="upsert_by_key",
        ),
    )
    return {
        "batch_id": str(approved_batch.id),
        "status": approved_batch.status,
        **(approved_batch.approval_summary or {}),
        "validation_summary": approved_batch.validation_summary,
    }


async def _run_pdf_batch(
    db: Session,
    *,
    org: Organization,
    admin: User,
    idempotency_key: str,
) -> dict[str, Any]:
    existing = db.execute(
        select(ImportBatch).where(
            ImportBatch.organization_id == org.id,
            ImportBatch.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"batch_id": str(existing.id), "status": "already_inspected"}

    manifest = json.loads(PDF_MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = manifest.get("pdfs", [])
    batch = ImportBatch(
        id=uuid.uuid4(),
        organization_id=org.id,
        source_domain="nhtsa",
        status="uploaded",
        idempotency_key=idempotency_key,
        created_by=admin.id,
    )
    db.add(batch)
    db.flush()

    uploaded = 0
    for entry in entries:
        pdf_path = ROOT_DIR / entry["filename"]
        if not pdf_path.exists():
            continue
        upload = _make_upload_file(pdf_path.name, pdf_path.read_bytes(), "application/pdf")
        stored = await store_validated_upload(upload, organization_id=org.id, batch_id=batch.id)
        doc = Document(
            organization_id=org.id,
            original_filename=stored.original_filename,
            storage_key=stored.storage_key,
            mime_type=stored.mime_type,
            document_type=stored.document_type,
            byte_size=stored.byte_size,
            sha256=stored.sha256,
            source_url=entry.get("source_url"),
            created_by=admin.id,
        )
        db.add(doc)
        db.flush()
        db.add(
            ImportFile(
                organization_id=org.id,
                batch_id=batch.id,
                document_id=doc.id,
                processing_status="uploaded",
            )
        )
        uploaded += 1

    db.flush()
    inspect_import_batch(db, batch=batch, actor_id=admin.id)
    return {"batch_id": str(batch.id), "pdfs_inspected": uploaded, "status": batch.status}


def _reset_demo_org() -> None:
    import shutil

    from sqlalchemy import create_engine, text

    from app.core.config import get_settings

    eng = create_engine(get_settings().migrator_database_url, future=True)
    with eng.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.current_organization_id', :oid, true)"),
            {"oid": str(DEMO_ORG_ID)},
        )
        for tbl in (
            "model_runs",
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
                {"oid": str(DEMO_ORG_ID)},
            )
        conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": str(DEMO_ORG_ID)})
    eng.dispose()
    shutil.rmtree(ROOT_DIR / "storage" / str(DEMO_ORG_ID), ignore_errors=True)


async def main() -> None:
    if "--reset" in sys.argv[1:]:
        _reset_demo_org()

    rcl_bytes = _extract_curated_rcl_tsv()
    inv_bytes = _extract_curated_inv_tsv()
    cmpl_bytes = _extract_curated_cmpl_tsv(max_rows=80)

    with SessionLocal() as db:
        org, admin = _ensure_demo_org_and_users(db)

        res_rcl = await _run_tabular_pipeline(
            db,
            org=org,
            admin=admin,
            filename="curated_nhtsa_recalls.tsv",
            payload=rcl_bytes,
            idempotency_key="curated-nhtsa-rcl-v1",
            template_name="NHTSA RCL Curated",
        )
        res_inv = await _run_tabular_pipeline(
            db,
            org=org,
            admin=admin,
            filename="curated_nhtsa_investigations.tsv",
            payload=inv_bytes,
            idempotency_key="curated-nhtsa-inv-v1",
            template_name="NHTSA INV Curated",
            extra_overrides={"SUBJECT": "notes", "SUMMARY": "defect_description"},
        )
        res_cmpl = await _run_tabular_pipeline(
            db,
            org=org,
            admin=admin,
            filename="curated_nhtsa_complaints_2025_2026.tsv",
            payload=cmpl_bytes,
            idempotency_key="curated-nhtsa-cmpl-v1",
            template_name="NHTSA CMPL Curated",
            extra_overrides={"LDATE": "report_received_date"},
        )
        res_pdfs = await _run_pdf_batch(
            db,
            org=org,
            admin=admin,
            idempotency_key="curated-nhtsa-pdfs-v1",
        )
        res_investigations = sync_nhtsa_investigations_from_records(db, organization_id=org.id)
        res_suppliers = extract_candidate_suppliers_from_sources(db, organization_id=org.id)
        res_graph = rebuild_organization_graph(db, organization_id=org.id)
        res_index = index_organization_corpus(db, organization_id=org.id)
        db.commit()

    print(
        json.dumps(
            {
                "organization_slug": DEMO_ORG_SLUG,
                "recalls_batch": res_rcl,
                "investigations_batch": res_inv,
                "complaints_batch": res_cmpl,
                "part573_pdfs_batch": res_pdfs,
                "grouped_nhtsa_investigations": {"created_count": res_investigations},
                "candidate_suppliers": {
                    "created_count": len(res_suppliers),
                    "names": [s.name for s in res_suppliers],
                },
                "evidence_graph": res_graph.model_dump(),
                "retrieval_index": res_index.model_dump(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
