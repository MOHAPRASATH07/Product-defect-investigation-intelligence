"""Upload, import-batch metadata, and private document download endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.models.document import Document
from app.models.document_page import DocumentPage
from app.models.import_batch import ImportBatch, ImportFile, ProcessingJob
from app.schemas.upload import (
    DocumentPagesResponse,
    DocumentPageSummary,
    DocumentSummary,
    ImportBatchDetail,
    ImportBatchSummary,
    ImportFileSummary,
    ProcessingJobSummary,
    UploadResponse,
)
from app.services.audit import record_audit_event
from app.services.inspection import inspect_import_batch
from app.services.uploads import resolve_private_storage_path, store_validated_upload

router = APIRouter(tags=["onboarding-uploads"])


def _build_batch_detail(db: Session, batch: ImportBatch) -> ImportBatchDetail:
    file_rows = db.execute(
        select(ImportFile, Document)
        .join(Document, ImportFile.document_id == Document.id)
        .where(
            ImportFile.batch_id == batch.id,
            ImportFile.organization_id == batch.organization_id,
        )
        .order_by(ImportFile.created_at.asc())
    ).all()
    job_rows = db.execute(
        select(ProcessingJob)
        .where(
            ProcessingJob.batch_id == batch.id,
            ProcessingJob.organization_id == batch.organization_id,
        )
        .order_by(ProcessingJob.created_at.asc())
    ).scalars().all()

    files = [
        ImportFileSummary(
            id=imp_file.id,
            batch_id=imp_file.batch_id,
            document_id=imp_file.document_id,
            processing_status=imp_file.processing_status,
            row_count=imp_file.row_count,
            encoding_detected=imp_file.encoding_detected,
            inspection_summary=imp_file.inspection_summary,
            created_at=imp_file.created_at,
            document=DocumentSummary.model_validate(doc, from_attributes=True),
        )
        for imp_file, doc in file_rows
    ]
    jobs = [ProcessingJobSummary.model_validate(j, from_attributes=True) for j in job_rows]

    return ImportBatchDetail(
        id=batch.id,
        organization_id=batch.organization_id,
        source_domain=batch.source_domain,
        status=batch.status,
        created_by=batch.created_by,
        approved_by=batch.approved_by,
        approved_at=batch.approved_at,
        mapping_template_id=batch.mapping_template_id,
        mapping_confirmed_by=batch.mapping_confirmed_by,
        mapping_confirmed_at=batch.mapping_confirmed_at,
        mapping_snapshot=batch.mapping_snapshot,
        validation_summary=batch.validation_summary,
        approval_summary=batch.approval_summary,
        created_at=batch.created_at,
        files=files,
        jobs=jobs,
    )


@router.post("/uploads", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File(...)],
    batch_id: Annotated[UUID | None, Form()] = None,
    source_domain: Annotated[str, Form()] = "nhtsa",
    source_url: Annotated[str | None, Form()] = None,
) -> UploadResponse:
    if source_domain not in {"nhtsa", "company_export", "other"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="source_domain must be one of: nhtsa, company_export, other",
        )

    batch: ImportBatch | None = None
    if batch_id is not None:
        batch = db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id,
                ImportBatch.organization_id == ctx.organization.id,
            )
        ).scalar_one_or_none()
        if batch is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Import batch not found",
            )
        if batch.status == "approved":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot add files to an already approved batch",
            )
    else:
        batch = ImportBatch(
            id=uuid.uuid4(),
            organization_id=ctx.organization.id,
            source_domain=source_domain,
            status="uploaded",
            created_by=ctx.user.id,
        )
        db.add(batch)
        db.flush()

    stored = await store_validated_upload(
        file,
        organization_id=ctx.organization.id,
        batch_id=batch.id,
    )

    now = datetime.now(UTC)
    doc = Document(
        organization_id=ctx.organization.id,
        original_filename=stored.original_filename,
        storage_key=stored.storage_key,
        mime_type=stored.mime_type,
        document_type=stored.document_type,
        byte_size=stored.byte_size,
        sha256=stored.sha256,
        source_url=source_url.strip()[:1000] if source_url else None,
        retrieved_at=now if source_url else None,
        created_by=ctx.user.id,
    )
    db.add(doc)
    db.flush()

    imp_file = ImportFile(
        organization_id=ctx.organization.id,
        batch_id=batch.id,
        document_id=doc.id,
        processing_status="uploaded",
    )
    db.add(imp_file)

    job = ProcessingJob(
        organization_id=ctx.organization.id,
        batch_id=batch.id,
        job_type="upload",
        status="completed",
        attempts=1,
        started_at=now,
        finished_at=now,
    )
    db.add(job)

    record_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        event_type="file.uploaded",
        resource_type="document",
        resource_id=str(doc.id),
        details={
            "batch_id": str(batch.id),
            "filename": doc.original_filename,
            "document_type": doc.document_type,
            "byte_size": doc.byte_size,
            "sha256": doc.sha256,
        },
    )
    db.flush()

    batch_detail = _build_batch_detail(db, batch)
    uploaded_summary = ImportFileSummary(
        id=imp_file.id,
        batch_id=imp_file.batch_id,
        document_id=imp_file.document_id,
        processing_status=imp_file.processing_status,
        row_count=imp_file.row_count,
        encoding_detected=imp_file.encoding_detected,
        inspection_summary=imp_file.inspection_summary,
        created_at=imp_file.created_at,
        document=DocumentSummary.model_validate(doc, from_attributes=True),
    )
    db.commit()
    return UploadResponse(batch=batch_detail, uploaded_file=uploaded_summary)


@router.get("/import-batches", response_model=list[ImportBatchSummary])
def list_import_batches(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ImportBatchSummary]:
    rows = db.execute(
        select(ImportBatch, func.count(ImportFile.id))
        .outerjoin(ImportFile, ImportFile.batch_id == ImportBatch.id)
        .where(ImportBatch.organization_id == ctx.organization.id)
        .group_by(ImportBatch.id)
        .order_by(ImportBatch.created_at.desc())
    ).all()
    return [
        ImportBatchSummary(
            id=batch.id,
            organization_id=batch.organization_id,
            source_domain=batch.source_domain,
            status=batch.status,
            created_by=batch.created_by,
            created_at=batch.created_at,
            file_count=int(file_count),
        )
        for batch, file_count in rows
    ]


@router.get("/import-batches/{batch_id}", response_model=ImportBatchDetail)
def get_import_batch(
    batch_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ImportBatchDetail:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")
    return _build_batch_detail(db, batch)


@router.delete(
    "/import-batches/{batch_id}/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def remove_uploaded_file(
    batch_id: UUID,
    file_id: UUID,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    row = db.execute(
        select(ImportFile, ImportBatch, Document)
        .join(ImportBatch, ImportFile.batch_id == ImportBatch.id)
        .join(Document, ImportFile.document_id == Document.id)
        .where(
            ImportFile.id == file_id,
            ImportFile.batch_id == batch_id,
            ImportFile.organization_id == ctx.organization.id,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file not found")

    imp_file, batch, doc = row
    if batch.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot remove files from an approved import batch",
        )

    private_path = resolve_private_storage_path(doc.storage_key)
    db.delete(imp_file)
    db.flush()
    db.delete(doc)
    record_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        event_type="file.removed",
        resource_type="document",
        resource_id=str(doc.id),
        details={"batch_id": str(batch.id), "filename": doc.original_filename},
    )
    db.commit()
    private_path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
    doc = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    private_path = resolve_private_storage_path(doc.storage_key)
    if not private_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored file not found on disk",
        )

    record_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        event_type="file.downloaded",
        resource_type="document",
        resource_id=str(doc.id),
        details={"filename": doc.original_filename, "sha256": doc.sha256},
    )
    db.commit()

    return FileResponse(
        path=private_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post("/import-batches/{batch_id}/inspect", response_model=ImportBatchDetail)
def inspect_batch(
    batch_id: UUID,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> ImportBatchDetail:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")
    if batch.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot re-inspect an already approved batch",
        )

    file_count = db.execute(
        select(func.count(ImportFile.id)).where(
            ImportFile.batch_id == batch.id,
            ImportFile.organization_id == ctx.organization.id,
        )
    ).scalar_one()
    if int(file_count) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch contains no files to inspect",
        )

    inspect_import_batch(db, batch=batch, actor_id=ctx.user.id)
    detail = _build_batch_detail(db, batch)
    db.commit()
    return detail


@router.get("/documents/{document_id}/pages", response_model=DocumentPagesResponse)
def get_document_pages(
    document_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentPagesResponse:
    doc = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    pages = db.execute(
        select(DocumentPage)
        .where(
            DocumentPage.document_id == doc.id,
            DocumentPage.organization_id == ctx.organization.id,
        )
        .order_by(DocumentPage.page_number.asc())
    ).scalars().all()

    return DocumentPagesResponse(
        document=DocumentSummary.model_validate(doc, from_attributes=True),
        total_pages=len(pages),
        pages=[DocumentPageSummary.model_validate(p, from_attributes=True) for p in pages],
    )
