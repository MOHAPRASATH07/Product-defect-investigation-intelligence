"""Pydantic v2 schemas for Milestone 6 Hybrid Retrieval, Indexing, and Benchmarks."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

SearchMode = Literal[
    "exact",
    "keyword",
    "dense",
    "hybrid",
    "hybrid_graph",
    "hybrid_graph_rerank",
]


class SearchFilters(BaseModel):
    manufacturer: str | None = Field(default=None, max_length=255)
    part_number: str | None = Field(default=None, max_length=255)
    campno: str | None = Field(default=None, max_length=64)
    source_type: str | None = Field(default=None, max_length=40)
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    mode: SearchMode = "hybrid_graph_rerank"
    top_k: int = Field(default=10, ge=1, le=50)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    include_graph_paths: bool = True


class SearchGraphPath(BaseModel):
    source_label: str | None = None
    relationship_type: str
    target_label: str | None = None
    verification_status: str
    is_causal: bool
    evidence_excerpt: str | None = None


class SearchResultItem(BaseModel):
    evidence_item_id: UUID
    evidence_code: str
    source_type: str
    source_id: UUID
    document_id: UUID | None = None
    page_number: int | None = None
    source_row: int | None = None
    external_reference: str | None = None
    campno: str | None = None
    manufacturer_name: str | None = None
    part_number: str | None = None
    component_name: str | None = None
    incident_date: date | None = None
    score: float
    match_signals: list[str] = Field(default_factory=list)
    snippet: str
    graph_paths: list[SearchGraphPath] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    latency_ms: float
    embedding_model: str | None = None
    reranker_model: str | None = None
    total_candidates_considered: int
    results: list[SearchResultItem]


class IndexCorpusResponse(BaseModel):
    evidence_items_created: int
    evidence_items_updated: int
    chunks_created: int
    embeddings_created: int
    embedding_model: str
    total_evidence_items: int
    total_chunks: int
    total_embeddings: int


class RunBenchmarkRequest(BaseModel):
    split: Literal["dev_tuning", "held_out_test", "all"] = "held_out_test"
    top_k: int = Field(default=5, ge=1, le=20)
    include_colbert: bool = True
    run_name_prefix: str = Field(default="NHTSA Ground Truth Ablation", max_length=80)


class RetrievalEvaluationResponse(BaseModel):
    id: UUID
    organization_id: UUID
    run_name: str
    experiment_code: str
    split: str
    config_json: dict[str, Any]
    metrics_json: dict[str, Any]
    latency_ms_p50: float
    latency_ms_p95: float
    created_at: datetime


class EvaluationDashboardResponse(BaseModel):
    total_runs: int
    corpus_stats: dict[str, int]
    runs: list[RetrievalEvaluationResponse]
