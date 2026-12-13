"""Milestone 2 Step 4: validation_issues, source_provenance, separated entities, FORCE RLS.

Revision ID: 0006_milestone2_step4_validation_approval
Revises: 0005_milestone2_step3_mapping
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_m2_step4_validation_import"
down_revision = "0005_milestone2_step3_mapping"
branch_labels = None
depends_on = None

NEW_TENANT_TABLES = (
    "validation_issues",
    "source_provenance",
    "manufacturers",
    "components",
    "parts",
    "recall_campaigns",
    "recall_remedies",
    "quality_records",
)


def upgrade() -> None:
    op.add_column(
        "import_batches",
        sa.Column("validation_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "import_batches",
        sa.Column("approval_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    op.create_table(
        "validation_issues",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("import_file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("source_record_key", sa.String(length=120), nullable=True),
        sa.Column("field_name", sa.String(length=120), nullable=False),
        sa.Column("issue_type", sa.String(length=50), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.Column("parsed_value", sa.Text(), nullable=True),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
        sa.Column("classification", sa.String(length=60), nullable=False),
        sa.Column("confidence", sa.String(length=20), nullable=False, server_default="high"),
        sa.Column("human_reviewed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_validation_issues_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batches.id"],
            name=op.f("fk_validation_issues_batch_id_import_batches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["import_file_id"],
            ["import_files.id"],
            name=op.f("fk_validation_issues_import_file_id_import_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_validation_issues_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_validation_issues")),
    )
    op.create_index(
        op.f("ix_validation_issues_organization_id"), "validation_issues", ["organization_id"]
    )
    op.create_index(op.f("ix_validation_issues_batch_id"), "validation_issues", ["batch_id"])
    op.create_index(
        op.f("ix_validation_issues_import_file_id"), "validation_issues", ["import_file_id"]
    )
    op.create_index(op.f("ix_validation_issues_issue_type"), "validation_issues", ["issue_type"])
    op.create_index(op.f("ix_validation_issues_severity"), "validation_issues", ["severity"])

    op.create_table(
        "source_provenance",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("import_file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("source_record_key", sa.String(length=120), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_source_provenance_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batches.id"],
            name=op.f("fk_source_provenance_batch_id_import_batches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_source_provenance_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["import_file_id"],
            ["import_files.id"],
            name=op.f("fk_source_provenance_import_file_id_import_files"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_provenance")),
        sa.UniqueConstraint(
            "organization_id",
            "batch_id",
            "import_file_id",
            "source_row",
            name="uq_provenance_org_batch_file_row",
        ),
    )
    op.create_index(
        op.f("ix_source_provenance_organization_id"), "source_provenance", ["organization_id"]
    )
    op.create_index(op.f("ix_source_provenance_batch_id"), "source_provenance", ["batch_id"])

    op.create_table(
        "manufacturers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_manufacturers_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_manufacturers_provenance_id_source_provenance"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_manufacturers")),
        sa.UniqueConstraint(
            "organization_id", "normalized_name", name="uq_manufacturers_org_norm_name"
        ),
    )
    op.create_index(op.f("ix_manufacturers_organization_id"), "manufacturers", ["organization_id"])

    op.create_table(
        "components",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("component_code", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_components_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_components")),
        sa.UniqueConstraint(
            "organization_id", "normalized_name", name="uq_components_org_norm_name"
        ),
    )
    op.create_index(op.f("ix_components_organization_id"), "components", ["organization_id"])

    op.create_table(
        "parts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("manufacturer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("part_number_raw", sa.Text(), nullable=False),
        sa.Column("part_number_normalized", sa.String(length=255), nullable=True),
        sa.Column(
            "is_anomalous_part_string",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_parts_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["manufacturer_id"],
            ["manufacturers.id"],
            name=op.f("fk_parts_manufacturer_id_manufacturers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_parts_provenance_id_source_provenance"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parts")),
        sa.UniqueConstraint("organization_id", "part_number_raw", name="uq_parts_org_part_raw"),
    )
    op.create_index(op.f("ix_parts_organization_id"), "parts", ["organization_id"])

    op.create_table(
        "recall_campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campno", sa.String(length=64), nullable=False),
        sa.Column("mfg_campno", sa.String(length=120), nullable=True),
        sa.Column("manufacturer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("influenced_by", sa.String(length=64), nullable=True),
        sa.Column("potential_units_affected", sa.Integer(), nullable=True),
        sa.Column("report_received_date", sa.Date(), nullable=True),
        sa.Column("mfg_begin_date", sa.Date(), nullable=True),
        sa.Column("mfg_end_date", sa.Date(), nullable=True),
        sa.Column(
            "date_range_warning", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("defect_summary", sa.Text(), nullable=True),
        sa.Column("consequence_summary", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("do_not_drive", sa.String(length=20), nullable=True),
        sa.Column("park_outside", sa.String(length=20), nullable=True),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_recall_campaigns_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["manufacturer_id"],
            ["manufacturers.id"],
            name=op.f("fk_recall_campaigns_manufacturer_id_manufacturers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_recall_campaigns_provenance_id_source_provenance"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recall_campaigns")),
        sa.UniqueConstraint("organization_id", "campno", name="uq_recall_campaigns_org_campno"),
    )
    op.create_index(
        op.f("ix_recall_campaigns_organization_id"), "recall_campaigns", ["organization_id"]
    )
    op.create_index(op.f("ix_recall_campaigns_campno"), "recall_campaigns", ["campno"])

    op.create_table(
        "recall_remedies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recall_campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("remedy_summary", sa.Text(), nullable=False),
        sa.Column("owner_notification_date", sa.Date(), nullable=True),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_recall_remedies_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recall_campaign_id"],
            ["recall_campaigns.id"],
            name=op.f("fk_recall_remedies_recall_campaign_id_recall_campaigns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_recall_remedies_provenance_id_source_provenance"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recall_remedies")),
        sa.UniqueConstraint(
            "organization_id", "recall_campaign_id", name="uq_recall_remedies_org_campaign"
        ),
    )
    op.create_index(
        op.f("ix_recall_remedies_organization_id"), "recall_remedies", ["organization_id"]
    )

    op.create_table(
        "quality_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("record_type", sa.String(length=40), nullable=False),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("manufacturer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("component_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("part_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recall_campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("defect_description", sa.Text(), nullable=True),
        sa.Column("corrected_description", sa.Text(), nullable=True),
        sa.Column("incident_date", sa.Date(), nullable=True),
        sa.Column("date_status", sa.String(length=40), nullable=False, server_default="valid"),
        sa.Column(
            "severity_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="imported"),
        sa.Column("provenance_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_quality_records_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["manufacturer_id"],
            ["manufacturers.id"],
            name=op.f("fk_quality_records_manufacturer_id_manufacturers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["component_id"],
            ["components.id"],
            name=op.f("fk_quality_records_component_id_components"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_quality_records_part_id_parts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recall_campaign_id"],
            ["recall_campaigns.id"],
            name=op.f("fk_quality_records_recall_campaign_id_recall_campaigns"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["provenance_id"],
            ["source_provenance.id"],
            name=op.f("fk_quality_records_provenance_id_source_provenance"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_records")),
        sa.UniqueConstraint(
            "organization_id", "provenance_id", name="uq_quality_records_org_provenance"
        ),
    )
    op.create_index(
        op.f("ix_quality_records_organization_id"), "quality_records", ["organization_id"]
    )
    op.create_index(
        op.f("ix_quality_records_external_reference"), "quality_records", ["external_reference"]
    )

    for tbl in NEW_TENANT_TABLES:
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
    for tbl in reversed(NEW_TENANT_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl}")
        op.drop_table(tbl)

    op.drop_column("import_batches", "approval_summary")
    op.drop_column("import_batches", "validation_summary")
