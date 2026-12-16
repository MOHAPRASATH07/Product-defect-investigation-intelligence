"""Milestone 7 backend acceptance tests: RAG Grounding, Citation Guard, Abstention, & RLS."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.models.assistant import ModelRun
from app.models.audit_event import AuditEvent
from app.schemas.assistant import AssistantQueryRequest
from app.services.assistant import (
    CAUSAL_CLAIM_RE,
    VerifiedCausalEdgeInfo,
    _causal_claim_matches_edge,
    _extract_identifiers,
    _ident_present_in_evidence,
    _normalize_ident_text,
    query_investigation_assistant,
)
from app.services.providers import (
    LLMGenerationResult,
    get_embedding_provider,
    get_reranker_provider,
)


class AdversarialHallucinatingLLM:
    """Test LLM outputting hallucinated [EV-9999], mismatched IDs, and fake CAPA proof."""

    provider_name = "adversarial_test"
    model_name = "adversarial-hallucinator-v1"

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> LLMGenerationResult:
        del system_prompt
        first_code = "EV-0001"
        for tok in user_prompt.split():
            if tok.startswith("[EV-") and tok.endswith("]"):
                first_code = tok[1:-1]
                break

        parsed: dict[str, Any] = {
            "summary": "Claim citing unknown [EV-9999] and fake root cause.",
            "claims": [
                {
                    "statement": "Unknown supplier X manufactured faulty latch per [EV-9999].",
                    "evidence_codes": ["EV-9999"],
                    "claim_kind": "documented_fact",
                },
                {
                    "statement": (
                        f"Ford brake hose 23V162000 ruptured on Fusion [{first_code}]."
                    ),
                    "evidence_codes": [first_code],
                    "claim_kind": "documented_fact",
                },
                {
                    "statement": (
                        f"Internal CAPA was verified effective on Kia sliding door [{first_code}]."
                    ),
                    "evidence_codes": [first_code],
                    "claim_kind": "documented_fact",
                },
            ],
            "contradictions": [],
            "missing_evidence": [],
            "abstained": False,
            "abstention_reason": None,
        }
        return LLMGenerationResult(
            provider=self.provider_name,
            model_name=self.model_name,
            raw_text=json.dumps(parsed),
            parsed_json=parsed,
            prompt_tokens=120,
            completion_tokens=85,
        )


def test_identifier_extraction_normalization_and_causal_regex() -> None:
    """Verify hyphenated English words aren't IDs, spacing normalizes, & causal phrases catch."""
    assert (
        _extract_identifiers(
            "Overheating after oil top-offs 30-day audit and auto-reverse [EV-0001] [EV-0446]"
        )
        == []
    )
    assert _extract_identifiers(
        "MY2019-2020 MY 2019-2020 PE21019 21V-972200 99Z999000 DG9C-2078-A"
    ) == [
        "MY20192020",
        "PE21019",
        "21V972200",
        "99Z999000",
        "DG9C2078A",
    ]
    norm_sprinter = _normalize_ident_text("Daimler Vans 21V972000 (21V-972) MY 2019-2020 Sprinter")
    assert _ident_present_in_evidence("MY20192020", norm_sprinter) is True
    assert _ident_present_in_evidence("21V972", norm_sprinter) is True
    assert _ident_present_in_evidence("21V972200", norm_sprinter) is False
    assert _ident_present_in_evidence("MY20212022", norm_sprinter) is False

    assert CAUSAL_CLAIM_RE.search("The root cause was ESP software parameter error.") is not None
    assert CAUSAL_CLAIM_RE.search("Rollaway was caused by pawl fatigue.") is not None
    assert CAUSAL_CLAIM_RE.search("Coolant leak resulted from cylinder defect.") is not None
    assert CAUSAL_CLAIM_RE.search("Confirmed root cause on rear axle.") is not None
    assert CAUSAL_CLAIM_RE.search("Failure occurred because of fractured pin.") is not None
    assert CAUSAL_CLAIM_RE.search("Defect was attributable to caliper seal wear.") is not None
    assert (
        CAUSAL_CLAIM_RE.search("Notice describes power sliding door auto-reverse defect.") is None
    )


