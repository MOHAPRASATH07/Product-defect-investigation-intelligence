"""Bounded tabular profiling and PDF/DOCX page & table extraction (Step 2)."""

from __future__ import annotations

import csv
import shutil
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pdfplumber
from docx import Document as DocxDocument
from pypdf import PdfReader
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.document import Document
from app.models.document_page import DocumentPage
from app.models.import_batch import ImportBatch, ImportFile, ProcessingJob
from app.services.audit import record_audit_event
from app.services.uploads import resolve_private_storage_path

# Allow large NHTSA narrative columns while staying bounded.
csv.field_size_limit(10 * 1024 * 1024)

SAMPLE_ROW_LIMIT = 5
MISMATCH_SAMPLE_LIMIT = 10
TYPE_INFER_SCAN_LIMIT = 500
DOCX_PAGE_CHAR_TARGET = 3000


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\x00", "")


def _detect_text_encoding(file_path: Path) -> str:
    sample = file_path.read_bytes()[:256 * 1024]
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        sample.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def _detect_delimiter(file_path: Path, encoding: str, doc_type: str) -> str:
    if doc_type == "tsv":
        return "\t"
    with file_path.open("r", encoding=encoding, errors="replace", newline="") as handle:
        head_lines: list[str] = []
        for _ in range(10):
            line = handle.readline()
            if not line:
                break
            if line.strip():
                head_lines.append(line)
    sample = "".join(head_lines)
    if not sample:
        return ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        return dialect.delimiter
    except csv.Error:
        if sample.count("\t") > sample.count(","):
            return "\t"
        return ","


def _infer_value_type(raw: str) -> str:
    val = raw.strip()
    if not val:
        return "empty"
    if val.lower() in {"true", "false", "yes", "no"}:
        return "boolean"
    if len(val) == 8 and val.isdigit():
        try:
            dt = datetime.strptime(val, "%Y%m%d")
            if 1900 <= dt.year <= 2100:
                return "date_yyyymmdd"
        except ValueError:
            pass
    if len(val) == 10 and val[4] == "-" and val[7] == "-":
        try:
            datetime.strptime(val, "%Y-%m-%d")
            return "date_iso"
        except ValueError:
            pass
    try:
        int(val)
        return "integer"
    except ValueError:
        pass
    try:
        float(val)
        return "number"
    except ValueError:
        pass
    return "text"


def _resolve_column_type(type_counts: Counter[str]) -> str:
    non_empty = {k: v for k, v in type_counts.items() if k != "empty"}
    if not non_empty:
        return "empty"
    if len(non_empty) == 1:
        return next(iter(non_empty))
    if set(non_empty.keys()) == {"integer", "number"}:
        return "number"
    top_type, top_count = max(non_empty.items(), key=lambda kv: kv[1])
    total = sum(non_empty.values())
    if top_count / total >= 0.85:
        return top_type
    return "mixed"


def _analyze_headers(raw_headers: list[str]) -> tuple[list[str], list[int], list[str]]:
    headers = [_clean_text(h).strip() for h in raw_headers]
    empty_indices = [idx + 1 for idx, name in enumerate(headers) if not name]
    seen: Counter[str] = Counter(name for name in headers if name)
    duplicates = sorted(name for name, cnt in seen.items() if cnt > 1)
    return headers, empty_indices, duplicates


