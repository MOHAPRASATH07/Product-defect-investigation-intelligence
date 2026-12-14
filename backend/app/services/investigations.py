"""8D Investigation state machine, manager approval gates, effectiveness, & candidate suppliers."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import Role
from app.models.document import Document
from app.models.imported_records import (
    Component,
    Manufacturer,
    Part,
    QualityRecord,
    RecallCampaign,
    RecallRemedy,
    SourceProvenance,
)
from app.models.investigation import (
    CorrectiveAction,
    Investigation,
    InvestigationRecord,
    RecurrenceEvent,
    RootCauseHypothesis,
    Supplier,
    Verification,
)
from app.schemas.investigations import (
    AddActionRequest,
    AddHypothesisRequest,
    AddRecurrenceRequest,
    AddVerificationRequest,
    ApproveHypothesisRequest,
    CandidateSupplierResponse,
    ConfirmSupplierRequest,
    CorrectiveActionResponse,
    CreateInvestigationRequest,
    InvestigationDetail,
    InvestigationsPageResponse,
    InvestigationSummary,
    RecurrenceEventResponse,
    RootCauseHypothesisResponse,
    StageTransitionRequest,
    VerificationResponse,
)
from app.schemas.records import RecallCampaignBrief, RecallRemedyBrief
from app.services.audit import record_audit_event
from app.services.records import _find_linked_documents, _to_record_summary

STAGE_INDEX = {
    stage: idx for idx, stage in enumerate(("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"))
}
MANAGER_GATED_STAGES = {"D5", "D6", "D7", "D8"}

SUPPLIED_BY_PATTERN = re.compile(
    r"\bSUPPLIED BY\s+([A-Z0-9][A-Z0-9 &.,'()/\\-]{2,90}?)"
    r"(?=\.|,|;|\bTHESE\b|\bWHICH\b|\bAND\s+ARE\b|$)",
    re.IGNORECASE,
)


def _normalize_supplier(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip()).lower()


def extract_candidate_suppliers_from_sources(
    db: Session,
    *,
    organization_id: uuid.UUID,
) -> list[Supplier]:
    """Deterministically extract candidate suppliers strictly from explicit SUPPLIED BY text."""
    existing_norms = {
        s.normalized_name
        for s in db.execute(
            select(Supplier).where(Supplier.organization_id == organization_id)
        )
        .scalars()
        .all()
    }
    created: list[Supplier] = []

    qr_rows = db.execute(
        select(
            QualityRecord.external_reference,
            QualityRecord.defect_description,
            QualityRecord.provenance_id,
        ).where(
            QualityRecord.organization_id == organization_id,
            QualityRecord.defect_description.is_not(None),
        )
    ).all()

    for ext_ref, text_val, prov_id in qr_rows:
        if not text_val:
            continue
        for match in SUPPLIED_BY_PATTERN.finditer(text_val):
            raw_name = match.group(1).strip(" .,:;")
            norm = _normalize_supplier(raw_name)
            if len(norm) < 3 or norm in existing_norms:
                continue
            existing_norms.add(norm)
            sup = Supplier(
                organization_id=organization_id,
                name=raw_name[:255],
                normalized_name=norm[:255],
                verification_status="candidate",
                source_excerpt=text_val[:500],
                source_record_key=ext_ref,
                provenance_id=prov_id,
            )
            db.add(sup)
            created.append(sup)

    db.flush()
    return created


def list_candidate_suppliers(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status_filter: str | None = None,
) -> list[CandidateSupplierResponse]:
    filters: list[Any] = [Supplier.organization_id == organization_id]
    if status_filter:
        filters.append(Supplier.verification_status == status_filter)
    rows = (
        db.execute(
            select(Supplier)
            .where(*filters)
            .order_by(Supplier.verification_status.asc(), Supplier.name.asc())
        )
        .scalars()
        .all()
    )
    return [CandidateSupplierResponse.model_validate(s, from_attributes=True) for s in rows]


def confirm_candidate_supplier(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    supplier_id: uuid.UUID,
    payload: ConfirmSupplierRequest,
) -> CandidateSupplierResponse:
    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate supplier not found",
        )

    supplier.verification_status = payload.decision
    supplier.reviewed_by = actor_id
    supplier.reviewed_at = datetime.now(UTC)
    supplier.review_notes = payload.review_notes

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="supplier.reviewed",
        resource_type="supplier",
        resource_id=str(supplier.id),
        details={"decision": payload.decision, "name": supplier.name},
    )
    db.flush()
    return CandidateSupplierResponse.model_validate(supplier, from_attributes=True)


def sync_nhtsa_investigations_from_records(
    db: Session,
    *,
    organization_id: uuid.UUID,
) -> int:
    """Group imported nhtsa_investigation QualityRecords into Investigations idempotently."""
    inv_records = db.execute(
        select(QualityRecord, SourceProvenance)
        .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
        .where(
            QualityRecord.organization_id == organization_id,
            QualityRecord.record_type == "nhtsa_investigation",
            QualityRecord.external_reference.is_not(None),
        )
        .order_by(QualityRecord.external_reference.asc())
    ).all()

    grouped: dict[str, list[tuple[QualityRecord, SourceProvenance]]] = {}
    for qr, prov in inv_records:
        raw_action = str((prov.raw_payload or {}).get("NHTSA_ACTION_NUMBER") or "").strip()
        group_key = raw_action or qr.external_reference
        if group_key:
            grouped.setdefault(group_key, []).append((qr, prov))

    created_count = 0
    for ext_ref, pairs in grouped.items():
        inv = db.execute(
            select(Investigation).where(
                Investigation.organization_id == organization_id,
                Investigation.external_reference == ext_ref,
                Investigation.source_type == "nhtsa_investigation",
            )
        ).scalar_one_or_none()

        first_qr, first_prov = pairs[0]
        if inv is None:
            raw_subj = str(first_prov.raw_payload.get("SUBJECT") or "").strip()
            title = f"{ext_ref} — {raw_subj}" if raw_subj else ext_ref
            raw_cdate = str(first_prov.raw_payload.get("CDATE") or "").strip()
            closed_dt = None
            if len(raw_cdate) == 8 and raw_cdate.isdigit():
                try:
                    closed_dt = datetime.strptime(raw_cdate, "%Y%m%d").date()
                except ValueError:
                    closed_dt = None

            inv = Investigation(
                organization_id=organization_id,
                external_reference=ext_ref[:120],
                title=title[:300],
                summary=first_qr.defect_description,
                problem_description=first_qr.defect_description,
                source_type="nhtsa_investigation",
                current_stage="D4",
                status="closed" if closed_dt else "open",
                opened_date=first_qr.incident_date,
                closed_date=closed_dt,
                recall_campaign_id=first_qr.recall_campaign_id,
                provenance_id=first_prov.id,
            )
            db.add(inv)
            db.flush()
            created_count += 1

        existing_links = {
            r.quality_record_id
            for r in db.execute(
                select(InvestigationRecord).where(
                    InvestigationRecord.organization_id == organization_id,
                    InvestigationRecord.investigation_id == inv.id,
                )
            )
            .scalars()
            .all()
        }
        for qr, _ in pairs:
            if qr.id not in existing_links:
                # Reassign any prior M4 CAMPNO-keyed nhtsa_investigation link if key evolved
                prior_links = (
                    db.execute(
                        select(InvestigationRecord)
                        .join(
                            Investigation,
                            Investigation.id == InvestigationRecord.investigation_id,
                        )
                        .where(
                            InvestigationRecord.organization_id == organization_id,
                            InvestigationRecord.quality_record_id == qr.id,
                            Investigation.source_type == "nhtsa_investigation",
                            Investigation.id != inv.id,
                        )
                    )
                    .scalars()
                    .all()
                )
                for old_link in prior_links:
                    db.delete(old_link)
                db.add(
                    InvestigationRecord(
                        organization_id=organization_id,
                        investigation_id=inv.id,
                        quality_record_id=qr.id,
                    )
                )
                existing_links.add(qr.id)

    db.flush()

    # Prune empty un-annotated nhtsa_investigation shells orphaned after action-ID grouping
    nhtsa_invs = (
        db.execute(
            select(Investigation).where(
                Investigation.organization_id == organization_id,
                Investigation.source_type == "nhtsa_investigation",
            )
        )
        .scalars()
        .all()
    )
    for cand_inv in nhtsa_invs:
        if cand_inv.external_reference in grouped:
            continue
        has_recs = db.execute(
            select(InvestigationRecord.quality_record_id).where(
                InvestigationRecord.investigation_id == cand_inv.id
            )
        ).first()
        has_hyps = db.execute(
            select(RootCauseHypothesis.id).where(
                RootCauseHypothesis.investigation_id == cand_inv.id
            )
        ).first()
        has_acts = db.execute(
            select(CorrectiveAction.id).where(CorrectiveAction.investigation_id == cand_inv.id)
        ).first()
        if not has_recs and not has_hyps and not has_acts:
            db.delete(cand_inv)

    db.flush()
    return created_count


def _get_investigation_or_404(
    db: Session,
    *,
    organization_id: uuid.UUID,
    investigation_id: uuid.UUID,
) -> Investigation:
    inv = db.execute(
        select(Investigation).where(
            Investigation.id == investigation_id,
            Investigation.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation not found",
        )
    return inv


def create_investigation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    payload: CreateInvestigationRequest,
) -> InvestigationDetail:
    if payload.recall_campaign_id:
        camp = db.execute(
            select(RecallCampaign).where(
                RecallCampaign.id == payload.recall_campaign_id,
                RecallCampaign.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if camp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked recall campaign not found",
            )

    inv = Investigation(
        organization_id=organization_id,
        title=payload.title.strip(),
        problem_description=payload.problem_description,
        containment_notes=payload.containment_notes,
        source_type="internal_8d",
        current_stage="D1",
        status="open",
        priority=payload.priority,
        opened_date=datetime.now(UTC).date(),
        due_date=payload.due_date,
        recall_campaign_id=payload.recall_campaign_id,
        created_by=actor_id,
        owner_id=actor_id,
    )
    db.add(inv)
    db.flush()

    for qr_id in dict.fromkeys(payload.quality_record_ids):
        qr = db.execute(
            select(QualityRecord).where(
                QualityRecord.id == qr_id,
                QualityRecord.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if qr is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Linked quality record {qr_id} not found",
            )
        db.add(
            InvestigationRecord(
                organization_id=organization_id,
                investigation_id=inv.id,
                quality_record_id=qr.id,
            )
        )

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="investigation.created",
        resource_type="investigation",
        resource_id=str(inv.id),
        details={"title": inv.title, "linked_records": len(payload.quality_record_ids)},
    )
    db.flush()
    return get_investigation_detail(
        db, organization_id=organization_id, investigation_id=inv.id
    )


def list_investigations(
    db: Session,
    *,
    organization_id: uuid.UUID,
    q: str | None = None,
    source_type: str | None = None,
    stage: str | None = None,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> InvestigationsPageResponse:
    filters: list[Any] = [Investigation.organization_id == organization_id]
    if source_type:
        filters.append(Investigation.source_type == source_type)
    if stage:
        filters.append(Investigation.current_stage == stage)
    if status_filter:
        filters.append(Investigation.status == status_filter)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        filters.append(
            or_(
                Investigation.title.ilike(pat),
                Investigation.external_reference.ilike(pat),
                Investigation.summary.ilike(pat),
                Investigation.problem_description.ilike(pat),
                RecallCampaign.campno.ilike(pat),
            )
        )

    total = int(
        db.execute(
            select(func.count(Investigation.id))
            .select_from(Investigation)
            .outerjoin(RecallCampaign, Investigation.recall_campaign_id == RecallCampaign.id)
            .where(*filters)
        ).scalar_one()
    )

    rec_cnt_sq = (
        select(
            InvestigationRecord.investigation_id.label("iid"),
            func.count(InvestigationRecord.quality_record_id).label("cnt"),
        )
        .where(InvestigationRecord.organization_id == organization_id)
        .group_by(InvestigationRecord.investigation_id)
        .subquery()
    )
    conf_cnt_sq = (
        select(
            RootCauseHypothesis.investigation_id.label("iid"),
            func.count(RootCauseHypothesis.id).label("cnt"),
        )
        .where(
            RootCauseHypothesis.organization_id == organization_id,
            RootCauseHypothesis.status == "confirmed",
        )
        .group_by(RootCauseHypothesis.investigation_id)
        .subquery()
    )
    act_cnt_sq = (
        select(
            CorrectiveAction.investigation_id.label("iid"),
            func.count(CorrectiveAction.id).label("cnt"),
        )
        .where(CorrectiveAction.organization_id == organization_id)
        .group_by(CorrectiveAction.investigation_id)
        .subquery()
    )

    rows = db.execute(
        select(
            Investigation,
            RecallCampaign.campno,
            func.coalesce(rec_cnt_sq.c.cnt, 0),
            func.coalesce(conf_cnt_sq.c.cnt, 0),
            func.coalesce(act_cnt_sq.c.cnt, 0),
        )
        .outerjoin(RecallCampaign, Investigation.recall_campaign_id == RecallCampaign.id)
        .outerjoin(rec_cnt_sq, rec_cnt_sq.c.iid == Investigation.id)
        .outerjoin(conf_cnt_sq, conf_cnt_sq.c.iid == Investigation.id)
        .outerjoin(act_cnt_sq, act_cnt_sq.c.iid == Investigation.id)
        .where(*filters)
        .order_by(Investigation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        InvestigationSummary(
            id=inv.id,
            external_reference=inv.external_reference,
            title=inv.title,
            source_type=inv.source_type,
            current_stage=inv.current_stage,
            status=inv.status,
            priority=inv.priority,
            opened_date=inv.opened_date,
            closed_date=inv.closed_date,
            campno=campno,
            linked_records_count=int(rec_cnt),
            confirmed_root_causes_count=int(conf_cnt),
            actions_count=int(act_cnt),
            updated_at=inv.updated_at,
        )
        for inv, campno, rec_cnt, conf_cnt, act_cnt in rows
    ]
    return InvestigationsPageResponse(total=total, limit=limit, offset=offset, items=items)


def get_investigation_detail(
    db: Session,
    *,
    organization_id: uuid.UUID,
    investigation_id: uuid.UUID,
) -> InvestigationDetail:
    inv = _get_investigation_or_404(
        db, organization_id=organization_id, investigation_id=investigation_id
    )

    camp: RecallCampaign | None = None
    remedy: RecallRemedy | None = None
    if inv.recall_campaign_id:
        pair = db.execute(
            select(RecallCampaign, RecallRemedy)
            .outerjoin(RecallRemedy, RecallRemedy.recall_campaign_id == RecallCampaign.id)
            .where(
                RecallCampaign.id == inv.recall_campaign_id,
                RecallCampaign.organization_id == organization_id,
            )
        ).one_or_none()
        if pair:
            camp, remedy = pair

    linked_rows = db.execute(
        select(
            QualityRecord,
            Manufacturer.name,
            Component.name,
            Part.part_number_raw,
            Part.is_anomalous_part_string,
            RecallCampaign.campno,
            RecallCampaign.date_range_warning,
            SourceProvenance.batch_id,
            SourceProvenance.source_row,
            Document.original_filename,
        )
        .join(InvestigationRecord, InvestigationRecord.quality_record_id == QualityRecord.id)
        .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
        .join(Document, SourceProvenance.document_id == Document.id)
        .outerjoin(Manufacturer, QualityRecord.manufacturer_id == Manufacturer.id)
        .outerjoin(Component, QualityRecord.component_id == Component.id)
        .outerjoin(Part, QualityRecord.part_id == Part.id)
        .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
        .where(
            InvestigationRecord.investigation_id == inv.id,
            InvestigationRecord.organization_id == organization_id,
        )
        .order_by(QualityRecord.incident_date.desc().nulls_last())
    ).all()

    hyps = (
        db.execute(
            select(RootCauseHypothesis)
            .where(
                RootCauseHypothesis.investigation_id == inv.id,
                RootCauseHypothesis.organization_id == organization_id,
            )
            .order_by(RootCauseHypothesis.created_at.asc())
        )
        .scalars()
        .all()
    )
    actions = (
        db.execute(
            select(CorrectiveAction)
            .where(
                CorrectiveAction.investigation_id == inv.id,
                CorrectiveAction.organization_id == organization_id,
            )
            .order_by(CorrectiveAction.created_at.asc())
        )
        .scalars()
        .all()
    )

    action_responses: list[CorrectiveActionResponse] = []
    for act in actions:
        vers = (
            db.execute(
                select(Verification)
                .where(
                    Verification.corrective_action_id == act.id,
                    Verification.organization_id == organization_id,
                )
                .order_by(Verification.created_at.desc())
            )
            .scalars()
            .all()
        )
        recs = (
            db.execute(
                select(RecurrenceEvent)
                .where(
                    RecurrenceEvent.related_action_id == act.id,
                    RecurrenceEvent.organization_id == organization_id,
                )
                .order_by(RecurrenceEvent.observed_at.desc())
            )
            .scalars()
            .all()
        )
        action_responses.append(
            CorrectiveActionResponse(
                id=act.id,
                investigation_id=act.investigation_id,
                root_cause_id=act.root_cause_id,
                action_type=act.action_type,
                description=act.description,
                action_status=act.action_status,
                implementation_status=act.implementation_status,
                due_date=act.due_date,
                implemented_at=act.implemented_at,
                created_at=act.created_at,
                verifications=[
                    VerificationResponse.model_validate(v, from_attributes=True) for v in vers
                ],
                recurrences=[
                    RecurrenceEventResponse.model_validate(r, from_attributes=True) for r in recs
                ],
            )
        )

    linked_docs = _find_linked_documents(
        db,
        organization_id=organization_id,
        campno=camp.campno if camp else None,
    )

    return InvestigationDetail(
        id=inv.id,
        organization_id=inv.organization_id,
        external_reference=inv.external_reference,
        title=inv.title,
        summary=inv.summary,
        problem_description=inv.problem_description,
        containment_notes=inv.containment_notes,
        source_type=inv.source_type,
        current_stage=inv.current_stage,
        status=inv.status,
        priority=inv.priority,
        opened_date=inv.opened_date,
        closed_date=inv.closed_date,
        due_date=inv.due_date,
        recall_campaign=(
            RecallCampaignBrief.model_validate(camp, from_attributes=True) if camp else None
        ),
        recall_remedy=(
            RecallRemedyBrief.model_validate(remedy, from_attributes=True) if remedy else None
        ),
        linked_records=[_to_record_summary(r) for r in linked_rows],
        linked_documents=linked_docs,
        hypotheses=[
            RootCauseHypothesisResponse.model_validate(h, from_attributes=True) for h in hyps
        ],
        actions=action_responses,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
    )


def transition_investigation_stage(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: Role,
    investigation_id: uuid.UUID,
    payload: StageTransitionRequest,
) -> InvestigationDetail:
    inv = _get_investigation_or_404(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    target = payload.target_stage

    if target in MANAGER_GATED_STAGES and STAGE_INDEX[target] > STAGE_INDEX[inv.current_stage]:
        if actor_role != Role.QUALITY_MANAGER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Advancing to {target} crosses a mandatory Quality Manager approval gate"
                ),
            )
        confirmed_count = db.execute(
            select(func.count(RootCauseHypothesis.id)).where(
                RootCauseHypothesis.investigation_id == inv.id,
                RootCauseHypothesis.organization_id == organization_id,
                RootCauseHypothesis.status == "confirmed",
            )
        ).scalar_one()
        if int(confirmed_count) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Cannot advance past D4 without a Quality Manager-confirmed root cause"
                ),
            )

    prev_stage = inv.current_stage
    inv.current_stage = target
    if payload.containment_notes is not None:
        inv.containment_notes = payload.containment_notes
    if target == "D8":
        inv.status = "closed"
        inv.closed_date = datetime.now(UTC).date()
    elif inv.status == "open" and STAGE_INDEX[target] >= STAGE_INDEX["D2"]:
        inv.status = "in_progress"
    inv.updated_at = datetime.now(UTC)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="investigation.stage_transitioned",
        resource_type="investigation",
        resource_id=str(inv.id),
        details={"from_stage": prev_stage, "to_stage": target, "notes": payload.notes},
    )
    db.flush()
    return get_investigation_detail(
        db, organization_id=organization_id, investigation_id=inv.id
    )


def add_hypothesis(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    investigation_id: uuid.UUID,
    payload: AddHypothesisRequest,
) -> InvestigationDetail:
    inv = _get_investigation_or_404(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    if payload.supporting_document_id:
        doc = db.execute(
            select(Document).where(
                Document.id == payload.supporting_document_id,
                Document.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Supporting document not found",
            )

    hyp = RootCauseHypothesis(
        organization_id=organization_id,
        investigation_id=inv.id,
        description=payload.description.strip(),
        evidence_summary=payload.evidence_summary,
        supporting_document_id=payload.supporting_document_id,
        status="hypothesis",
        confidence=payload.confidence,
        proposed_by=actor_id,
    )
    db.add(hyp)
    inv.updated_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="hypothesis.proposed",
        resource_type="investigation",
        resource_id=str(inv.id),
        details={"hypothesis_id": str(hyp.id), "status": "hypothesis"},
    )
    return get_investigation_detail(
        db, organization_id=organization_id, investigation_id=inv.id
    )


def approve_hypothesis(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    investigation_id: uuid.UUID,
    hypothesis_id: uuid.UUID,
    payload: ApproveHypothesisRequest,
) -> InvestigationDetail:
    inv = _get_investigation_or_404(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    hyp = db.execute(
        select(RootCauseHypothesis).where(
            RootCauseHypothesis.id == hypothesis_id,
            RootCauseHypothesis.investigation_id == inv.id,
            RootCauseHypothesis.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if hyp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Root-cause hypothesis not found",
        )

    hyp.status = payload.decision
    hyp.reviewer_id = actor_id
    hyp.reviewed_at = datetime.now(UTC)
    hyp.review_notes = payload.review_notes
    inv.updated_at = datetime.now(UTC)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="hypothesis.reviewed",
        resource_type="investigation",
        resource_id=str(inv.id),
        details={"hypothesis_id": str(hyp.id), "decision": payload.decision},
    )
    db.flush()
    return get_investigation_detail(
        db, organization_id=organization_id, investigation_id=inv.id
    )


def add_corrective_action(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    investigation_id: uuid.UUID,
    payload: AddActionRequest,
) -> InvestigationDetail:
    inv = _get_investigation_or_404(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    if payload.root_cause_id:
        rc = db.execute(
            select(RootCauseHypothesis).where(
                RootCauseHypothesis.id == payload.root_cause_id,
                RootCauseHypothesis.investigation_id == inv.id,
                RootCauseHypothesis.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if rc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked root-cause hypothesis not found",
            )

    impl_status = (
        "implemented_awaiting_verification"
        if payload.action_status == "implemented"
        else "unknown_insufficient_evidence"
    )
    act = CorrectiveAction(
        organization_id=organization_id,
        investigation_id=inv.id,
        root_cause_id=payload.root_cause_id,
        action_type=payload.action_type,
        description=payload.description.strip(),
        action_status=payload.action_status,
        implementation_status=impl_status,
        due_date=payload.due_date,
        implemented_at=datetime.now(UTC) if payload.action_status == "implemented" else None,
        created_by=actor_id,
        owner_id=actor_id,
    )
    db.add(act)
    inv.updated_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="action.created",
        resource_type="investigation",
        resource_id=str(inv.id),
        details={"action_id": str(act.id), "action_type": act.action_type},
    )
    return get_investigation_detail(
        db, organization_id=organization_id, investigation_id=inv.id
    )


def add_verification(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AddVerificationRequest,
) -> VerificationResponse:
    act = db.execute(
        select(CorrectiveAction).where(
            CorrectiveAction.id == action_id,
            CorrectiveAction.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Corrective action not found",
        )

    if payload.verification_status == "verified_effective":
        has_notes = bool(payload.evidence_notes and len(payload.evidence_notes.strip()) >= 5)
        if not has_notes and not payload.evidence_document_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Marking an action verified_effective requires evidence_notes or "
                    "supporting evidence_document_id"
                ),
            )

    if payload.evidence_document_id:
        doc = db.execute(
            select(Document).where(
                Document.id == payload.evidence_document_id,
                Document.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evidence document not found",
            )

    now = datetime.now(UTC)
    ver = Verification(
        organization_id=organization_id,
        corrective_action_id=act.id,
        method=payload.method.strip(),
        verification_status=payload.verification_status,
        verification_result=payload.verification_result.strip(),
        observation_period_days=payload.observation_period_days,
        verified_by=actor_id,
        verified_at=now,
        evidence_document_id=payload.evidence_document_id,
        evidence_notes=payload.evidence_notes,
        is_effective=(payload.verification_status == "verified_effective"),
    )
    db.add(ver)
    act.implementation_status = payload.verification_status
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="action.verified",
        resource_type="corrective_action",
        resource_id=str(act.id),
        details={
            "verification_id": str(ver.id),
            "verification_status": ver.verification_status,
        },
    )
    return VerificationResponse.model_validate(ver, from_attributes=True)


def add_recurrence_event(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AddRecurrenceRequest,
) -> RecurrenceEventResponse:
    act = db.execute(
        select(CorrectiveAction).where(
            CorrectiveAction.id == action_id,
            CorrectiveAction.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if act is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Corrective action not found",
        )
    if payload.quality_record_id:
        qr_exists = db.execute(
            select(QualityRecord.id).where(
                QualityRecord.id == payload.quality_record_id,
                QualityRecord.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if qr_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Quality record not found",
            )
    if payload.related_recall_id:
        rc_exists = db.execute(
            select(RecallCampaign.id).where(
                RecallCampaign.id == payload.related_recall_id,
                RecallCampaign.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if rc_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Recall campaign not found",
            )

    rec = RecurrenceEvent(
        organization_id=organization_id,
        related_action_id=act.id,
        related_recall_id=payload.related_recall_id,
        quality_record_id=payload.quality_record_id,
        evidence_excerpt=payload.evidence_excerpt.strip(),
        recorded_by=actor_id,
    )
    db.add(rec)
    act.implementation_status = "recurrence_observed"
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="action.recurrence_observed",
        resource_type="corrective_action",
        resource_id=str(act.id),
        details={"recurrence_id": str(rec.id)},
    )
    return RecurrenceEventResponse.model_validate(rec, from_attributes=True)
