"""Pydantic v2 schemas for Quality Records Explorer (Screens 8-9) and Recall Campaigns."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.organization import AuditEventResponse
from app.schemas.upload import DocumentSummary


class ManufacturerBrief(BaseModel):
    id: UUID
    name: str
    external_reference: str | None = None


class ComponentBrief(BaseModel):
    id: UUID
    name: str
    component_code: str | None = None


class PartBrief(BaseModel):
    id: UUID
    part_number_raw: str
    part_number_normalized: str | None = None
    is_anomalous_part_string: bool
    description: str | None = None


class RecallRemedyBrief(BaseModel):
    id: UUID
    remedy_summary: str
    owner_notification_date: date | None = None


class RecallCampaignBrief(BaseModel):
    id: UUID
    campno: str
    mfg_campno: str | None = None
    influenced_by: str | None = None
    potential_units_affected: int | None = None
    report_received_date: date | None = None
    mfg_begin_date: date | None = None
    mfg_end_date: date | None = None
    date_range_warning: bool
    defect_summary: str | None = None
    consequence_summary: str | None = None
    notes: str | None = None
    do_not_drive: str | None = None
    park_outside: str | None = None


class ProvenanceDetail(BaseModel):
    provenance_id: UUID
    batch_id: UUID
    import_file_id: UUID
    document_id: UUID
    original_filename: str
    document_sha256: str
    source_url: str | None = None
    source_row: int
    source_record_key: str | None = None
    imported_at: datetime
    raw_payload: dict[str, Any]


class QualityRecordSummary(BaseModel):
    id: UUID
    record_type: str
    external_reference: str | None = None
    status: str
    date_status: str
    incident_date: date | None = None
    manufacturer_name: str | None = None
    component_name: str | None = None
    part_number_raw: str | None = None
    is_anomalous_part_string: bool = False
    recall_campaign_id: UUID | None = None
    campno: str | None = None
    date_range_warning: bool = False
    defect_description_preview: str | None = None
    has_human_correction: bool = False
    source_filename: str
    batch_id: UUID
    source_row: int
    updated_at: datetime


class QualityRecordsPageResponse(BaseModel):
    total: int
    limit: int
    offset: int
    counts_by_type: dict[str, int]
    items: list[QualityRecordSummary]


class QualityRecordDetail(BaseModel):
    id: UUID
    organization_id: UUID
    record_type: str
    external_reference: str | None = None
    status: str
    date_status: str
    incident_date: date | None = None
    severity_flags: dict[str, Any]
    defect_description: str | None = None
    corrected_description: str | None = None
    manufacturer: ManufacturerBrief | None = None
    supplier_status: str = "Unknown / Not Present in Source"
    component: ComponentBrief | None = None
    part: PartBrief | None = None
    recall_campaign: RecallCampaignBrief | None = None
    recall_remedy: RecallRemedyBrief | None = None
    internal_capa_status: str = "Unknown / Not Present in Source"
    provenance: ProvenanceDetail
    linked_documents: list[DocumentSummary]
    edit_history: list[AuditEventResponse]
    created_at: datetime
    updated_at: datetime


class UpdateQualityRecordRequest(BaseModel):
    corrected_description: str | None = Field(default=None, max_length=20000)
    status: Literal["imported", "under_review", "verified", "closed"] | None = None


class RecallCampaignSummary(BaseModel):
    id: UUID
    campno: str
    mfg_campno: str | None = None
    manufacturer_name: str | None = None
    influenced_by: str | None = None
    potential_units_affected: int | None = None
    report_received_date: date | None = None
    mfg_begin_date: date | None = None
    mfg_end_date: date | None = None
    date_range_warning: bool
    remedy_summary: str | None = None
    linked_records_count: int


class RecallCampaignsPageResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[RecallCampaignSummary]


class RecallCampaignDetail(BaseModel):
    campaign: RecallCampaignBrief
    manufacturer: ManufacturerBrief | None = None
    supplier_status: str = "Unknown / Not Present in Source"
    remedy: RecallRemedyBrief | None = None
    internal_capa_status: str = "Unknown / Not Present in Source"
    linked_records: list[QualityRecordSummary]
    linked_documents: list[DocumentSummary]
