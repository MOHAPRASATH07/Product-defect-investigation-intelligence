"""Milestone 2 Step 2: document_pages + import_files.inspection_summary + FORCE RLS.

Revision ID: 0004_milestone2_step2_inspection
Revises: 0003_milestone2_uploads_batches
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_milestone2_step2_inspection"
down_revision = "0003_milestone2_uploads_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "import_files",
        sa.Column("inspection_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    op.create_table(
        "document_pages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("extraction_method", sa.String(length=40), nullable=False),
        sa.Column("confidence", sa.String(length=20), nullable=False, server_default="high"),
        sa.Column(
            "tables_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "warnings_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("image_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_document_pages_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_pages_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_pages")),
        sa.UniqueConstraint("document_id", "page_number", name="uq_document_pages_doc_page"),
    )
    op.create_index(
        op.f("ix_document_pages_organization_id"),
        "document_pages",
        ["organization_id"],
    )
    op.create_index(
        op.f("ix_document_pages_document_id"),
        "document_pages",
        ["document_id"],
    )

    op.execute("ALTER TABLE document_pages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_pages FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY document_pages_tenant_isolation ON document_pages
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
    op.execute("DROP POLICY IF EXISTS document_pages_tenant_isolation ON document_pages")
    op.drop_table("document_pages")
    op.drop_column("import_files", "inspection_summary")
