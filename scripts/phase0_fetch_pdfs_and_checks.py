"""Phase 0 technical checks:
1. Semantic audit of all 234 BGMAN > ENDMAN rows in FLAT_RCL_POST_2010.zip.
2. Curated download & SHA-256 manifest of ~12-15 genuine NHTSA Part 573 / Chronology /
   Remedy PDFs linked to verified overlapping CAMPNO campaigns.
3. Record-level graph-edge provenance manifest covering the 7 required audit fields.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

csv.field_size_limit(10 * 1024 * 1024)

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "raw"
PDF_DIR = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "pdfs"
DATE_CHECK_PATH = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "phase0_date_anomalies.json"
PDF_MANIFEST_PATH = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "pdf_manifest.json"
EDGE_MANIFEST_PATH = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "verified_graph_edges.json"

USER_AGENT = "SQIP-Phase0-Audit/1.0"

CURATED_CAMPNOS = [
    "23V236000",  # PE22004 - Kia Carnival PSD
    "23V210000",  # RQ22003 - Hyundai/Genesis Seat Belt Pretensioners
    "23V162000",  # RQ22004 - Ford Fusion Front Brake Hose
    "22V867000",  # PE22001 - Honda Ridgeline Camera Harness
    "22V796000",  # PE21019 - Mercedes-Benz Sprinter Park Pawl
    "22V709000",  # PE22006 - Cadillac XT5 Rear Camera
    "24V031000",  # PE23001 - Ford Explorer A-Pillar Trim
    "21V537000",  # Ford Explorer Rear Toe Link (expands 16V-245, 19V-435, 20V-675)
    "19V435000",  # Ford Explorer Rear Toe Link prior recall
    "11E015000",  # Meritor expansion of 10E-057
    "10E057000",  # ArvinMeritor superseded by 12E-015
    "10V090000",  # New Flyer w/ American Seating supplier mention + 09E-065
]


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def audit_inverted_dates() -> dict[str, Any]:
    rcl_zip = RAW_DIR / "FLAT_RCL_POST_2010.zip"
    by_campaign: dict[str, dict[str, Any]] = {}
    total_rows = 0
    bgman_after_rcdate = 0

    with zipfile.ZipFile(rcl_zip, "r") as zf:
        member = [n for n in zf.namelist() if n.lower().endswith(".txt")][0]
        with zf.open(member, "r") as raw_stream:
            reader = csv.reader((_decode(line) for line in raw_stream), delimiter="\t")
            for line_no, row in enumerate(reader, start=1):
                if len(row) < 20:
                    continue
                bgman = row[8].strip()
                endman = row[9].strip()
def parse_yyyymmdd(raw: str) -> str | None:
    if len(raw) != 8 or not raw.isdigit():
        return None
    try:
        return datetime.strptime(raw, "%Y%m%d").date().isoformat()
    except ValueError:
        return None


def audit_inverted_dates() -> dict[str, Any]:
    rcl_zip = RAW_DIR / "FLAT_RCL_POST_2010.zip"
    by_campaign: dict[str, dict[str, Any]] = {}
    total_rows = 0
    bgman_after_rcdate = 0
    invalid_calendar_date_rows = 0

    with zipfile.ZipFile(rcl_zip, "r") as zf:
        member = [n for n in zf.namelist() if n.lower().endswith(".txt")][0]
        with zf.open(member, "r") as raw_stream:
            reader = csv.reader((_decode(line) for line in raw_stream), delimiter="\t")
            for line_no, row in enumerate(reader, start=1):
                if len(row) < 20:
                    continue
                raw_bgman = row[8].strip()
                raw_endman = row[9].strip()
                raw_rcdate = row[15].strip()
                parsed_bgman = parse_yyyymmdd(raw_bgman)
                parsed_endman = parse_yyyymmdd(raw_endman)
                parsed_rcdate = parse_yyyymmdd(raw_rcdate)
                if (raw_bgman and not parsed_bgman) or (raw_endman and not parsed_endman):
                    invalid_calendar_date_rows += 1
                if parsed_bgman and parsed_endman and parsed_bgman > parsed_endman:
                    total_rows += 1
                    after_rc = bool(parsed_rcdate and parsed_bgman > parsed_rcdate)
                    if after_rc:
                        bgman_after_rcdate += 1
                    campno = row[1].strip()
                    if campno not in by_campaign:
                        classification = (
                            "inconsistent_date_range_post_report"
                            if after_rc
                            else "inconsistent_date_range"
                        )
                        confidence = "high" if after_rc else "medium"
                        by_campaign[campno] = {
                            "campno": campno,
                            "first_line_no": line_no,
                            "record_id": row[0].strip(),
                            "mfgname": row[7].strip(),
                            "raw_bgman": raw_bgman,
                            "raw_endman": raw_endman,
                            "raw_rcdate": raw_rcdate,
                            "parsed_bgman": parsed_bgman,
                            "parsed_endman": parsed_endman,
                            "parsed_rcdate": parsed_rcdate,
                            "bgman_gt_rcdate": after_rc,
                            "row_count": 1,
                            "classification": classification,
                            "severity": "warning",
                            "confidence": confidence,
                            "human_reviewed": False,
                            "evidence_from_desc_defect": row[19].strip()[:260],
                        }
                    else:
                        by_campaign[campno]["row_count"] += 1

    campaigns = sorted(by_campaign.values(), key=lambda x: x["row_count"], reverse=True)
    result = {
        "total_inverted_rows": total_rows,
        "unique_campaigns_affected": len(campaigns),
        "rows_where_bgman_after_rcdate": bgman_after_rcdate,
        "invalid_calendar_date_rows_observed": invalid_calendar_date_rows,
        "validation_policy": {
            "issue_type": "inconsistent_date_range",
            "severity": "warning",
            "immutable_source_rule": (
                "Raw BGMAN/ENDMAN/RCDATE values are never overwritten. Derived classifications "
                "and confidence remain unreviewed (human_reviewed=false) until confirmed by an analyst; "
                "not all 234 rows are assumed to have identical root cause."
            ),
        },
        "top_affected_campaigns": campaigns[:15],
    }
    DATE_CHECK_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def fetch_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_or_hash_pdf(url: str, dest: Path) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        hasher = hashlib.sha256()
        total = 0
        with dest.open("rb") as fh:
            while chunk := fh.read(256 * 1024):
                hasher.update(chunk)
                total += len(chunk)
        return {"bytes": total, "sha256": hasher.hexdigest(), "cached": True}

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    hasher = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as out:
        while chunk := resp.read(256 * 1024):
            out.write(chunk)
            hasher.update(chunk)
            total += len(chunk)
    return {"bytes": total, "sha256": hasher.hexdigest(), "cached": False}


def curate_pdfs_and_edges() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pdf_records: list[dict[str, Any]] = []
    edge_records: list[dict[str, Any]] = []

    for campno in CURATED_CAMPNOS:
        api_url = f"https://api.nhtsa.gov/safetyIssues/byNhtsaId?nhtsaId={campno}"
        try:
            payload = fetch_json(api_url)
        except Exception as exc:  # noqa: BLE001
            print(f"Warning: failed API lookup for {campno}: {exc}", file=sys.stderr)
            continue

        results = payload.get("results") or []
        if not results or not results[0].get("recalls"):
            continue
        recall = results[0]["recalls"][0]

        for inv in recall.get("investigations") or []:
            edge_records.append(
                {
                    "source_record_id": inv.get("nhtsaId"),
                    "target_record_id": campno,
                    "relationship_type": "INVESTIGATION_HAS_CAMPAIGN",
                    "source_field": "FLAT_INV.CAMPNO / safetyIssues.investigations",
                    "source_url_or_file": api_url,
                    "verification_status": "structurally_linked_not_causal",
                    "verification_rule": (
                        "exact_campno_key_match_and_nhtsa_safety_issues_api_join: establishes "
                        "official administrative linkage only, not causal root-cause proof"
                    ),
                    "is_causal": False,
                    "human_reviewed": False,
                    "evidence_excerpt": (inv.get("description") or inv.get("subject") or "")[:280],
                }
            )

        docs = recall.get("associatedDocuments") or []
        picked = []
        for d in docs:
            fname = (d.get("fileName") or "").upper()
            summary = (d.get("summary") or "").lower()
            if fname.startswith("RCLRPT-") or "573" in summary:
                picked.append(("part_573_report", d))
                break
        for d in docs:
            fname = (d.get("fileName") or "").upper()
            summary = (d.get("summary") or "").lower()
            if (fname.startswith("RMISC-") and "chronology" in summary) or fname.startswith("RCRIT-"):
                picked.append(("chronology_or_remedy", d))
                break

        for doc_role, d in picked:
            if len(pdf_records) >= 16:
                break
            url = d.get("url")
            fname = d.get("fileName")
            if not url or not fname:
                continue
            dest = PDF_DIR / f"{campno}_{fname}"
            try:
                dl = download_or_hash_pdf(url, dest)
            except Exception as exc:  # noqa: BLE001
                print(f"Warning: failed PDF download {url}: {exc}", file=sys.stderr)
                continue

            retrieved_at = datetime.now(timezone.utc).isoformat()
            pdf_records.append(
                {
                    "campno": campno,
                    "manufacturer": recall.get("manufacturer"),
                    "doc_role": doc_role,
                    "nhtsa_summary": d.get("summary"),
                    "filename": str(dest.relative_to(ROOT_DIR)).replace("\\", "/"),
                    "source_url": url,
                    "retrieved_at_utc": retrieved_at,
                    "bytes": dl["bytes"],
                    "sha256": dl["sha256"],
                }
            )
            edge_records.append(
                {
                    "source_record_id": campno,
                    "target_record_id": fname,
                    "relationship_type": "SUPPORTED_BY",
                    "source_field": "safetyIssues.associatedDocuments",
                    "source_url_or_file": url,
                    "verification_status": "official_source_document_link",
                    "verification_rule": (
                        "nhtsa_associated_document_attachment_with_sha256: proves document is "
                        "officially attached to this CAMPNO by NHTSA"
                    ),
                    "is_causal": False,
                    "human_reviewed": False,
                    "evidence_excerpt": f"{d.get('summary')} (SHA-256: {dl['sha256'][:16]}...)",
                }
            )

    PDF_MANIFEST_PATH.write_text(
        json.dumps(
            {"retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "pdfs": pdf_records},
            indent=2,
        ),
        encoding="utf-8",
    )
    EDGE_MANIFEST_PATH.write_text(
        json.dumps(
            {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "edges": edge_records},
            indent=2,
        ),
        encoding="utf-8",
    )
    return pdf_records, edge_records


def main() -> int:
    date_res = audit_inverted_dates()
    print(
        f"Date audit: {date_res['total_inverted_rows']} inverted rows across "
        f"{date_res['unique_campaigns_affected']} campaigns "
        f"({date_res['rows_where_bgman_after_rcdate']} with BGMAN > RCDATE)."
    )
    pdfs, edges = curate_pdfs_and_edges()
    print(f"Downloaded {len(pdfs)} genuine NHTSA PDFs and verified {len(edges)} record-level edges.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
