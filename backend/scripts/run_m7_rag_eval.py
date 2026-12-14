"""Reproducible Milestone 7 live Ollama RAG evaluation & retrieval/grounding reporter."""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import delete, select

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

from app.db.session import SessionLocal, set_tenant_context  # noqa: E402
from app.models.retrieval import RetrievalEvaluation  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.assistant import AssistantEvaluateRequest  # noqa: E402
from app.schemas.retrieval import SearchFilters  # noqa: E402
from app.services.assistant import evaluate_assistant_rag  # noqa: E402
from app.services.evaluation import _evaluate_rankings  # noqa: E402
from app.services.retrieval import search_organization_evidence  # noqa: E402

DEMO_ORG_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "public-nhtsa-demo.sqip.local")


def _compute_retrieval_section(
    db,
    *,
    organization_id: uuid.UUID,
    gt_path: Path,
    split: str,
    top_k: int = 6,
) -> dict[str, object]:
    raw_gt = json.loads(gt_path.read_text(encoding="utf-8"))
    answerable = [
        q
        for q in raw_gt["questions"]
        if (split == "all" or q.get("split") == split)
        and (q.get("expected_record_ids") or q.get("expected_document_filenames"))
        and q.get("query_category") != "insufficient_evidence_abstention"
    ]
    per_q_results = []
    for q in answerable:
        t0 = time.perf_counter()
        flt = SearchFilters(**(q.get("required_filters") or {}))
        res = search_organization_evidence(
            db,
            organization_id=organization_id,
            query=q["question_text"],
            mode="hybrid_graph_rerank",
            top_k=top_k,
            filters=flt,
            include_graph_paths=True,
        )
        per_q_results.append((res.results, (time.perf_counter() - t0) * 1000.0))

    metrics, p50, p95 = _evaluate_rankings(answerable, per_q_results, top_k=top_k)
    metrics["retrieval_latency_ms_p50"] = p50
    metrics["retrieval_latency_ms_p95"] = p95
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Milestone 7 grounded RAG & retrieval eval.")
    parser.add_argument(
        "--gt",
        default="evaluation/ground_truth/nhtsa_eval_questions.json",
        help="Path to ground-truth JSON relative to repository root",
    )
    parser.add_argument("--split", default="held_out_test")
    parser.add_argument("--model", default="gemma3:latest")
    parser.add_argument(
        "--out",
        default="evaluation/reports/m7_regression_eval.json",
        help="Output JSON report path relative to repository root",
    )
    parser.add_argument(
        "--run-name",
        default="M7 Regression Benchmark",
    )
    args = parser.parse_args()

    gt_path = ROOT_DIR / args.gt
    out_path = ROOT_DIR / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with SessionLocal() as db:
        set_tenant_context(db, DEMO_ORG_ID)
        mgr = db.execute(
            select(User).where(User.email == "alpha.manager@test-tenant.local")
        ).scalar_one_or_none()

        retrieval_quality = _compute_retrieval_section(
            db,
            organization_id=DEMO_ORG_ID,
            gt_path=gt_path,
            split=args.split,
            top_k=6,
        )

        # Replace previous E7_RAG runs in demo org for clean reproducibility per split
        db.execute(
            delete(RetrievalEvaluation).where(
                RetrievalEvaluation.organization_id == DEMO_ORG_ID,
                RetrievalEvaluation.split == args.split,
                RetrievalEvaluation.experiment_code == "E7_RAG",
            )
        )
        db.flush()

        def _log_progress(idx: int, total: int, qr: object) -> None:
            print(
                f"[{idx}/{total}] {qr.question_id} ({qr.query_category}) -> "
                f"outcome={qr.outcome} abstained={qr.abstained} "
                f"citation_valid={qr.citation_valid} "
                f"supported={qr.supported_claims_count}/{qr.claims_count} "
                f"latency_ms={qr.latency_ms}",
                flush=True,
            )

        res = evaluate_assistant_rag(
            db,
            organization_id=DEMO_ORG_ID,
            actor_id=mgr.id if mgr else None,
            payload=AssistantEvaluateRequest(
                split=args.split,
                retrieval_mode="hybrid_graph_rerank",
                model_name=args.model,
                run_name=args.run_name,
            ),
            gt_path=gt_path,
            on_question_done=_log_progress,
        )
        db.commit()

    payload = {
        "evaluation_id": str(res.evaluation_id),
        "run_name": res.run_name,
        "ground_truth_file": str(args.gt),
        "split": res.split,
        "provider": res.provider,
        "model_name": res.model_name,
        "prompt_version": res.prompt_version,
        "retrieval_mode": res.retrieval_mode,
        "retrieval_quality_k6": retrieval_quality,
        "grounding_and_citations": {
            "questions_evaluated": res.questions_evaluated,
            "citation_validity_rate": res.citation_validity_rate,
            "citation_coverage": res.citation_coverage,
            "claim_support_rate": res.claim_support_rate,
            "unsupported_claim_rate": res.unsupported_claim_rate,
            "citation_guard_rejection_rate": res.citation_guard_rejection_rate,
        },
        "abstention_performance": {
            "expected_abstention_questions": sum(
                1 for q in res.per_question if q.expected_abstention
            ),
            "expected_answer_questions": sum(
                1 for q in res.per_question if not q.expected_abstention
            ),
            "abstention_accuracy": res.abstention_accuracy,
            "abstention_false_negative_rate": res.abstention_false_negative_rate,
            "abstention_false_positive_rate": res.abstention_false_positive_rate,
        },
        "latency_and_tokens": {
            "total_prompt_tokens": res.total_prompt_tokens,
            "total_completion_tokens": res.total_completion_tokens,
            "latency_ms_p50": res.latency_ms_p50,
            "latency_ms_p95": res.latency_ms_p95,
        },
        "per_question": [q.model_dump(mode="json") for q in res.per_question],
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
