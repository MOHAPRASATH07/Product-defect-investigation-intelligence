"""Pydantic v2 schemas for Milestone 5 Provenance-Backed Evidence Graph."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class GraphNodeResponse(BaseModel):
    node_key: str
    entity_type: str
    entity_id: UUID
    label: str
    subtitle: str | None = None
    verification_status: str = "verified"
    is_anchor: bool = False
    hop_distance: int = 0
    metadata: dict[str, str | int | bool | None] = Field(default_factory=dict)


class GraphEdgeResponse(BaseModel):
    id: UUID
    source_type: str
    source_id: UUID
    source_label: str | None = None
    relationship_type: str
    target_type: str
    target_id: UUID
    target_label: str | None = None
    source_field: str
    source_url_or_file: str | None = None
    verification_status: str
    verification_rule: str
    is_causal: bool
    human_reviewed: bool
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    evidence_excerpt: str | None = None
    provenance_id: UUID | None = None
    created_method: str
    created_at: datetime


class GraphNeighborhoodResponse(BaseModel):
    anchor: GraphNodeResponse
    depth: int
    max_nodes: int
    truncated: bool
    nodes: list[GraphNodeResponse]
    edges: list[GraphEdgeResponse]
    edge_counts_by_type: dict[str, int]


class GraphAnchorSummary(BaseModel):
    entity_type: str
    entity_id: UUID
    label: str
    subtitle: str | None = None
    verification_status: str


class GraphAnchorsResponse(BaseModel):
    total_edges: int
    edge_counts_by_type: dict[str, int]
    anchors: list[GraphAnchorSummary]


class GraphRebuildResponse(BaseModel):
    edges_created: int
    edges_updated: int
    total_edges: int
    edge_counts_by_type: dict[str, int]


class ConfirmGraphEdgeRequest(BaseModel):
    decision: Literal["human_confirmed", "rejected"]
    review_notes: str | None = Field(default=None, max_length=1000)