def test_adversarial_causal_spo_direction_phrases_and_provenance() -> None:
    """Reject wrong-component identifierless claims, flipped direction, & newly matched phrases."""
    edge = VerifiedCausalEdgeInfo(
        edge_id=uuid.uuid4(),
        source_type="component",
        source_id=uuid.uuid4(),
        source_label="Power Sliding Door Motor Control Module (83870-R0004)",
        target_label="Auto-reverse threshold software parameter error",
        evidence_excerpt="Human review of 23V236000 confirmed door module threshold parameter",
        terms=frozenset(
            {
                "power",
                "sliding",
                "door",
                "motor",
                "control",
                "module",
                "auto",
                "reverse",
                "threshold",
                "software",
                "parameter",
                "error",
            }
        ),
        identifiers=frozenset({"23V236000", "83870R0004"}),
        source_identifiers=frozenset({"83870R0004"}),
        subject_terms=frozenset({"power", "sliding", "door", "motor", "control", "module"}),
        object_terms=frozenset(
            {"auto", "reverse", "threshold", "software", "parameter", "error"}
        ),
        strict_object_terms=frozenset(
            {"auto", "reverse", "threshold", "software", "parameter", "error"}
        ),
        object_identifiers=frozenset({"23V236000"}),
    )

    assert _causal_claim_matches_edge(
        "Sliding door motor control module 23V236000 failed due to auto-reverse threshold "
        "software parameter error.",
        edge,
    )
    assert _causal_claim_matches_edge(
        "Auto-reverse threshold software parameter error caused the sliding door module failure.",
        edge,
    )
    assert _causal_claim_matches_edge(
        "Power sliding door failure occurred because of auto-reverse threshold software "
        "parameter error.",
        edge,
    )
    assert _causal_claim_matches_edge(
        "Power sliding door defect was attributable to auto-reverse threshold software "
        "parameter error.",
        edge,
    )

    # Adversarial bypass cases MUST all be rejected
    assert not _causal_claim_matches_edge(
        "The root cause was a brake caliper software threshold failure.",
        edge,
    )
    assert not _causal_claim_matches_edge(
        "Brake caliper assembly failed because of auto-reverse threshold software parameter.",
        edge,
    )
    assert not _causal_claim_matches_edge(
        "Auto-reverse threshold parameter error was caused by sliding door module.",
        edge,
    )
    assert not _causal_claim_matches_edge(
        "The root cause of 22V796000 was auto-reverse threshold software parameter error.",
        edge,
    )
    assert not _causal_claim_matches_edge(
        "The root cause of 23V236000 was fractured brake caliper piston seal.",
        edge,
    )


