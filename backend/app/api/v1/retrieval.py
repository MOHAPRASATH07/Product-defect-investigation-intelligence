"""Milestone 6 API endpoints: Hybrid Search, Corpus Indexing, and Evaluation Benchmarks."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.schemas.retrieval import (
    EvaluationDashboardResponse,
    IndexCorpusResponse,
    RetrievalEvaluationResponse,
    RunBenchmarkRequest,
    SearchRequest,
    SearchResponse,
)
from app.services.evaluation import list_retrieval_evaluations, run_retrieval_benchmarks
from app.services.retrieval import index_organization_corpus, search_organization_evidence

router = APIRouter(tags=["retrieval-and-evaluation"])


@router.post("/search/index", response_model=IndexCorpusResponse)
def post_index_corpus(
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> IndexCorpusResponse:
    summary = index_organization_corpus(db, organization_id=ctx.organization.id)
    db.commit()
    return summary


@router.post("/search", response_model=SearchResponse)
def post_search(
    payload: SearchRequest,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> SearchResponse:
    return search_organization_evidence(
        db,
        organization_id=ctx.organization.id,
        query=payload.query,
        mode=payload.mode,
        top_k=payload.top_k,
        filters=payload.filters,
        include_graph_paths=payload.include_graph_paths,
    )


@router.get("/evaluations", response_model=EvaluationDashboardResponse)
def get_evaluations(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> EvaluationDashboardResponse:
    return list_retrieval_evaluations(db, organization_id=ctx.organization.id, limit=limit)


@router.post("/evaluations/run", response_model=list[RetrievalEvaluationResponse])
def post_run_benchmarks(
    payload: RunBenchmarkRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[RetrievalEvaluationResponse]:
    runs = run_retrieval_benchmarks(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        payload=payload,
    )
    db.commit()
    return runs
