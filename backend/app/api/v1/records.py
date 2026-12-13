"""Quality Records Explorer (Screens 8-9) and Recall Campaigns API endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.schemas.records import (
    QualityRecordDetail,
    QualityRecordsPageResponse,
    RecallCampaignDetail,
    RecallCampaignsPageResponse,
    UpdateQualityRecordRequest,
)
from app.services.records import (
    get_quality_record_detail,
    get_recall_campaign_detail,
    list_quality_records,
    list_recall_campaigns,
    update_quality_record,
)

router = APIRouter(tags=["quality-records"])


@router.get("/quality-records", response_model=QualityRecordsPageResponse)
def get_quality_records(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query()] = None,
    record_type: Annotated[str | None, Query()] = None,
    date_status: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    batch_id: Annotated[UUID | None, Query()] = None,
    campno: Annotated[str | None, Query()] = None,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QualityRecordsPageResponse:
    return list_quality_records(
        db,
        organization_id=ctx.organization.id,
        q=q,
        record_type=record_type,
        date_status=date_status,
        status_filter=status,
        batch_id=batch_id,
        campno=campno,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get("/quality-records/{record_id}", response_model=QualityRecordDetail)
def get_quality_record(
    record_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> QualityRecordDetail:
    return get_quality_record_detail(
        db,
        organization_id=ctx.organization.id,
        record_id=record_id,
    )


@router.patch("/quality-records/{record_id}", response_model=QualityRecordDetail)
def patch_quality_record(
    record_id: UUID,
    payload: UpdateQualityRecordRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER, Role.QUALITY_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> QualityRecordDetail:
    detail = update_quality_record(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        record_id=record_id,
        payload=payload,
    )
    db.commit()
    return detail


@router.get("/recall-campaigns", response_model=RecallCampaignsPageResponse)
def get_recall_campaigns(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query()] = None,
    date_range_warning: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RecallCampaignsPageResponse:
    return list_recall_campaigns(
        db,
        organization_id=ctx.organization.id,
        q=q,
        date_range_warning=date_range_warning,
        limit=limit,
        offset=offset,
    )


@router.get("/recall-campaigns/{campaign_id}", response_model=RecallCampaignDetail)
def get_recall_campaign(
    campaign_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> RecallCampaignDetail:
    return get_recall_campaign_detail(
        db,
        organization_id=ctx.organization.id,
        campaign_id=campaign_id,
    )
