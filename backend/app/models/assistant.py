"""Milestone 7 ORM model: Immutable audit telemetry for grounded LLM assistant runs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ModelRun(Base):
    """Persisted audit log for RAG assistant queries, citations, tokens, and abstentions."""

    __tablename__ = "model_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    run_type: Mapped[str] = mapped_column(String(40), nullable=False, default="rag_query")
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    retrieval_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    retrieved_evidence_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    rejected_citation_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    unsupported_claims_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_claims_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    claim_support_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    citation_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
