"""Milestone 5: Provenance-backed graph_edges table with FORCE ROW LEVEL SECURITY.

Revision ID: 0008_m5_evidence_graph
Revises: 0007_m4_8d_suppliers
Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_m5_evidence_graph"
down_revision = "0007_m4_8d_suppliers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "graph_edges",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=True),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_label", sa.String(length=255), nullable=True),
        sa.Column("source_field", sa.String(length=120), nullable=False),
        sa.Column("source_url_or_file", sa.String(length=500), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=40),
            nullable=False,
            server_default="structurally_linked_not_causal",
        ),
        sa.Column("verification_rule", sa.String(length=300), nullable=False),
        sa.Column("is_causal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("human_reviewed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_method",
            sa.String(length=60),
            nullable=False,
            server_default="deterministic_extraction",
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
            name=op.f("fk_graph_edges_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_graph_edges_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_graph_edges_provenance_id_source_provenance"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_graph_edges")),
        sa.UniqueConstraint(
            "organization_id",
            "source_type",
            "source_id",
            "relationship_type",
            "target_type",
            "target_id",
            name="uq_graph_edges_org_triple",
        ),
    )
    op.create_index(op.f("ix_graph_edges_organization_id"), "graph_edges", ["organization_id"])
    op.create_index(
        op.f("ix_graph_edges_relationship_type"), "graph_edges", ["relationship_type"]
    )
    op.create_index(
        op.f("ix_graph_edges_verification_status"), "graph_edges", ["verification_status"]
    )
    op.create_index(
        "ix_graph_edges_org_source", "graph_edges", ["organization_id", "source_type", "source_id"]
    )
    op.create_index(
        "ix_graph_edges_org_target", "graph_edges", ["organization_id", "target_type", "target_id"]
    )

    op.execute("ALTER TABLE graph_edges ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE graph_edges FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY graph_edges_tenant_isolation ON graph_edges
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
    op.execute("DROP POLICY IF EXISTS graph_edges_tenant_isolation ON graph_edges")
    op.drop_table("graph_edges")
