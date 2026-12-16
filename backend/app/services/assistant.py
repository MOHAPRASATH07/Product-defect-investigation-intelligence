"""Milestone 7 Evidence-Grounded Investigation Assistant & External Citation Guard."""

from __future__ import annotations

import json
import math
import re
import statistics
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assistant import ModelRun
from app.models.graph import GraphEdge
from app.models.imported_records import RecallCampaign
from app.models.investigation import CorrectiveAction, RootCauseHypothesis, Verification
from app.models.retrieval import EvidenceItem, RetrievalEvaluation
from app.schemas.assistant import (
    AssistantClaimItem,
    AssistantContradictionItem,
    AssistantEvaluateRequest,
    AssistantEvaluateResponse,
    AssistantQueryRequest,
    AssistantQueryResponse,
    AssistantQuestionEvalResult,
    ModelRunSummary,
)
from app.schemas.retrieval import SearchFilters, SearchResultItem
from app.services.audit import record_audit_event
from app.services.evaluation import DEFAULT_GT_PATH
from app.services.providers import LLMProvider, get_llm_provider
from app.services.retrieval import search_organization_evidence

PROMPT_VERSION = "m7-rag-v4"

EV_CODE_RE = re.compile(r"\bEV-\d{4}\b", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9]{4,}", re.IGNORECASE)
MY_SPACE_RE = re.compile(r"\bMY\s+(\d{4})\b", re.IGNORECASE)
RECALL_SHORT_RE = re.compile(r"^(\d{2}[A-Z])(\d{3})$", re.IGNORECASE)
RECALL_LONG_RE = re.compile(r"^(\d{2}[A-Z]\d{3})000$", re.IGNORECASE)
MY_IDENT_RE = re.compile(r"^MY(\d{4})(\d{4})?$", re.IGNORECASE)
DURATION_HYPHEN_RE = re.compile(
    r"^\d{1,3}-(?:day|days|month|months|year|years|hour|hours|mile|miles|step|stage)$",
    re.IGNORECASE,
)
IDENT_RE = re.compile(
    r"\b(?:"
    r"\d{2}[A-Z]-?\d{3}(?:000)?"
    r"|(?:PE|RQ|EA|AQ|DP)\d{5}"
    r"|(?=[A-Z0-9-]*\d)[A-Z0-9]{2,}-[A-Z0-9-]{1,}"
    r")\b",
    re.IGNORECASE,
)
INTERNAL_VERIFICATION_QUERY_RE = re.compile(
    r"\b(?:internal\s+(?:factory\s+)?capa|30-day\s+capa|supplier\s+capa|"
    r"capa\s+verif\w+|effectiveness\s+(?:audit|verif\w+)|"
    r"verified\s+effective|confirmed\s+(?:internal\s+)?root\s+cause)\b",
    re.IGNORECASE,
)
CAPA_CLAIM_RE = re.compile(
    r"\b(?:capa\s+(?:was\s+|is\s+)?(?:verified\s+)?effective|verified\s+effective)\b",
    re.IGNORECASE,
)
CAUSAL_CLAIM_RE = re.compile(
    r"\b(?:"
    r"(?:confirmed|established|proven|verified|definitive)\s+(?:the\s+)?(?:root\s+)?cause"
    r"|(?:the\s+|a\s+)?root\s+cause\s+(?:of\b|was\b|is\b|were\b|are\b|has\s+been\b)"
    r"|root\s+cause\s+was\s+confirmed"
    r"|caused\s+by"
    r"|caused\s+(?:the|this|a|an|that)\b"
    r"|resulted\s+from"
    r"|results\s+from"
    r"|stemmed\s+from"
    r"|stems\s+from"
    r"|because\s+of"
    r"|attributable\s+to"
    r"|attributed\s+to"
    r"|led\s+to"
    r"|leads\s+to"
    r"|triggered\s+(?:the|this|a|an|that)\b"
    r"|due\s+to"
    r"|capa\s+(?:was\s+|is\s+)?(?:verified\s+)?effective"
    r"|verified\s+effective"
    r")\b",
    re.IGNORECASE,
)
CAUSAL_TERM_RE = re.compile(r"[a-z0-9]{3,}", re.IGNORECASE)
_BACKWARD_CAUSAL_CONNECTOR_RE = re.compile(
    r"(?:\b(?:was|were|is|are|has\s+been|have\s+been|occurred|failed|happened|leaked|cracked|stalled|triggered)\s+)?"
    r"\b(?:caused\s+by|resulted\s+from|results\s+from|stemmed\s+from|stems\s+from|"
    r"because\s+of|attributable\s+to|attributed\s+to|due\s+to)\b",
    re.IGNORECASE,
)
_FORWARD_CAUSAL_CONNECTOR_RE = re.compile(
    r"\b(?:caused(?=\s+(?:the|this|a|an|that)\b)|led\s+to|leads\s+to|"
    r"triggered(?=\s+(?:the|this|a|an|that)\b))\b",
    re.IGNORECASE,
)
_COPULA_OF_CAUSE_RE = re.compile(
    r"\broot\s+cause\s+of\s+(.+?)\s+(?:was|is|were|are|has\s+been)\s+(.+)$",
    re.IGNORECASE,
)
_GENERIC_COPULA_CAUSE_RE = re.compile(
    r"\b(?:root\s+cause(?:\s+was\s+confirmed)?|confirmed\s+(?:the\s+)?(?:root\s+)?cause|"
    r"established\s+(?:the\s+)?(?:root\s+)?cause|traced)\b"
    r"(?:\s+(?:was|is|were|are|as|to))?\s*(.+)$",
    re.IGNORECASE,
)
ABSENCE_GAP_RE = re.compile(
    r"\b(?:does\s+not\s+(?:state|specify|mention|contain|establish|provide|identify|indicate)|"
    r"not\s+(?:stated|specified|established|documented|present|identified|confirmed)|"
    r"no\s+(?:evidence\s+of|confirmed\s+root\s+cause|recall\s+campaign)|"
    r"unknown|cannot\s+determine|missing\s+from|"
    r"primarily\s+focuses\s+on|addresses\s+a\s+different\s+issue)\b",
    re.IGNORECASE,
)
CONTRADICTION_SIGNAL_RE = re.compile(
    r"\b(?:contradict\w*|conflict\w*|rescind\w*|retract\w*|made\s+in\s+error|"
    r"discrepanc\w*|inconsistent|bgman\s*>\s*endman|whereas|disagree\w*|"
    r"while\s+other\s+records|confirm(?:ed)?\s+only\s+\d+\s+.*out\s+of\s+\d+)\b",
    re.IGNORECASE,
)