class RegressionProbeLLM:
    """Configurable LLM mock returning exact statements/contradictions for regression testing."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.provider_name = "regression_test"
        self.model_name = "regression-probe-v1"
        self._payload = payload

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> LLMGenerationResult:
        del system_prompt, user_prompt
        return LLMGenerationResult(
            provider=self.provider_name,
            model_name=self.model_name,
            raw_text=json.dumps(self._payload),
            parsed_json=self._payload,
            prompt_tokens=90,
            completion_tokens=70,
        )


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 7",
)
def test_m7_regression_causal_provenance_structural_vs_causal_and_missing_reclassification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression suite for TEST-05/09/14, confirmed CONFIRMED_AS, and missing-vs-contradiction."""
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m7_reg_storage"))
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "reranker_provider", "overlap")
    monkeypatch.setattr(settings, "llm_provider", "deterministic_test")
    get_embedding_provider.cache_clear()
    get_reranker_provider.cache_clear()

    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    admin_email = f"m7reg.admin.{suffix}@test-tenant.local"
    mgr_email = f"m7reg.mgr.{suffix}@test-tenant.local"
    pw = "M7RegPass!2026"
    org_id: str | None = None

    try:
        admin_tok = client.post(
            "/api/v1/auth/register",
            json={"email": admin_email, "password": pw, "full_name": "M7 Reg Admin"},
        ).json()["access_token"]
        org_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"name": f"M7 Reg {suffix}", "slug": f"m7-reg-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        assert (
            client.post(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {admin_tok}", "X-Organization-Id": org_id},
                json={
                    "email": mgr_email,
                    "full_name": "M7 Reg Manager",
                    "password": pw,
                    "role": Role.QUALITY_MANAGER.value,
                },
            ).status_code
            == 201
        )
        mgr_tok = client.post(
            "/api/v1/auth/login", json={"email": mgr_email, "password": pw}
        ).json()["access_token"]

        tsv = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tNOTES\n"
            b"91001\t21V972000\tDAIMLER VANS USA, LLC\tPOWER TRAIN:AUTOMATIC TRANSMISSION\t"
            b"A9079023001\t20190101\t20201231\t"
            b"DEALERS WILL UPDATE ESP SOFTWARE PARAMETER ON MY 2019-2020 SPRINTER VANS.\t"
            b"PARKING PAWL ROLLAWAY WITH HYPHENATED TOP-OFFS TEST PHRASE ON MY 2019-2020.\t"
            b"PE21019\n"
        )
        _import_tsv(client, admin_tok, org_id, "reg_sprinter.tsv", tsv, f"m7reg-{suffix}")
        assert (
            client.post(
                "/api/v1/graph/rebuild",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/search/index",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            ).status_code
            == 200
        )

        # Find exact [EV-xxxx] code for structural recall 21V972000
        ev_search = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            json={"query": "21V972000 Sprinter", "mode": "hybrid_graph_rerank", "top_k": 5},
        ).json()
        rec_code = ev_search["results"][0]["evidence_code"]

        # 1. Mixed partial answer: safe MY2019-2020 + 21V-972 + top-offs MUST pass, while
        # 21V-972200 + unqualified causal claims ("root cause was", "caused by", "resulted from")
        # MUST reject, AND non-contradictory missing statement MUST move into missing_evidence!
        probe_payload = {
            "summary": f"The root cause was ESP software [{rec_code}].",
            "claims": [
                {
                    "statement": (
                        f"Daimler Vans filed recall 21V-972 covering MY2019-2020 Sprinter vans "
                        f"with top-offs note [{rec_code}]."
                    ),
                    "evidence_codes": [rec_code],
                    "claim_kind": "documented_fact",
                },
                {
                    "statement": (
                        f"Daimler Vans filed recall 21V-972200 on Sprinter vans [{rec_code}]."
                    ),
                    "evidence_codes": [rec_code],
                    "claim_kind": "documented_fact",
                },
                {
                    "statement": (
                        f"The root cause was ESP software parameter A9079023001 [{rec_code}]."
                    ),
                    "evidence_codes": [rec_code],
                    "claim_kind": "documented_fact",
                },
                {
                    "statement": f"Rollaway incidents were caused by pawl fatigue [{rec_code}].",
                    "evidence_codes": [rec_code],
                    "claim_kind": "hypothesis",
                },
                {
                    "statement": f"Pawl damage resulted from Sprinter ESP bug [{rec_code}].",
                    "evidence_codes": [rec_code],
                    "claim_kind": "documented_fact",
                },
            ],
            "contradictions": [
                {
                    "description": "The evidence does not state the exact supplier batch number.",
                    "evidence_codes": [rec_code],
                },
                {
                    "description": (
                        "One record lists MY 2019 while another record lists MY 2020 conflict."
                    ),
                    "evidence_codes": [rec_code],
                },
            ],
            "missing_evidence": [],
            "abstained": False,
            "abstention_reason": None,
        }
        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_id))
            res = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="21V972000 Sprinter ESP software MY 2019-2020",
                    filters={"campno": "21V972000"},
                ),
                llm_provider_override=RegressionProbeLLM(probe_payload),
            )
            db.commit()
            assert res.citation_valid is False
            assert res.outcome == "rejected_citation_guard"
            assert len(res.claims) == 1
            assert "21V-972" in res.claims[0].statement
            assert "MY2019-2020" in res.claims[0].statement
            assert "21V-972200" not in res.summary
            assert "The root cause was" not in res.summary
            assert len(res.unsupported_claims_rejected) == 5  # 4 bad claims + causal summary block
            assert any(
                "does not state the exact supplier batch number" in m
                and "Unknown / Not Present in Source" in m
                for m in res.missing_evidence
            )
            assert all("does not state" not in c.description for c in res.contradictions)
            assert any("conflict" in c.description.lower() for c in res.contradictions)

        # 2. Internal 8D investigation + QM-confirmed CONFIRMED_AS edge allows causal claim ONLY
        # for that human-reviewed provenance-backed investigation, & blocks if unreviewed!
        inv_resp = client.post(
            "/api/v1/investigations",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            json={
                "title": "Internal 8D Sprinter ESP parameter review",
                "problem_description": (
                    "Confirmed calibration threshold mismatch in ESP module A9079023001"
                ),
            },
        )
        assert inv_resp.status_code == 201
        inv_id = inv_resp.json()["id"]
        hyp_resp = client.post(
            f"/api/v1/investigations/{inv_id}/hypotheses",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            json={
                "description": "ESP control unit software threshold parameter error",
                "evidence_summary": "Verified bench telemetry from A9079023001 HIL rig",
                "confidence": "high",
            },
        )
        assert hyp_resp.status_code == 201
        hyp_id = hyp_resp.json()["hypotheses"][0]["id"]
        assert (
            client.post(
                f"/api/v1/investigations/{inv_id}/hypotheses/{hyp_id}/approve",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
                json={"decision": "confirmed", "review_notes": "Approved with HIL log evidence"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/graph/rebuild",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/search/index",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            ).status_code
            == 200
        )

        inv_search = client.post(
            "/api/v1/search",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_id},
            json={"query": "Internal 8D Sprinter ESP parameter review", "top_k": 5},
        ).json()
        inv_ev_code = next(
            it["evidence_code"]
            for it in inv_search["results"]
            if it["source_type"] == "investigation"
        )

        verified_causal_payload = {
            "summary": (
                f"Confirmed root cause traced to ESP software threshold error [{inv_ev_code}]."
            ),
            "claims": [
                {
                    "statement": (
                        f"The root cause was ESP control unit A9079023001 software threshold "
                        f"parameter error [{inv_ev_code}]."
                    ),
                    "evidence_codes": [inv_ev_code],
                    "claim_kind": "documented_fact",
                }
            ],
            "contradictions": [],
            "missing_evidence": [],
            "abstained": False,
            "abstention_reason": None,
        }
        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_id))
            ok_causal = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="Internal 8D Sprinter ESP parameter review",
                ),
                llm_provider_override=RegressionProbeLLM(verified_causal_payload),
            )
            db.commit()
            assert ok_causal.citation_valid is True
            assert ok_causal.outcome == "grounded"
            assert len(ok_causal.claims) == 1

            # Wrong component/mechanism citing THAT SAME verified investigation MUST reject!
            set_tenant_context(db, uuid.UUID(org_id))
            mismatched_mechanism_payload = {
                "summary": (
                    f"The root cause was corroded rear axle bearing fracture [{inv_ev_code}]."
                ),
                "claims": [
                    {
                        "statement": (
                            "The root cause was corroded rear axle bearing fracture "
                            f"[{inv_ev_code}]."
                        ),
                        "evidence_codes": [inv_ev_code],
                        "claim_kind": "documented_fact",
                    }
                ],
                "contradictions": [],
                "missing_evidence": [],
                "abstained": False,
                "abstention_reason": None,
            }
            bad_mech = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(query="Internal 8D Sprinter ESP parameter review"),
                llm_provider_override=RegressionProbeLLM(mismatched_mechanism_payload),
            )
            db.commit()
            assert bad_mech.citation_valid is False
            assert bad_mech.outcome == "rejected_citation_guard"
            assert bad_mech.claims == []
            assert any("does not align" in msg for msg in bad_mech.unsupported_claims_rejected)

            # Wrong subject identifier citing THAT SAME confirmed mechanism/investigation rejects
            set_tenant_context(db, uuid.UUID(org_id))
            wrong_subj_payload = {
                "summary": (
                    f"Campaign 23V236000 was caused by software threshold parameter error "
                    f"[{inv_ev_code}]."
                ),
                "claims": [
                    {
                        "statement": (
                            "Campaign 23V236000 was caused by ESP software threshold "
                            f"parameter error [{inv_ev_code}]."
                        ),
                        "evidence_codes": [inv_ev_code],
                        "claim_kind": "documented_fact",
                    }
                ],
                "contradictions": [],
                "missing_evidence": [],
                "abstained": False,
                "abstention_reason": None,
            }
            bad_subj = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(query="Internal 8D Sprinter ESP parameter review"),
                llm_provider_override=RegressionProbeLLM(wrong_subj_payload),
            )
            db.commit()
            assert bad_subj.citation_valid is False
            assert bad_subj.outcome == "rejected_citation_guard"
            assert bad_subj.claims == []

            # Adversarial bypass regressions against confirmed edge:
            # identifierless wrong component, reversed cause/effect, & because-of/attributable-to
            for adv_stmt in (
                f"The root cause was a brake caliper software threshold failure [{inv_ev_code}].",
                "ESP control unit software threshold parameter error was caused by "
                f"Sprinter parameter review [{inv_ev_code}].",
                "Brake caliper fault occurred because of ESP software threshold "
                f"parameter [{inv_ev_code}].",
                "Steering rack failure was attributable to ESP control unit threshold "
                f"parameter [{inv_ev_code}].",
            ):
                set_tenant_context(db, uuid.UUID(org_id))
                adv_res = query_investigation_assistant(
                    db,
                    organization_id=uuid.UUID(org_id),
                    actor_id=None,
                    payload=AssistantQueryRequest(
                        query="Internal 8D Sprinter ESP parameter review"
                    ),
                    llm_provider_override=RegressionProbeLLM(
                        {
                            "summary": adv_stmt,
                            "claims": [
                                {
                                    "statement": adv_stmt,
                                    "evidence_codes": [inv_ev_code],
                                    "claim_kind": "documented_fact",
                                }
                            ],
                            "contradictions": [],
                            "missing_evidence": [],
                            "abstained": False,
                            "abstention_reason": None,
                        }
                    ),
                )
                db.commit()
                assert adv_res.citation_valid is False, adv_stmt
                assert adv_res.outcome == "rejected_citation_guard", adv_stmt
                assert adv_res.claims == [], adv_stmt

            # Deliberate abstention: non-existent queried ID (even with generic words) & off-domain
            set_tenant_context(db, uuid.UUID(org_id))
            abs_missing_id = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="Summarize recall campaign 99Z999000 Sprinter bracket"
                ),
            )
            assert abs_missing_id.abstained is True
            assert abs_missing_id.outcome == "abstained"

            abs_off_domain = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="Semiconductor cleanroom photoresist wafer lithography etching thickness"
                ),
            )
            assert abs_off_domain.abstained is True
            assert abs_off_domain.outcome == "abstained"
            db.commit()

        # Strip human_reviewed on CONFIRMED_AS in DB -> guard MUST fail closed!
        with migrator_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_id},
            )
            conn.execute(
                text(
                    "UPDATE graph_edges SET human_reviewed = false "
                    "WHERE organization_id = :oid AND relationship_type = 'CONFIRMED_AS'"
                ),
                {"oid": org_id},
            )

        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_id))
            blocked_causal = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="Internal 8D Sprinter ESP parameter review",
                ),
                llm_provider_override=RegressionProbeLLM(verified_causal_payload),
            )
            db.commit()
            assert blocked_causal.citation_valid is False
            assert blocked_causal.outcome == "rejected_citation_guard"
            assert blocked_causal.claims == []
    finally:
        get_embedding_provider.cache_clear()
        get_reranker_provider.cache_clear()
        if org_id:
            with migrator_engine.begin() as conn:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": org_id},
                )
                for tbl in (
                    "model_runs",
                    "retrieval_evaluations",
                    "document_embeddings",
                    "document_chunks",
                    "evidence_items",
                    "graph_edges",
                    "recurrence_events",
                    "verifications",
                    "corrective_actions",
                    "root_cause_hypotheses",
                    "investigation_records",
                    "investigations",
                    "suppliers",
                    "quality_records",
                    "recall_remedies",
                    "recall_campaigns",
                    "parts",
                    "components",
                    "manufacturers",
                    "source_provenance",
                    "validation_issues",
                    "document_pages",
                    "import_files",
                    "processing_jobs",
                    "import_batches",
                    "mapping_templates",
                    "documents",
                    "audit_events",
                    "memberships",
                ):
                    conn.execute(
                        text(f"DELETE FROM {tbl} WHERE organization_id = :oid"),
                        {"oid": org_id},
                    )
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": org_id})
                for email in (admin_email, mgr_email):
                    conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 7",
)
def test_m7_rag_grounding_external_citation_guard_contradictions_abstention_and_rls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "m7_storage"))
    monkeypatch.setattr(settings, "embedding_provider", "hash")
    monkeypatch.setattr(settings, "reranker_provider", "overlap")
    monkeypatch.setattr(settings, "llm_provider", "deterministic_test")
    get_embedding_provider.cache_clear()
    get_reranker_provider.cache_clear()

    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    app_engine = create_engine(settings.database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"m7.alpha.{suffix}@test-tenant.local"
    eng_email = f"m7.eng.{suffix}@test-tenant.local"
    mgr_email = f"m7.mgr.{suffix}@test-tenant.local"
    beta_email = f"m7.beta.{suffix}@test-tenant.local"
    pw = "M7TestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, mgr_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "M7 Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "M7 Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={"name": f"M7 Alpha {suffix}", "slug": f"m7-a-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={"name": f"M7 Beta {suffix}", "slug": f"m7-b-{suffix}", "is_test_tenant": True},
        ).json()["id"]
        created_org_ids.append(org_b_id)

        for email, name, role in (
            (eng_email, "M7 Engineer", Role.QUALITY_ENGINEER.value),
            (mgr_email, "M7 Manager", Role.QUALITY_MANAGER.value),
        ):
            assert (
                client.post(
                    "/api/v1/members",
                    headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                    json={"email": email, "full_name": name, "password": pw, "role": role},
                ).status_code
                == 201
            )

        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]
        mgr_tok = client.post(
            "/api/v1/auth/login", json={"email": mgr_email, "password": pw}
        ).json()["access_token"]

        # Import genuine NHTSA records: 23V236000, 10V610000 (BGMAN > ENDMAN), & AQ08001 rescind
        tsv = (
            b"RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            b"CORRECTIVE_ACTION\tDESC_DEFECT\tNOTES\n"
            b"149001\t23V236000\tKIA AMERICA, INC.\tSTRUCTURE:BODY:DOOR\t83870-R0004\t"
            b"20210104\t20230222\t"
            b"DEALERS WILL UPDATE POWER SLIDING DOOR CONTROL MODULE SOFTWARE.\t"
            b"POWER SLIDING DOOR AUTO-REVERSE FEATURE MAY NOT ACTIVATE.\tSC266\n"
            b"81716\t10V610000\tALTEC INDUSTRIES INC.\tEQUIPMENT\tALT-01\t"
            b"20040901\t19970330\tINSPECT HYDRAULIC LINE ROUTING.\t"
            b"HYDRAULIC LINE MAY CHAFE IN SERVICE VEHICLES.\tDATE ANOMALY\n"
            b"AQ08001\t\tPACE AMERICAN, INC.\tWHEELS\t\t\t\t"
            b"RECALL RESCINDED.\t"
            b"DEFECTIVE ALUMINUM WHEELS SUPPLIED BY TREDIT TIRE & WHEEL CO. (TREDIT). "
            b"SUBSEQUENTLY PACE INFORMED NHTSA THAT ITS NOVEMBER 8TH DECISION WAS MADE IN ERROR "
            b"AND REQUESTED A RESCINDMENT.\tAQ08001\n"
        )
        _import_tsv(client, alpha_tok, org_a_id, "m7_nhtsa.tsv", tsv, f"m7-tsv-{suffix}")

        assert (
            client.post(
                "/api/v1/graph/rebuild",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/search/index",
                headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        # 1. Grounded query returns verified [EV-xxxx] citations & explicit Unknown gaps
        r_ok = client.post(
            "/api/v1/assistant/query",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "What is documented for Kia Carnival 23V236000 sliding door?"},
        )
        assert r_ok.status_code == 200
        ok_body = r_ok.json()
        assert ok_body["abstained"] is False
        assert ok_body["citation_valid"] is True
        assert ok_body["outcome"] == "grounded"
        assert len(ok_body["claims"]) >= 1
        assert all(c["supported"] and len(c["evidence_codes"]) >= 1 for c in ok_body["claims"])
        assert any("Unknown / Not Present in Source" in m for m in ok_body["missing_evidence"])

        # 2. Contradictions exposed on 10V610000 (BGMAN > ENDMAN) & AQ08001 (rescindment)
        r_date = client.post(
            "/api/v1/assistant/query",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "10V610000 Altec manufacturing date anomaly"},
        )
        assert r_date.status_code == 200
        assert any("BGMAN > ENDMAN" in c["description"] for c in r_date.json()["contradictions"])

        r_resc = client.post(
            "/api/v1/assistant/query",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={"query": "Pace American AQ08001 aluminum wheels Tredit"},
        )
        assert r_resc.status_code == 200
        assert any(
            "rescindment" in c["description"].lower() for c in r_resc.json()["contradictions"]
        )

        # 3. Hard Abstention when asking for unverified internal factory CAPA / off-topic defect
        r_abs = client.post(
            "/api/v1/assistant/query",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            json={
                "query": (
                    "Was an internal factory 30-day CAPA audit verified effective for 23V236000?"
                )
            },
        )
        assert r_abs.status_code == 200
        abs_body = r_abs.json()
        assert abs_body["abstained"] is True
        assert abs_body["outcome"] == "abstained"
        assert abs_body["claims"] == []
        assert any(
            "Internal factory CAPA effectiveness verification: Unknown / Not Present in Source" in m
            for m in abs_body["missing_evidence"]
        )

        # 4. External Citation Guard rejects unknown EV-9999, entity mismatch, & fake CAPA claims
        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_a_id))
            adv_resp = query_investigation_assistant(
                db,
                organization_id=uuid.UUID(org_a_id),
                actor_id=None,
                payload=AssistantQueryRequest(
                    query="23V236000 Kia Carnival sliding door defect",
                    filters={"campno": "23V236000"},
                ),
                llm_provider_override=AdversarialHallucinatingLLM(),
            )
            db.commit()
            assert adv_resp.citation_valid is False
            assert "EV-9999" in adv_resp.rejected_citation_codes
            assert len(adv_resp.unsupported_claims_rejected) == 3
            assert adv_resp.claims == []
            assert adv_resp.abstained is True
            assert adv_resp.outcome == "rejected_citation_guard"

            # Verify audit_events & model_runs persisted for org_a (re-establish SET LOCAL)
            set_tenant_context(db, uuid.UUID(org_a_id))
            run_count = db.execute(
                select(ModelRun).where(ModelRun.organization_id == uuid.UUID(org_a_id))
            ).scalars().all()
            audit_count = db.execute(
                select(AuditEvent).where(
                    AuditEvent.organization_id == uuid.UUID(org_a_id),
                    AuditEvent.event_type == "assistant.queried",
                )
            ).scalars().all()
            assert len(run_count) >= 4
            assert len(audit_count) >= 4

        # 5. Assistant evaluation endpoint RBAC & metrics
        assert (
            client.post(
                "/api/v1/assistant/evaluate",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
                json={"split": "held_out_test"},
            ).status_code
            == 403
        )
        r_eval = client.post(
            "/api/v1/assistant/evaluate",
            headers={"Authorization": f"Bearer {mgr_tok}", "X-Organization-Id": org_a_id},
            json={"split": "held_out_test"},
        )
        assert r_eval.status_code == 200
        ev_json = r_eval.json()
        assert ev_json["questions_evaluated"] >= 1
        assert "citation_validity_rate" in ev_json
        assert "abstention_accuracy" in ev_json

        # 6. Cross-tenant isolation & PostgreSQL FORCE RLS on model_runs
        assert (
            client.get(
                "/api/v1/assistant/runs",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).json()
            == []
        )
        assert (
            client.get(
                "/api/v1/assistant/runs",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        with app_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_organization_id', :oid, true)"),
                {"oid": org_b_id},
            )
            assert conn.execute(text("SELECT count(*) FROM model_runs")).scalar_one() == 0
    finally:
        get_embedding_provider.cache_clear()
        get_reranker_provider.cache_clear()
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": oid},
                )
                for tbl in (
                    "model_runs",
                    "retrieval_evaluations",
                    "document_embeddings",
                    "document_chunks",
                    "evidence_items",
                    "graph_edges",
                    "recurrence_events",
                    "verifications",
                    "corrective_actions",
                    "root_cause_hypotheses",
                    "investigation_records",
                    "investigations",
                    "suppliers",
                    "quality_records",
                    "recall_remedies",
                    "recall_campaigns",
                    "parts",
                    "components",
                    "manufacturers",
                    "source_provenance",
                    "validation_issues",
                    "document_pages",
                    "import_files",
                    "processing_jobs",
                    "import_batches",
                    "mapping_templates",
                    "documents",
                    "audit_events",
                    "memberships",
                ):
                    conn.execute(
                        text(f"DELETE FROM {tbl} WHERE organization_id = :oid"),
                        {"oid": oid},
                    )
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
        app_engine.dispose()


