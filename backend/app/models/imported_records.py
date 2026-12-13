"""Provenance and separated master/defect ORM models populated on batch approval."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SourceProvenance(Base):
    """Immutable raw source row and unmapped columns for every approved row."""

    __tablename__ = "source_provenance"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "batch_id",
            "import_file_id",
            "source_row",
            name="uq_provenance_org_batch_file_row",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    import_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    source_record_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class Manufacturer(Base):
    """Filing OEM / vehicle or equipment manufacturer (distinct from upstream supplier)."""

    __tablename__ = "manufacturers"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "normalized_name",
            name="uq_manufacturers_org_norm_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    provenance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source_provenance.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class Component(Base):
    """Normalized component taxonomy entry (COMPNAME / COMPDESC)."""

    __tablename__ = "components"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "normalized_name",
            name="uq_components_org_norm_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    component_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Part(Base):
    """Part record preserving raw part strings and anomaly flag (MFR_COMP_PTNO)."""

    __tablename__ = "parts"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "part_number_raw",
            name="uq_parts_org_part_raw",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    manufacturer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("manufacturers.id", ondelete="SET NULL"),
        nullable=True,
    )
    part_number_raw: Mapped[str] = mapped_column(Text, nullable=False)
    part_number_normalized: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_anomalous_part_string: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source_provenance.id", ondelete="SET NULL"),
        nullable=True,
    )


class RecallCampaign(Base):
    """Public recall campaign (CAMPNO) preserving date-range anomaly flag."""

    __tablename__ = "recall_campaigns"
    __table_args__ = (
        UniqueConstraint("organization_id", "campno", name="uq_recall_campaigns_org_campno"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    campno: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mfg_campno: Mapped[str | None] = mapped_column(String(120), nullable=True)
    manufacturer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("manufacturers.id", ondelete="SET NULL"),
        nullable=True,
    )
    influenced_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    potential_units_affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    report_received_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    mfg_begin_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    mfg_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_range_warning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    defect_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    consequence_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    do_not_drive: Mapped[str | None] = mapped_column(String(20), nullable=True)
    park_outside: Mapped[str | None] = mapped_column(String(20), nullable=True)
    provenance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source_provenance.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class RecallRemedy(Base):
    """Public recall remedy (CORRECTIVE_ACTION) — strictly separate from factory CAPA."""

    __tablename__ = "recall_remedies"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "recall_campaign_id",
            name="uq_recall_remedies_org_campaign",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recall_campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recall_campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    remedy_summary: Mapped[str] = mapped_column(Text, nullable=False)
    owner_notification_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    provenance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source_provenance.id", ondelete="SET NULL"),
        nullable=True,
    )


class QualityRecord(Base):
    """Imported incident / defect / NCR / recall-row record linked to SourceProvenance."""

    __tablename__ = "quality_records"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "provenance_id",
            name="uq_quality_records_org_provenance",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    record_type: Mapped[str] = mapped_column(String(40), nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    manufacturer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("manufacturers.id", ondelete="SET NULL"),
        nullable=True,
    )
    component_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="SET NULL"),
        nullable=True,
    )
    part_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parts.id", ondelete="SET NULL"),
        nullable=True,
    )
    recall_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recall_campaigns.id", ondelete="SET NULL"),
        nullable=True,
    )
    defect_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    incident_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_status: Mapped[str] = mapped_column(String(40), nullable=False, default="valid")
    severity_flags: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="imported")
    provenance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source_provenance.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