STOPWORDS = {
    "about",
    "after",
    "also",
    "been",
    "between",
    "both",
    "could",
    "does",
    "documented",
    "during",
    "evidence",
    "from",
    "have",
    "investigation",
    "linked",
    "more",
    "most",
    "nhtsa",
    "other",
    "recall",
    "recalls",
    "record",
    "records",
    "report",
    "reported",
    "should",
    "some",
    "such",
    "than",
    "that",
    "their",
    "there",
    "these",
    "they",
    "this",
    "those",
    "under",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
}

QUERY_META_STOPWORDS = STOPWORDS | {
    "audit",
    "campaign",
    "campaigns",
    "component",
    "defect",
    "describe",
    "explain",
    "feature",
    "find",
    "inspection",
    "issue",
    "locate",
    "protocol",
    "procedure",
    "procedures",
    "show",
    "specification",
    "specifications",
    "summarize",
    "system",
    "warning",
}
CAUSAL_MECHANISM_STOPWORDS = STOPWORDS | {
    "and",
    "are",
    "attributable",
    "attributed",
    "because",
    "but",
    "can",
    "cause",
    "caused",
    "confirmed",
    "defect",
    "due",
    "effective",
    "failed",
    "failure",
    "for",
    "had",
    "happened",
    "has",
    "incident",
    "incidents",
    "into",
    "leads",
    "led",
    "may",
    "not",
    "occurred",
    "onto",
    "per",
    "resulted",
    "results",
    "root",
    "stemmed",
    "stems",
    "the",
    "triggered",
    "verified",
    "via",
    "was",
}


@dataclass(frozen=True)
class VerifiedCausalEdgeInfo:
    """Subject, object, provenance, and mechanism tokens of a verified CONFIRMED_AS edge."""

    edge_id: uuid.UUID
    source_type: str
    source_id: uuid.UUID
    source_label: str
    target_label: str
    evidence_excerpt: str
    terms: frozenset[str]
    identifiers: frozenset[str]
    source_identifiers: frozenset[str]
    subject_terms: frozenset[str] = frozenset()
    object_terms: frozenset[str] = frozenset()
    strict_object_terms: frozenset[str] = frozenset()
    object_identifiers: frozenset[str] = frozenset()

SYSTEM_PROMPT = """You are an evidence-traceable engineering investigation assistant.
Rules you MUST obey strictly:
1. Answer ONLY using the numbered [EV-xxxx] evidence items provided in the prompt. Never
invent records, dates, part numbers, supplier names, or outcomes.
2. NEVER state causal conclusions or use causal connectors ("root cause", "caused by",
"due to", "because of", "attributable to", "resulted from", "led to", "triggered",
"CAPA verified effective") unless an explicit CONFIRMED_AS (causal=True, status=human_confirmed)
or VERIFIED_BY link appears in Graph Links.
Bad (forbidden): "...stalled due to X" or "...triggered code P0303" or "...caused by Y".
Good (required): "Complaint [EV-0001] reports stalling when X occurred and code P0303 appeared."
3. Keep output concise: 1-2 sentence "summary" and 1-3 direct factual claims in "claims",
citing exact [EV-xxxx] codes (never combine two distinct vehicles into one incomplete citation).
4. Put genuine conflicting statements in "contradictions". Put missing facts in "missing_evidence"
as "<Item>: Unknown / Not Present in Source" — NEVER put missing info into "contradictions".
5. If retrieved evidence lacks meaningful support for the query, set "abstained": true
and state why.

Respond strictly as JSON:
{
  "summary": "Brief grounded synthesis citing [EV-xxxx]",
  "claims": [
    {
      "statement": "Concise factual statement from cited evidence",
      "evidence_codes": ["EV-0001"],
      "claim_kind": "documented_fact"
    }
  ],
  "contradictions": [],
  "missing_evidence": ["Item: Unknown / Not Present in Source"],
  "abstained": false,
  "abstention_reason": null
}"""


def _load_full_evidence_texts(
    db: Session,
    *,
    organization_id: uuid.UUID,
    items: list[SearchResultItem],
) -> dict[str, EvidenceItem]:
    if not items:
        return {}
    ids = [it.evidence_item_id for it in items]
    rows = (
        db.execute(
            select(EvidenceItem).where(
                EvidenceItem.organization_id == organization_id,
                EvidenceItem.id.in_(ids),
            )
        )
        .scalars()
        .all()
    )
    return {r.evidence_code.upper(): r for r in rows}


def _normalize_ident_text(text: str) -> str:
    """Normalize model-year spacing, Unicode dashes, and hyphens for identifier comparison."""
    collapsed_my = MY_SPACE_RE.sub(r"MY\1", text.upper())
    normalized_dash = collapsed_my.replace("\u2013", "-").replace("\u2014", "-")
    return normalized_dash.replace("-", "")


def _extract_identifiers(text: str) -> list[str]:
    """Extract normalized NHTSA campaign, investigation, model-year, and part codes."""
    without_ev_tags = EV_CODE_RE.sub(" ", text)
    collapsed_my = MY_SPACE_RE.sub(r"MY\1", without_ev_tags)
    normalized_dash = collapsed_my.replace("\u2013", "-").replace("\u2014", "-")
    seen: list[str] = []
    for match in IDENT_RE.finditer(normalized_dash):
        raw_tok = match.group(0)
        if DURATION_HYPHEN_RE.match(raw_tok):
            continue
        ident = _normalize_ident_text(raw_tok)
        if ident and ident not in seen:
            seen.append(ident)
    return seen


def _ident_present_in_evidence(ident: str, norm_evidence: str) -> bool:
    """Check whether normalized identifier (or exact variant) exists in cited evidence."""
    if ident in norm_evidence:
        return True

    my_m = MY_IDENT_RE.match(ident)
    if my_m:
        y_pair = f"{my_m.group(1)}{my_m.group(2) or ''}"
        return bool(re.search(rf"(?<!\d){re.escape(y_pair)}(?!\d)", norm_evidence))

    recall_m = RECALL_SHORT_RE.match(ident) or RECALL_LONG_RE.match(ident)
    if recall_m:
        base = recall_m.group(1) if RECALL_LONG_RE.match(ident) else recall_m.group(0)
        pat = rf"(?<![A-Z0-9]){re.escape(base)}(?:000)?(?![A-Z0-9])"
        return bool(re.search(pat, norm_evidence))

    return False


