"""Milestone 6: evidence_items, document_chunks, document_embeddings, & retrieval_evaluations.

Revision ID: 0009_m6_retrieval_eval
Revises: 0008_m5_evidence_graph
Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0009_m6_retrieval_eval"
down_revision = "0008_m5_evidence_graph"
branch_labels = None
depends_on = None

M6_TABLES = (
    "evidence_items",
    "document_chunks",
    "document_embeddings",
    "retrieval_evaluations",
)


def upgrade() -> None:
    op.create_table(
        "evidence_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_code", sa.String(length=32), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("source_row", sa.Integer(), nullable=True),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("campno", sa.String(length=64), nullable=True),
        sa.Column("manufacturer_name", sa.String(length=255), nullable=True),
        sa.Column("part_number", sa.String(length=255), nullable=True),
        sa.Column("component_name", sa.String(length=255), nullable=True),
        sa.Column("incident_date", sa.Date(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english', "
                "coalesce(external_reference, '') || ' ' || "
                "coalesce(campno, '') || ' ' || "
                "coalesce(manufacturer_name, '') || ' ' || "
                "coalesce(part_number, '') || ' ' || "
                "coalesce(component_name, '') || ' ' || "
                "content)",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_evidence_items_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_evidence_items_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_items")),
        sa.UniqueConstraint(
            "organization_id", "source_type", "source_id", name="uq_evidence_items_org_source"
        ),
        sa.UniqueConstraint(
            "organization_id", "evidence_code", name="uq_evidence_items_org_code"
        ),
    )
    op.create_index(
        op.f("ix_evidence_items_organization_id"), "evidence_items", ["organization_id"]
    )
    op.create_index(op.f("ix_evidence_items_source_type"), "evidence_items", ["source_type"])
    op.create_index(
        op.f("ix_evidence_items_external_reference"), "evidence_items", ["external_reference"]
    )
    op.create_index(op.f("ix_evidence_items_campno"), "evidence_items", ["campno"])
    op.create_index(
        "ix_evidence_items_tsv", "evidence_items", ["tsv"], postgresql_using="gin"
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', chunk_text)", persisted=True),
            nullable=False,
        ),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_document_chunks_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_item_id"],
            ["evidence_items.id"],
            name=op.f("fk_document_chunks_evidence_item_id_evidence_items"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint(
            "evidence_item_id", "chunk_index", name="uq_document_chunks_item_idx"
        ),
    )
    op.create_index(
        op.f("ix_document_chunks_organization_id"), "document_chunks", ["organization_id"]
    )
    op.create_index(
        op.f("ix_document_chunks_evidence_item_id"), "document_chunks", ["evidence_item_id"]
    )
    op.create_index(
        "ix_document_chunks_tsv", "document_chunks", ["tsv"], postgresql_using="gin"
    )

    op.create_table(
        "document_embeddings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_document_embeddings_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_document_embeddings_chunk_id_document_chunks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_embeddings")),
        sa.UniqueConstraint("chunk_id", "model_name", name="uq_doc_embeddings_chunk_model"),
    )
    op.create_index(
        op.f("ix_document_embeddings_organization_id"),
        "document_embeddings",
        ["organization_id"],
    )
    op.create_index(op.f("ix_document_embeddings_chunk_id"), "document_embeddings", ["chunk_id"])
    op.create_index(
        op.f("ix_document_embeddings_model_name"), "document_embeddings", ["model_name"]
    )

    op.create_table(
        "retrieval_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_name", sa.String(length=160), nullable=False),
        sa.Column("experiment_code", sa.String(length=32), nullable=False),
        sa.Column("split", sa.String(length=32), nullable=False, server_default="held_out_test"),
        sa.Column(
            "config_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "metrics_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("latency_ms_p50", sa.Float(), nullable=False, server_default="0"),
        sa.Column("latency_ms_p95", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_retrieval_evaluations_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_retrieval_evaluations_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retrieval_evaluations")),
    )
    op.create_index(
        op.f("ix_retrieval_evaluations_organization_id"),
        "retrieval_evaluations",
        ["organization_id"],
    )
    op.create_index(
        op.f("ix_retrieval_evaluations_experiment_code"),
        "retrieval_evaluations",
        ["experiment_code"],
    )

    for tbl in M6_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {tbl}_tenant_isolation ON {tbl}
            USING (
                organization_id = NULLIF(
                    current_setting('app.current_organization_id', true), ''
                )::uuid
            )
            WITH CHECK (
                organization_id = NULLIF(
                    current_setting('app.current_organization_id', true), ''
                )::uuid
            )
            """
        )


def downgrade() -> None:
    for tbl in reversed(M6_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl}")
        op.drop_table(tbl)
