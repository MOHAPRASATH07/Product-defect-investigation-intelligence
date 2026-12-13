"""Pydantic v2 schemas for configurable schema mapping and versioned templates."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.upload import ImportBatchDetail


class CanonicalFieldDef(BaseModel):
    name: str
    label: str
    group: str
    expected_type: str
    description: str


class MappingSuggestionItem(BaseModel):
    source_column: str
    inferred_type: str
    sample_values: list[str]
    suggested_field: str | None = None
    confidence: Literal["high", "medium", "low", "unmatched"]
    reason: str
    is_ambiguous: bool
    requires_confirmation: bool = True
    suggested_action: Literal["map", "ignore"] = "map"


class FileMappingSuggestions(BaseModel):
    import_file_id: UUID
    document_id: UUID
    original_filename: str
    row_count: int | None = None
    encoding_detected: str | None = None
    suggestions: list[MappingSuggestionItem]


class MappingSuggestionsResponse(BaseModel):
    batch_id: UUID
    source_domain: str
    applied_template_id: UUID | None = None
    applied_template_name: str | None = None
    applied_template_version: int | None = None
    tabular_files: list[FileMappingSuggestions]
    non_tabular_files_count: int


class ColumnMappingDecision(BaseModel):
    source_column: str = Field(..., min_length=1, max_length=255)
    action: Literal["map", "ignore"]
    canonical_field: str | None = Field(default=None, max_length=120)
    ignore_reason: str | None = Field(default=None, max_length=500)
    confirmed_by_human: bool


class ConfirmBatchMappingRequest(BaseModel):
    preserve_unmapped_in_raw_payload: bool = True
    save_as_template_name: str | None = Field(default=None, max_length=120)
    columns: list[ColumnMappingDecision] = Field(..., min_length=1)


class MappingTemplateResponse(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    version: int
    source_domain: str
    mapping_json: dict[str, Any]
    created_by: UUID | None = None
    created_at: datetime


class ConfirmMappingResponse(BaseModel):
    batch: ImportBatchDetail
    template: MappingTemplateResponse | None = None
