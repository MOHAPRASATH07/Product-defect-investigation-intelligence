"""Milestone 7 API endpoints: Evidence-Grounded Investigation Assistant & Model Runs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.schemas.assistant import (
    AssistantEvaluateRequest,
    AssistantEvaluateResponse,
    AssistantQueryRequest,
    AssistantQueryResponse,
    ModelRunSummary,
)
from app.services.assistant import (
    evaluate_assistant_rag,
    list_model_runs,
    query_investigation_assistant,
)

router = APIRouter(tags=["assistant"])


@router.post("/assistant/query", response_model=AssistantQueryResponse)
def post_assistant_query(
    payload: AssistantQueryRequest,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistantQueryResponse:
    res = query_investigation_assistant(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        payload=payload,
    )
    db.commit()
    return res


@router.get("/assistant/runs", response_model=list[ModelRunSummary])
def get_assistant_runs(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ModelRunSummary]:
    return list_model_runs(db, organization_id=ctx.organization.id, limit=limit)


@router.post("/assistant/evaluate", response_model=AssistantEvaluateResponse)
def post_evaluate_assistant(
    payload: AssistantEvaluateRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssistantEvaluateResponse:
    report = evaluate_assistant_rag(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        payload=payload,
    )
    db.commit()
    return report
