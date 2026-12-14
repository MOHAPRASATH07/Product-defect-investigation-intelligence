"""Milestone 5 Evidence Graph builder, provenance rules, & bounded recursive CTE traversal."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.document import Document
from app.models.graph import GraphEdge
from app.models.imported_records import (
    Component,
    Manufacturer,
    Part,
    QualityRecord,
    RecallCampaign,
    RecallRemedy,
    SourceProvenance,
)
from app.models.investigation import (
    CorrectiveAction,
    Investigation,
    InvestigationRecord,
    RecurrenceEvent,
    RootCauseHypothesis,
    Supplier,
    Verification,
)
from app.schemas.graph import (
    ConfirmGraphEdgeRequest,
    GraphAnchorsResponse,
    GraphAnchorSummary,
    GraphEdgeResponse,
    GraphNeighborhoodResponse,
    GraphNodeResponse,
    GraphRebuildResponse,
)
from app.services.audit import record_audit_event

CAMPNO_TOKEN_RE = re.compile(r"\b(\d{2}[A-Z]-?\d{3}(?:000)?)\b", re.IGNORECASE)
EXPANSION_OF_RE = re.compile(
    r"(?:EXPANSION OF A PREVIOUS (?:CAMPAIGN|RECALL)|SUPERSEDES (?:SAFETY )?RECALL CAMPAIGNS?)"
    r"[^0-9A-Z]*(\d{2}[A-Z]-?\d{3}(?:000)?)",
    re.IGNORECASE,
)
SUPERSEDED_BY_RE = re.compile(
    r"SUPERSEDED BY (?:SAFETY )?RECALL CAMPAIGN[^0-9A-Z]*(\d{2}[A-Z]-?\d{3}(?:000)?)",
    re.IGNORECASE,
)
RELATED_TO_RE = re.compile(
    r"(?:ASSOCIATED WITH A PREVIOUS RECALL|PREVIOUS RECALL)\D{0,40}(\d{2}[A-Z]-?\d{3}(?:000)?)",
    re.IGNORECASE,
)


def _normalize_campno_ref(raw_token: str) -> str:
    cleaned = re.sub(r"[-\s]", "", raw_token.strip().upper())
    if len(cleaned) == 6:
        return f"{cleaned}000"
    return cleaned


def _excerpt(val: str | None, limit: int = 260) -> str | None:
    if not val:
        return None
    normalized = " ".join(val.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 3] + "..."


def _upsert_edge(
    db: Session,
    existing_by_triple: dict[tuple[str, uuid.UUID, str, str, uuid.UUID], GraphEdge],
    *,
    organization_id: uuid.UUID,
    source_type: str,
    source_id: uuid.UUID,
    source_label: str | None,
    relationship_type: str,
    target_type: str,
    target_id: uuid.UUID,
    target_label: str | None,
    source_field: str,
    source_url_or_file: str | None,
    verification_status: str,
    verification_rule: str,
    is_causal: bool,
    human_reviewed: bool,
    evidence_excerpt: str | None,
    provenance_id: uuid.UUID | None,
    counts: dict[str, int],
    reviewed_by: uuid.UUID | None = None,
    reviewed_at: datetime | None = None,
    review_notes: str | None = None,
) -> None:
    key = (source_type, source_id, relationship_type, target_type, target_id)
    existing = existing_by_triple.get(key)
    if existing is None:
        edge = GraphEdge(
            organization_id=organization_id,
            source_type=source_type,
            source_id=source_id,
            source_label=source_label[:255] if source_label else None,
            relationship_type=relationship_type,
            target_type=target_type,
            target_id=target_id,
            target_label=target_label[:255] if target_label else None,
            source_field=source_field[:120],
            source_url_or_file=source_url_or_file[:500] if source_url_or_file else None,
            verification_status=verification_status,
            verification_rule=verification_rule[:300],
            is_causal=is_causal,
            human_reviewed=human_reviewed,
            reviewed_by=reviewed_by,
            reviewed_at=reviewed_at,
            review_notes=review_notes,
            evidence_excerpt=evidence_excerpt,
            provenance_id=provenance_id,
            created_method="deterministic_extraction",
        )
        db.add(edge)
        existing_by_triple[key] = edge
        counts["created"] += 1
        return

    changed = False
    for attr, val in (
        ("source_label", source_label[:255] if source_label else None),
        ("target_label", target_label[:255] if target_label else None),
        ("source_field", source_field[:120]),
        ("source_url_or_file", source_url_or_file[:500] if source_url_or_file else None),
        ("verification_rule", verification_rule[:300]),
        ("is_causal", is_causal),
    ):
        if getattr(existing, attr) != val:
            setattr(existing, attr, val)
            changed = True
    if not existing.human_reviewed and existing.verification_status != verification_status:
        existing.verification_status = verification_status
        existing.human_reviewed = human_reviewed
        changed = True
    if evidence_excerpt and existing.evidence_excerpt != evidence_excerpt:
        existing.evidence_excerpt = evidence_excerpt
        changed = True
    if changed:
        counts["updated"] += 1


def rebuild_organization_graph(
    db: Session,
    *,
    organization_id: uuid.UUID,
) -> GraphRebuildResponse:
    """Materialize provenance-backed graph_edges deterministically and idempotently."""
    existing_edges = (
        db.execute(select(GraphEdge).where(GraphEdge.organization_id == organization_id))
        .scalars()
        .all()
    )
    existing_by_triple: dict[tuple[str, uuid.UUID, str, str, uuid.UUID], GraphEdge] = {
        (e.source_type, e.source_id, e.relationship_type, e.target_type, e.target_id): e
        for e in existing_edges
    }
    counts = {"created": 0, "updated": 0}

    invs = (
        db.execute(select(Investigation).where(Investigation.organization_id == organization_id))
        .scalars()
        .all()
    )
    inv_by_id = {i.id: i for i in invs}

    campaigns = (
        db.execute(select(RecallCampaign).where(RecallCampaign.organization_id == organization_id))
        .scalars()
        .all()
    )
    camp_by_id = {c.id: c for c in campaigns}
    camp_by_code = {c.campno.upper(): c for c in campaigns}

    remedies = (
        db.execute(select(RecallRemedy).where(RecallRemedy.organization_id == organization_id))
        .scalars()
        .all()
    )
    remedies_by_camp: dict[uuid.UUID, list[str]] = {}
    for rem in remedies:
        if rem.remedy_summary:
            remedies_by_camp.setdefault(rem.recall_campaign_id, []).append(rem.remedy_summary)
    mfrs = {
        m.id: m
        for m in db.execute(
            select(Manufacturer).where(Manufacturer.organization_id == organization_id)
        )
        .scalars()
        .all()
    }
    comps = {
        c.id: c
        for c in db.execute(select(Component).where(Component.organization_id == organization_id))
        .scalars()
        .all()
    }
    parts = {
        p.id: p
        for p in db.execute(select(Part).where(Part.organization_id == organization_id))
        .scalars()
        .all()
    }
    docs = (
        db.execute(
            select(Document).where(
                Document.organization_id == organization_id,
                Document.document_type.in_(["pdf", "docx"]),
            )
        )
        .scalars()
        .all()
    )

    qrs = (
        db.execute(
            select(QualityRecord, SourceProvenance)
            .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
            .where(QualityRecord.organization_id == organization_id)
        )
        .all()
    )
    qr_map = {qr.id: (qr, prov) for qr, prov in qrs}

    # 1. Investigation <-> RecallCampaign (many-to-many) + Investigation -> QualityRecord
    inv_links = (
        db.execute(
            select(InvestigationRecord).where(
                InvestigationRecord.organization_id == organization_id
            )
        )
        .scalars()
        .all()
    )
    inv_to_qrs: dict[uuid.UUID, list[QualityRecord]] = {}
    for link in inv_links:
        pair = qr_map.get(link.quality_record_id)
        if not pair:
            continue
        qr, prov = pair
        inv = inv_by_id.get(link.investigation_id)
        if not inv:
            continue
        inv_to_qrs.setdefault(inv.id, []).append(qr)
        _upsert_edge(
            db,
            existing_by_triple,
            organization_id=organization_id,
            source_type="investigation",
            source_id=inv.id,
            source_label=inv.external_reference or inv.title,
            relationship_type="HAS_INCIDENT",
            target_type="quality_record",
            target_id=qr.id,
            target_label=f"{qr.record_type}:{qr.external_reference or str(qr.id)[:8]}",
            source_field="investigation_records",
            source_url_or_file=None,
            verification_status="structurally_linked_not_causal",
            verification_rule="investigation_record_join_membership",
            is_causal=False,
            human_reviewed=False,
            evidence_excerpt=_excerpt(qr.defect_description),
            provenance_id=prov.id,
            counts=counts,
        )
        if qr.recall_campaign_id and qr.recall_campaign_id in camp_by_id:
            camp = camp_by_id[qr.recall_campaign_id]
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="investigation",
                source_id=inv.id,
                source_label=inv.external_reference or inv.title,
                relationship_type="INVESTIGATION_HAS_CAMPAIGN",
                target_type="recall_campaign",
                target_id=camp.id,
                target_label=camp.campno,
                source_field="FLAT_INV.CAMPNO",
                source_url_or_file=None,
                verification_status="structurally_linked_not_causal",
                verification_rule=(
                    "exact_campno_key_match_establishes_administrative_linkage_not_causation"
                ),
                is_causal=False,
                human_reviewed=False,
                evidence_excerpt=_excerpt(qr.defect_description or camp.defect_summary),
                provenance_id=prov.id,
                counts=counts,
            )

    for inv in invs:
        if inv.recall_campaign_id and inv.recall_campaign_id in camp_by_id:
            camp = camp_by_id[inv.recall_campaign_id]
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="investigation",
                source_id=inv.id,
                source_label=inv.external_reference or inv.title,
                relationship_type="INVESTIGATION_HAS_CAMPAIGN",
                target_type="recall_campaign",
                target_id=camp.id,
                target_label=camp.campno,
                source_field="investigations.recall_campaign_id",
                source_url_or_file=None,
                verification_status="structurally_linked_not_causal",
                verification_rule=(
                    "explicit_campaign_link_on_investigation_not_causal_proof"
                ),
                is_causal=False,
                human_reviewed=False,
                evidence_excerpt=_excerpt(inv.summary or camp.defect_summary),
                provenance_id=inv.provenance_id,
                counts=counts,
            )

    # 2. RecallCampaign -> RecallRemedy (kept strictly separate from CAPA)
    for rem in remedies:
        camp = camp_by_id.get(rem.recall_campaign_id)
        if not camp:
            continue
        _upsert_edge(
            db,
            existing_by_triple,
            organization_id=organization_id,
            source_type="recall_campaign",
            source_id=camp.id,
            source_label=camp.campno,
            relationship_type="HAS_RECALL_REMEDY",
            target_type="recall_remedy",
            target_id=rem.id,
            target_label=f"Remedy:{camp.campno}",
            source_field="FLAT_RCL.CORRECTIVE_ACTION",
            source_url_or_file=None,
            verification_status="official_source_document_link",
            verification_rule="public_nhtsa_recall_remedy_text_distinct_from_internal_capa",
            is_causal=False,
            human_reviewed=False,
            evidence_excerpt=_excerpt(rem.remedy_summary),
            provenance_id=rem.provenance_id,
            counts=counts,
        )

    # 3. Manufacturer / Component / Part structural links & Campaign <-> Campaign cross-references
    for camp in campaigns:
        if camp.manufacturer_id and camp.manufacturer_id in mfrs:
            mfr = mfrs[camp.manufacturer_id]
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="manufacturer",
                source_id=mfr.id,
                source_label=mfr.name,
                relationship_type="MANUFACTURES",
                target_type="recall_campaign",
                target_id=camp.id,
                target_label=camp.campno,
                source_field="FLAT_RCL.MFGNAME",
                source_url_or_file=None,
                verification_status="official_source_document_link",
                verification_rule="oem_manufacturer_recorded_in_nhtsa_recall_filing",
                is_causal=False,
                human_reviewed=False,
                evidence_excerpt=_excerpt(camp.defect_summary),
                provenance_id=camp.provenance_id,
                counts=counts,
            )

        # SUPPORTED_BY linked Part 573 PDFs (match full campno or 6-char stem e.g. 23V236)
        core = (
            camp.campno[:-3]
            if len(camp.campno) == 9 and camp.campno.endswith("000")
            else camp.campno
        )
        for doc in docs:
            fname_up = doc.original_filename.upper()
            url_up = (doc.source_url or "").upper()
            matched_doc = (
                camp.campno.upper() in fname_up
                or core.upper() in fname_up
                or camp.campno.upper() in url_up
            )
            if matched_doc:
                _upsert_edge(
                    db,
                    existing_by_triple,
                    organization_id=organization_id,
                    source_type="recall_campaign",
                    source_id=camp.id,
                    source_label=camp.campno,
                    relationship_type="SUPPORTED_BY",
                    target_type="document",
                    target_id=doc.id,
                    target_label=doc.original_filename,
                    source_field="safetyIssues.associatedDocuments / filename_campno",
                    source_url_or_file=doc.source_url or doc.original_filename,
                    verification_status="official_source_document_link",
                    verification_rule="nhtsa_associated_document_attachment_with_sha256",
                    is_causal=False,
                    human_reviewed=False,
                    evidence_excerpt=f"{doc.original_filename} (SHA-256: {doc.sha256[:16]}...)",
                    provenance_id=camp.provenance_id,
                    counts=counts,
                )

        # SUPERSEDES & RELATED_TO from explicit campaign & remedy narrative references
        combined_text = " ".join(
            part
            for part in (
                camp.notes,
                camp.defect_summary,
                camp.consequence_summary,
                *remedies_by_camp.get(camp.id, []),
            )
            if part
        )
        for m in EXPANSION_OF_RE.finditer(combined_text):
            prior_code = _normalize_campno_ref(m.group(1))
            prior_camp = camp_by_code.get(prior_code)
            if prior_camp and prior_camp.id != camp.id:
                _upsert_edge(
                    db,
                    existing_by_triple,
                    organization_id=organization_id,
                    source_type="recall_campaign",
                    source_id=camp.id,
                    source_label=camp.campno,
                    relationship_type="SUPERSEDES",
                    target_type="recall_campaign",
                    target_id=prior_camp.id,
                    target_label=prior_camp.campno,
                    source_field="FLAT_RCL.NOTES (EXPANSION / SUPERSEDES)",
                    source_url_or_file=None,
                    verification_status="official_source_document_link",
                    verification_rule=(
                        "explicit_expansion_or_supersession_statement_in_recall_narrative"
                    ),
                    is_causal=False,
                    human_reviewed=False,
                    evidence_excerpt=_excerpt(combined_text),
                    provenance_id=camp.provenance_id,
                    counts=counts,
                )
        for m in SUPERSEDED_BY_RE.finditer(combined_text):
            newer_code = _normalize_campno_ref(m.group(1))
            newer_camp = camp_by_code.get(newer_code)
            if newer_camp and newer_camp.id != camp.id:
                _upsert_edge(
                    db,
                    existing_by_triple,
                    organization_id=organization_id,
                    source_type="recall_campaign",
                    source_id=newer_camp.id,
                    source_label=newer_camp.campno,
                    relationship_type="SUPERSEDES",
                    target_type="recall_campaign",
                    target_id=camp.id,
                    target_label=camp.campno,
                    source_field="FLAT_RCL.NOTES (SUPERSEDED_BY)",
                    source_url_or_file=None,
                    verification_status="official_source_document_link",
                    verification_rule=(
                        "explicit_superseded_by_campaign_statement_in_recall_narrative"
                    ),
                    is_causal=False,
                    human_reviewed=False,
                    evidence_excerpt=_excerpt(combined_text),
                    provenance_id=camp.provenance_id,
                    counts=counts,
                )
        for m in RELATED_TO_RE.finditer(combined_text):
            rel_code = _normalize_campno_ref(m.group(1))
            rel_camp = camp_by_code.get(rel_code)
            if rel_camp and rel_camp.id != camp.id:
                _upsert_edge(
                    db,
                    existing_by_triple,
                    organization_id=organization_id,
                    source_type="recall_campaign",
                    source_id=camp.id,
                    source_label=camp.campno,
                    relationship_type="RELATED_TO",
                    target_type="recall_campaign",
                    target_id=rel_camp.id,
                    target_label=rel_camp.campno,
                    source_field="FLAT_RCL.NOTES (ASSOCIATED_RECALL)",
                    source_url_or_file=None,
                    verification_status="official_source_document_link",
                    verification_rule=(
                        "explicit_related_recall_reference_without_supersession_or_recurrence"
                    ),
                    is_causal=False,
                    human_reviewed=False,
                    evidence_excerpt=_excerpt(combined_text),
                    provenance_id=camp.provenance_id,
                    counts=counts,
                )

    # 4. QualityRecord -> Component / Part (on recall_campaign where linked)
    seen_comp_links: set[tuple[uuid.UUID, uuid.UUID]] = set()
    seen_part_links: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for qr, prov in qrs:
        if qr.recall_campaign_id and qr.recall_campaign_id in camp_by_id:
            camp = camp_by_id[qr.recall_campaign_id]
            if qr.component_id and qr.component_id in comps:
                pair_c = (camp.id, qr.component_id)
                if pair_c not in seen_comp_links:
                    seen_comp_links.add(pair_c)
                    comp = comps[qr.component_id]
                    _upsert_edge(
                        db,
                        existing_by_triple,
                        organization_id=organization_id,
                        source_type="recall_campaign",
                        source_id=camp.id,
                        source_label=camp.campno,
                        relationship_type="AFFECTS_COMPONENT",
                        target_type="component",
                        target_id=comp.id,
                        target_label=comp.name,
                        source_field="COMPNAME",
                        source_url_or_file=None,
                        verification_status="structurally_linked_not_causal",
                        verification_rule="component_recorded_on_linked_quality_record",
                        is_causal=False,
                        human_reviewed=False,
                        evidence_excerpt=_excerpt(qr.defect_description),
                        provenance_id=prov.id,
                        counts=counts,
                    )
            if qr.part_id and qr.part_id in parts:
                pair_p = (camp.id, qr.part_id)
                if pair_p not in seen_part_links:
                    seen_part_links.add(pair_p)
                    part = parts[qr.part_id]
                    _upsert_edge(
                        db,
                        existing_by_triple,
                        organization_id=organization_id,
                        source_type="recall_campaign",
                        source_id=camp.id,
                        source_label=camp.campno,
                        relationship_type="AFFECTS_PART",
                        target_type="part",
                        target_id=part.id,
                        target_label=part.part_number_raw,
                        source_field="MFR_COMP_PTNO",
                        source_url_or_file=None,
                        verification_status="structurally_linked_not_causal",
                        verification_rule=(
                            "part_number_recorded_on_linked_recall_preserving_anomalies"
                        ),
                        is_causal=False,
                        human_reviewed=False,
                        evidence_excerpt=part.part_number_raw,
                        provenance_id=prov.id,
                        counts=counts,
                    )

    # 5. Candidate / Verified Suppliers -> QualityRecord / Component (strictly from SUPPLIED BY)
    suppliers = (
        db.execute(select(Supplier).where(Supplier.organization_id == organization_id))
        .scalars()
        .all()
    )
    for sup in suppliers:
        if sup.verification_status == "rejected":
            continue
        ver_status = (
            "human_confirmed" if sup.verification_status == "verified" else "candidate"
        )
        matched_qrs = [
            qr
            for qr, _ in qrs
            if (sup.source_record_key and qr.external_reference == sup.source_record_key)
            or (sup.provenance_id and qr.provenance_id == sup.provenance_id)
        ]
        for qr in matched_qrs:
            target_type = "quality_record"
            target_id = qr.id
            target_label = f"{qr.record_type}:{qr.external_reference or str(qr.id)[:8]}"
            if qr.component_id and qr.component_id in comps:
                target_type = "component"
                target_id = qr.component_id
                target_label = comps[qr.component_id].name
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="supplier",
                source_id=sup.id,
                source_label=sup.name,
                relationship_type="SUPPLIES",
                target_type=target_type,
                target_id=target_id,
                target_label=target_label,
                source_field="DESC_DEFECT / SUMMARY (SUPPLIED BY)",
                source_url_or_file=None,
                verification_status=ver_status,
                verification_rule=(
                    "explicit_supplied_by_phrase_requires_human_confirmation"
                    if ver_status == "candidate"
                    else "human_confirmed_supplied_by_citation"
                ),
                is_causal=False,
                human_reviewed=(sup.verification_status == "verified"),
                evidence_excerpt=sup.source_excerpt,
                provenance_id=sup.provenance_id,
                counts=counts,
            )

    # 6. 8D Hypotheses, Root Causes, CAPA Actions, Verifications, & Recurrence Events
    # Anchor internal 8D edges to immutable audit_event IDs when import provenance is absent
    audit_by_resource_event: dict[tuple[str, str], uuid.UUID] = {}
    audit_rows = db.execute(
        select(AuditEvent.id, AuditEvent.event_type, AuditEvent.details_json)
        .where(
            AuditEvent.organization_id == organization_id,
            AuditEvent.event_type.in_(
                [
                    "hypothesis.proposed",
                    "hypothesis.reviewed",
                    "action.created",
                    "action.verified",
                    "action.recurrence_observed",
                ]
            ),
        )
        .order_by(AuditEvent.created_at.desc())
    ).all()
    for ev_id, ev_type, details in audit_rows:
        d = details or {}
        key_id = (
            d.get("hypothesis_id")
            or d.get("verification_id")
            or d.get("recurrence_id")
            or d.get("action_id")
        )
        if key_id and (ev_type, str(key_id)) not in audit_by_resource_event:
            audit_by_resource_event[(ev_type, str(key_id))] = ev_id

    hyps = (
        db.execute(
            select(RootCauseHypothesis).where(
                RootCauseHypothesis.organization_id == organization_id
            )
        )
        .scalars()
        .all()
    )
    hyp_map = {h.id: h for h in hyps}
    for hyp in hyps:
        inv = inv_by_id.get(hyp.investigation_id)
        if not inv or hyp.status == "rejected":
            continue
        is_confirmed = hyp.status == "confirmed"
        audit_id = audit_by_resource_event.get(
            ("hypothesis.reviewed" if is_confirmed else "hypothesis.proposed", str(hyp.id))
        )
        trace_ref = (
            f"audit_event:{audit_id}"
            if audit_id
            else (
                f"document:{hyp.supporting_document_id}"
                if hyp.supporting_document_id
                else f"hypothesis:{hyp.id}"
            )
        )
        _upsert_edge(
            db,
            existing_by_triple,
            organization_id=organization_id,
            source_type="investigation",
            source_id=inv.id,
            source_label=inv.external_reference or inv.title,
            relationship_type="CONFIRMED_AS" if is_confirmed else "HAS_HYPOTHESIS",
            target_type="hypothesis",
            target_id=hyp.id,
            target_label=_excerpt(hyp.description, 80),
            source_field="root_cause_hypotheses",
            source_url_or_file=trace_ref,
            verification_status="human_confirmed" if is_confirmed else "candidate",
            verification_rule=(
                "quality_manager_confirmed_root_cause"
                if is_confirmed
                else "unconfirmed_engineer_hypothesis"
            ),
            is_causal=is_confirmed,
            human_reviewed=is_confirmed,
            reviewed_by=hyp.reviewer_id if is_confirmed else None,
            reviewed_at=hyp.reviewed_at if is_confirmed else None,
            review_notes=hyp.review_notes if is_confirmed else None,
            evidence_excerpt=_excerpt(hyp.evidence_summary or hyp.description),
            provenance_id=inv.provenance_id,
            counts=counts,
        )

    acts = (
        db.execute(
            select(CorrectiveAction).where(CorrectiveAction.organization_id == organization_id)
        )
        .scalars()
        .all()
    )
    act_map = {a.id: a for a in acts}
    for act in acts:
        if act.root_cause_id and act.root_cause_id in hyp_map:
            hyp = hyp_map[act.root_cause_id]
            act_audit_id = audit_by_resource_event.get(("action.created", str(act.id)))
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="corrective_action",
                source_id=act.id,
                source_label=f"{act.action_type}:{_excerpt(act.description, 60)}",
                relationship_type="ADDRESSES",
                target_type="hypothesis",
                target_id=hyp.id,
                target_label=_excerpt(hyp.description, 80),
                source_field="corrective_actions.root_cause_id",
                source_url_or_file=(
                    f"audit_event:{act_audit_id}" if act_audit_id else f"action:{act.id}"
                ),
                verification_status=(
                    "human_confirmed"
                    if act.implementation_status == "verified_effective"
                    else "structurally_linked_not_causal"
                ),
                verification_rule="internal_capa_linked_to_hypothesis",
                is_causal=False,
                human_reviewed=False,
                evidence_excerpt=_excerpt(act.description),
                provenance_id=None,
                counts=counts,
            )

    vers = (
        db.execute(select(Verification).where(Verification.organization_id == organization_id))
        .scalars()
        .all()
    )
    for ver in vers:
        act = act_map.get(ver.corrective_action_id)
        if not act:
            continue
        ver_audit_id = audit_by_resource_event.get(("action.verified", str(ver.id)))
        _upsert_edge(
            db,
            existing_by_triple,
            organization_id=organization_id,
            source_type="verification",
            source_id=ver.id,
            source_label=f"{ver.verification_status}:{ver.method}",
            relationship_type="VERIFIED_BY",
            target_type="corrective_action",
            target_id=act.id,
            target_label=_excerpt(act.description, 60),
            source_field="verifications",
            source_url_or_file=(
                f"audit_event:{ver_audit_id}" if ver_audit_id else f"verification:{ver.id}"
            ),
            verification_status="human_confirmed",
            verification_rule="quality_manager_effectiveness_verification",
            is_causal=False,
            human_reviewed=True,
            reviewed_by=ver.verified_by,
            reviewed_at=ver.verified_at,
            evidence_excerpt=_excerpt(ver.evidence_notes or ver.verification_result),
            provenance_id=None,
            counts=counts,
        )

    recs = (
        db.execute(
            select(RecurrenceEvent).where(RecurrenceEvent.organization_id == organization_id)
        )
        .scalars()
        .all()
    )
    for rec in recs:
        if rec.related_action_id and rec.related_action_id in act_map:
            act = act_map[rec.related_action_id]
            rec_audit_id = audit_by_resource_event.get(("action.recurrence_observed", str(rec.id)))
            _upsert_edge(
                db,
                existing_by_triple,
                organization_id=organization_id,
                source_type="recurrence_event",
                source_id=rec.id,
                source_label=f"Recurrence:{_excerpt(rec.evidence_excerpt, 50)}",
                relationship_type="RECURRED_AS",
                target_type="corrective_action",
                target_id=act.id,
                target_label=_excerpt(act.description, 60),
                source_field="recurrence_events",
                source_url_or_file=(
                    f"audit_event:{rec_audit_id}" if rec_audit_id else f"recurrence:{rec.id}"
                ),
                verification_status="human_confirmed",
                verification_rule="explicit_recurrence_evidence_after_corrective_action",
                is_causal=False,
                human_reviewed=True,
                reviewed_by=rec.recorded_by,
                reviewed_at=rec.observed_at,
                evidence_excerpt=_excerpt(rec.evidence_excerpt),
                provenance_id=None,
                counts=counts,
            )

    db.flush()
    edge_counts = dict(
        db.execute(
            select(GraphEdge.relationship_type, func.count(GraphEdge.id))
            .where(GraphEdge.organization_id == organization_id)
            .group_by(GraphEdge.relationship_type)
        ).all()
    )
    return GraphRebuildResponse(
        edges_created=counts["created"],
        edges_updated=counts["updated"],
        total_edges=sum(int(v) for v in edge_counts.values()),
        edge_counts_by_type={k: int(v) for k, v in edge_counts.items()},
    )


def _resolve_anchor_node(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
) -> GraphNodeResponse:
    if entity_type == "investigation":
        row = db.execute(
            select(Investigation).where(
                Investigation.id == entity_id,
                Investigation.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if row:
            return GraphNodeResponse(
                node_key=f"investigation:{row.id}",
                entity_type="investigation",
                entity_id=row.id,
                label=row.external_reference or row.title,
                subtitle=row.title,
                verification_status="verified",
                is_anchor=True,
                hop_distance=0,
                metadata={"stage": row.current_stage, "status": row.status},
            )
    elif entity_type == "recall_campaign":
        row = db.execute(
            select(RecallCampaign).where(
                RecallCampaign.id == entity_id,
                RecallCampaign.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if row:
            return GraphNodeResponse(
                node_key=f"recall_campaign:{row.id}",
                entity_type="recall_campaign",
                entity_id=row.id,
                label=row.campno,
                subtitle=_excerpt(row.defect_summary, 90),
                verification_status="official_source_document_link",
                is_anchor=True,
                hop_distance=0,
                metadata={"date_range_warning": row.date_range_warning},
            )
    elif entity_type == "supplier":
        row = db.execute(
            select(Supplier).where(
                Supplier.id == entity_id,
                Supplier.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if row:
            return GraphNodeResponse(
                node_key=f"supplier:{row.id}",
                entity_type="supplier",
                entity_id=row.id,
                label=row.name,
                subtitle=f"Supplier ({row.verification_status})",
                verification_status=(
                    "human_confirmed" if row.verification_status == "verified" else "candidate"
                ),
                is_anchor=True,
                hop_distance=0,
            )
    elif entity_type == "document":
        row = db.execute(
            select(Document).where(
                Document.id == entity_id,
                Document.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if row:
            return GraphNodeResponse(
                node_key=f"document:{row.id}",
                entity_type="document",
                entity_id=row.id,
                label=row.original_filename,
                subtitle=f"{row.document_type.upper()} document",
                verification_status="official_source_document_link",
                is_anchor=True,
                hop_distance=0,
            )
    elif entity_type in {
        "quality_record",
        "manufacturer",
        "component",
        "part",
        "recall_remedy",
        "hypothesis",
        "corrective_action",
        "verification",
        "recurrence_event",
    }:
        # Verify presence in graph_edges (tenant-scoped under RLS)
        edge_hit = db.execute(
            select(GraphEdge)
            .where(
                GraphEdge.organization_id == organization_id,
                (
                    (GraphEdge.source_type == entity_type) & (GraphEdge.source_id == entity_id)
                )
                | (
                    (GraphEdge.target_type == entity_type) & (GraphEdge.target_id == entity_id)
                ),
            )
            .limit(1)
        ).scalar_one_or_none()
        if edge_hit:
            lbl = (
                edge_hit.source_label
                if edge_hit.source_type == entity_type and edge_hit.source_id == entity_id
                else edge_hit.target_label
            )
            return GraphNodeResponse(
                node_key=f"{entity_type}:{entity_id}",
                entity_type=entity_type,
                entity_id=entity_id,
                label=lbl or f"{entity_type}:{str(entity_id)[:8]}",
                subtitle=entity_type,
                verification_status="structurally_linked_not_causal",
                is_anchor=True,
                hop_distance=0,
            )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Graph anchor {entity_type}:{entity_id} not found in organization",
    )


def get_graph_neighborhood(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    depth: int = 2,
    max_nodes: int = 40,
    relationship_types: list[str] | None = None,
    verification_statuses: list[str] | None = None,
    include_candidates: bool = True,
) -> GraphNeighborhoodResponse:
    """Execute bounded recursive CTE neighborhood expansion under FORCE RLS."""
    anchor = _resolve_anchor_node(
        db, organization_id=organization_id, entity_type=entity_type, entity_id=entity_id
    )

    filters_sql = ["ge.organization_id = :org_id"]
    params: dict[str, Any] = {
        "org_id": organization_id,
        "start_type": entity_type,
        "start_id": entity_id,
        "max_depth": depth,
        "max_edges": max_nodes * 3,
    }
    if relationship_types:
        filters_sql.append("ge.relationship_type = ANY(:rel_types)")
        params["rel_types"] = relationship_types
    if verification_statuses:
        filters_sql.append("ge.verification_status = ANY(:ver_statuses)")
        params["ver_statuses"] = verification_statuses
    elif not include_candidates:
        filters_sql.append("ge.verification_status != 'candidate'")

    where_clause = " AND ".join(filters_sql)
    cte_sql = text(
        f"""
        WITH RECURSIVE walk AS (
            SELECT
                ge.id AS edge_id,
                ge.source_type AS from_type,
                ge.source_id AS from_id,
                ge.target_type AS to_type,
                ge.target_id AS to_id,
                CASE
                    WHEN ge.source_type = :start_type AND ge.source_id = :start_id
                        THEN ge.target_type
                    ELSE ge.source_type
                END AS next_type,
                CASE
                    WHEN ge.source_type = :start_type AND ge.source_id = :start_id
                        THEN ge.target_id
                    ELSE ge.source_id
                END AS next_id,
                1 AS hop,
                ARRAY[
                    :start_type || ':' || CAST(:start_id AS text),
                    (CASE
                        WHEN ge.source_type = :start_type AND ge.source_id = :start_id
                            THEN ge.target_type || ':' || CAST(ge.target_id AS text)
                        ELSE ge.source_type || ':' || CAST(ge.source_id AS text)
                    END)
                ] AS visited
            FROM graph_edges ge
            WHERE {where_clause}
              AND (
                  (ge.source_type = :start_type AND ge.source_id = :start_id)
                  OR (ge.target_type = :start_type AND ge.target_id = :start_id)
              )
            UNION ALL
            SELECT
                ge.id AS edge_id,
                ge.source_type AS from_type,
                ge.source_id AS from_id,
                ge.target_type AS to_type,
                ge.target_id AS to_id,
                CASE
                    WHEN ge.source_type = w.next_type AND ge.source_id = w.next_id
                        THEN ge.target_type
                    ELSE ge.source_type
                END AS next_type,
                CASE
                    WHEN ge.source_type = w.next_type AND ge.source_id = w.next_id
                        THEN ge.target_id
                    ELSE ge.source_id
                END AS next_id,
                w.hop + 1 AS hop,
                w.visited || (
                    CASE
                        WHEN ge.source_type = w.next_type AND ge.source_id = w.next_id
                            THEN ge.target_type || ':' || CAST(ge.target_id AS text)
                        ELSE ge.source_type || ':' || CAST(ge.source_id AS text)
                    END
                ) AS visited
            FROM graph_edges ge
            JOIN walk w
              ON (
                  (ge.source_type = w.next_type AND ge.source_id = w.next_id)
                  OR (ge.target_type = w.next_type AND ge.target_id = w.next_id)
              )
            WHERE {where_clause}
              AND w.hop < :max_depth
              AND NOT (
                  (CASE
                      WHEN ge.source_type = w.next_type AND ge.source_id = w.next_id
                          THEN ge.target_type || ':' || CAST(ge.target_id AS text)
                      ELSE ge.source_type || ':' || CAST(ge.source_id AS text)
                  END) = ANY(w.visited)
              )
        )
        SELECT DISTINCT ON (edge_id) edge_id, next_type, next_id, hop
        FROM walk
        ORDER BY edge_id, hop ASC
        LIMIT :max_edges
        """
    )

    cte_rows = db.execute(cte_sql, params).all()
    if not cte_rows:
        return GraphNeighborhoodResponse(
            anchor=anchor,
            depth=depth,
            max_nodes=max_nodes,
            truncated=False,
            nodes=[anchor],
            edges=[],
            edge_counts_by_type={},
        )

    edge_ids = [r[0] for r in cte_rows]
    hop_by_node: dict[str, int] = {anchor.node_key: 0}
    for _, next_type, next_id, hop in cte_rows:
        nk = f"{next_type}:{next_id}"
        if nk not in hop_by_node or int(hop) < hop_by_node[nk]:
            hop_by_node[nk] = int(hop)

    edges_orm = (
        db.execute(
            select(GraphEdge)
            .where(GraphEdge.organization_id == organization_id, GraphEdge.id.in_(edge_ids))
            .order_by(GraphEdge.relationship_type.asc(), GraphEdge.created_at.asc())
        )
        .scalars()
        .all()
    )

    nodes_map: dict[str, GraphNodeResponse] = {anchor.node_key: anchor}
    selected_edges: list[GraphEdgeResponse] = []
    truncated = False

    def _register_node(
        n_type: str,
        n_id: uuid.UUID,
        label: str | None,
        ver_status: str,
    ) -> bool:
        nonlocal truncated
        nk = f"{n_type}:{n_id}"
        if nk in nodes_map:
            return True
        if len(nodes_map) >= max_nodes:
            truncated = True
            return False
        nodes_map[nk] = GraphNodeResponse(
            node_key=nk,
            entity_type=n_type,
            entity_id=n_id,
            label=label or f"{n_type}:{str(n_id)[:8]}",
            subtitle=n_type,
            verification_status=ver_status,
            is_anchor=False,
            hop_distance=hop_by_node.get(nk, 1),
        )
        return True

    # Order edges by min endpoint hop so 1-hop evidence fills node budget before 2-hop leaves
    edges_sorted = sorted(
        edges_orm,
        key=lambda e: (
            min(
                hop_by_node.get(f"{e.source_type}:{e.source_id}", 99),
                hop_by_node.get(f"{e.target_type}:{e.target_id}", 99),
            ),
            e.relationship_type,
        ),
    )

    counts_by_type: dict[str, int] = {}
    for edge in edges_sorted:
        ok_src = _register_node(
            edge.source_type, edge.source_id, edge.source_label, edge.verification_status
        )
        ok_tgt = _register_node(
            edge.target_type, edge.target_id, edge.target_label, edge.verification_status
        )
        if not (ok_src and ok_tgt):
            continue
        selected_edges.append(GraphEdgeResponse.model_validate(edge, from_attributes=True))
        counts_by_type[edge.relationship_type] = counts_by_type.get(edge.relationship_type, 0) + 1

    return GraphNeighborhoodResponse(
        anchor=anchor,
        depth=depth,
        max_nodes=max_nodes,
        truncated=truncated,
        nodes=list(nodes_map.values()),
        edges=selected_edges,
        edge_counts_by_type=counts_by_type,
    )


def list_graph_anchors(
    db: Session,
    *,
    organization_id: uuid.UUID,
) -> GraphAnchorsResponse:
    """List discoverable starting anchors and edge summary counts for Screen 13."""
    edge_counts = {
        k: int(v)
        for k, v in db.execute(
            select(GraphEdge.relationship_type, func.count(GraphEdge.id))
            .where(GraphEdge.organization_id == organization_id)
            .group_by(GraphEdge.relationship_type)
        ).all()
    }

    anchors: list[GraphAnchorSummary] = []
    for inv in (
        db.execute(
            select(Investigation)
            .where(Investigation.organization_id == organization_id)
            .order_by(Investigation.source_type.asc(), Investigation.external_reference.asc())
            .limit(25)
        )
        .scalars()
        .all()
    ):
        anchors.append(
            GraphAnchorSummary(
                entity_type="investigation",
                entity_id=inv.id,
                label=inv.external_reference or inv.title,
                subtitle=inv.title,
                verification_status="verified",
            )
        )

    for camp in (
        db.execute(
            select(RecallCampaign)
            .where(RecallCampaign.organization_id == organization_id)
            .order_by(RecallCampaign.campno.asc())
            .limit(25)
        )
        .scalars()
        .all()
    ):
        anchors.append(
            GraphAnchorSummary(
                entity_type="recall_campaign",
                entity_id=camp.id,
                label=camp.campno,
                subtitle=_excerpt(camp.defect_summary, 70),
                verification_status="official_source_document_link",
            )
        )

    for sup in (
        db.execute(
            select(Supplier)
            .where(
                Supplier.organization_id == organization_id,
                Supplier.verification_status != "rejected",
            )
            .order_by(Supplier.name.asc())
            .limit(20)
        )
        .scalars()
        .all()
    ):
        anchors.append(
            GraphAnchorSummary(
                entity_type="supplier",
                entity_id=sup.id,
                label=sup.name,
                subtitle=f"Supplier ({sup.verification_status})",
                verification_status=(
                    "human_confirmed" if sup.verification_status == "verified" else "candidate"
                ),
            )
        )

    return GraphAnchorsResponse(
        total_edges=sum(edge_counts.values()),
        edge_counts_by_type=edge_counts,
        anchors=anchors,
    )


def confirm_graph_edge(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    edge_id: uuid.UUID,
    payload: ConfirmGraphEdgeRequest,
) -> GraphEdgeResponse:
    edge = db.execute(
        select(GraphEdge).where(
            GraphEdge.id == edge_id,
            GraphEdge.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if edge is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Graph edge not found",
        )
    if edge.relationship_type in {"HAS_HYPOTHESIS", "CONFIRMED_AS"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Root-cause hypotheses can only be confirmed by a Quality Manager "
                "via the 8D hypothesis approval endpoint"
            ),
        )
    if edge.verification_status != "candidate":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only candidate graph edges can be confirmed or rejected",
        )

    edge.verification_status = payload.decision
    edge.human_reviewed = True
    edge.reviewed_by = actor_id
    edge.reviewed_at = datetime.now(UTC)
    edge.review_notes = payload.review_notes
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_id=actor_id,
        event_type="graph_edge.reviewed",
        resource_type="graph_edge",
        resource_id=str(edge.id),
        details={
            "relationship_type": edge.relationship_type,
            "decision": payload.decision,
            "source_label": edge.source_label,
            "target_label": edge.target_label,
        },
    )
    return GraphEdgeResponse.model_validate(edge, from_attributes=True)