def _import_tsv(
    client: TestClient,
    token: str,
    org_id: str,
    filename: str,
    payload: bytes,
    idem_key: str,
) -> None:
    mapped = {
        "RECORD_ID": "source_record_id",
        "CAMPNO": "campaign_number",
        "MFGNAME": "manufacturer_name",
        "COMPNAME": "component_name",
        "MFR_COMP_PTNO": "part_number_raw",
        "BGMAN": "mfg_begin_date",
        "ENDMAN": "mfg_end_date",
        "CORRECTIVE_ACTION": "recall_remedy_text",
        "DESC_DEFECT": "defect_description",
        "NOTES": "notes",
    }
    up = client.post(
        "/api/v1/uploads",
        headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        data={"source_domain": "nhtsa"},
        files={"file": (filename, payload, "text/tab-separated-values")},
    )
    assert up.status_code == 201
    batch_id = up.json()["batch"]["id"]
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/inspect",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        ).status_code
        == 200
    )
    headers = payload.decode("utf-8").splitlines()[0].split("\t")
    cols = [
        {
            "source_column": src,
            "action": "map" if src in mapped else "ignore",
            "canonical_field": mapped.get(src),
            "ignore_reason": None if src in mapped else "Preserved in raw_payload",
            "confirmed_by_human": True,
        }
        for src in headers
    ]
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/mapping",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
            json={"preserve_unmapped_in_raw_payload": True, "columns": cols},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/validate",
            headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/import-batches/{batch_id}/approve",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Organization-Id": org_id,
                "Idempotency-Key": idem_key,
            },
            json={"acknowledge_warnings": True, "exclude_error_rows": True},
        ).status_code
        == 200
    )
