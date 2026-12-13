"""Pydantic schemas for file uploads, inspection summaries, document pages, and batches."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class DocumentSummary(BaseModel):
    id: UUID
    organization_id: UUID
    original_filename: str
    mime_type: str
    document_type: str
    byte_size: int
    sha256: str
    source_url: str | None = None
    created_at: datetime


class DocumentPageSummary(BaseModel):
    id: UUID
    document_id: UUID
    page_number: int
    extracted_text: str
    extraction_method: str
    confidence: str
    tables_json: list[dict[str, Any]]
    warnings_json: list[str]
    char_count: int
    image_count: int
    created_at: datetime


class DocumentPagesResponse(BaseModel):
    document: DocumentSummary
    total_pages: int
    pages: list[DocumentPageSummary]


class ImportFileSummary(BaseModel):
    id: UUID
    batch_id: UUID
    document_id: UUID
    processing_status: str
    row_count: int | None = None
    encoding_detected: str | None = None
    inspection_summary: dict[str, Any] | None = None
    created_at: datetime
    document: DocumentSummary


class ProcessingJobSummary(BaseModel):
    id: UUID
    batch_id: UUID
    job_type: str
    status: str
    attempts: int
    error_detail: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class ImportBatchSummary(BaseModel):
    id: UUID
    organization_id: UUID
    source_domain: str
    status: str
    created_by: UUID | None = None
    created_at: datetime
    file_count: int


class ImportBatchDetail(BaseModel):
    id: UUID
    organization_id: UUID
    source_domain: str
    status: str
    created_by: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    mapping_template_id: UUID | None = None
    mapping_confirmed_by: UUID | None = None
    mapping_confirmed_at: datetime | None = None
    mapping_snapshot: dict[str, Any] | None = None
    validation_summary: dict[str, Any] | None = None
    approval_summary: dict[str, Any] | None = None
    created_at: datetime
    files: list[ImportFileSummary]
    jobs: list[ProcessingJobSummary]


class UploadResponse(BaseModel):
    batch: ImportBatchDetail
    uploaded_file: ImportFileSummary
