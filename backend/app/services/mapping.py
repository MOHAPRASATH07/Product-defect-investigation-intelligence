"""Configurable schema mapping suggestions, strict human confirmation, and versioned templates."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.import_batch import ImportBatch, ImportFile, ProcessingJob
from app.models.mapping_template import MappingTemplate
from app.schemas.mapping import (
    CanonicalFieldDef,
    ConfirmBatchMappingRequest,
    FileMappingSuggestions,
    MappingSuggestionItem,
    MappingSuggestionsResponse,
)
from app.services.audit import record_audit_event

CANONICAL_FIELDS: tuple[CanonicalFieldDef, ...] = (
    # Source & Cross-File Identifiers
    CanonicalFieldDef(
        name="source_record_id",
        label="Source Record ID",
        group="identifiers",
        expected_type="text",
        description="Upstream source line or record ID (e.g., RECORD_ID, CMPLID, ODINO).",
    ),
    CanonicalFieldDef(
        name="campaign_number",
        label="Recall Campaign Number (CAMPNO)",
        group="identifiers",
        expected_type="text",
        description="Official recall campaign identifier (e.g., 23V236000).",
    ),
    CanonicalFieldDef(
        name="manufacturer_campaign_number",
        label="Manufacturer Campaign Number",
        group="identifiers",
        expected_type="text",
        description="OEM-assigned campaign number (MFGCAMPNO).",
    ),
    CanonicalFieldDef(
        name="investigation_number",
        label="Investigation Action Number",
        group="identifiers",
        expected_type="text",
        description="Official defect investigation ID (e.g., PE22004 / NHTSA_ACTION_NUMBER).",
    ),
    CanonicalFieldDef(
        name="external_incident_ref",
        label="External Incident / NCR Reference",
        group="identifiers",
        expected_type="text",
        description="Company NCR, complaint, or incident reference number.",
    ),
    # Separated Master Entities (Manufacturer vs Supplier)
    CanonicalFieldDef(
        name="manufacturer_name",
        label="Filing Manufacturer (OEM)",
        group="entities",
        expected_type="text",
        description=(
            "Filing vehicle/equipment manufacturer (MFGNAME / MFR_NAME). Not upstream supplier."
        ),
    ),
    CanonicalFieldDef(
        name="supplier_name",
        label="Upstream Supplier Name",
        group="entities",
        expected_type="text",
        description="Explicit component supplier name from authorized company/supplier data.",
    ),
    CanonicalFieldDef(
        name="supplier_code",
        label="Upstream Supplier Code",
        group="entities",
        expected_type="text",
        description="Authorized company vendor/supplier identifier.",
    ),
    # Components, Parts & Revisions
    CanonicalFieldDef(
        name="component_name",
        label="Component Taxonomy Name",
        group="parts",
        expected_type="text",
        description="Component category or assembly name (COMPNAME / COMPDESC).",
    ),
    CanonicalFieldDef(
        name="mfr_component_name",
        label="Manufacturer Component Name",
        group="parts",
        expected_type="text",
        description="Manufacturer-specific component label (MFR_COMP_NAME).",
    ),
    CanonicalFieldDef(
        name="part_number_raw",
        label="Part Number (Raw Source String)",
        group="parts",
        expected_type="text",
        description="Raw part number string (MFR_COMP_PTNO / Part_No) preserving dirty prose.",
    ),
    CanonicalFieldDef(
        name="part_description",
        label="Part Description",
        group="parts",
        expected_type="text",
        description="Component or part description text (MFR_COMP_DESC).",
    ),
    CanonicalFieldDef(
        name="revision_code",
        label="Part Revision Code",
        group="parts",
        expected_type="text",
        description="Engineering revision code for traceability.",
    ),
    CanonicalFieldDef(
        name="make",
        label="Product / Vehicle Make",
        group="parts",
        expected_type="text",
        description="Product or vehicle make (MAKE / MAKETXT).",
    ),
    CanonicalFieldDef(
        name="model",
        label="Product / Vehicle Model",
        group="parts",
        expected_type="text",
        description="Product or vehicle model (MODEL / MODELTXT).",
    ),
    CanonicalFieldDef(
        name="model_year",
        label="Model Year",
        group="parts",
        expected_type="text",
        description="Model year value (YEAR / YEARTXT).",
    ),
    # Defect Descriptions, Public Recall Remedy & Internal CAPA (Separated!)
    CanonicalFieldDef(
        name="defect_description",
        label="Defect / Nonconformance Description",
        group="defect_and_remedy",
        expected_type="text",
        description="Primary defect narrative (DESC_DEFECT / CDESCR / NC_Desc / SUMMARY).",
    ),
    CanonicalFieldDef(
        name="consequence_summary",
        label="Safety / Quality Consequence",
        group="defect_and_remedy",
        expected_type="text",
        description="Safety or operational consequence (CONEQUENCE_DEFECT).",
    ),
    CanonicalFieldDef(
        name="recall_remedy_text",
        label="Public Recall Remedy (Not Internal CAPA)",
        group="defect_and_remedy",
        expected_type="text",
        description="NHTSA CORRECTIVE_ACTION text describing public recall remedy.",
    ),
    CanonicalFieldDef(
        name="capa_action_text",
        label="Internal Factory CAPA / SCAR Action",
        group="company_capa",
        expected_type="text",
        description="Authorized company SCAR/CAPA action (never auto-mapped from NHTSA remedies).",
    ),
    CanonicalFieldDef(
        name="verification_status",
        label="CAPA Effectiveness Verification Status",
        group="company_capa",
        expected_type="text",
        description="Authorized company verification status (absent in NHTSA public data).",
    ),
    CanonicalFieldDef(
        name="notes",
        label="Notes / Additional Context",
        group="defect_and_remedy",
        expected_type="text",
        description="Supplemental recall or investigation notes (NOTES / SUBJECT).",
    ),
    CanonicalFieldDef(
        name="influenced_by",
        label="Influenced By (NHTSA Source)",
        group="defect_and_remedy",
        expected_type="text",
        description="NHTSA INFLUENCED_BY attribution (MFR / ODI / etc.).",
    ),
    CanonicalFieldDef(
        name="potential_affected_units",
        label="Potential Affected Units",
        group="defect_and_remedy",
        expected_type="integer",
        description="Estimated affected unit count (POTAFF).",
    ),
    CanonicalFieldDef(
        name="do_not_drive",
        label="Do Not Drive Advisory Flag",
        group="defect_and_remedy",
        expected_type="text",
        description="NHTSA DO_NOT_DRIVE flag.",
    ),
    CanonicalFieldDef(
        name="park_outside",
        label="Park Outside Advisory Flag",
        group="defect_and_remedy",
        expected_type="text",
        description="NHTSA PARK_OUTSIDE flag.",
    ),
    # Dates & Status
    CanonicalFieldDef(
        name="incident_date",
        label="Incident / Failure Date",
        group="dates_and_status",
        expected_type="date",
        description="Failure or incident raised date (FAILDATE / Raised_On).",
    ),
    CanonicalFieldDef(
        name="report_received_date",
        label="Report Received Date",
        group="dates_and_status",
        expected_type="date",
        description="Date report was received by agency or team (RCDATE / LDATE).",
    ),
    CanonicalFieldDef(
        name="mfg_begin_date",
        label="Manufacturing Begin Date",
        group="dates_and_status",
        expected_type="date",
        description="Production start date (BGMAN). Preserves raw value on inverted ranges.",
    ),
    CanonicalFieldDef(
        name="mfg_end_date",
        label="Manufacturing End Date",
        group="dates_and_status",
        expected_type="date",
        description="Production end date (ENDMAN).",
    ),
    CanonicalFieldDef(
        name="opened_date",
        label="Opened / Owner Notification Date",
        group="dates_and_status",
        expected_type="date",
        description="Investigation opened date or notification date (ODATE).",
    ),
    CanonicalFieldDef(
        name="closed_date",
        label="Closed Date",
        group="dates_and_status",
        expected_type="date",
        description="Investigation closed date (CDATE).",
    ),
    CanonicalFieldDef(
        name="ncr_status",
        label="Record Status",
        group="dates_and_status",
        expected_type="text",
        description="Workflow or nonconformance status.",
    ),
    CanonicalFieldDef(
        name="severity",
        label="Severity / Crash / Fire Indicator",
        group="dates_and_status",
        expected_type="text",
        description="Severity classification or incident indicator.",
    ),
)

CANONICAL_FIELDS_BY_NAME: dict[str, CanonicalFieldDef] = {f.name: f for f in CANONICAL_FIELDS}

# Exact normalized column name -> (canonical_field, confidence, is_ambiguous, reason)
_EXACT_ALIASES: dict[str, tuple[str, str, bool, str]] = {
    "record_id": ("source_record_id", "high", False, "Exact match to NHTSA RECORD_ID"),
    "cmplid": ("source_record_id", "high", False, "Exact match to NHTSA CMPLID"),
    "odino": ("external_incident_ref", "high", False, "Exact match to NHTSA ODINO"),
    "campno": ("campaign_number", "high", False, "Exact match to NHTSA CAMPNO"),
    "campaign_no": ("campaign_number", "high", False, "Alias match to recall campaign_number"),
    "campaign_number": ("campaign_number", "high", False, "Exact canonical match"),
    "mfgcampno": ("manufacturer_campaign_number", "high", False, "Exact match to NHTSA MFGCAMPNO"),
    "nhtsa_action_number": (
        "investigation_number",
        "high",
        False,
        "Exact match to NHTSA_ACTION_NUMBER",
    ),
    "investigation_id": ("investigation_number", "high", False, "Alias to investigation_number"),
    "ncr_id": ("external_incident_ref", "high", False, "Alias to external_incident_ref"),
    "incident_id": ("external_incident_ref", "high", False, "Alias to external_incident_ref"),
    "mfgname": ("manufacturer_name", "high", False, "Exact NHTSA filing manufacturer (MFGNAME)"),
    "mfr_name": ("manufacturer_name", "high", False, "Exact NHTSA filing manufacturer (MFR_NAME)"),
    "manufacturer_name": ("manufacturer_name", "high", False, "Exact canonical match"),
    "manufacturer": ("manufacturer_name", "medium", True, "Verify OEM vs upstream supplier"),
    "vendor_code": ("supplier_code", "high", False, "Alias match to supplier_code"),
    "supplier_code": ("supplier_code", "high", False, "Exact canonical match"),
    "supplier_id": ("supplier_code", "high", False, "Alias match to supplier_code"),
    "vendor_id": ("supplier_code", "high", False, "Alias match to supplier_code"),
    "supplier_name": ("supplier_name", "high", False, "Exact canonical match"),
    "vendor_name": ("supplier_name", "high", False, "Alias match to supplier_name"),
    "compname": ("component_name", "high", False, "Exact match to NHTSA COMPNAME"),
    "compdesc": ("component_name", "high", False, "Exact match to NHTSA COMPDESC"),
    "component_name": ("component_name", "high", False, "Exact canonical match"),
    "mfr_comp_name": ("mfr_component_name", "high", False, "Exact match to MFR_COMP_NAME"),
    "mfr_comp_ptno": ("part_number_raw", "high", False, "Exact match to NHTSA MFR_COMP_PTNO"),
    "part_no": ("part_number_raw", "high", False, "Alias match to part_number_raw"),
    "part_number": ("part_number_raw", "high", False, "Alias match to part_number_raw"),
    "part_number_raw": ("part_number_raw", "high", False, "Exact canonical match"),
    "mfr_comp_desc": ("part_description", "high", False, "Exact match to MFR_COMP_DESC"),
    "revision": ("revision_code", "high", False, "Alias match to revision_code"),
    "revision_code": ("revision_code", "high", False, "Exact canonical match"),
    "make": ("make", "high", False, "Exact canonical match"),
    "maketxt": ("make", "high", False, "Exact match to NHTSA MAKETXT"),
    "model": ("model", "high", False, "Exact canonical match"),
    "modeltxt": ("model", "high", False, "Exact match to NHTSA MODELTXT"),
    "year": ("model_year", "high", False, "Alias match to model_year"),
    "yeartxt": ("model_year", "high", False, "Exact match to NHTSA YEARTXT"),
    "model_year": ("model_year", "high", False, "Exact canonical match"),
    "desc_defect": ("defect_description", "high", False, "Exact match to NHTSA DESC_DEFECT"),
    "cdescr": ("defect_description", "high", False, "Exact match to NHTSA CDESCR"),
    "nc_desc": ("defect_description", "high", False, "Alias match to defect_description"),
    "defect_description": ("defect_description", "high", False, "Exact canonical match"),
    "summary": (
        "defect_description",
        "medium",
        True,
        "Ambiguous narrative summary; verify target field",
    ),
    "conequence_defect": (
        "consequence_summary",
        "high",
        False,
        "Exact match to NHTSA CONEQUENCE_DEFECT",
    ),
    "consequence_summary": ("consequence_summary", "high", False, "Exact canonical match"),
    "notes": ("notes", "high", False, "Exact match to NOTES"),
    "subject": ("notes", "medium", True, "Investigation subject line; confirm notes vs defect"),
    "influenced_by": ("influenced_by", "high", False, "Exact match to NHTSA INFLUENCED_BY"),
    "potaff": ("potential_affected_units", "high", False, "Exact match to NHTSA POTAFF"),
    "do_not_drive": ("do_not_drive", "high", False, "Exact match to NHTSA DO_NOT_DRIVE"),
    "park_outside": ("park_outside", "high", False, "Exact match to NHTSA PARK_OUTSIDE"),
    "faildate": ("incident_date", "high", False, "Exact match to NHTSA FAILDATE"),
    "raised_on": ("incident_date", "high", False, "Alias match to incident_date"),
    "incident_date": ("incident_date", "high", False, "Exact canonical match"),
    "rcdate": ("report_received_date", "high", False, "Exact match to NHTSA RCDATE"),
    "ldate": ("report_received_date", "medium", True, "NHTSA LDATE; verify report_received_date"),
    "bgman": ("mfg_begin_date", "high", False, "Exact match to NHTSA BGMAN"),
    "endman": ("mfg_end_date", "high", False, "Exact match to NHTSA ENDMAN"),
    "odate": (
        "opened_date",
        "medium",
        True,
        "ODATE differs between NHTSA INV (opened) and RCL (owner notice); confirm",
    ),
    "cdate": ("closed_date", "high", False, "Exact match to NHTSA CDATE"),
    "status": ("ncr_status", "medium", True, "Generic status field; verify domain status target"),
    "severity": ("severity", "high", False, "Exact canonical match"),
    "capa_action": ("capa_action_text", "high", False, "Alias match to capa_action_text"),
    "verification_status": (
        "verification_status",
        "high",
        False,
        "Exact canonical match",
    ),
}


def _normalize_col(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    return cleaned


def _suggest_single_column(
    source_column: str,
    inferred_type: str,
    sample_values: list[str],
    source_domain: str,
) -> MappingSuggestionItem:
    if source_column.startswith("(empty_col_"):
        return MappingSuggestionItem(
            source_column=source_column,
            inferred_type=inferred_type,
            sample_values=sample_values,
            suggested_field=None,
            confidence="unmatched",
            reason="Empty column header; map manually or select Ignore with an explicit reason.",
            is_ambiguous=True,
            requires_confirmation=True,
            suggested_action="ignore",
        )

    norm = _normalize_col(source_column)
    if norm in {"corrective_action", "remedy"}:
        if source_domain == "nhtsa":
            return MappingSuggestionItem(
                source_column=source_column,
                inferred_type=inferred_type,
                sample_values=sample_values,
                suggested_field="recall_remedy_text",
                confidence="high",
                reason=(
                    "NHTSA recall domain: maps to public recall_remedy_text (never factory CAPA)."
                ),
                is_ambiguous=False,
                requires_confirmation=True,
                suggested_action="map",
            )
        return MappingSuggestionItem(
            source_column=source_column,
            inferred_type=inferred_type,
            sample_values=sample_values,
            suggested_field="capa_action_text",
            confidence="medium",
            reason="Ambiguous in non-NHTSA domain: verify internal CAPA vs public recall remedy.",
            is_ambiguous=True,
            requires_confirmation=True,
            suggested_action="map",
        )

    match = _EXACT_ALIASES.get(norm)
    if match is not None:
        field_name, confidence, is_ambiguous, reason = match
        field_def = CANONICAL_FIELDS_BY_NAME[field_name]
        if (
            field_def.expected_type == "date"
            and inferred_type not in {"date_yyyymmdd", "date_iso", "empty"}
        ):
            confidence = "medium"
            is_ambiguous = True
            reason = f"{reason}; inferred sample type is {inferred_type!r} (check date format)."
        return MappingSuggestionItem(
            source_column=source_column,
            inferred_type=inferred_type,
            sample_values=sample_values,
            suggested_field=field_name,
            confidence=confidence,  # type: ignore[arg-type]
            reason=reason,
            is_ambiguous=is_ambiguous,
            requires_confirmation=True,
            suggested_action="map",
        )

    return MappingSuggestionItem(
        source_column=source_column,
        inferred_type=inferred_type,
        sample_values=sample_values,
        suggested_field=None,
        confidence="unmatched",
        reason=(
            "No deterministic canonical alias matched; select target field or Ignore with reason."
        ),
        is_ambiguous=True,
        requires_confirmation=True,
        suggested_action="map",
    )


def _get_inspected_tabular_files(
    db: Session,
    batch: ImportBatch,
) -> tuple[list[tuple[ImportFile, Document]], int]:
    rows = db.execute(
        select(ImportFile, Document)
        .join(Document, ImportFile.document_id == Document.id)
        .where(
            ImportFile.batch_id == batch.id,
            ImportFile.organization_id == batch.organization_id,
        )
        .order_by(ImportFile.created_at.asc())
    ).all()

    tabular: list[tuple[ImportFile, Document]] = []
    non_tabular = 0
    for imp_file, doc in rows:
        if doc.document_type in {"csv", "tsv", "xlsx"}:
            if imp_file.processing_status != "inspected" or not imp_file.inspection_summary:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Tabular file '{doc.original_filename}' must be inspected before mapping"
                    ),
                )
            tabular.append((imp_file, doc))
        else:
            non_tabular += 1
    return tabular, non_tabular


def suggest_mappings_for_batch(
    db: Session,
    *,
    batch: ImportBatch,
    template_id: uuid.UUID | None = None,
) -> MappingSuggestionsResponse:
    """Generate deterministic or template-backed suggestions (never auto-approved)."""
    template: MappingTemplate | None = None
    template_by_col: dict[str, dict[str, Any]] = {}
    if template_id is not None:
        template = db.execute(
            select(MappingTemplate).where(
                MappingTemplate.id == template_id,
                MappingTemplate.organization_id == batch.organization_id,
            )
        ).scalar_one_or_none()
        if template is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Mapping template not found",
            )
        for item in template.mapping_json.get("columns", []):
            src_col = item.get("source_column")
            if src_col:
                template_by_col[src_col] = item

    tabular_rows, non_tabular_count = _get_inspected_tabular_files(db, batch)
    file_suggestions: list[FileMappingSuggestions] = []

    for imp_file, doc in tabular_rows:
        profiles = (imp_file.inspection_summary or {}).get("column_profiles", [])
        items: list[MappingSuggestionItem] = []
        for col in profiles:
            col_name = str(col.get("name", ""))
            inferred_type = str(col.get("inferred_type", "text"))
            samples = [str(s) for s in col.get("sample_values", [])]

            if col_name in template_by_col:
                tpl_item = template_by_col[col_name]
                action = str(tpl_item.get("action", "map"))
                target = tpl_item.get("canonical_field")
                items.append(
                    MappingSuggestionItem(
                        source_column=col_name,
                        inferred_type=inferred_type,
                        sample_values=samples,
                        suggested_field=target if action == "map" else None,
                        confidence="high",
                        reason=(
                            f"Loaded from saved template '{template.name}' v{template.version}; "
                            "human confirmation still required."
                        ),
                        is_ambiguous=False,
                        requires_confirmation=True,
                        suggested_action="ignore" if action == "ignore" else "map",
                    )
                )
            else:
                items.append(
                    _suggest_single_column(col_name, inferred_type, samples, batch.source_domain)
                )

        file_suggestions.append(
            FileMappingSuggestions(
                import_file_id=imp_file.id,
                document_id=doc.id,
                original_filename=doc.original_filename,
                row_count=imp_file.row_count,
                encoding_detected=imp_file.encoding_detected,
                suggestions=items,
            )
        )

    return MappingSuggestionsResponse(
        batch_id=batch.id,
        source_domain=batch.source_domain,
        applied_template_id=template.id if template else None,
        applied_template_name=template.name if template else None,
        applied_template_version=template.version if template else None,
        tabular_files=file_suggestions,
        non_tabular_files_count=non_tabular_count,
    )


def confirm_batch_mapping(
    db: Session,
    *,
    batch: ImportBatch,
    actor_id: uuid.UUID,
    req: ConfirmBatchMappingRequest,
) -> tuple[ImportBatch, MappingTemplate | None]:
    """Validate strict human confirmation and optionally create a versioned MappingTemplate."""
    if batch.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify mapping on an already approved import batch",
        )

    tabular_rows, _ = _get_inspected_tabular_files(db, batch)
    if not tabular_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch has no inspected tabular files to map",
        )

    expected_columns: set[str] = set()
    for imp_file, _doc in tabular_rows:
        for col in (imp_file.inspection_summary or {}).get("column_profiles", []):
            expected_columns.add(str(col.get("name", "")))

    submitted_by_col: dict[str, dict[str, Any]] = {}
    used_canonical_targets: set[str] = set()

    for decision in req.columns:
        if not decision.confirmed_by_human:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Column '{decision.source_column}' lacks explicit human confirmation "
                    "(confirmed_by_human must be true)"
                ),
            )
        if decision.source_column in submitted_by_col:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate source_column entry: '{decision.source_column}'",
            )

        if decision.action == "map":
            target = (decision.canonical_field or "").strip()
            if not target or target not in CANONICAL_FIELDS_BY_NAME:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Column '{decision.source_column}' specifies unknown canonical field "
                        f"{decision.canonical_field!r}"
                    ),
                )
            if target in used_canonical_targets:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Duplicate canonical target '{target}' across columns; map it once "
                        "and ignore redundant columns with a reason"
                    ),
                )
            used_canonical_targets.add(target)
            submitted_by_col[decision.source_column] = {
                "source_column": decision.source_column,
                "action": "map",
                "canonical_field": target,
                "ignore_reason": None,
                "confirmed_by_human": True,
            }
        else:
            reason = (decision.ignore_reason or "").strip()
            if len(reason) < 3:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Ignoring column '{decision.source_column}' requires an explicit "
                        "ignore_reason (min 3 characters)"
                    ),
                )
            submitted_by_col[decision.source_column] = {
                "source_column": decision.source_column,
                "action": "ignore",
                "canonical_field": None,
                "ignore_reason": reason,
                "confirmed_by_human": True,
            }

    missing = sorted(expected_columns - set(submitted_by_col.keys()))
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing explicit mapping decision for columns: {', '.join(missing)}",
        )

    now = datetime.now(UTC)
    snapshot = {
        "preserve_unmapped_in_raw_payload": req.preserve_unmapped_in_raw_payload,
        "source_domain": batch.source_domain,
        "confirmed_by": str(actor_id),
        "confirmed_at": now.isoformat(),
        "columns": list(submitted_by_col.values()),
    }

    saved_template: MappingTemplate | None = None
    tpl_name = (req.save_as_template_name or "").strip()
    if tpl_name:
        max_ver = db.execute(
            select(func.coalesce(func.max(MappingTemplate.version), 0)).where(
                MappingTemplate.organization_id == batch.organization_id,
                MappingTemplate.name == tpl_name,
            )
        ).scalar_one()
        saved_template = MappingTemplate(
            organization_id=batch.organization_id,
            name=tpl_name,
            version=int(max_ver) + 1,
            source_domain=batch.source_domain,
            mapping_json=snapshot,
            created_by=actor_id,
        )
        db.add(saved_template)
        db.flush()
        batch.mapping_template_id = saved_template.id

        record_audit_event(
            db,
            organization_id=batch.organization_id,
            actor_id=actor_id,
            event_type="mapping_template.created",
            resource_type="mapping_template",
            resource_id=str(saved_template.id),
            details={"name": saved_template.name, "version": saved_template.version},
        )

    batch.mapping_confirmed_by = actor_id
    batch.mapping_confirmed_at = now
    batch.mapping_snapshot = snapshot
    batch.status = "mapped"

    prior_jobs = (
        db.execute(
            select(ProcessingJob).where(
                ProcessingJob.batch_id == batch.id,
                ProcessingJob.organization_id == batch.organization_id,
                ProcessingJob.job_type == "mapping",
            )
        )
        .scalars()
        .all()
    )
    db.add(
        ProcessingJob(
            organization_id=batch.organization_id,
            batch_id=batch.id,
            job_type="mapping",
            status="completed",
            attempts=len(prior_jobs) + 1,
            started_at=now,
            finished_at=now,
        )
    )

    record_audit_event(
        db,
        organization_id=batch.organization_id,
        actor_id=actor_id,
        event_type="batch.mapping_confirmed",
        resource_type="import_batch",
        resource_id=str(batch.id),
        details={
            "mapped_columns": len(used_canonical_targets),
            "ignored_columns": len(submitted_by_col) - len(used_canonical_targets),
            "preserve_unmapped_in_raw_payload": req.preserve_unmapped_in_raw_payload,
            "template_id": str(saved_template.id) if saved_template else None,
            "template_version": saved_template.version if saved_template else None,
        },
    )
    db.flush()
    return batch, saved_template
