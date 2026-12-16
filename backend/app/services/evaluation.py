"""Milestone 6 Evaluation Benchmark Runner (E1-E6 + ColBERT ablation)."""

from __future__ import annotations

import hashlib
import json
import math
import platform
import statistics
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.retrieval import (
    DocumentChunk,
    DocumentEmbedding,
    EvidenceItem,
    RetrievalEvaluation,
)
from app.schemas.retrieval import (
    EvaluationDashboardResponse,
    RetrievalEvaluationResponse,
    RunBenchmarkRequest,
    SearchFilters,
    SearchMode,
    SearchResultItem,
)
from app.services.providers import get_colbert_provider
from app.services.retrieval import search_organization_evidence

DEFAULT_GT_PATH = (
    Path(__file__).resolve().parents[3]
    / "evaluation"
    / "ground_truth"
    / "nhtsa_eval_questions.json"
)

EXPERIMENTS: tuple[tuple[str, SearchMode], ...] = (
    ("E1", "exact"),
    ("E2", "keyword"),
    ("E3", "dense"),
    ("E4", "hybrid"),
    ("E5", "hybrid_graph"),
    ("E6", "hybrid_graph_rerank"),
)


def _match_keys(item: SearchResultItem) -> set[str]:
    keys: set[str] = set()
    if item.external_reference:
        keys.add(item.external_reference.upper())
    if item.campno:
        keys.add(item.campno.upper())
    if item.part_number:
        keys.add(item.part_number.upper())
    fname = item.metadata.get("filename") if isinstance(item.metadata, dict) else None
    if fname:
        keys.add(str(fname).upper())
    return keys


def _item_grade(item: SearchResultItem, graded_rel: dict[str, int]) -> int:
    mkeys = _match_keys(item)
    best = 0
    for target, grade in graded_rel.items():
        t_up = target.upper()
        if t_up in mkeys:
            best = max(best, int(grade))
    return best


def _dcg(grades: list[int]) -> float:
    return sum(((2**g) - 1) / math.log2(idx + 2) for idx, g in enumerate(grades) if g > 0)


def _evaluate_rankings(
    questions: list[dict[str, Any]],
    per_question_results: list[tuple[list[SearchResultItem], float]],
    *,
    top_k: int,
) -> tuple[dict[str, Any], float, float]:
    precisions: list[float] = []
    returned_precisions: list[float] = []
    returned_counts: list[int] = []
    recalls: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []
    graph_recalls: list[float] = []
    latencies: list[float] = []

    for q_obj, (items, elapsed_ms) in zip(questions, per_question_results, strict=True):
        latencies.append(elapsed_ms)
        graded_rel = {k: int(v) for k, v in q_obj.get("graded_relevance", {}).items()}
        expected_ids = [s.upper() for s in q_obj.get("expected_record_ids", [])]
        expected_docs = [s.upper() for s in q_obj.get("expected_document_filenames", [])]
        expected_all = set(expected_ids + expected_docs)

        top_items = items[:top_k]
        # Track unique relevant canonical targets recovered in top_k (avoiding over-counting chunks)
        recovered_targets: set[str] = set()
        hit_positions: list[int] = []
        gains: list[int] = []
        seen_target_for_dcg: set[str] = set()

        for rank_idx, it in enumerate(top_items, start=1):
            mkeys = _match_keys(it)
            matched = expected_all & mkeys
            if matched:
                hit_positions.append(rank_idx)
                recovered_targets.update(matched)
            best_new_grade = 0
            for t, g in graded_rel.items():
                t_up = t.upper()
                if t_up in mkeys and t_up not in seen_target_for_dcg:
                    best_new_grade = max(best_new_grade, g)
                    seen_target_for_dcg.add(t_up)
            gains.append(best_new_grade)

        relevant_hits = sum(1 for it in top_items if (expected_all & _match_keys(it)))
        precisions.append(relevant_hits / max(1, top_k))
        returned_precisions.append(relevant_hits / len(top_items) if top_items else 0.0)
        returned_counts.append(len(top_items))
        recalls.append(len(recovered_targets) / max(1, len(expected_all)))
        mrrs.append((1.0 / hit_positions[0]) if hit_positions else 0.0)

        ideal_grades = sorted(graded_rel.values(), reverse=True)[:top_k]
        idcg = _dcg(ideal_grades)
        ndcgs.append((_dcg(gains) / idcg) if idcg > 0 else 0.0)

        if q_obj.get("query_category") == "multi_hop_graph_traversal" and expected_all:
            graph_recalls.append(len(recovered_targets) / len(expected_all))

    sorted_lat = sorted(latencies)
    p50 = round(statistics.median(sorted_lat), 2) if sorted_lat else 0.0
    p95_idx = min(len(sorted_lat) - 1, math.ceil(0.95 * len(sorted_lat)) - 1) if sorted_lat else 0
    p95 = round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0

    metrics = {
        "questions_evaluated": len(questions),
        "precision_at_k": round(statistics.mean(precisions), 4) if precisions else 0.0,
        "returned_precision": (
            round(statistics.mean(returned_precisions), 4) if returned_precisions else 0.0
        ),
        "avg_returned_k": (
            round(statistics.mean(returned_counts), 2) if returned_counts else 0.0
        ),
        "recall_at_k": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "mrr": round(statistics.mean(mrrs), 4) if mrrs else 0.0,
        "ndcg_at_k": round(statistics.mean(ndcgs), 4) if ndcgs else 0.0,
        "graph_evidence_recall": (
            round(statistics.mean(graph_recalls), 4) if graph_recalls else None
        ),
    }
    return metrics, p50, p95