def _load_verified_causal_and_capa_entities(
    db: Session,
    *,
    organization_id: uuid.UUID,
) -> tuple[dict[tuple[str, uuid.UUID], list[VerifiedCausalEdgeInfo]], set[tuple[str, uuid.UUID]]]:
    """Return verified CONFIRMED_AS edge descriptors by entity key & verified CAPA entity keys."""
    causal_edges = (
        db.execute(
            select(GraphEdge).where(
                GraphEdge.organization_id == organization_id,
                GraphEdge.relationship_type == "CONFIRMED_AS",
                GraphEdge.is_causal.is_(True),
                GraphEdge.verification_status == "human_confirmed",
                GraphEdge.human_reviewed.is_(True),
                GraphEdge.reviewed_by.is_not(None),
                GraphEdge.reviewed_at.is_not(None),
            )
        )
        .scalars()
        .all()
    )
    valid_edges: list[GraphEdge] = []
    target_hyp_ids: list[uuid.UUID] = []
    for edge in causal_edges:
        has_provenance = edge.provenance_id is not None or (
            bool(edge.source_field)
            and bool(edge.source_url_or_file)
            and bool(edge.evidence_excerpt)
        )
        if not has_provenance:
            continue
        valid_edges.append(edge)
        if edge.target_type == "hypothesis":
            target_hyp_ids.append(edge.target_id)

    hyps_by_id: dict[uuid.UUID, RootCauseHypothesis] = {}
    if target_hyp_ids:
        for hyp in (
            db.execute(
                select(RootCauseHypothesis).where(
                    RootCauseHypothesis.organization_id == organization_id,
                    RootCauseHypothesis.id.in_(target_hyp_ids),
                    RootCauseHypothesis.status == "confirmed",
                    RootCauseHypothesis.reviewer_id.is_not(None),
                    RootCauseHypothesis.reviewed_at.is_not(None),
                )
            )
            .scalars()
            .all()
        ):
            hyps_by_id[hyp.id] = hyp

    causal_by_entity: dict[tuple[str, uuid.UUID], list[VerifiedCausalEdgeInfo]] = {}
    for edge in valid_edges:
        hyp = hyps_by_id.get(edge.target_id) if edge.target_type == "hypothesis" else None
        if edge.target_type == "hypothesis" and hyp is None:
            continue
        subject_text = edge.source_label or ""
        mechanism_desc = hyp.description if hyp else (edge.target_label or "")
        object_text = " ".join(
            p
            for p in (
                mechanism_desc,
                edge.evidence_excerpt or "",
                hyp.evidence_summary or "" if hyp else "",
            )
            if p
        )
        subject_terms = frozenset(
            t.lower()
            for t in CAUSAL_TERM_RE.findall(subject_text)
            if t.lower() not in CAUSAL_MECHANISM_STOPWORDS
        )
        object_terms = frozenset(
            t.lower()
            for t in CAUSAL_TERM_RE.findall(object_text)
            if t.lower() not in CAUSAL_MECHANISM_STOPWORDS
        )
        strict_object_terms = frozenset(
            t.lower()
            for t in CAUSAL_TERM_RE.findall(mechanism_desc)
            if t.lower() not in CAUSAL_MECHANISM_STOPWORDS
        )
        src_idents = frozenset(_extract_identifiers(subject_text))
        obj_idents = frozenset(_extract_identifiers(object_text))
        edge_info = VerifiedCausalEdgeInfo(
            edge_id=edge.id,
            source_type=edge.source_type,
            source_id=edge.source_id,
            source_label=subject_text,
            target_label=mechanism_desc,
            evidence_excerpt=edge.evidence_excerpt or "",
            terms=subject_terms | object_terms,
            identifiers=src_idents | obj_idents,
            source_identifiers=src_idents,
            subject_terms=subject_terms,
            object_terms=object_terms,
            strict_object_terms=strict_object_terms,
            object_identifiers=obj_idents,
        )
        causal_by_entity.setdefault((edge.source_type, edge.source_id), []).append(edge_info)
        causal_by_entity.setdefault((edge.target_type, edge.target_id), []).append(edge_info)
        if hyp and hyp.supporting_document_id is not None:
            causal_by_entity.setdefault(("document", hyp.supporting_document_id), []).append(
                edge_info
            )

    ver_rows = db.execute(
        select(Verification, CorrectiveAction.investigation_id)
        .join(CorrectiveAction, Verification.corrective_action_id == CorrectiveAction.id)
        .where(
            Verification.organization_id == organization_id,
            Verification.verification_status == "verified_effective",
            Verification.is_effective.is_(True),
            Verification.verified_by.is_not(None),
        )
    ).all()
    capa_entities: set[tuple[str, uuid.UUID]] = set()
    for ver, inv_id in ver_rows:
        capa_entities.add(("investigation", inv_id))
        capa_entities.add(("corrective_action", ver.corrective_action_id))
        if ver.evidence_document_id is not None:
            capa_entities.add(("document", ver.evidence_document_id))

    return causal_by_entity, capa_entities


def _causal_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in CAUSAL_TERM_RE.findall(text)
        if t.lower() not in CAUSAL_MECHANISM_STOPWORDS
    }


def _parse_causal_spo(statement: str) -> tuple[str, str, bool]:
    """Return (effect_span, cause_span, has_directional_spans) for a causal claim."""
    clean = EV_CODE_RE.sub("", statement).strip()
    m_back = _BACKWARD_CAUSAL_CONNECTOR_RE.search(clean)
    if m_back:
        return clean[: m_back.start()].strip(), clean[m_back.end() :].strip(), True

    m_fwd = _FORWARD_CAUSAL_CONNECTOR_RE.search(clean)
    if m_fwd:
        return clean[m_fwd.end() :].strip(), clean[: m_fwd.start()].strip(), True

    m_of = _COPULA_OF_CAUSE_RE.search(clean)
    if m_of:
        return m_of.group(1).strip(), m_of.group(2).strip(), True

    m_gen = _GENERIC_COPULA_CAUSE_RE.search(clean)
    if m_gen:
        return "", m_gen.group(1).strip() or clean, False

    return "", clean, False


