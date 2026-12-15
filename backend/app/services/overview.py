"""SQL-aggregated tenant-scoped overview metrics for Screen 2 (zero LLM fabrication)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import Role
from app.models.assistant import ModelRun
from app.models.audit_event import AuditEvent
from app.models.graph import GraphEdge
from app.models.import_batch import ImportBatch
from app.models.imported_records import QualityRecord, RecallCampaign
from app.models.investigation import (
    CorrectiveAction,
    Investigation,
    RootCauseHypothesis,
    Verification,
)
from app.models.retrieval import EvidenceItem
from app.models.validation_issue import ValidationIssue
from app.schemas.overview import (
    OverviewAuditItem,
    OverviewBatchItem,
    OverviewIncidentItem,
    OverviewInvestigationItem,
    OverviewResponse,
)


def _scalar_count(db: Session, stmt: object) -> int:
    return int(db.execute(stmt).scalar_one())


def get_organization_overview(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: Role,
) -> OverviewResponse:
    """Compute strictly SQL-backed workspace metrics and recent activity under active RLS."""
    today = datetime.now(UTC).date()

    open_investigations = _scalar_count(
        db,
        select(func.count(Investigation.id)).where(
            Investigation.organization_id == organization_id,
            Investigation.status != "closed",
        ),
    )
    pending_hypotheses = _scalar_count(
        db,
        select(func.count(RootCauseHypothesis.id)).where(
            RootCauseHypothesis.organization_id == organization_id,
            RootCauseHypothesis.status == "hypothesis",
        ),
    )
    overdue_actions = _scalar_count(
        db,
        select(func.count(CorrectiveAction.id)).where(
            CorrectiveAction.organization_id == organization_id,
            CorrectiveAction.due_date.is_not(None),
            CorrectiveAction.due_date < today,
            CorrectiveAction.action_status != "implemented",
        ),
    )
    total_records = _scalar_count(
        db,
        select(func.count(QualityRecord.id)).where(
            QualityRecord.organization_id == organization_id
        ),
    )
    total_recalls = _scalar_count(
        db,
        select(func.count(RecallCampaign.id)).where(
            RecallCampaign.organization_id == organization_id
        ),
    )
    total_evidence = _scalar_count(
        db,
        select(func.count(EvidenceItem.id)).where(
            EvidenceItem.organization_id == organization_id
        ),
    )
    total_edges = _scalar_count(
        db,
        select(func.count(GraphEdge.id)).where(GraphEdge.organization_id == organization_id),
    )
    total_runs = _scalar_count(
        db,
        select(func.count(ModelRun.id)).where(ModelRun.organization_id == organization_id),
    )
    unresolved_warnings = _scalar_count(
        db,
        select(func.count(ValidationIssue.id)).where(
            ValidationIssue.organization_id == organization_id,
            ValidationIssue.human_reviewed.is_(False),
        ),
    )
    total_verifications = _scalar_count(
        db,
        select(func.count(Verification.id)).where(Verification.organization_id == organization_id),
    )
    effective_verifications = _scalar_count(
        db,
        select(func.count(Verification.id)).where(
            Verification.organization_id == organization_id,
            Verification.verification_status == "verified_effective",
            Verification.is_effective.is_(True),
        ),
    )

    if total_verifications == 0:
        capa_rate: float | None = None
        capa_label = "Not Applicable / No Verified Records"
    else:
        capa_rate = round(effective_verifications / total_verifications, 4)
        capa_label = (
            f"{effective_verifications}/{total_verifications} verified effective "
            f"({capa_rate * 100:.1f}%)"
        )

    rec_rows = db.execute(
        select(QualityRecord, RecallCampaign.campno)
        .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
        .where(QualityRecord.organization_id == organization_id)
        .order_by(QualityRecord.created_at.desc())
        .limit(5)
    ).all()
    recent_incidents = [
        OverviewIncidentItem(
            id=qr.id,
            record_type=qr.record_type,
            external_reference=qr.external_reference,
            campno=campno,
            defect_excerpt=(
                qr.defect_description[:160] + "..."
                if qr.defect_description and len(qr.defect_description) > 160
                else qr.defect_description
            ),
            incident_date=qr.incident_date,
            date_status=qr.date_status,
            status=qr.status,
        )
        for qr, campno in rec_rows
    ]

    batches = (
        db.execute(
            select(ImportBatch)
            .where(ImportBatch.organization_id == organization_id)
            .order_by(ImportBatch.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    recent_batches = [
        OverviewBatchItem(
            id=b.id,
            source_domain=b.source_domain,
            status=b.status,
            created_at=b.created_at,
        )
        for b in batches
    ]

    invs = (
        db.execute(
            select(Investigation)
            .where(Investigation.organization_id == organization_id)
            .order_by(Investigation.updated_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    recent_investigations = [
        OverviewInvestigationItem(
            id=inv.id,
            external_reference=inv.external_reference,
            title=inv.title,
            source_type=inv.source_type,
            current_stage=inv.current_stage,
            status=inv.status,
            priority=inv.priority,
            updated_at=inv.updated_at,
        )
        for inv in invs
    ]

    audit_stmt = select(AuditEvent).where(AuditEvent.organization_id == organization_id)
    if actor_role == Role.QUALITY_ENGINEER:
        audit_stmt = audit_stmt.where(AuditEvent.actor_id == actor_id)
    audits = db.execute(audit_stmt.order_by(AuditEvent.created_at.desc()).limit(5)).scalars().all()
    recent_audits = [
        OverviewAuditItem(
            id=a.id,
            event_type=a.event_type,
            resource_type=a.resource_type,
            resource_id=a.resource_id,
            created_at=a.created_at,
        )
        for a in audits
    ]

    return OverviewResponse(
        organization_id=organization_id,
        open_investigations_count=open_investigations,
        pending_hypothesis_approvals_count=pending_hypotheses,
        overdue_corrective_actions_count=overdue_actions,
        total_quality_records=total_records,
        total_recall_campaigns=total_recalls,
        total_evidence_items=total_evidence,
        total_graph_edges=total_edges,
        total_model_runs=total_runs,
        unresolved_validation_warnings_count=unresolved_warnings,
        verified_capa_count=effective_verifications,
        verified_capa_effectiveness_rate=capa_rate,
        verified_capa_status_label=capa_label,
        recent_incidents=recent_incidents,
        recent_import_batches=recent_batches,
        recent_investigations=recent_investigations,
        recent_audit_events=recent_audits,
    )
