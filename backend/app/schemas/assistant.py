"""Pydantic v2 schemas for Milestone 7 Evidence-Grounded Investigation Assistant."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.retrieval import SearchFilters, SearchMode, SearchResultItem


class AssistantQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    retrieval_mode: SearchMode = "hybrid_graph_rerank"
    top_k: int = Field(default=8, ge=1, le=20)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    model_name: str | None = Field(default=None, max_length=120)


class AssistantClaimItem(BaseModel):
    statement: str
    evidence_codes: list[str]
    claim_kind: Literal["documented_fact", "hypothesis", "open_gap"] = "documented_fact"
    supported: bool = True
    support_reason: str


class AssistantContradictionItem(BaseModel):
    description: str
    evidence_codes: list[str]
    source: Literal["deterministic_check", "model_extracted"] = "deterministic_check"


class AssistantQueryResponse(BaseModel):
    run_id: UUID
    query: str
    provider: str
    model_name: str
    prompt_version: str
    retrieval_mode: SearchMode
    abstained: bool
    abstention_reason: str | None = None
    citation_valid: bool
    outcome: Literal["grounded", "abstained", "rejected_citation_guard", "error"]
    summary: str
    claims: list[AssistantClaimItem] = Field(default_factory=list)
    unsupported_claims_rejected: list[str] = Field(default_factory=list)
    rejected_citation_codes: list[str] = Field(default_factory=list)
    contradictions: list[AssistantContradictionItem] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    evidence_drawer: list[SearchResultItem] = Field(default_factory=list)
    claim_support_rate: float
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    created_at: datetime


class ModelRunSummary(BaseModel):
    id: UUID
    run_type: str
    provider: str
    model_name: str
    prompt_version: str
    retrieval_mode: str
    query_text: str
    retrieved_evidence_codes: list[str]
    rejected_citation_codes: list[str]
    unsupported_claims_count: int
    total_claims_count: int
    claim_support_rate: float
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    abstained: bool
    citation_valid: bool
    outcome: str
    created_at: datetime


class AssistantEvaluateRequest(BaseModel):
    split: Literal["dev_tuning", "held_out_test", "fresh_held_out", "all"] = "held_out_test"
    retrieval_mode: SearchMode = "hybrid_graph_rerank"
    model_name: str | None = Field(default=None, max_length=120)
    run_name: str = Field(default="NHTSA Grounded RAG Evaluation", max_length=120)


class AssistantQuestionEvalResult(BaseModel):
    question_id: str
    query_category: str
    abstained: bool
    expected_abstention: bool
    citation_valid: bool
    claims_count: int
    supported_claims_count: int
    rejected_citations_count: int
    latency_ms: float
    outcome: str


class AssistantEvaluateResponse(BaseModel):
    evaluation_id: UUID
    run_name: str
    split: str
    provider: str
    model_name: str
    prompt_version: str
    retrieval_mode: str
    questions_evaluated: int
    citation_validity_rate: float
    citation_coverage: float
    claim_support_rate: float
    unsupported_claim_rate: float
    citation_guard_rejection_rate: float
    abstention_accuracy: float
    abstention_false_negative_rate: float
    abstention_false_positive_rate: float
    total_prompt_tokens: int
    total_completion_tokens: int
    latency_ms_p50: float
    latency_ms_p95: float
    per_question: list[AssistantQuestionEvalResult]