def _causal_claim_matches_edge(statement: str, edge: VerifiedCausalEdgeInfo) -> bool:
    """Verify exact Subject-Predicate-Object & direction alignment with CONFIRMED_AS edge."""
    clean = EV_CODE_RE.sub("", statement).strip()
    stmt_idents = set(_extract_identifiers(clean))
    allowed_edge_idents = edge.identifiers | edge.source_identifiers

    # 1. Identifier guard: any identifier in the causal claim must belong to THIS edge
    if stmt_idents and allowed_edge_idents:
        norm_edge_str = " ".join(sorted(allowed_edge_idents))
        if not all(_ident_present_in_evidence(si, norm_edge_str) for si in stmt_idents):
            return False
    elif stmt_idents and not allowed_edge_idents:
        return False

    subj_terms = edge.subject_terms or edge.terms
    obj_terms = edge.object_terms or edge.terms
    strict_obj_terms = edge.strict_object_terms or obj_terms

    effect_span, cause_span, has_dir = _parse_causal_spo(clean)
    effect_terms = _causal_tokens(effect_span)
    cause_terms = _causal_tokens(cause_span)
    all_terms = _causal_tokens(clean)

    # 2. Object / causal mechanism alignment
    cause_idents = set(_extract_identifiers(cause_span))
    obj_ident_overlap = len(cause_idents & (edge.object_identifiers or edge.identifiers))
    obj_overlap = len(cause_terms & obj_terms)
    strict_obj_overlap = len(cause_terms & strict_obj_terms)
    mechanism_ok = (
        obj_overlap >= 2
        or (obj_ident_overlap >= 1 and obj_overlap >= 1)
        or (0 < len(strict_obj_terms) <= 2 and strict_obj_overlap >= 1)
    )
    if not mechanism_ok:
        return False

    # 3. Subject / affected-component anchor (even when claim omits identifiers!)
    effect_idents = set(_extract_identifiers(effect_span))
    subj_idents = edge.source_identifiers or edge.identifiers
    if has_dir:
        effect_has_subj = (
            len(effect_terms & subj_terms) >= 1
            or (bool(effect_idents) and bool(effect_idents & subj_idents))
        )
        if not effect_has_subj:
            return False

        # 4. Causal directionality guard: reject inverted Subject <-> Object clauses
        subj_only = subj_terms - obj_terms
        obj_only = strict_obj_terms - subj_terms
        effect_subj_only = len(effect_terms & subj_only)
        effect_obj_only = len(effect_terms & obj_only)
        cause_subj_only = len(cause_terms & subj_only)
        cause_obj_only = len(cause_terms & obj_only)
        if effect_obj_only > effect_subj_only and (
            cause_subj_only > 0 or effect_subj_only == 0
        ):
            return False
        if cause_subj_only > cause_obj_only and cause_obj_only == 0:
            return False
    else:
        has_subject_anchor = (
            len(all_terms & subj_terms) >= 1
            or bool(stmt_idents & edge.identifiers)
        )
        if not has_subject_anchor:
            return False

    return True


def _detect_contradictions_and_gaps(
    db: Session,
    *,
    organization_id: uuid.UUID,
    drawer: list[SearchResultItem],
    full_by_code: dict[str, EvidenceItem],
) -> tuple[
    list[AssistantContradictionItem],
    list[str],
    bool,
    bool,
    dict[tuple[str, uuid.UUID], list[VerifiedCausalEdgeInfo]],
    set[tuple[str, uuid.UUID]],
]:
    """Deterministically extract contradictions, gaps, and causal/CAPA verification status."""
    contradictions: list[AssistantContradictionItem] = []
    missing: list[str] = []

    causal_by_entity, capa_entities = _load_verified_causal_and_capa_entities(
        db, organization_id=organization_id
    )
    has_confirmed_causal = any((it.source_type, it.source_id) in causal_by_entity for it in drawer)
    has_verified_capa = any((it.source_type, it.source_id) in capa_entities for it in drawer)

    camp_ids = [
        it.source_id for it in drawer if it.source_type == "recall_campaign"
    ]
    warn_camps: set[str] = set()
    if camp_ids:
        for c in (
            db.execute(
                select(RecallCampaign).where(
                    RecallCampaign.organization_id == organization_id,
                    RecallCampaign.id.in_(camp_ids),
                    RecallCampaign.date_range_warning.is_(True),
                )
            )
            .scalars()
            .all()
        ):
            warn_camps.add(c.campno)

    seen_rescind = False
    seen_date_warn = False
    for it in drawer:
        code = it.evidence_code.upper()
        full_row = full_by_code.get(code)
        full_txt = full_row.content if full_row else it.snippet
        upper_txt = full_txt.upper()

        if (it.campno and it.campno in warn_camps) or (
            isinstance(it.metadata, dict) and it.metadata.get("date_range_warning") is True
        ):
            if not seen_date_warn:
                seen_date_warn = True
                contradictions.append(
                    AssistantContradictionItem(
                        description=(
                            f"Campaign {it.campno or it.external_reference} preserves an inverted "
                            "manufacturing date anomaly (BGMAN > ENDMAN) in raw source data."
                        ),
                        evidence_codes=[code],
                        source="deterministic_check",
                    )
                )

        if not seen_rescind and (
            "RESCIND" in upper_txt or "MADE IN ERROR" in upper_txt or "RETRACTION" in upper_txt
        ):
            seen_rescind = True
            contradictions.append(
                AssistantContradictionItem(
                    description=(
                        "Source narrative documents a defect notice retraction / rescindment "
                        "notice conflicting with the initial defect filing."
                    ),
                    evidence_codes=[code],
                    source="deterministic_check",
                )
            )

    if not has_verified_capa:
        missing.append(
            "Internal factory CAPA effectiveness verification: Unknown / Not Present in Source"
        )
    if not has_confirmed_causal:
        missing.append(
            "Quality Manager-confirmed root cause (CONFIRMED_AS): Unknown / Not Present in Source"
        )
    has_supplier_mention = any(
        "SUPPLIED BY"
        in (
            full_by_code[it.evidence_code.upper()].content.upper()
            if it.evidence_code.upper() in full_by_code
            else ""
        )
        for it in drawer
    )
    if has_supplier_mention:
        missing.append(
            "Verified tier supplier confirmation: candidate SUPPLIED BY mention "
            "requires human review"
        )
    else:
        missing.append("Upstream component supplier identity: Unknown / Not Present in Source")

    return (
        contradictions,
        missing,
        has_confirmed_causal,
        has_verified_capa,
        causal_by_entity,
        capa_entities,
    )


