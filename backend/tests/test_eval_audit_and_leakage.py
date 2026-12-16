"""Milestone 6.1 Audit Tests: Ground-Truth Disjoint Split & Zero-Leakage Verification."""

from __future__ import annotations

import json
import re
from pathlib import Path

GT_PATH = (
    Path(__file__).resolve().parents[2]
    / "evaluation"
    / "ground_truth"
    / "nhtsa_eval_questions.json"
)
ID_TOKEN_RE = re.compile(
    r"\b(?:\d{2}[EFVCT]\d{3}(?:000)?|PE\d{5}|RQ\d{5}|EA\d{5}|AQ\d{5}|2052\d{3}|81716|82058)\b",
    re.IGNORECASE,
)


def _extract_entities(q_list: list[dict]) -> set[str]:
    found: set[str] = set()
    for q in q_list:
        for field in ("expected_record_ids", "expected_document_filenames"):
            for val in q.get(field, []):
                found.add(str(val).upper())
        for k in (q.get("graded_relevance") or {}).keys():
            found.add(str(k).upper())
        for v in (q.get("required_filters") or {}).values():
            found.add(str(v).upper())
        for tok in ID_TOKEN_RE.findall(q.get("question_text", "")):
            found.add(tok.upper())
        # Normalize PDF filename stem to campaign number so doc & campaign share cluster check
        for item in list(found):
            m = re.match(r"^(\d{2}[EFVCT]\d{3}000)_", item)
            if m:
                found.add(m.group(1))
    return found


def test_ground_truth_split_is_disjoint_and_covers_all_categories() -> None:
    assert GT_PATH.exists()
    data = json.loads(GT_PATH.read_text(encoding="utf-8"))
    questions = data["questions"]
    assert len(questions) >= 25

    dev_qs = [q for q in questions if q["split"] == "dev_tuning"]
    test_qs = [q for q in questions if q["split"] == "held_out_test"]
    assert len(dev_qs) >= 6
    assert len(test_qs) >= 15

    dev_entities = _extract_entities(dev_qs)
    test_entities = _extract_entities(test_qs)
    overlap = dev_entities & test_entities
    assert overlap == set(), f"Split leakage detected across dev_tuning & held_out_test: {overlap}"

    # Verify declared cluster lists are also strictly disjoint
    declared_dev = {s.upper() for s in data["splits"]["dev_tuning_clusters"]}
    declared_test = {s.upper() for s in data["splits"]["held_out_test_clusters"]}
    assert (declared_dev & declared_test) == set()

    # Verify all 6 required query categories appear in held_out_test
    required_categories = {
        "exact_identifier",
        "technical_terminology",
        "multi_record_investigation",
        "multi_hop_graph_traversal",
        "missing_or_contradictory_evidence",
        "insufficient_evidence_abstention",
    }
    observed_categories = {q["query_category"] for q in test_qs}
    assert required_categories <= observed_categories

    # Ensure unique question IDs and non-empty reference annotations
    q_ids = [q["question_id"] for q in questions]
    assert len(q_ids) == len(set(q_ids))
    for q in questions:
        assert q["expected_record_ids"]
        assert q["graded_relevance"]
        assert q["reference_facts"]


def test_remediation_ground_truth_sets_are_strictly_disjoint() -> None:
    """Remediation dev and final held-out benchmarks share zero records with prior splits."""
    gt_dir = GT_PATH.parent
    base_data = json.loads(GT_PATH.read_text(encoding="utf-8"))
    fresh_m7 = json.loads((gt_dir / "nhtsa_m7_fresh_held_out.json").read_text(encoding="utf-8"))
    rem_dev = json.loads((gt_dir / "nhtsa_remediation_dev.json").read_text(encoding="utf-8"))
    rem_final = json.loads(
        (gt_dir / "nhtsa_remediation_final_held_out.json").read_text(encoding="utf-8")
    )

    base_entities = _extract_entities(base_data["questions"]) | {
        s.upper()
        for s in (
            base_data["splits"]["dev_tuning_clusters"]
            + base_data["splits"]["held_out_test_clusters"]
        )
    }
    fresh_entities = _extract_entities(fresh_m7["questions"]) | {
        str(s).upper() for s in fresh_m7.get("disjoint_record_clusters", [])
    }
    dev_entities = _extract_entities(rem_dev["questions"]) | {
        str(s).upper() for s in rem_dev.get("disjoint_record_clusters", [])
    }
    final_entities = _extract_entities(rem_final["questions"]) | {
        str(s).upper() for s in rem_final.get("disjoint_record_clusters", [])
    }

    assert (dev_entities & base_entities) == set()
    assert (dev_entities & fresh_entities) == set()
    assert (final_entities & base_entities) == set()
    assert (final_entities & fresh_entities) == set()
    assert (dev_entities & final_entities) == set()
    assert len(rem_dev["questions"]) == 10
    assert len(rem_final["questions"]) == 12
