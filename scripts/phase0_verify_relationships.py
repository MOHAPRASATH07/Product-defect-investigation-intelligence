"""Phase 0 semantic verification of NHTSA cross-file relationships and anomalies.

Reads the downloaded genuine NHTSA archives (`FLAT_INV.zip`, `FLAT_RCL_POST_2010.zip`)
and verifies:
1. Cardinality and semantic alignment of the 886 CAMPNO overlaps between
   investigations and post-2010 recalls.
2. Genuine recall-expansion / superseded campaign references in recall text.
3. Genuine manufacturer vs. upstream supplier mentions (proving MFGNAME != supplier).
4. Exact count and examples of real data anomalies (column mismatches, inverted dates).

Outputs:
    data/public_sources/nhtsa/phase0_relationship_evidence.json
"""

from __future__ import annotations

import csv
import json
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

csv.field_size_limit(10 * 1024 * 1024)

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "raw"
OUT_PATH = ROOT_DIR / "data" / "public_sources" / "nhtsa" / "phase0_relationship_evidence.json"

INV_COLS = [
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
]

RCL_COLS = [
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
]

CAMPNO_REF_RE = re.compile(
    r"(?:expands?|expansion of|supersedes?|replaces?|previous recall|prior recall)[^.]{0,120}?\b(\d{2}[VETC]-?\d{3}(?:\d{3})?)\b",
    re.IGNORECASE,
)

SUPPLIER_MENTION_RE = re.compile(
    r"(?:supplied by|manufactured by|produced by)\s+([A-Z0-9][A-Za-z0-9&.,'()\- ]{2,60})",
    re.IGNORECASE,
)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def iter_zip_tsv(zip_path: Path, columns: list[str]):
    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_members = [n for n in zf.namelist() if n.lower().endswith(".txt")]
        with zf.open(txt_members[0], "r") as raw_stream:
            reader = csv.reader((_decode(line) for line in raw_stream), delimiter="\t")
            for line_no, row in enumerate(reader, start=1):
                mismatch = len(row) != len(columns)
                padded = row + [""] * max(0, len(columns) - len(row))
                yield line_no, mismatch, len(row), dict(zip(columns, padded[: len(columns)]))