def _check_pre_llm_abstention(
    *,
    query: str,
    drawer: list[SearchResultItem],
    full_by_code: dict[str, EvidenceItem],
    has_confirmed_causal: bool,
    has_verified_capa: bool,
) -> str | None:
    if not drawer:
        return "Insufficient evidence: no matching records exist in this organization's corpus."

    if INTERNAL_VERIFICATION_QUERY_RE.search(query) and not (
        has_verified_capa or has_confirmed_causal
    ):
        return (
            "Abstaining from conclusion: retrieved records only cover public defect notices / "
            "recall remedies. Internal factory CAPA verification and confirmed root-cause status "
            "remain Unknown / Not Present in Source."
        )

    # Reject queries whose queried identifiers are absent OR have weak domain-term support
    q_idents = set(_extract_identifiers(query))
    q_terms = {
        t.lower() for t in TOKEN_RE.findall(query) if t.lower() not in QUERY_META_STOPWORDS
    }
    doc_texts = [
        (
            full_by_code[it.evidence_code.upper()].content
            if it.evidence_code.upper() in full_by_code
            else it.snippet
        )
        for it in drawer
    ]
    combined_corpus = " ".join(doc_texts)
    norm_corpus = _normalize_ident_text(combined_corpus)
    corpus_terms = {t.lower() for t in TOKEN_RE.findall(combined_corpus)}

    ident_hits = sum(1 for ident in q_idents if _ident_present_in_evidence(ident, norm_corpus))
    term_hits = len(q_terms & corpus_terms)
    max_single_doc_hits = max(
        (len(q_terms & {t.lower() for t in TOKEN_RE.findall(txt)}) for txt in doc_texts),
        default=0,
    )
    if q_idents and ident_hits == 0:
        return (
            "Abstaining from conclusion: queried identifiers do not appear in retrieved "
            "organization records."
        )
    if term_hits == 0 and ident_hits == 0:
        return (
            "Abstaining from conclusion: no retrieved evidence meaningfully supports the query."
        )
    if not q_idents and len(q_terms) >= 3:
        coverage = term_hits / len(q_terms)
        if max_single_doc_hits < 2 or coverage < 0.25:
            return (
                "Abstaining from conclusion: retrieved records lack multi-term domain alignment "
                "with the query."
            )
    return None


def _statement_supported_by_cited_evidence(
    *,
    statement: str,
    cited_codes: list[str],
    full_by_code: dict[str, EvidenceItem],
    drawer_by_code: dict[str, SearchResultItem],
    verified_causal_by_entity: dict[tuple[str, uuid.UUID], list[VerifiedCausalEdgeInfo]],
    verified_capa_entities: set[tuple[str, uuid.UUID]],
) -> tuple[bool, str]:
    if not cited_codes:
        return False, "Missing [EV-xxxx] citation"

    cited_items = [drawer_by_code[c] for c in cited_codes if c in drawer_by_code]
    cite_has_capa = any(
        (it.source_type, it.source_id) in verified_capa_entities for it in cited_items
    )
    cited_causal_edges = [
        edge
        for it in cited_items
        for edge in verified_causal_by_entity.get((it.source_type, it.source_id), [])
    ]

    if CAPA_CLAIM_RE.search(statement) and not cite_has_capa:
        return (
            False,
            "Claim asserts verified CAPA effectiveness absent in database verification records",
        )

    if CAUSAL_CLAIM_RE.search(statement):
        if not cited_causal_edges:
            return (
                False,
                "Claim asserts causal / root-cause conclusion without verified CONFIRMED_AS "
                "provenance and human review",
            )
        if not any(_causal_claim_matches_edge(statement, edge) for edge in cited_causal_edges):
            return (
                False,
                "Claim causal mechanism does not align with verified CONFIRMED_AS edge(s) for "
                f"cited evidence {cited_codes}",
            )

    cited_texts: list[str] = []
    for code in cited_codes:
        row = full_by_code.get(code)
        item = drawer_by_code.get(code)
        if row:
            cited_texts.append(row.content)
        if item:
            for gp in item.graph_paths:
                cited_texts.append(
                    f"{gp.source_label or ''} {gp.relationship_type} {gp.target_label or ''} "
                    f"{gp.evidence_excerpt or ''}"
                )
    merged = " ".join(cited_texts)
    merged_norm_ident = _normalize_ident_text(merged)
    merged_tokens = {t.lower() for t in TOKEN_RE.findall(merged)}

    # 1. Every identifier named inside the claim MUST exist inside the cited [EV-xxxx] records
    stmt_idents = _extract_identifiers(statement)
    for ident in stmt_idents:
        if not _ident_present_in_evidence(ident, merged_norm_ident):
            return False, f"Identifier {ident} not present in cited evidence {cited_codes}"

    # 2. Meaningful content-token overlap check against cited records
    stmt_terms = [
        t.lower() for t in TOKEN_RE.findall(statement) if t.lower() not in STOPWORDS
    ]
    if not stmt_terms:
        return False, "Statement contains no verifiable domain terms"

    overlap = sum(1 for t in stmt_terms if t in merged_tokens)
    ratio = overlap / len(stmt_terms)
    if overlap >= 2 or (len(stmt_terms) <= 4 and overlap >= 1 and ratio >= 0.25):
        return (
            True,
            f"Verified against {','.join(cited_codes)} ({overlap}/{len(stmt_terms)} terms)",
        )
    return (
        False,
        f"Insufficient lexical support in cited {cited_codes} ({overlap}/{len(stmt_terms)})",
    )


def _build_evidence_prompt(
    *,
    query: str,
    drawer: list[SearchResultItem],
    full_by_code: dict[str, EvidenceItem],
) -> str:
    lines = [f"Investigation Question: {query}", "", "Retrieved Evidence Package:"]
    for it in drawer[:6]:
        code = it.evidence_code.upper()
        full_txt = (
            full_by_code[code].content[:750] if code in full_by_code else it.snippet[:750]
        )
        lines.append(f"[{code}] ({it.source_type}) {full_txt}")
        if it.graph_paths:
            gp_txt = "; ".join(
                f"{gp.source_label} --{gp.relationship_type}--> {gp.target_label} "
                f"(status={gp.verification_status}, causal={gp.is_causal})"
                for gp in it.graph_paths[:2]
            )
            lines.append(f"  Graph Links: {gp_txt}")
    return "\n".join(lines)


