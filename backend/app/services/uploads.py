"""OWASP-aligned file signature verification and tenant-isolated private storage."""

from __future__ import annotations

import hashlib
import re
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".pdf", ".docx"}

BINARY_FORBIDDEN_PREFIXES = (
    b"%PDF-",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"MZ",
    b"\x7fELF",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
)


@dataclass(frozen=True)
class StoredUpload:
    original_filename: str
    storage_key: str
    document_type: str
    mime_type: str
    byte_size: int
    sha256: str


def sanitize_filename(raw_name: str | None) -> tuple[str, str]:
    if not raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a filename",
        )
    basename = Path(raw_name).name.strip()
    basename = re.sub(r"[\x00-\x1f\x7f]+", "", basename)
    if not basename or basename in {".", ".."}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename",
        )
    ext = Path(basename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file extension {ext!r}. Allowed: .csv, .tsv, .xlsx, .pdf, .docx",
        )
    return basename[:255], ext


def _verify_ooxml_zip(file_path: Path, *, required_prefix: str, expected_ext: str) -> None:
    max_uncompressed = get_settings().max_zip_uncompressed_bytes
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            infos = zf.infolist()
            total_uncompressed = sum(i.file_size for i in infos)
            if total_uncompressed > max_uncompressed:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Compressed office document exceeds safe decompression size limit",
                )
            names = {i.filename for i in infos}
            has_content_types = "[Content_Types].xml" in names
            has_domain_dir = any(n.startswith(required_prefix) for n in names)
            if not (has_content_types and has_domain_dir):
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail=f"File content does not match a valid {expected_ext} archive structure",
                )
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File signature is not a valid {expected_ext} ZIP container",
        ) from exc


def verify_file_signature(file_path: Path, ext: str) -> tuple[str, str]:
    """Validate file content signature (ignoring client Content-Type).

    Returns (document_type, verified_mime_type).
    """
    with file_path.open("rb") as fh:
        head = fh.read(8192)

    if not head:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    if ext == ".pdf":
        if not head.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="File content does not match PDF signature (%PDF-)",
            )
        return "pdf", "application/pdf"

    if ext == ".xlsx":
        if not head.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="File content does not match XLSX ZIP signature",
            )
        _verify_ooxml_zip(file_path, required_prefix="xl/", expected_ext=".xlsx")
        return "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    if ext == ".docx":
        if not head.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="File content does not match DOCX ZIP signature",
            )
        _verify_ooxml_zip(file_path, required_prefix="word/", expected_ext=".docx")
        return "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    # CSV / TSV validation: reject binary headers, NUL bytes, and undecodable binary payloads
    if b"\x00" in head or any(head.startswith(prefix) for prefix in BINARY_FORBIDDEN_PREFIXES):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Binary signature rejected for text {ext} upload",
        )
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        try:
            head.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"File content is not valid UTF-8 or Windows-1252 text for {ext}",
            ) from exc

    doc_type = "tsv" if ext == ".tsv" else "csv"
    mime_type = "text/tab-separated-values" if ext == ".tsv" else "text/csv"
    return doc_type, mime_type


def resolve_private_storage_path(storage_key: str) -> Path:
    root = Path(get_settings().storage_root).resolve()
    candidate = (root / storage_key).resolve()
    if not candidate.is_relative_to(root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage key path",
        )
    return candidate


async def store_validated_upload(
    upload: UploadFile,
    *,
    organization_id: uuid.UUID,
    batch_id: uuid.UUID,
) -> StoredUpload:
    settings = get_settings()
    original_filename, ext = sanitize_filename(upload.filename)

    storage_root = Path(settings.storage_root).resolve()
    rel_key = f"{organization_id}/{batch_id}/{uuid.uuid4()}{ext}"
    dest = (storage_root / rel_key).resolve()
    if not dest.is_relative_to(storage_root):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        with tmp_path.open("wb") as out:
            while chunk := await upload.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=(
                            f"File exceeds maximum allowed size of "
                            f"{settings.max_upload_bytes} bytes"
                        ),
                    )
                out.write(chunk)
                hasher.update(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty",
            )

        doc_type, verified_mime = verify_file_signature(tmp_path, ext)
        tmp_path.replace(dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return StoredUpload(
        original_filename=original_filename,
        storage_key=rel_key,
        document_type=doc_type,
        mime_type=verified_mime,
        byte_size=total_bytes,
        sha256=hasher.hexdigest(),
    )
