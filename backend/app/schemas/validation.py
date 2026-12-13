"""Pydantic v2 schemas for deterministic validation issues and idempotent approval."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.upload import ImportBatchDetail


class ValidationIssueResponse(BaseModel):
    id: UUID
    organization_id: UUID
    batch_id: UUID
    import_file_id: UUID
    source_row: int
    source_record_key: str | None = None
    field_name: str
    issue_type: str
    severity: str
    raw_value: str | None = None
    parsed_value: str | None = None
    evidence_excerpt: str | None = None
    classification: str
    confidence: str
    human_reviewed: bool
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    message: str
    created_at: datetime


class ValidationIssuesPageResponse(BaseModel):
    batch_id: UUID
    summary: dict[str, Any] | None = None
    total: int
    limit: int
    offset: int
    issues: list[ValidationIssueResponse]


class ReviewValidationIssueRequest(BaseModel):
    human_reviewed: bool = True


class ApproveImportBatchRequest(BaseModel):
    acknowledge_warnings: bool = False
    exclude_error_rows: bool = False
    duplicate_policy: Literal["upsert_by_key", "skip_duplicates"] = "upsert_by_key"
    notes: str | None = Field(default=None, max_length=500)


class ApproveImportBatchResponse(BaseModel):
    batch: ImportBatchDetail
    already_approved: bool