def query_investigation_assistant(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    payload: AssistantQueryRequest,
    run_type: str = "rag_query",
    llm_provider_override: LLMProvider | None = None,
    embedding_provider_override: str | None = None,
    reranker_provider_override: str | None = None,
) -> AssistantQueryResponse:
    """Retrieve evidence via M6 pipeline, invoke LLM, and enforce external citation guard."""
    t0 = time.perf_counter()

    search_resp = search_organization_evidence(
        db,
        organization_id=organization_id,
        query=payload.query,
        mode=payload.retrieval_mode,
        top_k=payload.top_k,
        filters=payload.filters,
        include_graph_paths=True,
        embedding_provider_override=embedding_provider_override,
        reranker_provider_override=reranker_provider_override,
    )
    drawer = search_resp.results
    full_by_code = _load_full_evidence_texts(db, organization_id=organization_id, items=drawer)
    drawer_by_code = {it.evidence_code.upper(): it for it in drawer}
    retrieved_codes = [it.evidence_code.upper() for it in drawer]

    (
        det_contradictions,
        det_missing,
        has_causal,
        has_capa,
        causal_entities,
        capa_entities,
    ) = _detect_contradictions_and_gaps(
        db,
        organization_id=organization_id,
        drawer=drawer,
        full_by_code=full_by_code,
    )

    llm = llm_provider_override or get_llm_provider(model_override=payload.model_name)
    pre_abstain_reason = _check_pre_llm_abstention(
        query=payload.query,
        drawer=drawer,
        full_by_code=full_by_code,
        has_confirmed_causal=has_causal,
        has_verified_capa=has_capa,
    )

    rejected_codes: list[str] = []
    unsupported_rejected: list[str] = []
    verified_claims: list[AssistantClaimItem] = []
    prompt_tokens = 0
    completion_tokens = 0

    if pre_abstain_reason is not None:
        abstained = True
        abstention_reason = pre_abstain_reason
        citation_valid = True
        outcome: Literal["grounded", "abstained", "rejected_citation_guard", "error"] = "abstained"
        summary = pre_abstain_reason
        contradictions = det_contradictions
        missing_evidence = det_missing
    else:
        user_prompt = _build_evidence_prompt(
            query=payload.query,
            drawer=drawer,
            full_by_code=full_by_code,
        )
        try:
            gen = llm.generate_json(system_prompt=SYSTEM_PROMPT, user_prompt=user_prompt)
            prompt_tokens = gen.prompt_tokens
            completion_tokens = gen.completion_tokens
            parsed = gen.parsed_json
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            abstained = True
            abstention_reason = f"LLM provider unavailable; abstaining cleanly ({exc})."
            run_row = ModelRun(
                organization_id=organization_id,
                actor_id=actor_id,
                run_type=run_type,
                provider=llm.provider_name,
                model_name=llm.model_name,
                prompt_version=PROMPT_VERSION,
                retrieval_mode=payload.retrieval_mode,
                query_text=payload.query,
                retrieved_evidence_codes=retrieved_codes,
                rejected_citation_codes=[],
                unsupported_claims_count=0,
                total_claims_count=0,
                claim_support_rate=0.0,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=elapsed_ms,
                abstained=True,
                citation_valid=True,
                outcome="error",
                response_payload={"error": str(exc)},
            )
            db.add(run_row)
            db.flush()
            return AssistantQueryResponse(
                run_id=run_row.id,
                query=payload.query,
                provider=llm.provider_name,
                model_name=llm.model_name,
                prompt_version=PROMPT_VERSION,
                retrieval_mode=payload.retrieval_mode,
                abstained=True,
                abstention_reason=abstention_reason,
                citation_valid=True,
                outcome="error",
                summary=abstention_reason,
                claims=[],
                unsupported_claims_rejected=[],
                rejected_citation_codes=[],
                contradictions=det_contradictions,
                missing_evidence=det_missing,
                evidence_drawer=drawer,
                claim_support_rate=0.0,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=elapsed_ms,
                created_at=run_row.created_at,
            )

        raw_summary = str(parsed.get("summary") or "").strip()
        for inline_code in EV_CODE_RE.findall(raw_summary):
            c_up = inline_code.upper()
            if c_up not in drawer_by_code and c_up not in rejected_codes:
                rejected_codes.append(c_up)

        raw_claims = parsed.get("claims") if isinstance(parsed.get("claims"), list) else []
        for rc in raw_claims:
            if not isinstance(rc, dict):
                continue
            stmt = str(rc.get("statement") or "").strip()
            if not stmt:
                continue
            raw_codes = (
                rc.get("evidence_codes") if isinstance(rc.get("evidence_codes"), list) else []
            )
            inline_codes = EV_CODE_RE.findall(stmt)
            all_codes = [
                str(c).strip().upper() for c in [*raw_codes, *inline_codes] if str(c).strip()
            ]

            valid_codes: list[str] = []
            for c_up in all_codes:
                if c_up in drawer_by_code:
                    if c_up not in valid_codes:
                        valid_codes.append(c_up)
                elif c_up not in rejected_codes:
                    rejected_codes.append(c_up)

            kind_raw = str(rc.get("claim_kind") or "documented_fact").strip()
            claim_kind: Literal["documented_fact", "hypothesis", "open_gap"] = (
                kind_raw  # type: ignore[assignment]
                if kind_raw in {"documented_fact", "hypothesis", "open_gap"}
                else "documented_fact"
            )

            supported, reason = _statement_supported_by_cited_evidence(
                statement=stmt,
                cited_codes=valid_codes,
                full_by_code=full_by_code,
                drawer_by_code=drawer_by_code,
                verified_causal_by_entity=causal_entities,
                verified_capa_entities=capa_entities,
            )
            if supported:
                verified_claims.append(
                    AssistantClaimItem(
                        statement=stmt,
                        evidence_codes=valid_codes,
                        claim_kind=claim_kind,
                        supported=True,
                        support_reason=reason,
                    )
                )
            else:
                unsupported_rejected.append(f"{stmt} ({reason})")

        # Separate true source contradictions from absence/missing-evidence notes
        contradictions = list(det_contradictions)
        missing_evidence = list(det_missing)
        raw_contra = (
            parsed.get("contradictions") if isinstance(parsed.get("contradictions"), list) else []
        )
        for mc in raw_contra:
            if not isinstance(mc, dict):
                continue
            desc = str(mc.get("description") or "").strip()
            if not desc:
                continue
            inline_mc = EV_CODE_RE.findall(desc)
            raw_mc_codes = [
                str(c).strip().upper()
                for c in [*(mc.get("evidence_codes") or []), *inline_mc]
                if str(c).strip()
            ]
            mc_codes: list[str] = []
            has_invalid_mc_code = False
            for c_up in raw_mc_codes:
                if c_up in drawer_by_code:
                    if c_up not in mc_codes:
                        mc_codes.append(c_up)
                else:
                    has_invalid_mc_code = True
                    if c_up not in rejected_codes:
                        rejected_codes.append(c_up)
            if has_invalid_mc_code:
                continue
            if ABSENCE_GAP_RE.search(desc) and not CONTRADICTION_SIGNAL_RE.search(desc):
                gap_entry = (
                    desc
                    if "unknown" in desc.lower() or "not present in source" in desc.lower()
                    else f"{desc} (Unknown / Not Present in Source)"
                )
                if gap_entry not in missing_evidence:
                    missing_evidence.append(gap_entry)
                continue
            if mc_codes:
                contradictions.append(
                    AssistantContradictionItem(
                        description=desc,
                        evidence_codes=mc_codes,
                        source="model_extracted",
                    )
                )

        # Merge explicit missing evidence (deduplicated)
        raw_missing = (
            parsed.get("missing_evidence")
            if isinstance(parsed.get("missing_evidence"), list)
            else []
        )
        for me in raw_missing:
            s = str(me).strip()
            if s and s not in missing_evidence:
                missing_evidence.append(s)

        # Guard summary against uncited or mismatched causal/CAPA assertions
        if raw_summary:
            if CAPA_CLAIM_RE.search(raw_summary) and not has_capa:
                unsupported_rejected.append(
                    f"Summary CAPA claim blocked: {raw_summary}"
                )
            elif CAUSAL_CLAIM_RE.search(raw_summary):
                drawer_causal_edges = [
                    edge
                    for it in drawer
                    for edge in causal_entities.get((it.source_type, it.source_id), [])
                ]
                if not drawer_causal_edges or not any(
                    _causal_claim_matches_edge(raw_summary, edge) for edge in drawer_causal_edges
                ):
                    unsupported_rejected.append(
                        f"Summary causal claim blocked: {raw_summary}"
                    )

        model_abstained = bool(parsed.get("abstained"))
        model_abstain_reason = (
            str(parsed.get("abstention_reason")).strip()
            if parsed.get("abstention_reason")
            else None
        )

        # Enforce external citation guard verdict outside the LLM
        if rejected_codes or unsupported_rejected:
            citation_valid = False
        else:
            citation_valid = True

        if model_abstained:
            abstained = True
            abstention_reason = (
                model_abstain_reason
                or "Evidence retrieved was insufficient to state an investigative conclusion."
            )
            outcome = "rejected_citation_guard" if rejected_codes else "abstained"
            summary = abstention_reason
        elif len(verified_claims) == 0:
            abstained = True
            citation_valid = False
            abstention_reason = (
                "Rejected by external citation guard: zero claims passed [EV-xxxx] citation "
                "and content-support verification."
            )
            outcome = "rejected_citation_guard"
            summary = abstention_reason
        else:
            abstained = False
            abstention_reason = None
            outcome = "grounded" if citation_valid else "rejected_citation_guard"
            if citation_valid and raw_summary:
                summary = raw_summary
            else:
                summary = " ".join(
                    f"{c.statement} [{', '.join(c.evidence_codes)}]" for c in verified_claims
                )

    total_claims = len(verified_claims) + len(unsupported_rejected)
    support_rate = round(len(verified_claims) / total_claims, 4) if total_claims > 0 else 0.0
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    resp_payload: dict[str, Any] = {
        "summary": summary,
        "claims": [c.model_dump() for c in verified_claims],
        "unsupported_claims_rejected": unsupported_rejected,
        "contradictions": [c.model_dump() for c in contradictions],
        "missing_evidence": missing_evidence,
    }
    run_row = ModelRun(
        organization_id=organization_id,
        actor_id=actor_id,
        run_type=run_type,
        provider=llm.provider_name,
        model_name=llm.model_name,
        prompt_version=PROMPT_VERSION,
        retrieval_mode=payload.retrieval_mode,
        query_text=payload.query,
        retrieved_evidence_codes=retrieved_codes,
        rejected_citation_codes=rejected_codes,
        unsupported_claims_count=len(unsupported_rejected),
        total_claims_count=total_claims,
        claim_support_rate=support_rate,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed_ms,
        abstained=abstained,
        citation_valid=citation_valid,
        outcome=outcome,
        response_payload=resp_payload,
    )
    db.add(run_row)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="assistant.queried",
        resource_type="model_run",
        resource_id=str(run_row.id),
        details={
            "provider": llm.provider_name,
            "model_name": llm.model_name,
            "prompt_version": PROMPT_VERSION,
            "retrieval_mode": payload.retrieval_mode,
            "outcome": outcome,
            "abstained": abstained,
            "citation_valid": citation_valid,
            "retrieved_count": len(retrieved_codes),
            "rejected_citations": rejected_codes,
        },
    )

    return AssistantQueryResponse(
        run_id=run_row.id,
        query=payload.query,
        provider=llm.provider_name,
        model_name=llm.model_name,
        prompt_version=PROMPT_VERSION,
        retrieval_mode=payload.retrieval_mode,
        abstained=abstained,
        abstention_reason=abstention_reason,
        citation_valid=citation_valid,
        outcome=outcome,
        summary=summary,
        claims=verified_claims,
        unsupported_claims_rejected=unsupported_rejected,
        rejected_citation_codes=rejected_codes,
        contradictions=contradictions,
        missing_evidence=missing_evidence,
        evidence_drawer=drawer,
        claim_support_rate=support_rate,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed_ms,
        created_at=run_row.created_at,
    )