def inspect_tabular_file(file_path: Path, doc_type: str) -> tuple[str, int, dict[str, Any]]:
    """Profile CSV, TSV, or XLSX file structure without mutating source values."""
    settings = get_settings()
    max_rows = settings.max_tabular_inspect_rows
    warnings: list[str] = []
    sheet_names: list[str] = []
    active_sheet: str | None = None

    if doc_type == "xlsx":
        encoding = "xlsx-xml"
        delimiter = None
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            sheet_names = list(wb.sheetnames)
            if not sheet_names:
                return encoding, 0, {
                    "kind": "tabular",
                    "format": "xlsx",
                    "sheet_names": [],
                    "active_sheet": None,
                    "header_names": [],
                    "column_count": 0,
                    "row_count": 0,
                    "empty_columns": [],
                    "duplicate_headers": [],
                    "column_profiles": [],
                    "sample_rows": [],
                    "column_mismatch_count": 0,
                    "column_mismatch_samples": [],
                    "truncated_at_row_limit": False,
                    "warnings": ["workbook_has_no_sheets"],
                }
            active_sheet = sheet_names[0]
            ws = wb[active_sheet]
            rows_iter = (
                [_clean_text(cell) for cell in row]
                for row in ws.iter_rows(values_only=True)
            )
            return _profile_row_iterator(
                rows_iter,
                encoding=encoding,
                doc_type=doc_type,
                delimiter=delimiter,
                sheet_names=sheet_names,
                active_sheet=active_sheet,
                max_rows=max_rows,
                warnings=warnings,
            )
        finally:
            wb.close()

    encoding = _detect_text_encoding(file_path)
    delimiter = _detect_delimiter(file_path, encoding, doc_type)
    with file_path.open("r", encoding=encoding, errors="replace", newline="") as handle:
        reader = build_delimited_reader(handle, delimiter=delimiter, doc_type=doc_type)
        return _profile_row_iterator(
            ([_clean_text(cell) for cell in row] for row in reader),
            encoding=encoding,
            doc_type=doc_type,
            delimiter=delimiter,
            sheet_names=sheet_names,
            active_sheet=active_sheet,
            max_rows=max_rows,
            warnings=warnings,
        )


def build_delimited_reader(handle: Any, *, delimiter: str, doc_type: str) -> Any:
    """Create a csv.reader respecting raw unquoted TSV flat files (e.g., NHTSA)."""
    if doc_type == "tsv" and delimiter == "\t":
        return csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)
    return csv.reader(handle, delimiter=delimiter)


