"""Pydantic v2 schemas for 8D Investigations, Hypotheses, CAPA, Verifications, & Suppliers."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.records import QualityRecordSummary, RecallCampaignBrief, RecallRemedyBrief
from app.schemas.upload import DocumentSummary


class CandidateSupplierResponse(BaseModel):
    id: UUID
    organization_id: UUID
    external_reference: str | None = None
    name: str
    verification_status: str
    source_excerpt: str | None = None
    source_record_key: str | None = None
    provenance_id: UUID | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    created_at: datetime


class ConfirmSupplierRequest(BaseModel):
    decision: Literal["verified", "rejected"]
    review_notes: str | None = Field(default=None, max_length=500)


class CreateInvestigationRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=300)
    problem_description: str | None = Field(default=None, max_length=10000)
    containment_notes: str | None = Field(default=None, max_length=10000)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    due_date: date | None = None
    recall_campaign_id: UUID | None = None
    quality_record_ids: list[UUID] = Field(default_factory=list)


class StageTransitionRequest(BaseModel):
    target_stage: Literal["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"]
    containment_notes: str | None = Field(default=None, max_length=10000)
    notes: str | None = Field(default=None, max_length=1000)


class AddHypothesisRequest(BaseModel):
    description: str = Field(..., min_length=3, max_length=5000)
    evidence_summary: str | None = Field(default=None, max_length=5000)
    supporting_document_id: UUID | None = None
    confidence: Literal["high", "medium", "low"] = "medium"


class ApproveHypothesisRequest(BaseModel):
    decision: Literal["confirmed", "rejected"]
    review_notes: str | None = Field(default=None, max_length=1000)


class AddActionRequest(BaseModel):
    root_cause_id: UUID | None = None
    action_type: Literal["containment", "internal_capa", "scar"] = "internal_capa"
    description: str = Field(..., min_length=3, max_length=5000)
    action_status: Literal["planned", "in_progress", "implemented"] = "planned"
    due_date: date | None = None


class AddVerificationRequest(BaseModel):
    method: str = Field(..., min_length=2, max_length=120)
    verification_status: Literal[
        "unknown_insufficient_evidence",
        "verified_effective",
        "verification_failed",
        "recurrence_observed",
    ]
    verification_result: str = Field(..., min_length=3, max_length=5000)
    observation_period_days: int | None = Field(default=None, ge=0, le=3650)
    evidence_document_id: UUID | None = None
    evidence_notes: str | None = Field(default=None, max_length=2000)


class AddRecurrenceRequest(BaseModel):
    evidence_excerpt: str = Field(..., min_length=3, max_length=5000)
    quality_record_id: UUID | None = None
    related_recall_id: UUID | None = None


class RootCauseHypothesisResponse(BaseModel):
    id: UUID
    investigation_id: UUID
    description: str
    evidence_summary: str | None = None
    supporting_document_id: UUID | None = None
    status: str
    confidence: str
    proposed_by: UUID | None = None
    reviewer_id: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    created_at: datetime


class VerificationResponse(BaseModel):
    id: UUID
    corrective_action_id: UUID
    method: str
    verification_status: str
    verification_result: str
    observation_period_days: int | None = None
    verified_by: UUID | None = None
    verified_at: datetime
    evidence_document_id: UUID | None = None
    evidence_notes: str | None = None
    is_effective: bool
    created_at: datetime


class RecurrenceEventResponse(BaseModel):
    id: UUID
    related_action_id: UUID | None = None
    related_recall_id: UUID | None = None
    quality_record_id: UUID | None = None
    observed_at: datetime
    evidence_excerpt: str
    recorded_by: UUID | None = None
    created_at: datetime


class CorrectiveActionResponse(BaseModel):
    id: UUID
    investigation_id: UUID
    root_cause_id: UUID | None = None
    action_type: str
    description: str
    action_status: str
    implementation_status: str
    due_date: date | None = None
    implemented_at: datetime | None = None
    created_at: datetime
    verifications: list[VerificationResponse]
    recurrences: list[RecurrenceEventResponse]


class InvestigationSummary(BaseModel):
    id: UUID
    external_reference: str | None = None
    title: str
    source_type: str
    current_stage: str
    status: str
    priority: str
    opened_date: date | None = None
    closed_date: date | None = None
    campno: str | None = None
    linked_records_count: int
    confirmed_root_causes_count: int
    actions_count: int
    updated_at: datetime


class InvestigationsPageResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[InvestigationSummary]


class InvestigationDetail(BaseModel):
    id: UUID
    organization_id: UUID
    external_reference: str | None = None
    title: str
    summary: str | None = None
    problem_description: str | None = None
    containment_notes: str | None = None
    source_type: str
    current_stage: str
    status: str
    priority: str
    opened_date: date | None = None
    closed_date: date | None = None
    due_date: date | None = None
    recall_campaign: RecallCampaignBrief | None = None
    recall_remedy: RecallRemedyBrief | None = None
    linked_records: list[QualityRecordSummary]
    linked_documents: list[DocumentSummary]
    hypotheses: list[RootCauseHypothesisResponse]
    actions: list[CorrectiveActionResponse]
    created_at: datetime
    updated_at: datetime