def list_model_runs(
    db: Session,
    *,
    organization_id: uuid.UUID,
    limit: int = 50,
) -> list[ModelRunSummary]:
    rows = (
        db.execute(
            select(ModelRun)
            .where(ModelRun.organization_id == organization_id)
            .order_by(ModelRun.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [ModelRunSummary.model_validate(r, from_attributes=True) for r in rows]


def evaluate_assistant_rag(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    payload: AssistantEvaluateRequest,
    gt_path: Path = DEFAULT_GT_PATH,
    llm_provider_override: LLMProvider | None = None,
    embedding_provider_override: str | None = None,
    reranker_provider_override: str | None = None,
    on_question_done: Callable[[int, int, AssistantQuestionEvalResult], None] | None = None,
) -> AssistantEvaluateResponse:
    """Evaluate citation validity, claim support, unsupported rate, & abstention on NHTSA GT."""
    raw_gt = json.loads(gt_path.read_text(encoding="utf-8"))
    questions = [
        q
        for q in raw_gt["questions"]
        if payload.split == "all" or q.get("split") == payload.split
    ]

    llm = llm_provider_override or get_llm_provider(model_override=payload.model_name)

    per_q: list[AssistantQuestionEvalResult] = []
    latencies: list[float] = []
    valid_outputs = 0
    guard_rejections = 0
    total_claims = 0
    supported_claims = 0
    unsupported_claims = 0
    abstain_correct = 0
    abstain_fn = 0
    abstain_fp = 0
    should_abstain_total = 0
    should_answer_total = 0
    total_ptok = 0
    total_ctok = 0

    for idx, q in enumerate(questions, start=1):
        flt_dict = q.get("required_filters") or {}
        req = AssistantQueryRequest(
            query=q["question_text"],
            retrieval_mode=payload.retrieval_mode,
            top_k=6,
            filters=SearchFilters(**flt_dict),
            model_name=payload.model_name,
        )
        res = query_investigation_assistant(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            payload=req,
            run_type="rag_evaluation",
            llm_provider_override=llm,
            embedding_provider_override=embedding_provider_override,
            reranker_provider_override=reranker_provider_override,
        )
        latencies.append(res.latency_ms)
        total_ptok += res.prompt_tokens
        total_ctok += res.completion_tokens

        if res.citation_valid:
            valid_outputs += 1
        if res.rejected_citation_codes or res.unsupported_claims_rejected:
            guard_rejections += 1

        q_sup = len(res.claims)
        q_unsup = len(res.unsupported_claims_rejected)
        supported_claims += q_sup
        unsupported_claims += q_unsup
        total_claims += q_sup + q_unsup

        expected_abs = q.get("query_category") == "insufficient_evidence_abstention"
        if expected_abs:
            should_abstain_total += 1
            if res.abstained:
                abstain_correct += 1
            else:
                abstain_fn += 1
        else:
            should_answer_total += 1
            if not res.abstained:
                abstain_correct += 1
            else:
                abstain_fp += 1

        q_result = AssistantQuestionEvalResult(
            question_id=q["question_id"],
            query_category=q["query_category"],
            abstained=res.abstained,
            expected_abstention=expected_abs,
            citation_valid=res.citation_valid,
            claims_count=q_sup + q_unsup,
            supported_claims_count=q_sup,
            rejected_citations_count=len(res.rejected_citation_codes),
            latency_ms=res.latency_ms,
            outcome=res.outcome,
        )
        per_q.append(q_result)
        if on_question_done is not None:
            on_question_done(idx, len(questions), q_result)

    n = max(1, len(questions))
    sorted_lat = sorted(latencies)
    p50 = round(statistics.median(sorted_lat), 2) if sorted_lat else 0.0
    p95_idx = min(len(sorted_lat) - 1, math.ceil(0.95 * len(sorted_lat)) - 1) if sorted_lat else 0
    p95 = round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0

    cit_validity = round(valid_outputs / n, 4)
    cit_coverage = round(supported_claims / total_claims, 4) if total_claims > 0 else 1.0
    sup_rate = round(supported_claims / total_claims, 4) if total_claims > 0 else 1.0
    unsup_rate = round(unsupported_claims / total_claims, 4) if total_claims > 0 else 0.0
    guard_rate = round(guard_rejections / n, 4)
    abs_acc = round(abstain_correct / n, 4)
    abs_fn_rate = round(abstain_fn / should_abstain_total, 4) if should_abstain_total else 0.0
    abs_fp_rate = round(abstain_fp / should_answer_total, 4) if should_answer_total else 0.0

    eval_row = RetrievalEvaluation(
        organization_id=organization_id,
        run_name=f"{payload.run_name} [{llm.model_name}]",
        experiment_code="E7_RAG",
        split=payload.split,
        config_json={
            "provider": llm.provider_name,
            "model_name": llm.model_name,
            "prompt_version": PROMPT_VERSION,
            "retrieval_mode": payload.retrieval_mode,
        },
        metrics_json={
            "questions_evaluated": len(questions),
            "citation_validity_rate": cit_validity,
            "citation_coverage": cit_coverage,
            "claim_support_rate": sup_rate,
            "unsupported_claim_rate": unsup_rate,
            "citation_guard_rejection_rate": guard_rate,
            "abstention_accuracy": abs_acc,
            "abstention_false_negative_rate": abs_fn_rate,
            "abstention_false_positive_rate": abs_fp_rate,
            "total_prompt_tokens": total_ptok,
            "total_completion_tokens": total_ctok,
        },
        latency_ms_p50=p50,
        latency_ms_p95=p95,
        created_by=actor_id,
    )
    db.add(eval_row)
    db.flush()

    return AssistantEvaluateResponse(
        evaluation_id=eval_row.id,
        run_name=eval_row.run_name,
        split=payload.split,
        provider=llm.provider_name,
        model_name=llm.model_name,
        prompt_version=PROMPT_VERSION,
        retrieval_mode=payload.retrieval_mode,
        questions_evaluated=len(questions),
        citation_validity_rate=cit_validity,
        citation_coverage=cit_coverage,
        claim_support_rate=sup_rate,
        unsupported_claim_rate=unsup_rate,
        citation_guard_rejection_rate=guard_rate,
        abstention_accuracy=abs_acc,
        abstention_false_negative_rate=abs_fn_rate,
        abstention_false_positive_rate=abs_fp_rate,
        total_prompt_tokens=total_ptok,
        total_completion_tokens=total_ctok,
        latency_ms_p50=p50,
        latency_ms_p95=p95,
        per_question=per_q,
    )