def _profile_row_iterator(
    rows_iter: Any,
    *,
    encoding: str,
    doc_type: str,
    delimiter: str | None,
    sheet_names: list[str],
    active_sheet: str | None,
    max_rows: int,
    warnings: list[str],
) -> tuple[str, int, dict[str, Any]]:
    raw_first = next(rows_iter, None)
    if raw_first is None:
        warnings.append("file_has_no_rows")
        return encoding, 0, {
            "kind": "tabular",
            "format": doc_type,
            "encoding_detected": encoding,
            "delimiter": delimiter,
            "sheet_names": sheet_names,
            "active_sheet": active_sheet,
            "header_names": [],
            "column_count": 0,
            "row_count": 0,
            "empty_columns": [],
            "duplicate_headers": [],
            "column_profiles": [],
            "sample_rows": [],
            "column_mismatch_count": 0,
            "column_mismatch_samples": [],
            "truncated_at_row_limit": False,
            "warnings": warnings,
        }

    headers, empty_cols, duplicate_headers = _analyze_headers(raw_first)
    expected_cols = len(headers)

    if empty_cols:
        warnings.append(f"empty_header_columns_at_positions:{empty_cols}")
    if duplicate_headers:
        warnings.append(f"duplicate_headers_detected:{duplicate_headers}")

    col_type_counts: list[Counter[str]] = [Counter() for _ in range(expected_cols)]
    col_non_empty: list[int] = [0] * expected_cols
    col_samples: list[list[str]] = [[] for _ in range(expected_cols)]

    sample_rows: list[list[str]] = []
    mismatch_count = 0
    mismatch_samples: list[dict[str, Any]] = []
    data_row_count = 0
    truncated = False

    for idx, row in enumerate(rows_iter, start=2):
        if data_row_count >= max_rows:
            truncated = True
            warnings.append(f"inspection_truncated_at_{max_rows}_rows")
            break
        data_row_count += 1

        if len(row) != expected_cols:
            mismatch_count += 1
            if len(mismatch_samples) < MISMATCH_SAMPLE_LIMIT:
                mismatch_samples.append(
                    {
                        "row_number": idx,
                        "expected_columns": expected_cols,
                        "actual_columns": len(row),
                        "raw_preview": [_clean_text(c)[:80] for c in row[:6]],
                    }
                )

        if len(sample_rows) < SAMPLE_ROW_LIMIT:
            sample_rows.append([_clean_text(c)[:200] for c in row[:expected_cols]])

        if data_row_count <= TYPE_INFER_SCAN_LIMIT:
            for col_i in range(expected_cols):
                cell_val = row[col_i].strip() if col_i < len(row) else ""
                if cell_val:
                    col_non_empty[col_i] += 1
                    if len(col_samples[col_i]) < 5 and cell_val[:120] not in col_samples[col_i]:
                        col_samples[col_i].append(cell_val[:120])
                col_type_counts[col_i][_infer_value_type(cell_val)] += 1

    if mismatch_count > 0:
        warnings.append(f"column_count_mismatch_rows:{mismatch_count}")

    scanned_rows = min(data_row_count, TYPE_INFER_SCAN_LIMIT)
    column_profiles = [
        {
            "index": i,
            "name": headers[i] or f"(empty_col_{i + 1})",
            "is_empty_header": not bool(headers[i]),
            "inferred_type": _resolve_column_type(col_type_counts[i]),
            "sampled_rows": scanned_rows,
            "non_empty_in_sample": col_non_empty[i],
            "sample_values": col_samples[i],
        }
        for i in range(expected_cols)
    ]

    summary = {
        "kind": "tabular",
        "format": doc_type,
        "encoding_detected": encoding,
        "delimiter": "\t" if delimiter == "\t" else delimiter,
        "sheet_names": sheet_names,
        "active_sheet": active_sheet,
        "header_names": headers,
        "column_count": expected_cols,
        "row_count": data_row_count,
        "empty_columns": empty_cols,
        "duplicate_headers": duplicate_headers,
        "column_profiles": column_profiles,
        "sample_rows": sample_rows,
        "column_mismatch_count": mismatch_count,
        "column_mismatch_samples": mismatch_samples,
        "truncated_at_row_limit": truncated,
        "warnings": warnings,
    }
    return encoding, data_row_count, summary


@dataclass
class ExtractedPagePayload:
    page_number: int
    extracted_text: str
    extraction_method: str
    confidence: str
    tables_json: list[dict[str, Any]]
    warnings_json: list[str]
    char_count: int
    image_count: int


