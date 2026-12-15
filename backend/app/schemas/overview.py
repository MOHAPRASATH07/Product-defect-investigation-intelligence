"""Pydantic v2 schemas for Milestone 8 Screen 2 — SQL-Aggregated Overview Dashboard."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class OverviewIncidentItem(BaseModel):
    id: UUID
    record_type: str
    external_reference: str | None = None
    campno: str | None = None
    defect_excerpt: str | None = None
    incident_date: date | None = None
    date_status: str
    status: str


class OverviewBatchItem(BaseModel):
    id: UUID
    source_domain: str
    status: str
    created_at: datetime


class OverviewInvestigationItem(BaseModel):
    id: UUID
    external_reference: str | None = None
    title: str
    source_type: str
    current_stage: str
    status: str
    priority: str
    updated_at: datetime


class OverviewAuditItem(BaseModel):
    id: UUID
    event_type: str
    resource_type: str
    resource_id: str
    created_at: datetime


class OverviewResponse(BaseModel):
    organization_id: UUID
    open_investigations_count: int
    pending_hypothesis_approvals_count: int
    overdue_corrective_actions_count: int
    total_quality_records: int
    total_recall_campaigns: int
    total_evidence_items: int
    total_graph_edges: int
    total_model_runs: int
    unresolved_validation_warnings_count: int
    verified_capa_count: int
    verified_capa_effectiveness_rate: float | None = None
    verified_capa_status_label: str
    recent_incidents: list[OverviewIncidentItem]
    recent_import_batches: list[OverviewBatchItem]
    recent_investigations: list[OverviewInvestigationItem]
    recent_audit_events: list[OverviewAuditItem]
