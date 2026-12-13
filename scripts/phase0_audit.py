"""Phase 0 reproducible audit script for NHTSA ODI public flat files.

Downloads verified NHTSA Office of Defects Investigation (ODI) public datasets
into `data/public_sources/nhtsa/raw/`, records SHA-256 checksums for provenance,
profiles exact row counts, missingness, duplicates, and cross-file join coverage
(Investigations -> Recalls via CAMPNO; Recalls part numbers & corrective actions),
and saves a machine-readable report to `data/public_sources/nhtsa/phase0_profile.json`.

Usage:
    python scripts/phase0_audit.py --head-only
    python scripts/phase0_audit.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

csv.field_size_limit(10 * 1024 * 1024)

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "raw"
REPORT_PATH = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "phase0_profile.json"

USER_AGENT = "SQIP-Phase0-Audit/1.0 (Research & Public Data Provenance Check)"

DATASETS: dict[str, dict[str, Any]] = {
    "investigations": {
        "url": "https://static.nhtsa.gov/odi/ffdd/inv/FLAT_INV.zip",
        "schema_url": "https://static.nhtsa.gov/odi/ffdd/inv/INV.txt",
        "filename": "FLAT_INV.zip",
        "columns": [
            "NHTSA_ACTION_NUMBER",
            "MAKE",
            "MODEL",
            "YEAR",
            "COMPNAME",
            "MFR_NAME",
            "ODATE",
            "CDATE",
            "CAMPNO",
            "SUBJECT",
            "SUMMARY",
        ],
        "download_default": True,
    },
    "recalls_post_2010": {
        "url": "https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip",
        "schema_url": "https://static.nhtsa.gov/odi/ffdd/rcl/RCL.txt",
        "filename": "FLAT_RCL_POST_2010.zip",
        "columns": [
            "RECORD_ID",
            "CAMPNO",
            "MAKETXT",
            "MODELTXT",
            "YEARTXT",
            "MFGCAMPNO",
            "COMPNAME",
            "MFGNAME",
            "BGMAN",
            "ENDMAN",
            "RCLTYPECD",
            "POTAFF",
            "ODATE",
            "INFLUENCED_BY",
            "MFGTXT",
            "RCDATE",
            "DATEA",
            "RPNO",
            "FMVSS",
            "DESC_DEFECT",
            "CONEQUENCE_DEFECT",
            "CORRECTIVE_ACTION",
            "NOTES",
            "RCL_CMPT_ID",
            "MFR_COMP_NAME",
            "MFR_COMP_DESC",
            "MFR_COMP_PTNO",
            "DO_NOT_DRIVE",
            "PARK_OUTSIDE",
        ],
        "download_default": True,
    },
    "complaints_2025_2026": {
        "url": "https://static.nhtsa.gov/odi/ffdd/cmpl/COMPLAINTS_RECEIVED_2025-2026.zip",
        "schema_url": "https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt",
        "filename": "COMPLAINTS_RECEIVED_2025-2026.zip",
        "columns": [
            "CMPLID",
            "ODINO",
            "MFR_NAME",
            "MAKETXT",
            "MODELTXT",
            "YEARTXT",
            "CRASH",
            "FAILDATE",
            "FIRE",
            "INJURED",
            "DEATHS",
            "COMPDESC",
            "CITY",
            "STATE",
            "VIN",
            "DATEA",
            "LDATE",
            "MILES",
            "OCCURENCES",
            "CDESCR",
            "CMPL_TYPE",
            "POLICE_RPT_YN",
            "PURCH_DT",
            "ORIG_OWNER_YN",
            "ANTI_BRAKES_YN",
            "CRUISE_CONT_YN",
            "NUM_CYLS",
            "DRIVE_TRAIN",
            "FUEL_SYS",
            "FUEL_TYPE",
            "TRANS_TYPE",
            "VEH_SPEED",
            "DOT",
            "TIRE_SIZE",
            "LOC_OF_TIRE",
            "TIRE_FAIL_TYPE",
            "ORIG_EQUIP_YN",
            "MANUF_DT",
            "SEAT_TYPE",
            "RESTRAINT_TYPE",
            "DEALER_NAME",
            "DEALER_TEL",
            "DEALER_CITY",
            "DEALER_STATE",
            "DEALER_ZIP",
            "PROD_TYPE",
            "REPAIRED_YN",
            "MEDICAL_ATTN",
            "VEHICLES_TOWED_YN",
            "STATE_OF_INCIDENT",
            "VEHICLE_OPERATOR",
        ],
        "download_default": True,
    },
    "complaints_full_archive": {
        "url": "https://static.nhtsa.gov/odi/ffdd/cmpl/FLAT_CMPL.zip",
        "schema_url": "https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt",
        "filename": "FLAT_CMPL.zip",
        "columns": [],
        "download_default": False,
    },
    "tsbs_full_archive": {
        "url": "https://static.nhtsa.gov/odi/ffdd/tsbs/FLAT_TSBS.zip",
        "schema_url": "",
        "filename": "FLAT_TSBS.zip",
        "columns": [],
        "download_default": False,
    },
}


def head_url(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            length = resp.headers.get("Content-Length")
            return {
                "url": url,
                "status": resp.status,
                "content_length_bytes": int(length) if length and length.isdigit() else None,
                "content_length_mb": round(int(length) / (1024 * 1024), 2)
                if length and length.isdigit()
                else None,
                "last_modified": resp.headers.get("Last-Modified"),
                "etag": resp.headers.get("ETag"),
            }
    except urllib.error.HTTPError as exc:
        return {"url": url, "status": exc.code, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "status": None, "error": str(exc)}


def download_file(url: str, dest: Path, max_mb: float = 150.0) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    hasher = hashlib.sha256()
    total_bytes = 0
    max_bytes = int(max_mb * 1024 * 1024)
    tmp_dest = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=180) as resp, tmp_dest.open("wb") as out:
        while chunk := resp.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                out.close()
                tmp_dest.unlink(missing_ok=True)
                raise ValueError(f"{url} exceeded --max-mb={max_mb} limit during download")
            out.write(chunk)
            hasher.update(chunk)
    tmp_dest.replace(dest)
    return {
        "file": str(dest.relative_to(ROOT_DIR)).replace("\\", "/"),
        "bytes": total_bytes,
        "mb": round(total_bytes / (1024 * 1024), 2),
        "sha256": hasher.hexdigest(),
    }


def is_missing(val: str | None) -> bool:
    if val is None:
        return True
    cleaned = val.strip()
    return cleaned == "" or cleaned == "9999"


def profile_zip_tsv(
    zip_path: Path,
    expected_columns: list[str],
    id_column: str,
    sample_limit: int = 3,
    extra_keys: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, set[str]]]:
    non_missing = Counter()
    column_count_mismatch = 0
    total_rows = 0
    seen_ids: set[str] = set()
    duplicate_ids = 0
    samples: list[dict[str, str]] = []
    collected_sets: dict[str, set[str]] = {k: set() for k in (extra_keys or [])}

    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_members = [n for n in zf.namelist() if n.lower().endswith(".txt")]
        if not txt_members:
            raise ValueError(f"No .txt file inside {zip_path}")
        member = txt_members[0]
        with zf.open(member, "r") as raw_stream:
            def _decode(raw: bytes) -> str:
                try:
                    return raw.decode("utf-8")
                except UnicodeDecodeError:
                    return raw.decode("cp1252", errors="replace")

            lines = (_decode(line) for line in raw_stream)
            reader = csv.reader(lines, delimiter="\t")
            for row in reader:
                total_rows += 1
                if len(row) != len(expected_columns):
                    column_count_mismatch += 1
                padded = row + [""] * max(0, len(expected_columns) - len(row))
                record = dict(zip(expected_columns, padded[: len(expected_columns)]))

                for col, val in record.items():
                    if not is_missing(val):
                        non_missing[col] += 1

                rec_id = record.get(id_column, "").strip()
                if rec_id:
                    if rec_id in seen_ids:
                        duplicate_ids += 1
                    else:
                        seen_ids.add(rec_id)

                for k in collected_sets:
                    v = record.get(k, "").strip()
                    if v:
                        collected_sets[k].add(v)

                if len(samples) < sample_limit and not is_missing(record.get(id_column)):
                    compact = {
                        k: (v[:240] + "..." if len(v) > 240 else v)
                        for k, v in record.items()
                        if v.strip() != "" and k not in {"DEALER_TEL", "VEHICLE_OPERATOR", "VIN"}
                    }
                    samples.append(compact)

    missing_summary = {}
    for col in expected_columns:
        present = non_missing[col]
        missing = total_rows - present
        missing_pct = round((missing / total_rows) * 100, 2) if total_rows else 0.0
        missing_summary[col] = {
            "present": present,
            "missing_or_9999": missing,
            "missing_pct": missing_pct,
        }

    profile = {
        "zip_member": member,
        "total_rows": total_rows,
        "expected_column_count": len(expected_columns),
        "column_count_mismatches": column_count_mismatch,
        "id_column": id_column,
        "unique_ids": len(seen_ids),
        "duplicate_ids": duplicate_ids,
        "fields": missing_summary,
        "samples": samples,
    }
    return profile, collected_sets


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit NHTSA ODI public flat files.")
    parser.add_argument(
        "--head-only",
        action="store_true",
        help="Only check remote file headers and sizes without downloading.",
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        default=150.0,
        help="Skip downloading default datasets larger than this MB threshold.",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download archives even if they already exist locally.",
    )
    args = parser.parse_args()

    print("=== Phase 0 NHTSA Remote Header Check ===")
    remote_headers: dict[str, Any] = {}
    for name, cfg in DATASETS.items():
        info = head_url(cfg["url"])
        remote_headers[name] = info
        print(
            f"- {name}: HTTP {info.get('status')} | "
            f"{info.get('content_length_mb')} MB | Last-Modified: {info.get('last_modified')}"
        )

    if args.head_only:
        return 0

    downloads: dict[str, Any] = {}
    profiles: dict[str, Any] = {}
    inv_sets: dict[str, set[str]] = {}
    rcl_sets: dict[str, set[str]] = {}

    for name, cfg in DATASETS.items():
        if not cfg["download_default"]:
            continue
        dest = RAW_DIR / cfg["filename"]
        if dest.exists() and not args.force_download:
            hasher = hashlib.sha256()
            with dest.open("rb") as fh:
                while chunk := fh.read(1024 * 1024):
                    hasher.update(chunk)
            size_bytes = dest.stat().st_size
            downloads[name] = {
                "file": str(dest.relative_to(ROOT_DIR)).replace("\\", "/"),
                "bytes": size_bytes,
                "mb": round(size_bytes / (1024 * 1024), 2),
                "sha256": hasher.hexdigest(),
                "cached": True,
            }
            print(f"Using cached {name}: {dest} ({downloads[name]['mb']} MB)")
            continue
        size_mb = remote_headers[name].get("content_length_mb")
        if size_mb is not None and size_mb > args.max_mb:
            print(f"Skipping {name}: {size_mb} MB exceeds --max-mb={args.max_mb}")
            continue
        print(f"Downloading {name} -> {dest} ...")
        try:
            downloads[name] = download_file(cfg["url"], dest, max_mb=args.max_mb)
            print(f"  Saved {downloads[name]['mb']} MB (sha256: {downloads[name]['sha256'][:12]}...)")
        except ValueError as exc:
            print(f"  Skipped {name}: {exc}")
            downloads[name] = {"skipped": True, "reason": str(exc)}

    if (RAW_DIR / "FLAT_INV.zip").exists():
        profiles["investigations"], inv_sets = profile_zip_tsv(
            RAW_DIR / "FLAT_INV.zip",
            DATASETS["investigations"]["columns"],
            id_column="NHTSA_ACTION_NUMBER",
            extra_keys=["CAMPNO", "MFR_NAME"],
        )

    if (RAW_DIR / "FLAT_RCL_POST_2010.zip").exists():
        profiles["recalls_post_2010"], rcl_sets = profile_zip_tsv(
            RAW_DIR / "FLAT_RCL_POST_2010.zip",
            DATASETS["recalls_post_2010"]["columns"],
            id_column="RECORD_ID",
            extra_keys=["CAMPNO", "MFGNAME", "MFR_COMP_PTNO"],
        )

    if (RAW_DIR / "COMPLAINTS_RECEIVED_2025-2026.zip").exists():
        profiles["complaints_2025_2026"], _ = profile_zip_tsv(
            RAW_DIR / "COMPLAINTS_RECEIVED_2025-2026.zip",
            DATASETS["complaints_2025_2026"]["columns"],
            id_column="CMPLID",
        )

    inv_campnos = inv_sets.get("CAMPNO", set())
    rcl_campnos = rcl_sets.get("CAMPNO", set())
    joined_campnos = inv_campnos & rcl_campnos

    cross_links = {
        "unique_inv_campno": len(inv_campnos),
        "unique_rcl_post_2010_campno": len(rcl_campnos),
        "inv_to_rcl_post_2010_campno_overlap": len(joined_campnos),
        "unique_rcl_component_part_numbers": len(rcl_sets.get("MFR_COMP_PTNO", set())),
    }

    report = {
        "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        "remote_headers": remote_headers,
        "downloads": downloads,
        "profiles": profiles,
        "cross_links": cross_links,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport written to {REPORT_PATH}")
    print(json.dumps(cross_links, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
