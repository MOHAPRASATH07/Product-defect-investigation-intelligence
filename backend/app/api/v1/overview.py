"""Milestone 8 API endpoint: SQL-Aggregated Overview Dashboard (Screen 2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context
from app.db.session import get_db
from app.schemas.overview import OverviewResponse
from app.services.overview import get_organization_overview

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=OverviewResponse)
def get_overview(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> OverviewResponse:
    return get_organization_overview(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
    )