def _normalize_tables(raw_tables: list[list[list[str | None]]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, table in enumerate(raw_tables):
        cleaned_rows = [[_clean_text(cell).strip() for cell in row] for row in table if row]
        if not cleaned_rows:
            continue
        headers = cleaned_rows[0]
        body = cleaned_rows[1:]
        normalized.append(
            {
                "table_index": idx,
                "headers": headers,
                "rows": body[:50],
                "total_rows": len(body),
            }
        )
    return normalized


def _extract_pdf_pages(file_path: Path) -> tuple[list[ExtractedPagePayload], dict[str, Any]]:
    settings = get_settings()
    max_pages = settings.max_pdf_pages
    pages_out: list[ExtractedPagePayload] = []
    doc_warnings: list[str] = []
    ocr_available = shutil.which("tesseract") is not None

    with pdfplumber.open(file_path) as pdf:
        total_pages = len(pdf.pages)
        inspect_limit = min(total_pages, max_pages)
        if total_pages > max_pages:
            doc_warnings.append(f"pdf_truncated_at_{max_pages}_of_{total_pages}_pages")

        pypdf_reader: PdfReader | None = None
        for idx in range(inspect_limit):
            page_num = idx + 1
            page = pdf.pages[idx]
            page_warnings: list[str] = []
            method = "pdfplumber"

            try:
                text = _clean_text(page.extract_text() or "").strip()
                raw_tables = page.extract_tables() or []
                tables = _normalize_tables(raw_tables)
                image_count = len(page.images or [])
            except Exception:
                if pypdf_reader is None:
                    pypdf_reader = PdfReader(str(file_path))
                text = _clean_text(pypdf_reader.pages[idx].extract_text() or "").strip()
                tables = []
                image_count = 0
                method = "pypdf_fallback"
                page_warnings.append("pdfplumber_page_fallback_to_pypdf")

            char_count = len(text)
            if char_count < 40 and (image_count > 0 or char_count == 0):
                if ocr_available:
                    method = "pdfplumber_low_text_ocr_ready"
                    page_warnings.append("low_text_page_requires_ocr_pass")
                else:
                    method = "pdfplumber_low_text"
                    page_warnings.append("scanned_or_low_text_page_ocr_unavailable")
                confidence = "low"
            elif char_count < 100 and not tables:
                confidence = "medium"
            else:
                confidence = "high"

            pages_out.append(
                ExtractedPagePayload(
                    page_number=page_num,
                    extracted_text=text,
                    extraction_method=method,
                    confidence=confidence,
                    tables_json=tables,
                    warnings_json=page_warnings,
                    char_count=char_count,
                    image_count=image_count,
                )
            )

    summary = _build_document_summary("pdf", total_pages, pages_out, doc_warnings)
    return pages_out, summary


def _extract_docx_pages(file_path: Path) -> tuple[list[ExtractedPagePayload], dict[str, Any]]:
    doc = DocxDocument(str(file_path))
    tables = [
        {
            "table_index": idx,
            "headers": [_clean_text(c.text).strip() for c in tbl.rows[0].cells] if tbl.rows else [],
            "rows": [
                [_clean_text(c.text).strip() for c in r.cells]
                for r in tbl.rows[1:51]
            ],
            "total_rows": max(0, len(tbl.rows) - 1),
        }
        for idx, tbl in enumerate(doc.tables)
    ]

    paragraphs = [
        cleaned
        for p in doc.paragraphs
        if (cleaned := _clean_text(p.text).strip())
    ]
    sections: list[str] = []
    current_buf: list[str] = []
    current_len = 0
    for para in paragraphs:
        current_buf.append(para)
        current_len += len(para) + 1
        if current_len >= DOCX_PAGE_CHAR_TARGET:
            sections.append("\n\n".join(current_buf))
            current_buf = []
            current_len = 0
    if current_buf or not sections:
        sections.append("\n\n".join(current_buf))

    pages_out: list[ExtractedPagePayload] = []
    doc_warnings: list[str] = []
    for idx, section_text in enumerate(sections, start=1):
        section_tables = tables if idx == 1 else []
        char_count = len(section_text.strip())
        warnings_json: list[str] = []
        confidence = "high"
        if char_count == 0 and not section_tables:
            confidence = "low"
            warnings_json.append("docx_empty_content")

        pages_out.append(
            ExtractedPagePayload(
                page_number=idx,
                extracted_text=section_text,
                extraction_method="python_docx",
                confidence=confidence,
                tables_json=section_tables,
                warnings_json=warnings_json,
                char_count=char_count,
                image_count=0,
            )
        )

    summary = _build_document_summary("docx", len(pages_out), pages_out, doc_warnings)
    return pages_out, summary


def _build_document_summary(
    doc_format: str,
    total_pages: int,
    pages: list[ExtractedPagePayload],
    doc_warnings: list[str],
) -> dict[str, Any]:
    methods = sorted({p.extraction_method for p in pages})
    low_pages = [p.page_number for p in pages if p.confidence == "low"]
    all_warnings = list(doc_warnings)
    if low_pages:
        all_warnings.append(f"low_confidence_pages:{low_pages}")
    return {
        "kind": "document",
        "format": doc_format,
        "page_count": total_pages,
        "pages_inspected": len(pages),
        "extraction_methods": methods,
        "total_tables_detected": sum(len(p.tables_json) for p in pages),
        "total_chars_extracted": sum(p.char_count for p in pages),
        "low_confidence_pages": low_pages,
        "truncated_at_page_limit": len(pages) < total_pages,
        "warnings": all_warnings,
    }


def inspect_import_batch(
    db: Session,
    *,
    batch: ImportBatch,
    actor_id: uuid.UUID,
) -> ImportBatch:
    """Inspect all files in a tenant-scoped import batch and persist inspection/page results."""
    now = datetime.now(UTC)
    prior_attempts = (
        db.execute(
            select(ProcessingJob).where(
                ProcessingJob.batch_id == batch.id,
                ProcessingJob.organization_id == batch.organization_id,
                ProcessingJob.job_type == "inspect",
            )
        )
        .scalars()
        .all()
    )
    job = ProcessingJob(
        organization_id=batch.organization_id,
        batch_id=batch.id,
        job_type="inspect",
        status="running",
        attempts=len(prior_attempts) + 1,
        started_at=now,
    )
    db.add(job)
    db.flush()

    file_rows = db.execute(
        select(ImportFile, Document)
        .join(Document, ImportFile.document_id == Document.id)
        .where(
            ImportFile.batch_id == batch.id,
            ImportFile.organization_id == batch.organization_id,
        )
        .order_by(ImportFile.created_at.asc())
    ).all()

    failed_errors: list[str] = []
    inspected_files = 0

    for imp_file, doc in file_rows:
        try:
            file_path = resolve_private_storage_path(doc.storage_key)
            if not file_path.exists():
                raise FileNotFoundError(f"Stored file missing for document {doc.id}")

            if doc.document_type in {"csv", "tsv", "xlsx"}:
                encoding, row_count, summary = inspect_tabular_file(file_path, doc.document_type)
                imp_file.encoding_detected = encoding
                imp_file.row_count = row_count
                imp_file.inspection_summary = summary
                imp_file.processing_status = "inspected"
            elif doc.document_type in {"pdf", "docx"}:
                if doc.document_type == "pdf":
                    extracted_pages, summary = _extract_pdf_pages(file_path)
                else:
                    extracted_pages, summary = _extract_docx_pages(file_path)

                db.execute(
                    delete(DocumentPage).where(
                        DocumentPage.document_id == doc.id,
                        DocumentPage.organization_id == batch.organization_id,
                    )
                )
                db.flush()

                for p in extracted_pages:
                    db.add(
                        DocumentPage(
                            organization_id=batch.organization_id,
                            document_id=doc.id,
                            page_number=p.page_number,
                            extracted_text=p.extracted_text,
                            extraction_method=p.extraction_method,
                            confidence=p.confidence,
                            tables_json=p.tables_json,
                            warnings_json=p.warnings_json,
                            char_count=p.char_count,
                            image_count=p.image_count,
                        )
                    )
                imp_file.encoding_detected = "binary"
                imp_file.row_count = summary["pages_inspected"]
                imp_file.inspection_summary = summary
                imp_file.processing_status = "inspected"
            else:
                raise ValueError(f"Unsupported document_type {doc.document_type!r}")

            inspected_files += 1
        except Exception as exc:
            imp_file.processing_status = "failed"
            imp_file.inspection_summary = {
                "kind": "error",
                "error": str(exc)[:500],
            }
            failed_errors.append(f"{doc.original_filename}: {str(exc)[:200]}")

    finished = datetime.now(UTC)
    if failed_errors:
        job.status = "failed"
        job.error_detail = "; ".join(failed_errors)[:1000]
        batch.status = "inspection_failed"
    else:
        job.status = "completed"
        batch.status = "inspected"
    job.finished_at = finished

    record_audit_event(
        db,
        organization_id=batch.organization_id,
        actor_id=actor_id,
        event_type="batch.inspected",
        resource_type="import_batch",
        resource_id=str(batch.id),
        details={
            "inspected_files": inspected_files,
            "failed_files": len(failed_errors),
            "job_status": job.status,
        },
    )
    db.flush()
    return batch
