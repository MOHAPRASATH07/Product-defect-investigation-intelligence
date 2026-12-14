"""Reproducible Milestone 6 benchmark runner on curated genuine NHTSA data."""

from __future__ import annotations

import json
import sys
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
from app.schemas.retrieval import RunBenchmarkRequest  # noqa: E402
from app.services.evaluation import run_retrieval_benchmarks  # noqa: E402

DEMO_ORG_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "public-nhtsa-demo.sqip.local")
REPORT_PATH = ROOT_DIR / "evaluation" / "reports" / "m6_retrieval_benchmark.json"


def main() -> int:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        set_tenant_context(db, DEMO_ORG_ID)
        mgr = db.execute(
            select(User).where(User.email == "alpha.manager@test-tenant.local")
        ).scalar_one_or_none()

        # Replace previous benchmark runs in demo org for clean reproducibility
        db.execute(
            delete(RetrievalEvaluation).where(
                RetrievalEvaluation.organization_id == DEMO_ORG_ID,
                RetrievalEvaluation.split == "held_out_test",
            )
        )
        db.flush()

        runs = run_retrieval_benchmarks(
            db,
            organization_id=DEMO_ORG_ID,
            actor_id=mgr.id if mgr else None,
            payload=RunBenchmarkRequest(
                split="held_out_test",
                top_k=5,
                include_colbert=True,
                run_name_prefix="NHTSA Held-Out Benchmark",
            ),
        )
        db.commit()

    payload = {
        "organization_id": str(DEMO_ORG_ID),
        "split": "held_out_test",
        "top_k": 5,
        "runs": [
            {
                "experiment_code": r.experiment_code,
                "run_name": r.run_name,
                "config": r.config_json,
                "metrics": r.metrics_json,
                "latency_ms_p50": r.latency_ms_p50,
                "latency_ms_p95": r.latency_ms_p95,
            }
            for r in runs
        ],
    }
    REPORT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
