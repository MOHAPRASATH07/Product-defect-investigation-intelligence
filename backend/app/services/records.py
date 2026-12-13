"""Tenant-scoped queries, provenance linkage, and safe human edits for Quality Records."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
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
from app.schemas.organization import AuditEventResponse
from app.schemas.records import (
    ComponentBrief,
    ManufacturerBrief,
    PartBrief,
    ProvenanceDetail,
    QualityRecordDetail,
    QualityRecordsPageResponse,
    QualityRecordSummary,
    RecallCampaignBrief,
    RecallCampaignDetail,
    RecallCampaignsPageResponse,
    RecallCampaignSummary,
    RecallRemedyBrief,
    UpdateQualityRecordRequest,
)
from app.schemas.upload import DocumentSummary
from app.services.audit import record_audit_event


def _find_linked_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    campno: str | None,
    source_document_id: uuid.UUID | None = None,
) -> list[DocumentSummary]:
    conditions = [Document.document_type.in_(["pdf", "docx"])]
    if campno:
        like_pat = f"%{campno}%"
        conditions.append(
            or_(
                Document.original_filename.ilike(like_pat),
                Document.source_url.ilike(like_pat),
                Document.id == source_document_id,
            )
            if source_document_id
            else or_(
                Document.original_filename.ilike(like_pat),
                Document.source_url.ilike(like_pat),
            )
        )
    elif source_document_id:
        conditions.append(Document.id == source_document_id)
    else:
        return []

    docs = (
        db.execute(
            select(Document)
            .where(Document.organization_id == organization_id, *conditions)
            .order_by(Document.original_filename.asc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    return [DocumentSummary.model_validate(d, from_attributes=True) for d in docs]


def _to_record_summary(row: Any) -> QualityRecordSummary:
    qr, mfg_name, comp_name, part_raw, is_anom, campno, date_warn, batch_id, src_row, filename = row
    desc = qr.corrected_description or qr.defect_description
    preview = (desc[:180] + "...") if desc and len(desc) > 180 else desc
    return QualityRecordSummary(
        id=qr.id,
        record_type=qr.record_type,
        external_reference=qr.external_reference,
        status=qr.status,
        date_status=qr.date_status,
        incident_date=qr.incident_date,
        manufacturer_name=mfg_name,
        component_name=comp_name,
        part_number_raw=part_raw,
        is_anomalous_part_string=bool(is_anom) if is_anom is not None else False,
        recall_campaign_id=qr.recall_campaign_id,
        campno=campno,
        date_range_warning=bool(date_warn) if date_warn is not None else False,
        defect_description_preview=preview,
        has_human_correction=bool(qr.corrected_description and qr.corrected_description.strip()),
        source_filename=filename,
        batch_id=batch_id,
        source_row=src_row,
        updated_at=qr.updated_at,
    )


def list_quality_records(
    db: Session,
    *,
    organization_id: uuid.UUID,
    q: str | None = None,
    record_type: str | None = None,
    date_status: str | None = None,
    status_filter: str | None = None,
    batch_id: uuid.UUID | None = None,
    campno: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> QualityRecordsPageResponse:
    base_joins = (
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
        .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
        .join(Document, SourceProvenance.document_id == Document.id)
        .outerjoin(Manufacturer, QualityRecord.manufacturer_id == Manufacturer.id)
        .outerjoin(Component, QualityRecord.component_id == Component.id)
        .outerjoin(Part, QualityRecord.part_id == Part.id)
        .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
    )

    filters: list[Any] = [QualityRecord.organization_id == organization_id]
    if record_type:
        filters.append(QualityRecord.record_type == record_type)
    if date_status:
        filters.append(QualityRecord.date_status == date_status)
    if status_filter:
        filters.append(QualityRecord.status == status_filter)
    if batch_id:
        filters.append(SourceProvenance.batch_id == batch_id)
    if campno:
        filters.append(RecallCampaign.campno == campno.strip())
    if date_from:
        filters.append(QualityRecord.incident_date >= date_from)
    if date_to:
        filters.append(QualityRecord.incident_date <= date_to)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        filters.append(
            or_(
                QualityRecord.external_reference.ilike(pat),
                QualityRecord.defect_description.ilike(pat),
                QualityRecord.corrected_description.ilike(pat),
                Manufacturer.name.ilike(pat),
                Component.name.ilike(pat),
                Part.part_number_raw.ilike(pat),
                RecallCampaign.campno.ilike(pat),
            )
        )

    count_stmt = (
        select(func.count(QualityRecord.id))
        .select_from(QualityRecord)
        .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
        .outerjoin(Manufacturer, QualityRecord.manufacturer_id == Manufacturer.id)
        .outerjoin(Component, QualityRecord.component_id == Component.id)
        .outerjoin(Part, QualityRecord.part_id == Part.id)
        .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
        .where(*filters)
    )
    total = int(db.execute(count_stmt).scalar_one())

    counts_rows = db.execute(
        select(QualityRecord.record_type, func.count(QualityRecord.id))
        .where(QualityRecord.organization_id == organization_id)
        .group_by(QualityRecord.record_type)
    ).all()
    counts_by_type = {str(rt): int(cnt) for rt, cnt in counts_rows}

    rows = db.execute(
        base_joins.where(*filters)
        .order_by(QualityRecord.incident_date.desc().nulls_last(), QualityRecord.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return QualityRecordsPageResponse(
        total=total,
        limit=limit,
        offset=offset,
        counts_by_type=counts_by_type,
        items=[_to_record_summary(r) for r in rows],
    )


def get_quality_record_detail(
    db: Session,
    *,
    organization_id: uuid.UUID,
    record_id: uuid.UUID,
) -> QualityRecordDetail:
    row = db.execute(
        select(
            QualityRecord,
            SourceProvenance,
            Document,
            Manufacturer,
            Component,
            Part,
            RecallCampaign,
            RecallRemedy,
        )
        .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
        .join(Document, SourceProvenance.document_id == Document.id)
        .outerjoin(Manufacturer, QualityRecord.manufacturer_id == Manufacturer.id)
        .outerjoin(Component, QualityRecord.component_id == Component.id)
        .outerjoin(Part, QualityRecord.part_id == Part.id)
        .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
        .outerjoin(RecallRemedy, RecallRemedy.recall_campaign_id == RecallCampaign.id)
        .where(
            QualityRecord.id == record_id,
            QualityRecord.organization_id == organization_id,
        )
    ).one_or_none()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quality record not found",
        )

    qr, prov, doc, mfg, comp, part, camp, remedy = row

    linked_docs = _find_linked_documents(
        db,
        organization_id=organization_id,
        campno=camp.campno if camp else None,
        source_document_id=doc.id if doc.document_type in {"pdf", "docx"} else None,
    )

    events = (
        db.execute(
            select(AuditEvent)
            .where(
                AuditEvent.organization_id == organization_id,
                AuditEvent.resource_type == "quality_record",
                AuditEvent.resource_id == str(qr.id),
            )
            .order_by(AuditEvent.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )

    return QualityRecordDetail(
        id=qr.id,
        organization_id=qr.organization_id,
        record_type=qr.record_type,
        external_reference=qr.external_reference,
        status=qr.status,
        date_status=qr.date_status,
        incident_date=qr.incident_date,
        severity_flags=qr.severity_flags,
        defect_description=qr.defect_description,
        corrected_description=qr.corrected_description,
        manufacturer=ManufacturerBrief.model_validate(mfg, from_attributes=True) if mfg else None,
        component=ComponentBrief.model_validate(comp, from_attributes=True) if comp else None,
        part=PartBrief.model_validate(part, from_attributes=True) if part else None,
        recall_campaign=(
            RecallCampaignBrief.model_validate(camp, from_attributes=True) if camp else None
        ),
        recall_remedy=(
            RecallRemedyBrief.model_validate(remedy, from_attributes=True) if remedy else None
        ),
        provenance=ProvenanceDetail(
            provenance_id=prov.id,
            batch_id=prov.batch_id,
            import_file_id=prov.import_file_id,
            document_id=doc.id,
            original_filename=doc.original_filename,
            document_sha256=doc.sha256,
            source_url=doc.source_url,
            source_row=prov.source_row,
            source_record_key=prov.source_record_key,
            imported_at=prov.imported_at,
            raw_payload=prov.raw_payload,
        ),
        linked_documents=linked_docs,
        edit_history=[AuditEventResponse.model_validate(e, from_attributes=True) for e in events],
        created_at=qr.created_at,
        updated_at=qr.updated_at,
    )


def update_quality_record(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: UpdateQualityRecordRequest,
) -> QualityRecordDetail:
    qr = db.execute(
        select(QualityRecord).where(
            QualityRecord.id == record_id,
            QualityRecord.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if qr is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quality record not found",
        )

    changes: dict[str, Any] = {}
    if payload.corrected_description is not None:
        new_corr = payload.corrected_description.strip() or None
        if new_corr != qr.corrected_description:
            changes["corrected_description"] = {
                "before": qr.corrected_description,
                "after": new_corr,
            }
            qr.corrected_description = new_corr

    if payload.status is not None and payload.status != qr.status:
        changes["status"] = {"before": qr.status, "after": payload.status}
        qr.status = payload.status

    if changes:
        qr.updated_at = datetime.now(UTC)
        record_audit_event(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            event_type="quality_record.corrected",
            resource_type="quality_record",
            resource_id=str(qr.id),
            details=changes,
        )
        db.flush()

    return get_quality_record_detail(db, organization_id=organization_id, record_id=qr.id)


def list_recall_campaigns(
    db: Session,
    *,
    organization_id: uuid.UUID,
    q: str | None = None,
    date_range_warning: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RecallCampaignsPageResponse:
    filters: list[Any] = [RecallCampaign.organization_id == organization_id]
    if date_range_warning is not None:
        filters.append(RecallCampaign.date_range_warning == date_range_warning)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        filters.append(
            or_(
                RecallCampaign.campno.ilike(pat),
                RecallCampaign.mfg_campno.ilike(pat),
                RecallCampaign.defect_summary.ilike(pat),
                Manufacturer.name.ilike(pat),
                RecallRemedy.remedy_summary.ilike(pat),
            )
        )

    total = int(
        db.execute(
            select(func.count(RecallCampaign.id))
            .select_from(RecallCampaign)
            .outerjoin(Manufacturer, RecallCampaign.manufacturer_id == Manufacturer.id)
            .outerjoin(RecallRemedy, RecallRemedy.recall_campaign_id == RecallCampaign.id)
            .where(*filters)
        ).scalar_one()
    )

    rec_count_subq = (
        select(
            QualityRecord.recall_campaign_id.label("cid"),
            func.count(QualityRecord.id).label("cnt"),
        )
        .where(QualityRecord.organization_id == organization_id)
        .group_by(QualityRecord.recall_campaign_id)
        .subquery()
    )

    rows = db.execute(
        select(
            RecallCampaign,
            Manufacturer.name,
            RecallRemedy.remedy_summary,
            func.coalesce(rec_count_subq.c.cnt, 0),
        )
        .outerjoin(Manufacturer, RecallCampaign.manufacturer_id == Manufacturer.id)
        .outerjoin(RecallRemedy, RecallRemedy.recall_campaign_id == RecallCampaign.id)
        .outerjoin(rec_count_subq, rec_count_subq.c.cid == RecallCampaign.id)
        .where(*filters)
        .order_by(
            RecallCampaign.report_received_date.desc().nulls_last(),
            RecallCampaign.campno.asc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        RecallCampaignSummary(
            id=camp.id,
            campno=camp.campno,
            mfg_campno=camp.mfg_campno,
            manufacturer_name=mfg_name,
            influenced_by=camp.influenced_by,
            potential_units_affected=camp.potential_units_affected,
            report_received_date=camp.report_received_date,
            mfg_begin_date=camp.mfg_begin_date,
            mfg_end_date=camp.mfg_end_date,
            date_range_warning=camp.date_range_warning,
            remedy_summary=remedy_sum,
            linked_records_count=int(cnt),
        )
        for camp, mfg_name, remedy_sum, cnt in rows
    ]
    return RecallCampaignsPageResponse(total=total, limit=limit, offset=offset, items=items)


def get_recall_campaign_detail(
    db: Session,
    *,
    organization_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> RecallCampaignDetail:
    row = db.execute(
        select(RecallCampaign, Manufacturer, RecallRemedy)
        .outerjoin(Manufacturer, RecallCampaign.manufacturer_id == Manufacturer.id)
        .outerjoin(RecallRemedy, RecallRemedy.recall_campaign_id == RecallCampaign.id)
        .where(
            RecallCampaign.id == campaign_id,
            RecallCampaign.organization_id == organization_id,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recall campaign not found",
        )
    camp, mfg, remedy = row

    rec_page = list_quality_records(
        db,
        organization_id=organization_id,
        campno=camp.campno,
        limit=100,
        offset=0,
    )
    linked_docs = _find_linked_documents(db, organization_id=organization_id, campno=camp.campno)

    return RecallCampaignDetail(
        campaign=RecallCampaignBrief.model_validate(camp, from_attributes=True),
        manufacturer=ManufacturerBrief.model_validate(mfg, from_attributes=True) if mfg else None,
        remedy=RecallRemedyBrief.model_validate(remedy, from_attributes=True) if remedy else None,
        linked_records=rec_page.items,
        linked_documents=linked_docs,
    )
