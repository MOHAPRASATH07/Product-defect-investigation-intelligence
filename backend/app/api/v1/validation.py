"""Validation report, CSV export, review, idempotent approval, and retry endpoints."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.api.v1.uploads import _build_batch_detail
from app.core.security import Role
from app.db.session import get_db
from app.models.import_batch import ImportBatch
from app.models.validation_issue import ValidationIssue
from app.schemas.upload import ImportBatchDetail
from app.schemas.validation import (
    ApproveImportBatchRequest,
    ApproveImportBatchResponse,
    ReviewValidationIssueRequest,
    ValidationIssueResponse,
    ValidationIssuesPageResponse,
)
from app.services.audit import record_audit_event
from app.services.validation import (
    approve_import_batch,
    retry_failed_batch,
    validate_import_batch,
)

router = APIRouter(tags=["onboarding-validation"])


def _csv_safe(val: str | None) -> str:
    if not val:
        return ""
    if val[0] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + val
    return val


@router.post("/import-batches/{batch_id}/validate", response_model=ImportBatchDetail)
def run_batch_validation(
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

    validate_import_batch(db, batch=batch, actor_id=ctx.user.id)
    detail = _build_batch_detail(db, batch)
    db.commit()
    return detail


@router.get(
    "/import-batches/{batch_id}/validation-issues",
    response_model=ValidationIssuesPageResponse,
)
def get_validation_issues(
    batch_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    severity: Annotated[str | None, Query()] = None,
    issue_type: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    export: Annotated[Literal["json", "csv"], Query()] = "json",
) -> ValidationIssuesPageResponse | Response:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    filters = [
        ValidationIssue.batch_id == batch.id,
        ValidationIssue.organization_id == ctx.organization.id,
    ]
    if severity:
        filters.append(ValidationIssue.severity == severity)
    if issue_type:
        filters.append(ValidationIssue.issue_type == issue_type)

    if export == "csv":
        all_rows = (
            db.execute(
                select(ValidationIssue)
                .where(*filters)
                .order_by(ValidationIssue.source_row.asc(), ValidationIssue.field_name.asc())
            )
            .scalars()
            .all()
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "source_row",
                "source_record_key",
                "severity",
                "issue_type",
                "field_name",
                "classification",
                "raw_value",
                "parsed_value",
                "human_reviewed",
                "message",
                "evidence_excerpt",
            ]
        )
        for item in all_rows:
            writer.writerow(
                [
                    item.source_row,
                    _csv_safe(item.source_record_key),
                    item.severity,
                    item.issue_type,
                    item.field_name,
                    item.classification,
                    _csv_safe(item.raw_value),
                    _csv_safe(item.parsed_value),
                    item.human_reviewed,
                    _csv_safe(item.message),
                    _csv_safe(item.evidence_excerpt),
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="validation-issues-{batch.id}.csv"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    total = int(
        db.execute(select(func.count(ValidationIssue.id)).where(*filters)).scalar_one()
    )
    rows = (
        db.execute(
            select(ValidationIssue)
            .where(*filters)
            .order_by(ValidationIssue.source_row.asc(), ValidationIssue.field_name.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return ValidationIssuesPageResponse(
        batch_id=batch.id,
        summary=batch.validation_summary,
        total=total,
        limit=limit,
        offset=offset,
        issues=[ValidationIssueResponse.model_validate(r, from_attributes=True) for r in rows],
    )


@router.post(
    "/import-batches/{batch_id}/validation-issues/{issue_id}/review",
    response_model=ValidationIssueResponse,
)
def review_validation_issue(
    batch_id: UUID,
    issue_id: UUID,
    payload: ReviewValidationIssueRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER))],
    db: Annotated[Session, Depends(get_db)],
) -> ValidationIssueResponse:
    issue = db.execute(
        select(ValidationIssue).where(
            ValidationIssue.id == issue_id,
            ValidationIssue.batch_id == batch_id,
            ValidationIssue.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if issue is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Validation issue not found",
        )

    issue.human_reviewed = payload.human_reviewed
    issue.reviewed_by = ctx.user.id if payload.human_reviewed else None
    issue.reviewed_at = datetime.now(UTC) if payload.human_reviewed else None

    record_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        event_type="validation_issue.reviewed",
        resource_type="validation_issue",
        resource_id=str(issue.id),
        details={"batch_id": str(batch_id), "human_reviewed": issue.human_reviewed},
    )
    db.flush()
    resp = ValidationIssueResponse.model_validate(issue, from_attributes=True)
    db.commit()
    return resp


@router.post(
    "/import-batches/{batch_id}/approve",
    response_model=ApproveImportBatchResponse,
)
def approve_batch(
    batch_id: UUID,
    payload: ApproveImportBatchRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ApproveImportBatchResponse:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    updated_batch, already_approved = approve_import_batch(
        db,
        batch=batch,
        actor_id=ctx.user.id,
        idempotency_key=idempotency_key,
        req=payload,
    )
    detail = _build_batch_detail(db, updated_batch)
    db.commit()
    return ApproveImportBatchResponse(batch=detail, already_approved=already_approved)


@router.post("/import-batches/{batch_id}/retry", response_model=ImportBatchDetail)
def retry_batch(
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

    updated = retry_failed_batch(db, batch=batch, actor_id=ctx.user.id)
    detail = _build_batch_detail(db, updated)
    db.commit()
    return detail
