"""Milestone 5 API endpoints: Provenance-Backed Evidence Graph & Bounded Recursive Traversal."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.schemas.graph import (
    ConfirmGraphEdgeRequest,
    GraphAnchorsResponse,
    GraphEdgeResponse,
    GraphNeighborhoodResponse,
    GraphRebuildResponse,
)
from app.services.graph import (
    confirm_graph_edge,
    get_graph_neighborhood,
    list_graph_anchors,
    rebuild_organization_graph,
)

router = APIRouter(tags=["evidence-graph"])


@router.get("/graph/anchors", response_model=GraphAnchorsResponse)
def get_graph_anchors(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> GraphAnchorsResponse:
    return list_graph_anchors(db, organization_id=ctx.organization.id)


@router.post("/graph/rebuild", response_model=GraphRebuildResponse)
def post_rebuild_graph(
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> GraphRebuildResponse:
    summary = rebuild_organization_graph(db, organization_id=ctx.organization.id)
    db.commit()
    return summary


@router.post("/graph/edges/{edge_id}/confirm", response_model=GraphEdgeResponse)
def post_confirm_graph_edge(
    edge_id: UUID,
    payload: ConfirmGraphEdgeRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> GraphEdgeResponse:
    edge = confirm_graph_edge(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        edge_id=edge_id,
        payload=payload,
    )
    db.commit()
    return edge


@router.get("/graph/{entity_type}/{entity_id}", response_model=GraphNeighborhoodResponse)
def get_graph_by_anchor(
    entity_type: str,
    entity_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    depth: Annotated[int, Query(ge=1, le=2)] = 2,
    max_nodes: Annotated[int, Query(ge=5, le=80)] = 40,
    relationship_types: Annotated[list[str] | None, Query()] = None,
    verification_statuses: Annotated[list[str] | None, Query()] = None,
    include_candidates: Annotated[bool, Query()] = True,
) -> GraphNeighborhoodResponse:
    return get_graph_neighborhood(
        db,
        organization_id=ctx.organization.id,
        entity_type=entity_type,
        entity_id=entity_id,
        depth=depth,
        max_nodes=max_nodes,
        relationship_types=relationship_types,
        verification_statuses=verification_statuses,
        include_candidates=include_candidates,
    )