def _compute_repro_meta(
    db: Session,
    *,
    organization_id: uuid.UUID,
    gt_path: Path,
) -> dict[str, Any]:
    rows = db.execute(
        select(EvidenceItem.evidence_code, EvidenceItem.source_type, EvidenceItem.source_id)
        .where(EvidenceItem.organization_id == organization_id)
        .order_by(EvidenceItem.evidence_code.asc())
    ).all()
    corpus_hasher = hashlib.sha256()
    for code, stype, sid in rows:
        corpus_hasher.update(f"{code}|{stype}|{sid}\n".encode())
    gt_hash = hashlib.sha256(gt_path.read_bytes()).hexdigest()[:16]

    git_sha = "unknown"
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            git_sha = res.stdout.strip()
    except Exception:
        pass

    return {
        "git_commit": git_sha,
        "python_version": platform.python_version(),
        "corpus_evidence_items": len(rows),
        "corpus_sha256_prefix": corpus_hasher.hexdigest()[:16],
        "ground_truth_sha256_prefix": gt_hash,
        "rerank_pool_size": 12,
        "deterministic_seed": 42,
    }


def run_retrieval_benchmarks(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    payload: RunBenchmarkRequest,
    gt_path: Path = DEFAULT_GT_PATH,
    embedding_provider_override: str | None = None,
    reranker_provider_override: str | None = None,
) -> list[RetrievalEvaluationResponse]:
    """Run E1-E6 (+ optional ColBERT ablation) on manually reviewed NHTSA ground truth."""
    raw_gt = json.loads(gt_path.read_text(encoding="utf-8"))
    questions = [
        q
        for q in raw_gt["questions"]
        if payload.split == "all" or q.get("split") == payload.split
    ]
    repro_meta = _compute_repro_meta(db, organization_id=organization_id, gt_path=gt_path)

    recorded_runs: list[RetrievalEvaluationResponse] = []

    for exp_code, mode in EXPERIMENTS:
        per_q: list[tuple[list[SearchResultItem], float]] = []
        embed_model_used = None
        rerank_model_used = None
        for q_obj in questions:
            flt_dict = q_obj.get("required_filters") or {}
            resp = search_organization_evidence(
                db,
                organization_id=organization_id,
                query=q_obj["question_text"],
                mode=mode,
                top_k=payload.top_k,
                filters=SearchFilters(**flt_dict),
                include_graph_paths=True,
                embedding_provider_override=embedding_provider_override,
                reranker_provider_override=reranker_provider_override,
            )
            per_q.append((resp.results, resp.latency_ms))
            embed_model_used = resp.embedding_model or embed_model_used
            rerank_model_used = resp.reranker_model or rerank_model_used

        metrics, p50, p95 = _evaluate_rankings(questions, per_q, top_k=payload.top_k)
        row = RetrievalEvaluation(
            organization_id=organization_id,
            run_name=f"{payload.run_name_prefix} [{exp_code}:{mode}]",
            experiment_code=exp_code,
            split=payload.split,
            config_json={
                "mode": mode,
                "top_k": payload.top_k,
                "embedding_model": embed_model_used,
                "reranker_model": rerank_model_used,
                **repro_meta,
            },
            metrics_json=metrics,
            latency_ms_p50=p50,
            latency_ms_p95=p95,
            created_by=actor_id,
        )
        db.add(row)
        db.flush()
        recorded_runs.append(RetrievalEvaluationResponse.model_validate(row, from_attributes=True))

    if payload.include_colbert and questions:
        try:
            colbert = get_colbert_provider()
            col_per_q: list[tuple[list[SearchResultItem], float]] = []
            for q_obj in questions:
                flt_dict = q_obj.get("required_filters") or {}
                base_resp = search_organization_evidence(
                    db,
                    organization_id=organization_id,
                    query=q_obj["question_text"],
                    mode="hybrid_graph",
                    top_k=12,
                    filters=SearchFilters(**flt_dict),
                    include_graph_paths=True,
                    embedding_provider_override=embedding_provider_override,
                )
                t0 = time.perf_counter()
                if not base_resp.results:
                    col_per_q.append(([], base_resp.latency_ms))
                    continue
                passages = [it.snippet for it in base_resp.results[:12]]
                maxsim_scores = colbert.score_query_passages(q_obj["question_text"], passages)
                rescored = sorted(
                    zip(base_resp.results[:12], maxsim_scores, strict=True),
                    key=lambda pair: pair[1],
                    reverse=True,
                )
                elapsed_ms = round(base_resp.latency_ms + (time.perf_counter() - t0) * 1000.0, 2)
                col_per_q.append(([it for it, _ in rescored[: payload.top_k]], elapsed_ms))

            metrics_col, p50_col, p95_col = _evaluate_rankings(
                questions, col_per_q, top_k=payload.top_k
            )
            col_row = RetrievalEvaluation(
                organization_id=organization_id,
                run_name=f"{payload.run_name_prefix} [E_COLBERT:late_interaction]",
                experiment_code="E_COLBERT",
                split=payload.split,
                config_json={
                    "mode": "hybrid_graph_colbert_rerank",
                    "top_k": payload.top_k,
                    "colbert_model": colbert.model_name,
                    **repro_meta,
                },
                metrics_json=metrics_col,
                latency_ms_p50=p50_col,
                latency_ms_p95=p95_col,
                created_by=actor_id,
            )
            db.add(col_row)
            db.flush()
            recorded_runs.append(
                RetrievalEvaluationResponse.model_validate(col_row, from_attributes=True)
            )
        except Exception as exc:  # pragma: no cover - optional ColBERT fallback if model absent
            col_row = RetrievalEvaluation(
                organization_id=organization_id,
                run_name=f"{payload.run_name_prefix} [E_COLBERT:unavailable]",
                experiment_code="E_COLBERT",
                split=payload.split,
                config_json={"mode": "hybrid_graph_colbert_rerank", "error": str(exc)},
                metrics_json={"error": str(exc)},
                latency_ms_p50=0.0,
                latency_ms_p95=0.0,
                created_by=actor_id,
            )
            db.add(col_row)
            db.flush()
            recorded_runs.append(
                RetrievalEvaluationResponse.model_validate(col_row, from_attributes=True)
            )

    return recorded_runs


def list_retrieval_evaluations(
    db: Session,
    *,
    organization_id: uuid.UUID,
    limit: int = 50,
) -> EvaluationDashboardResponse:
    rows = (
        db.execute(
            select(RetrievalEvaluation)
            .where(RetrievalEvaluation.organization_id == organization_id)
            .order_by(RetrievalEvaluation.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    ev_cnt = int(
        db.execute(
            select(func.count(EvidenceItem.id)).where(
                EvidenceItem.organization_id == organization_id
            )
        ).scalar_one()
    )
    ch_cnt = int(
        db.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.organization_id == organization_id
            )
        ).scalar_one()
    )
    emb_cnt = int(
        db.execute(
            select(func.count(DocumentEmbedding.id)).where(
                DocumentEmbedding.organization_id == organization_id
            )
        ).scalar_one()
    )
    return EvaluationDashboardResponse(
        total_runs=len(rows),
        corpus_stats={
            "evidence_items": ev_cnt,
            "document_chunks": ch_cnt,
            "document_embeddings": emb_cnt,
        },
        runs=[RetrievalEvaluationResponse.model_validate(r, from_attributes=True) for r in rows],
    )
