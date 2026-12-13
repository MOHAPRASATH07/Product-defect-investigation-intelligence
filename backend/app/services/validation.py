"""Deterministic validation engine & idempotent batch approval (Step 4)."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import openpyxl
from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.document import Document
from app.models.import_batch import ImportBatch, ImportFile, ProcessingJob
from app.models.imported_records import (
    Component,
    Manufacturer,
    Part,
    QualityRecord,
    RecallCampaign,
    RecallRemedy,
    SourceProvenance,
)
from app.models.validation_issue import ValidationIssue
from app.schemas.validation import ApproveImportBatchRequest
from app.services.audit import record_audit_event
from app.services.uploads import resolve_private_storage_path

DATE_CANONICAL_FIELDS = (
    "mfg_begin_date",
    "mfg_end_date",
    "incident_date",
    "report_received_date",
    "opened_date",
    "closed_date",
)
PROSE_PART_HINTS = (
    "refer to",
    "see attached",
    "appendix",
    "various",
    "contact dealer",
    "multiple part",
    "see list",
)
SENTINEL_MISSING_DATES = {"9999", "99999999", "00000000", "unknown", "n/a", "na", "null"}


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    return str(val).replace("\x00", "").strip()


def _normalize_name(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip()).lower()


def _normalize_part(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", raw.upper())


def parse_source_date(raw: str) -> tuple[str, date | None]:
    """Classify a raw source date into ('missing'|'valid'|'invalid', parsed_date)."""
    val = raw.strip()
    if not val or val.lower() in SENTINEL_MISSING_DATES:
        return "missing", None

    if len(val) == 8 and val.isdigit():
        try:
            dt = datetime.strptime(val, "%Y%m%d").date()
            if 1900 <= dt.year <= 2100:
                return "valid", dt
            return "invalid", None
        except ValueError:
            return "invalid", None

    if len(val) == 10 and val[4] == "-" and val[7] == "-":
        try:
            dt = datetime.strptime(val, "%Y-%m-%d").date()
            if 1900 <= dt.year <= 2100:
                return "valid", dt
            return "invalid", None
        except ValueError:
            return "invalid", None

    return "invalid", None


def is_anomalous_part_string(raw: str) -> bool:
    """Detect prose or non-atomic descriptions stored inside a part-number column."""
    val = raw.strip()
    if not val:
        return False
    lowered = val.lower()
    if any(hint in lowered for hint in PROSE_PART_HINTS):
        return True
    if len(val) > 60 or len(val.split()) > 5:
        return True
    return False


def _iter_tabular_rows(
    file_path: Path,
    doc_type: str,
    inspection_summary: dict[str, Any],
) -> Iterator[tuple[int, list[str], list[str]]]:
    """Yield (1-based source_row, raw_cells, header_names) bounded by max_tabular_inspect_rows."""
    max_rows = get_settings().max_tabular_inspect_rows
    headers: list[str] = [str(h) for h in inspection_summary.get("header_names", [])]

    if doc_type == "xlsx":
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            sheet_name = inspection_summary.get("active_sheet") or wb.sheetnames[0]
            ws = wb[sheet_name]
            row_iter = ws.iter_rows(values_only=True)
            next(row_iter, None)  # skip header row
            for idx, row in enumerate(row_iter, start=2):
                if idx - 1 > max_rows:
                    break
                yield idx, [_clean_cell(c) for c in row], headers
        finally:
            wb.close()
        return

    encoding = str(inspection_summary.get("encoding_detected") or "utf-8")
    delimiter = inspection_summary.get("delimiter")
    if not delimiter:
        delimiter = "\t" if doc_type == "tsv" else ","

    from app.services.inspection import build_delimited_reader

    with file_path.open("r", encoding=encoding, errors="replace", newline="") as handle:
        reader = build_delimited_reader(handle, delimiter=str(delimiter), doc_type=doc_type)
        next(reader, None)  # skip header row
        for idx, row in enumerate(reader, start=2):
            if idx - 1 > max_rows:
                break
            yield idx, [_clean_cell(c) for c in row], headers


def _extract_col_mapping(mapping_snapshot: dict[str, Any]) -> tuple[dict[str, str], bool]:
    col_to_canonical: dict[str, str] = {}
    for entry in mapping_snapshot.get("columns", []):
        if entry.get("action") == "map" and entry.get("canonical_field"):
            col_to_canonical[str(entry["source_column"])] = str(entry["canonical_field"])
    preserve_raw = bool(mapping_snapshot.get("preserve_unmapped_in_raw_payload", True))
    return col_to_canonical, preserve_raw


def _map_row(
    headers: list[str],
    cells: list[str],
    col_to_canonical: dict[str, str],
) -> tuple[dict[str, str], dict[str, Any]]:
    mapped: dict[str, str] = {}
    raw_payload: dict[str, Any] = {}
    for idx, hdr in enumerate(headers):
        key = hdr or f"(empty_col_{idx + 1})"
        val = cells[idx] if idx < len(cells) else ""
        raw_payload[key] = val
        canonical = col_to_canonical.get(key)
        if canonical:
            mapped[canonical] = val
    if len(cells) > len(headers):
        raw_payload["_extra_unmapped_cells"] = cells[len(headers) :]
    return mapped, raw_payload


def _get_inspected_tabular_for_batch(
    db: Session,
    batch: ImportBatch,
) -> list[tuple[ImportFile, Document]]:
    rows = db.execute(
        select(ImportFile, Document)
        .join(Document, ImportFile.document_id == Document.id)
        .where(
            ImportFile.batch_id == batch.id,
            ImportFile.organization_id == batch.organization_id,
        )
        .order_by(ImportFile.created_at.asc())
    ).all()
    tabular = [
        (imp_file, doc)
        for imp_file, doc in rows
        if doc.document_type in {"csv", "tsv", "xlsx"}
    ]
    if not tabular:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch contains no tabular files to validate or approve",
        )
    for imp_file, doc in tabular:
        if imp_file.processing_status != "inspected" or not imp_file.inspection_summary:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File '{doc.original_filename}' must be inspected before validation",
            )
    return tabular


def validate_import_batch(
    db: Session,
    *,
    batch: ImportBatch,
    actor_id: uuid.UUID,
) -> ImportBatch:
    """Run deterministic non-mutating row validation and persist ValidationIssue records."""
    if batch.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot re-validate an already approved import batch",
        )
    if not batch.mapping_snapshot:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Schema mapping must be confirmed before running validation",
        )

    tabular_files = _get_inspected_tabular_for_batch(db, batch)
    col_to_canonical, _ = _extract_col_mapping(batch.mapping_snapshot)
    mapped_targets = set(col_to_canonical.values())

    db.execute(
        delete(ValidationIssue).where(
            ValidationIssue.batch_id == batch.id,
            ValidationIssue.organization_id == batch.organization_id,
        )
    )
    db.flush()

    total_rows = 0
    error_row_ids: set[tuple[uuid.UUID, int]] = set()
    warning_row_ids: set[tuple[uuid.UUID, int]] = set()
    issues_by_type: Counter[str] = Counter()
    seen_record_ids: set[str] = set()
    seen_camp_part_keys: set[tuple[str, str, str]] = set()
    duplicate_candidates = 0

    def add_issue(
        *,
        imp_file_id: uuid.UUID,
        row_num: int,
        rec_key: str | None,
        field_name: str,
        issue_type: str,
        severity: str,
        raw_value: str | None,
        parsed_value: str | None,
        excerpt: str | None,
        classification: str,
        message: str,
        confidence: str = "high",
    ) -> None:
        issues_by_type[issue_type] += 1
        if severity == "error":
            error_row_ids.add((imp_file_id, row_num))
        else:
            warning_row_ids.add((imp_file_id, row_num))
        db.add(
            ValidationIssue(
                organization_id=batch.organization_id,
                batch_id=batch.id,
                import_file_id=imp_file_id,
                source_row=row_num,
                source_record_key=rec_key[:120] if rec_key else None,
                field_name=field_name,
                issue_type=issue_type,
                severity=severity,
                raw_value=raw_value[:2000] if raw_value is not None else None,
                parsed_value=parsed_value[:500] if parsed_value is not None else None,
                evidence_excerpt=excerpt[:500] if excerpt else None,
                classification=classification,
                confidence=confidence,
                message=message,
            )
        )

    for imp_file, doc in tabular_files:
        file_path = resolve_private_storage_path(doc.storage_key)
        summary = imp_file.inspection_summary or {}
        for row_num, cells, headers in _iter_tabular_rows(file_path, doc.document_type, summary):
            total_rows += 1
            if len(cells) != len(headers):
                rec_guess = cells[0][:120] if cells else None
                add_issue(
                    imp_file_id=imp_file.id,
                    row_num=row_num,
                    rec_key=rec_guess,
                    field_name="row_structure",
                    issue_type="column_mismatch",
                    severity="error",
                    raw_value=" | ".join(cells[:8]),
                    parsed_value=f"actual={len(cells)}, expected={len(headers)}",
                    excerpt=None,
                    classification="structural_column_mismatch",
                    message=(
                        f"Row {row_num} has {len(cells)} columns but header defines {len(headers)}."
                    ),
                )
                continue

            mapped, _raw_payload = _map_row(headers, cells, col_to_canonical)
            rec_key = (
                mapped.get("source_record_id")
                or mapped.get("campaign_number")
                or mapped.get("investigation_number")
                or mapped.get("external_incident_ref")
                or None
            )
            excerpt = (
                mapped.get("defect_description")
                or mapped.get("notes")
                or mapped.get("recall_remedy_text")
                or ""
            )[:300] or None

            has_core_content = any(
                mapped.get(k)
                for k in (
                    "source_record_id",
                    "campaign_number",
                    "investigation_number",
                    "external_incident_ref",
                    "defect_description",
                )
            )
            if not has_core_content:
                add_issue(
                    imp_file_id=imp_file.id,
                    row_num=row_num,
                    rec_key=rec_key,
                    field_name="row_content",
                    issue_type="missing_required",
                    severity="error",
                    raw_value="",
                    parsed_value=None,
                    excerpt=None,
                    classification="empty_identifier_and_description",
                    message=(
                        f"Row {row_num} is missing all primary identifiers and defect narrative."
                    ),
                )

            parsed_dates: dict[str, date | None] = {}
            for d_field in DATE_CANONICAL_FIELDS:
                if d_field not in mapped_targets:
                    continue
                raw_d = mapped.get(d_field, "")
                d_state, dt_val = parse_source_date(raw_d)
                parsed_dates[d_field] = dt_val
                if d_state == "missing":
                    add_issue(
                        imp_file_id=imp_file.id,
                        row_num=row_num,
                        rec_key=rec_key,
                        field_name=d_field,
                        issue_type="missing_date",
                        severity="warning",
                        raw_value=raw_d,
                        parsed_value=None,
                        excerpt=excerpt,
                        classification="missing_or_sentinel_date",
                        message=f"{d_field} is blank or sentinel value ({raw_d!r}).",
                    )
                elif d_state == "invalid":
                    add_issue(
                        imp_file_id=imp_file.id,
                        row_num=row_num,
                        rec_key=rec_key,
                        field_name=d_field,
                        issue_type="invalid_date",
                        severity="error",
                        raw_value=raw_d,
                        parsed_value=None,
                        excerpt=excerpt,
                        classification="unparseable_calendar_date",
                        message=f"{d_field} value {raw_d!r} is not a valid calendar date.",
                    )

            bg_dt = parsed_dates.get("mfg_begin_date")
            end_dt = parsed_dates.get("mfg_end_date")
            if bg_dt and end_dt and bg_dt > end_dt:
                raw_bg = mapped.get("mfg_begin_date", "")
                raw_end = mapped.get("mfg_end_date", "")
                add_issue(
                    imp_file_id=imp_file.id,
                    row_num=row_num,
                    rec_key=rec_key,
                    field_name="mfg_begin_date/mfg_end_date",
                    issue_type="inconsistent_date_range",
                    severity="warning",
                    raw_value=f"{raw_bg} > {raw_end}",
                    parsed_value=f"{bg_dt.isoformat()} > {end_dt.isoformat()}",
                    excerpt=excerpt,
                    classification="inverted_mfg_date_range",
                    message=(
                        f"Manufacturing begin date ({bg_dt.isoformat()}) is later than "
                        f"end date ({end_dt.isoformat()}); raw values preserved."
                    ),
                )

            part_raw = mapped.get("part_number_raw", "")
            if is_anomalous_part_string(part_raw):
                add_issue(
                    imp_file_id=imp_file.id,
                    row_num=row_num,
                    rec_key=rec_key,
                    field_name="part_number_raw",
                    issue_type="unusual_source_value",
                    severity="warning",
                    raw_value=part_raw,
                    parsed_value="non_atomic_or_prose_part_string",
                    excerpt=excerpt,
                    classification="non_atomic_or_prose_part_number",
                    message="Part-number field contains prose or abnormally long text.",
                )

            for int_field in ("potential_affected_units", "model_year"):
                raw_int = mapped.get(int_field, "")
                if raw_int and raw_int.lower() not in {"9999", "unknown", "n/a"}:
                    try:
                        int(raw_int)
                    except ValueError:
                        add_issue(
                            imp_file_id=imp_file.id,
                            row_num=row_num,
                            rec_key=rec_key,
                            field_name=int_field,
                            issue_type="unusual_source_value",
                            severity="warning",
                            raw_value=raw_int,
                            parsed_value=None,
                            excerpt=excerpt,
                            classification="non_integer_numeric",
                            message=f"{int_field} value {raw_int!r} is not an integer.",
                        )

            src_id = mapped.get("source_record_id", "")
            camp_no = mapped.get("campaign_number", "")
            comp_no = mapped.get("component_name", "")
            is_dup = False
            if src_id:
                if src_id in seen_record_ids:
                    is_dup = True
                seen_record_ids.add(src_id)
            elif camp_no:
                key_tuple = (camp_no, part_raw, comp_no)
                if key_tuple in seen_camp_part_keys:
                    is_dup = True
                seen_camp_part_keys.add(key_tuple)

            if is_dup:
                duplicate_candidates += 1
                add_issue(
                    imp_file_id=imp_file.id,
                    row_num=row_num,
                    rec_key=rec_key,
                    field_name="source_record_id" if src_id else "campaign_number",
                    issue_type="duplicate_candidate",
                    severity="warning",
                    raw_value=src_id or camp_no,
                    parsed_value=None,
                    excerpt=excerpt,
                    classification="duplicate_within_batch",
                    message="Potential duplicate record key detected within batch.",
                )

    error_rows = len(error_row_ids)
    warning_only_rows = len(warning_row_ids - error_row_ids)
    valid_rows = max(0, total_rows - len(error_row_ids | warning_row_ids))
    now = datetime.now(UTC)

    batch.validation_summary = {
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "warning_rows": len(warning_row_ids),
        "warning_only_rows": warning_only_rows,
        "error_rows": error_rows,
        "duplicate_candidates": duplicate_candidates,
        "issues_by_type": dict(issues_by_type),
        "validated_at": now.isoformat(),
    }
    batch.status = "validation_failed" if error_rows > 0 else "validated"

    prior_jobs = (
        db.execute(
            select(ProcessingJob).where(
                ProcessingJob.batch_id == batch.id,
                ProcessingJob.organization_id == batch.organization_id,
                ProcessingJob.job_type == "validate",
            )
        )
        .scalars()
        .all()
    )
    db.add(
        ProcessingJob(
            organization_id=batch.organization_id,
            batch_id=batch.id,
            job_type="validate",
            status="completed" if error_rows == 0 else "failed",
            attempts=len(prior_jobs) + 1,
            error_detail=(
                f"{error_rows} error row(s) found during validation" if error_rows > 0 else None
            ),
            started_at=now,
            finished_at=now,
        )
    )

    record_audit_event(
        db,
        organization_id=batch.organization_id,
        actor_id=actor_id,
        event_type="batch.validated",
        resource_type="import_batch",
        resource_id=str(batch.id),
        details=batch.validation_summary,
    )
    db.flush()
    return batch


def _get_or_create_manufacturer(
    db: Session,
    *,
    org_id: uuid.UUID,
    name: str,
    provenance_id: uuid.UUID,
    cache: dict[str, Manufacturer],
) -> Manufacturer | None:
    cleaned = name.strip()
    if not cleaned:
        return None
    norm = _normalize_name(cleaned)
    if norm in cache:
        return cache[norm]
    existing = db.execute(
        select(Manufacturer).where(
            Manufacturer.organization_id == org_id,
            Manufacturer.normalized_name == norm,
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = Manufacturer(
            organization_id=org_id,
            name=cleaned[:255],
            normalized_name=norm[:255],
            provenance_id=provenance_id,
        )
        db.add(existing)
        db.flush()
    cache[norm] = existing
    return existing


def _get_or_create_component(
    db: Session,
    *,
    org_id: uuid.UUID,
    name: str,
    cache: dict[str, Component],
) -> Component | None:
    cleaned = name.strip()
    if not cleaned:
        return None
    norm = _normalize_name(cleaned)
    if norm in cache:
        return cache[norm]
    existing = db.execute(
        select(Component).where(
            Component.organization_id == org_id,
            Component.normalized_name == norm,
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = Component(
            organization_id=org_id,
            name=cleaned[:255],
            normalized_name=norm[:255],
        )
        db.add(existing)
        db.flush()
    cache[norm] = existing
    return existing


def _get_or_create_part(
    db: Session,
    *,
    org_id: uuid.UUID,
    part_raw: str,
    manufacturer_id: uuid.UUID | None,
    description: str | None,
    provenance_id: uuid.UUID,
    cache: dict[str, Part],
) -> Part | None:
    cleaned = part_raw.strip()
    if not cleaned:
        return None
    if cleaned in cache:
        return cache[cleaned]
    existing = db.execute(
        select(Part).where(
            Part.organization_id == org_id,
            Part.part_number_raw == cleaned,
        )
    ).scalar_one_or_none()
    if existing is None:
        anomalous = is_anomalous_part_string(cleaned)
        existing = Part(
            organization_id=org_id,
            manufacturer_id=manufacturer_id,
            part_number_raw=cleaned,
            part_number_normalized=None if anomalous else (_normalize_part(cleaned)[:255] or None),
            is_anomalous_part_string=anomalous,
            description=description,
            provenance_id=provenance_id,
        )
        db.add(existing)
        db.flush()
    cache[cleaned] = existing
    return existing


def _upsert_recall_campaign_and_remedy(
    db: Session,
    *,
    org_id: uuid.UUID,
    mapped: dict[str, str],
    manufacturer_id: uuid.UUID | None,
    provenance_id: uuid.UUID,
    camp_cache: dict[str, RecallCampaign],
) -> RecallCampaign | None:
    campno = mapped.get("campaign_number", "").strip()
    if not campno:
        return None

    _, bg_dt = parse_source_date(mapped.get("mfg_begin_date", ""))
    _, end_dt = parse_source_date(mapped.get("mfg_end_date", ""))
    _, rcv_dt = parse_source_date(mapped.get("report_received_date", ""))
    date_warning = bool(bg_dt and end_dt and bg_dt > end_dt)

    potaff: int | None = None
    if mapped.get("potential_affected_units"):
        try:
            potaff = int(mapped["potential_affected_units"])
        except ValueError:
            potaff = None

    campaign = camp_cache.get(campno)
    if campaign is None:
        campaign = db.execute(
            select(RecallCampaign).where(
                RecallCampaign.organization_id == org_id,
                RecallCampaign.campno == campno,
            )
        ).scalar_one_or_none()

    if campaign is None:
        campaign = RecallCampaign(
            organization_id=org_id,
            campno=campno[:64],
            mfg_campno=(mapped.get("manufacturer_campaign_number") or "")[:120] or None,
            manufacturer_id=manufacturer_id,
            influenced_by=(mapped.get("influenced_by") or "")[:64] or None,
            potential_units_affected=potaff,
            report_received_date=rcv_dt,
            mfg_begin_date=bg_dt,
            mfg_end_date=end_dt,
            date_range_warning=date_warning,
            defect_summary=mapped.get("defect_description") or None,
            consequence_summary=mapped.get("consequence_summary") or None,
            notes=mapped.get("notes") or None,
            do_not_drive=(mapped.get("do_not_drive") or "")[:20] or None,
            park_outside=(mapped.get("park_outside") or "")[:20] or None,
            provenance_id=provenance_id,
        )
        db.add(campaign)
        db.flush()
    camp_cache[campno] = campaign

    remedy_text = mapped.get("recall_remedy_text", "").strip()
    if remedy_text:
        existing_remedy = db.execute(
            select(RecallRemedy).where(
                RecallRemedy.organization_id == org_id,
                RecallRemedy.recall_campaign_id == campaign.id,
            )
        ).scalar_one_or_none()
        if existing_remedy is None:
            _, notice_dt = parse_source_date(mapped.get("opened_date", ""))
            db.add(
                RecallRemedy(
                    organization_id=org_id,
                    recall_campaign_id=campaign.id,
                    remedy_summary=remedy_text,
                    owner_notification_date=notice_dt,
                    provenance_id=provenance_id,
                )
            )
    return campaign


def approve_import_batch(
    db: Session,
    *,
    batch: ImportBatch,
    actor_id: uuid.UUID,
    idempotency_key: str | None,
    req: ApproveImportBatchRequest,
) -> tuple[ImportBatch, bool]:
    """Idempotently and transactionally import validated rows with full raw provenance."""
    raw_key = idempotency_key.strip()[:128] if idempotency_key else ""
    clean_key = raw_key or None
    if clean_key:
        existing_by_key = db.execute(
            select(ImportBatch).where(
                ImportBatch.organization_id == batch.organization_id,
                ImportBatch.idempotency_key == clean_key,
            )
        ).scalar_one_or_none()
        if existing_by_key is not None:
            if existing_by_key.id != batch.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key already used by another import batch",
                )
            if existing_by_key.status == "approved":
                return existing_by_key, True

    if batch.status == "approved":
        return batch, True

    if batch.status not in {"validated", "validation_failed"} or not batch.validation_summary:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch must be validated before approval",
        )
    if not batch.mapping_snapshot:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch mapping snapshot is missing",
        )

    v_summary = batch.validation_summary
    error_rows_count = int(v_summary.get("error_rows", 0))
    warning_rows_count = int(v_summary.get("warning_rows", 0))

    if error_rows_count > 0 and not req.exclude_error_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Batch has {error_rows_count} validation error row(s). Fix inputs or explicitly "
                "set exclude_error_rows=true to exclude invalid rows."
            ),
        )
    if warning_rows_count > 0 and not req.acknowledge_warnings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Batch has {warning_rows_count} warning row(s). Explicitly set "
                "acknowledge_warnings=true to approve import."
            ),
        )

    now = datetime.now(UTC)
    if warning_rows_count > 0 and req.acknowledge_warnings:
        db.execute(
            update(ValidationIssue)
            .where(
                ValidationIssue.batch_id == batch.id,
                ValidationIssue.organization_id == batch.organization_id,
                ValidationIssue.severity == "warning",
            )
            .values(human_reviewed=True, reviewed_by=actor_id, reviewed_at=now)
        )

    error_row_keys = {
        (row_imp_file_id, row_num)
        for row_imp_file_id, row_num in db.execute(
            select(ValidationIssue.import_file_id, ValidationIssue.source_row).where(
                ValidationIssue.batch_id == batch.id,
                ValidationIssue.organization_id == batch.organization_id,
                ValidationIssue.severity == "error",
            )
        ).all()
    }

    tabular_files = _get_inspected_tabular_for_batch(db, batch)
    col_to_canonical, preserve_raw = _extract_col_mapping(batch.mapping_snapshot)

    mfg_cache: dict[str, Manufacturer] = {}
    comp_cache: dict[str, Component] = {}
    part_cache: dict[str, Part] = {}
    camp_cache: dict[str, RecallCampaign] = {}

    records_accepted = 0
    records_excluded = 0
    seen_record_ids: set[str] = set()

    for imp_file, doc in tabular_files:
        file_path = resolve_private_storage_path(doc.storage_key)
        insp_summary = imp_file.inspection_summary or {}
        for row_num, cells, headers in _iter_tabular_rows(
            file_path, doc.document_type, insp_summary
        ):
            if (imp_file.id, row_num) in error_row_keys:
                records_excluded += 1
                continue

            mapped, raw_payload = _map_row(headers, cells, col_to_canonical)
            if not preserve_raw:
                mapped_source_cols = set(col_to_canonical.keys())
                raw_payload = {k: v for k, v in raw_payload.items() if k in mapped_source_cols}

            src_id = mapped.get("source_record_id", "").strip()
            if req.duplicate_policy == "skip_duplicates" and src_id:
                if src_id in seen_record_ids:
                    records_excluded += 1
                    continue
                seen_record_ids.add(src_id)

            rec_key = (
                src_id
                or mapped.get("campaign_number")
                or mapped.get("investigation_number")
                or mapped.get("external_incident_ref")
                or None
            )

            prov = SourceProvenance(
                organization_id=batch.organization_id,
                batch_id=batch.id,
                document_id=doc.id,
                import_file_id=imp_file.id,
                source_row=row_num,
                source_record_key=rec_key[:120] if rec_key else None,
                raw_payload=raw_payload,
            )
            db.add(prov)
            db.flush()

            mfg = _get_or_create_manufacturer(
                db,
                org_id=batch.organization_id,
                name=mapped.get("manufacturer_name", ""),
                provenance_id=prov.id,
                cache=mfg_cache,
            )
            comp = _get_or_create_component(
                db,
                org_id=batch.organization_id,
                name=mapped.get("component_name", ""),
                cache=comp_cache,
            )
            part = _get_or_create_part(
                db,
                org_id=batch.organization_id,
                part_raw=mapped.get("part_number_raw", ""),
                manufacturer_id=mfg.id if mfg else None,
                description=mapped.get("part_description") or None,
                provenance_id=prov.id,
                cache=part_cache,
            )
            campaign = _upsert_recall_campaign_and_remedy(
                db,
                org_id=batch.organization_id,
                mapped=mapped,
                manufacturer_id=mfg.id if mfg else None,
                provenance_id=prov.id,
                camp_cache=camp_cache,
            )

            inc_state, inc_dt = parse_source_date(mapped.get("incident_date", ""))
            if inc_dt is None:
                if mapped.get("report_received_date"):
                    _, inc_dt = parse_source_date(mapped.get("report_received_date", ""))
                elif mapped.get("opened_date"):
                    _, inc_dt = parse_source_date(mapped.get("opened_date", ""))

            date_status = "valid"
            if campaign and campaign.date_range_warning:
                date_status = "inconsistent_date_range"
            elif inc_state == "missing" and "incident_date" in col_to_canonical.values():
                date_status = "missing_date"

            if batch.source_domain == "company_export":
                rec_type = "ncr"
            elif mapped.get("investigation_number") and not src_id:
                rec_type = "nhtsa_investigation"
            elif campaign is not None and not mapped.get("external_incident_ref"):
                rec_type = "recall_item"
            else:
                rec_type = "complaint"

            db.add(
                QualityRecord(
                    organization_id=batch.organization_id,
                    record_type=rec_type,
                    external_reference=rec_key[:120] if rec_key else None,
                    manufacturer_id=mfg.id if mfg else None,
                    component_id=comp.id if comp else None,
                    part_id=part.id if part else None,
                    recall_campaign_id=campaign.id if campaign else None,
                    defect_description=mapped.get("defect_description") or None,
                    incident_date=inc_dt,
                    date_status=date_status,
                    severity_flags=(
                        {"severity": mapped["severity"]} if mapped.get("severity") else {}
                    ),
                    status=mapped.get("ncr_status") or "imported",
                    provenance_id=prov.id,
                )
            )
            records_accepted += 1

    batch.idempotency_key = clean_key
    batch.approved_by = actor_id
    batch.approved_at = now
    batch.status = "approved"
    batch.approval_summary = {
        "total_rows": int(v_summary.get("total_rows", 0)),
        "records_accepted": records_accepted,
        "records_excluded": records_excluded,
        "duplicate_policy": req.duplicate_policy,
        "warnings_acknowledged": req.acknowledge_warnings,
        "error_rows_excluded": req.exclude_error_rows,
        "manufacturers_created": len(mfg_cache),
        "components_created": len(comp_cache),
        "parts_created": len(part_cache),
        "recall_campaigns_linked": len(camp_cache),
        "approved_at": now.isoformat(),
    }

    prior_jobs = (
        db.execute(
            select(ProcessingJob).where(
                ProcessingJob.batch_id == batch.id,
                ProcessingJob.organization_id == batch.organization_id,
                ProcessingJob.job_type == "approve",
            )
        )
        .scalars()
        .all()
    )
    db.add(
        ProcessingJob(
            organization_id=batch.organization_id,
            batch_id=batch.id,
            job_type="approve",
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
        event_type="batch.approved",
        resource_type="import_batch",
        resource_id=str(batch.id),
        details=batch.approval_summary,
    )
    db.flush()
    return batch, False


def retry_failed_batch(
    db: Session,
    *,
    batch: ImportBatch,
    actor_id: uuid.UUID,
) -> ImportBatch:
    """Safely reset a failed batch back to its last safe recoverable state without duplication."""
    if batch.status == "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot retry an already approved batch",
        )
    if batch.status not in {"inspection_failed", "validation_failed"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch in status {batch.status!r} does not require retry",
        )

    previous_status = batch.status
    if batch.status == "validation_failed":
        batch.status = "mapped"
    else:
        batch.status = "uploaded"

    record_audit_event(
        db,
        organization_id=batch.organization_id,
        actor_id=actor_id,
        event_type="batch.retried",
        resource_type="import_batch",
        resource_id=str(batch.id),
        details={"previous_status": previous_status, "reset_to_status": batch.status},
    )
    db.flush()
    return batch