def main() -> int:
    inv_zip = RAW_DIR / "FLAT_INV.zip"
    rcl_zip = RAW_DIR / "FLAT_RCL_POST_2010.zip"
    if not inv_zip.exists() or not rcl_zip.exists():
        print("Missing NHTSA zip archives. Run scripts/phase0_audit.py first.", file=sys.stderr)
        return 1

    inv_by_campno: dict[str, dict[str, Any]] = {}
    campnos_per_action: dict[str, set[str]] = defaultdict(set)
    actions_per_campno: dict[str, set[str]] = defaultdict(set)
    inv_supplier_mentions: list[dict[str, str]] = []

    for line_no, _mismatch, _col_len, rec in iter_zip_tsv(inv_zip, INV_COLS):
        action = rec["NHTSA_ACTION_NUMBER"].strip()
        campno = rec["CAMPNO"].strip()
        if campno and action:
            campnos_per_action[action].add(campno)
            actions_per_campno[campno].add(action)
            if campno not in inv_by_campno:
                inv_by_campno[campno] = {
                    "line_no": line_no,
                    "NHTSA_ACTION_NUMBER": action,
                    "MFR_NAME": rec["MFR_NAME"].strip(),
                    "MAKE": rec["MAKE"].strip(),
                    "MODEL": rec["MODEL"].strip(),
                    "COMPNAME": rec["COMPNAME"].strip(),
                    "ODATE": rec["ODATE"].strip(),
                    "CDATE": rec["CDATE"].strip(),
                    "SUBJECT": rec["SUBJECT"].strip(),
                    "SUMMARY": rec["SUMMARY"].strip()[:350],
                }
        if len(inv_supplier_mentions) < 5:
            match = SUPPLIER_MENTION_RE.search(rec["SUMMARY"])
            if match:
                candidate = match.group(1).strip(" .,:;")
                inv_supplier_mentions.append(
                    {
                        "source": "FLAT_INV.txt",
                        "line_no": str(line_no),
                        "NHTSA_ACTION_NUMBER": action,
                        "MFR_NAME": rec["MFR_NAME"].strip(),
                        "extracted_supplier_phrase": candidate,
                        "excerpt": rec["SUMMARY"].strip()[:280],
                    }
                )

    rcl_by_campno: dict[str, dict[str, Any]] = {}
    rcl_rows_per_campno: dict[str, int] = defaultdict(int)
    expansion_examples: list[dict[str, str]] = []
    seen_expansion_campnos: set[str] = set()
    mismatch_rows: list[dict[str, Any]] = []
    inverted_date_count = 0
    inverted_date_samples: list[dict[str, str]] = []
    rcl_supplier_mentions: list[dict[str, str]] = []

    for line_no, mismatch, col_len, rec in iter_zip_tsv(rcl_zip, RCL_COLS):
        if mismatch:
            mismatch_rows.append(
                {
                    "line_no": line_no,
                    "actual_columns": col_len,
                    "expected_columns": len(RCL_COLS),
                    "RECORD_ID": rec["RECORD_ID"].strip(),
                    "CAMPNO": rec["CAMPNO"].strip(),
                }
            )
        bgman = rec["BGMAN"].strip()
        endman = rec["ENDMAN"].strip()
        if len(bgman) == 8 and len(endman) == 8 and bgman.isdigit() and endman.isdigit():
            if bgman > endman:
                inverted_date_count += 1
                if len(inverted_date_samples) < 5:
                    inverted_date_samples.append(
                        {
                            "line_no": line_no,
                            "RECORD_ID": rec["RECORD_ID"].strip(),
                            "CAMPNO": rec["CAMPNO"].strip(),
                            "BGMAN": bgman,
                            "ENDMAN": endman,
                        }
                    )

        campno = rec["CAMPNO"].strip()
        if campno:
            rcl_rows_per_campno[campno] += 1
            if campno not in rcl_by_campno:
                rcl_by_campno[campno] = {
                    "line_no": line_no,
                    "RECORD_ID": rec["RECORD_ID"].strip(),
                    "CAMPNO": campno,
                    "MFGNAME": rec["MFGNAME"].strip(),
                    "MAKETXT": rec["MAKETXT"].strip(),
                    "MODELTXT": rec["MODELTXT"].strip(),
                    "COMPNAME": rec["COMPNAME"].strip(),
                    "MFR_COMP_PTNO": rec["MFR_COMP_PTNO"].strip(),
                    "RCDATE": rec["RCDATE"].strip(),
                    "INFLUENCED_BY": rec["INFLUENCED_BY"].strip(),
                    "DESC_DEFECT": rec["DESC_DEFECT"].strip()[:350],
                    "CORRECTIVE_ACTION": rec["CORRECTIVE_ACTION"].strip()[:300],
                }

        combined_text = f"{rec['DESC_DEFECT']} {rec['CORRECTIVE_ACTION']} {rec['NOTES']}"
        if campno and campno not in seen_expansion_campnos and len(expansion_examples) < 8:
            m = CAMPNO_REF_RE.search(combined_text)
            if m:
                seen_expansion_campnos.add(campno)
                start = max(0, m.start() - 40)
                end = min(len(combined_text), m.end() + 80)
                expansion_examples.append(
                    {
                        "source": "FLAT_RCL_POST_2010.txt",
                        "line_no": str(line_no),
                        "CAMPNO": campno,
                        "MFGNAME": rec["MFGNAME"].strip(),
                        "referenced_prior_campno": m.group(1).upper(),
                        "excerpt": combined_text[start:end].strip(),
                    }
                )

        if len(rcl_supplier_mentions) < 5:
            sm = SUPPLIER_MENTION_RE.search(rec["DESC_DEFECT"])
            if sm:
                candidate = sm.group(1).strip(" .,:;")
                if candidate.upper() not in rec["MFGNAME"].strip().upper():
                    rcl_supplier_mentions.append(
                        {
                            "source": "FLAT_RCL_POST_2010.txt",
                            "line_no": str(line_no),
                            "CAMPNO": campno,
                            "MFGNAME": rec["MFGNAME"].strip(),
                            "MFR_COMP_PTNO": rec["MFR_COMP_PTNO"].strip(),
                            "extracted_supplier_phrase": candidate,
                            "excerpt": rec["DESC_DEFECT"].strip()[:280],
                        }
                    )

    overlap_campnos = sorted(set(inv_by_campno.keys()) & set(rcl_by_campno.keys()))
    multi_action_overlaps = [c for c in overlap_campnos if len(actions_per_campno[c]) > 1]
    multi_campno_actions = [a for a, cs in campnos_per_action.items() if len(cs) > 1]

    # Sample up to 6 diverse overlaps (different manufacturers / years)
    overlap_samples: list[dict[str, Any]] = []
    seen_mfrs: set[str] = set()
    for campno in reversed(overlap_campnos):
        inv_rec = inv_by_campno[campno]
        rcl_rec = rcl_by_campno[campno]
        mfr = rcl_rec["MFGNAME"]
        if mfr in seen_mfrs:
            continue
        seen_mfrs.add(mfr)
        overlap_samples.append(
            {
                "CAMPNO": campno,
                "linked_action_count": len(actions_per_campno[campno]),
                "recall_row_count": rcl_rows_per_campno[campno],
                "investigation": inv_rec,
                "recall": rcl_rec,
            }
        )
        if len(overlap_samples) >= 6:
            break

    evidence = {
        "overlap_cardinality": {
            "total_overlapping_campnos": len(overlap_campnos),
            "campnos_linked_to_multiple_investigations": len(multi_action_overlaps),
            "investigations_linked_to_multiple_campnos": len(multi_campno_actions),
            "sample_overlaps": overlap_samples,
        },
        "recall_expansion_examples": expansion_examples,
        "manufacturer_vs_supplier_mentions": {
            "from_investigations": inv_supplier_mentions,
            "from_recalls": rcl_supplier_mentions,
        },
        "dirty_data_anomalies": {
            "rcl_column_mismatch_rows": mismatch_rows,
            "rcl_inverted_bgman_gt_endman_count": inverted_date_count,
            "rcl_inverted_date_samples": inverted_date_samples,
        },
    }

    OUT_PATH.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(f"Wrote relationship evidence to {OUT_PATH}")
    print(
        json.dumps(
            {
                "total_overlapping_campnos": len(overlap_campnos),
                "campnos_with_multiple_investigations": len(multi_action_overlaps),
                "investigations_with_multiple_campnos": len(multi_campno_actions),
                "expansion_examples_found": len(expansion_examples),
                "rcl_column_mismatch_rows": len(mismatch_rows),
                "rcl_inverted_bgman_gt_endman_count": inverted_date_count,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
