"""Milestone 2 Step 3: mapping_templates + import_batches mapping metadata + FORCE RLS.

Revision ID: 0005_milestone2_step3_mapping
Revises: 0004_milestone2_step2_inspection
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_milestone2_step3_mapping"
down_revision = "0004_milestone2_step2_inspection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mapping_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source_domain", sa.String(length=50), nullable=False, server_default="nhtsa"),
        sa.Column("mapping_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            name=op.f("fk_mapping_templates_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_mapping_templates_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mapping_templates")),
        sa.UniqueConstraint(
            "organization_id",
            "name",
            "version",
            name="uq_mapping_templates_org_name_ver",
        ),
    )
    op.create_index(
        op.f("ix_mapping_templates_organization_id"),
        "mapping_templates",
        ["organization_id"],
    )

    op.execute("ALTER TABLE mapping_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE mapping_templates FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY mapping_templates_tenant_isolation ON mapping_templates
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

    op.add_column(
        "import_batches",
        sa.Column("mapping_template_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "import_batches",
        sa.Column("mapping_confirmed_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "import_batches",
        sa.Column("mapping_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "import_batches",
        sa.Column("mapping_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_import_batches_mapping_template_id_mapping_templates"),
        "import_batches",
        "mapping_templates",
        ["mapping_template_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_import_batches_mapping_confirmed_by_users"),
        "import_batches",
        "users",
        ["mapping_confirmed_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_import_batches_mapping_template_id"),
        "import_batches",
        ["mapping_template_id"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_import_batches_mapping_template_id"), table_name="import_batches")
    op.drop_constraint(
        op.f("fk_import_batches_mapping_confirmed_by_users"),
        "import_batches",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_import_batches_mapping_template_id_mapping_templates"),
        "import_batches",
        type_="foreignkey",
    )
    op.drop_column("import_batches", "mapping_snapshot")
    op.drop_column("import_batches", "mapping_confirmed_at")
    op.drop_column("import_batches", "mapping_confirmed_by")
    op.drop_column("import_batches", "mapping_template_id")

    op.execute("DROP POLICY IF EXISTS mapping_templates_tenant_isolation ON mapping_templates")
    op.drop_table("mapping_templates")
