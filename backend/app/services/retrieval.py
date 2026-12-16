"""Milestone 6 Hybrid Retrieval, Indexing, RRF Fusion, Graph Expansion, & Reranking."""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_page import DocumentPage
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
from app.models.investigation import Investigation
from app.models.retrieval import DocumentChunk, DocumentEmbedding, EvidenceItem
from app.schemas.retrieval import (
    IndexCorpusResponse,
    SearchFilters,
    SearchGraphPath,
    SearchMode,
    SearchResponse,
    SearchResultItem,
)
from app.services.providers import (
    get_embedding_provider,
    get_reranker_provider,
)

logger = logging.getLogger("sqip.retrieval")

TOKEN_WORD_RE = re.compile(r"[A-Za-z0-9]{2,}")
IDENTIFIER_RE = re.compile(
    r"\b(?:\d{2}[EFVCT]-?\d{3}(?:000)?|PE\d{5}|RQ\d{5}|EA\d{5}|AQ\d{5}|[A-Z0-9]{3,}-[A-Z0-9-]{2,})\b",
    re.IGNORECASE,
)


def _chunk_text(
    text_val: str, max_chars: int = 900, overlap: int = 150
) -> list[tuple[int, int, str]]:
    clean = " ".join(text_val.split())
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [(0, len(clean), clean)]
    chunks: list[tuple[int, int, str]] = []
    start = 0
    step = max(100, max_chars - overlap)
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        chunks.append((start, end, clean[start:end]))
        if end >= len(clean):
            break
        start += step
    return chunks


def _build_or_tsquery(query: str) -> str:
    tokens = [t.lower() for t in TOKEN_WORD_RE.findall(query) if len(t) >= 2]
    # Preserve unique terms without raw tsquery syntax characters
    seen: list[str] = []
    for t in tokens:
        safe = re.sub(r"[^a-z0-9]", "", t)
        if safe and safe not in seen:
            seen.append(safe)
    return " | ".join(seen[:24])


def index_organization_corpus(
    db: Session,
    *,
    organization_id: uuid.UUID,
    embedding_provider_override: str | None = None,
) -> IndexCorpusResponse:
    """Idempotently materialize EvidenceItems, DocumentChunks, and pgvector embeddings."""
    provider = get_embedding_provider(embedding_provider_override)
    existing_items = (
        db.execute(select(EvidenceItem).where(EvidenceItem.organization_id == organization_id))
        .scalars()
        .all()
    )
    by_source = {(e.source_type, e.source_id): e for e in existing_items}
    next_num = (
        max(
            (int(e.evidence_code.split("-")[1]) for e in existing_items if "-" in e.evidence_code),
            default=0,
        )
        + 1
    )

    created_items = 0
    updated_items = 0
    dirty_items: list[EvidenceItem] = []

    def _upsert_item(
        *,
        source_type: str,
        source_id: uuid.UUID,
        content: str,
        external_reference: str | None = None,
        campno: str | None = None,
        manufacturer_name: str | None = None,
        part_number: str | None = None,
        component_name: str | None = None,
        incident_date: Any = None,
        document_id: uuid.UUID | None = None,
        page_number: int | None = None,
        source_row: int | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> None:
        nonlocal next_num, created_items, updated_items
        clean_content = content.strip()
        if not clean_content:
            return
        key = (source_type, source_id)
        item = by_source.get(key)
        meta = metadata_json or {}
        if item is None:
            code = f"EV-{next_num:04d}"
            next_num += 1
            item = EvidenceItem(
                organization_id=organization_id,
                evidence_code=code,
                source_type=source_type,
                source_id=source_id,
                document_id=document_id,
                page_number=page_number,
                source_row=source_row,
                external_reference=external_reference[:120] if external_reference else None,
                campno=campno[:64] if campno else None,
                manufacturer_name=manufacturer_name[:255] if manufacturer_name else None,
                part_number=part_number[:255] if part_number else None,
                component_name=component_name[:255] if component_name else None,
                incident_date=incident_date,
                content=clean_content,
                metadata_json=meta,
            )
            db.add(item)
            by_source[key] = item
            dirty_items.append(item)
            created_items += 1
            return

        changed = False
        for attr, val in (
            ("external_reference", external_reference[:120] if external_reference else None),
            ("campno", campno[:64] if campno else None),
            ("manufacturer_name", manufacturer_name[:255] if manufacturer_name else None),
            ("part_number", part_number[:255] if part_number else None),
            ("component_name", component_name[:255] if component_name else None),
            ("content", clean_content),
        ):
            if getattr(item, attr) != val:
                setattr(item, attr, val)
                changed = True
        if changed:
            dirty_items.append(item)
            updated_items += 1

    # 1. Investigations
    invs = (
        db.execute(
            select(Investigation, RecallCampaign.campno)
            .outerjoin(RecallCampaign, Investigation.recall_campaign_id == RecallCampaign.id)
            .where(Investigation.organization_id == organization_id)
        )
        .all()
    )
    for inv, camp_code in invs:
        txt = " | ".join(
            p
            for p in (
                f"Investigation {inv.external_reference or inv.id}",
                inv.title,
                f"Campaign {camp_code}" if camp_code else None,
                inv.problem_description or inv.summary,
            )
            if p
        )
        _upsert_item(
            source_type="investigation",
            source_id=inv.id,
            content=txt,
            external_reference=inv.external_reference,
            campno=camp_code,
            incident_date=inv.opened_date,
            metadata_json={"source_type": inv.source_type, "stage": inv.current_stage},
        )

    # 2. Recall Campaigns + Recall Remedies
    rems_by_camp = {
        r.recall_campaign_id: r.remedy_summary
        for r in db.execute(
            select(RecallRemedy).where(RecallRemedy.organization_id == organization_id)
        )
        .scalars()
        .all()
    }
    camps = (
        db.execute(
            select(RecallCampaign, Manufacturer.name)
            .outerjoin(Manufacturer, RecallCampaign.manufacturer_id == Manufacturer.id)
            .where(RecallCampaign.organization_id == organization_id)
        )
        .all()
    )
    for camp, mfr_name in camps:
        rem = rems_by_camp.get(camp.id)
        txt = " | ".join(
            p
            for p in (
                f"Recall Campaign {camp.campno}",
                f"Manufacturer {mfr_name}" if mfr_name else None,
                camp.defect_summary,
                camp.consequence_summary,
                f"Recall Remedy: {rem}" if rem else None,
                camp.notes,
            )
            if p
        )
        _upsert_item(
            source_type="recall_campaign",
            source_id=camp.id,
            content=txt,
            external_reference=camp.campno,
            campno=camp.campno,
            manufacturer_name=mfr_name,
            incident_date=camp.report_received_date,
            metadata_json={"date_range_warning": camp.date_range_warning},
        )

    # 3. Quality Records (incidents / recalls / nhtsa_investigation tuples / complaints)
    qrs = (
        db.execute(
            select(
                QualityRecord,
                Manufacturer.name,
                Component.name,
                Part.part_number_raw,
                RecallCampaign.campno,
                SourceProvenance.source_row,
            )
            .join(SourceProvenance, QualityRecord.provenance_id == SourceProvenance.id)
            .outerjoin(Manufacturer, QualityRecord.manufacturer_id == Manufacturer.id)
            .outerjoin(Component, QualityRecord.component_id == Component.id)
            .outerjoin(Part, QualityRecord.part_id == Part.id)
            .outerjoin(RecallCampaign, QualityRecord.recall_campaign_id == RecallCampaign.id)
            .where(QualityRecord.organization_id == organization_id)
        )
        .all()
    )
    for qr, mfr_name, comp_name, part_num, camp_code, src_row in qrs:
        txt = " | ".join(
            p
            for p in (
                f"{qr.record_type} {qr.external_reference or ''}".strip(),
                f"Campaign {camp_code}" if camp_code else None,
                f"Manufacturer {mfr_name}" if mfr_name else None,
                f"Component {comp_name}" if comp_name else None,
                f"Part {part_num}" if part_num else None,
                qr.defect_description,
                (
                    f"Human Annotation: {qr.corrected_description}"
                    if qr.corrected_description
                    else None
                ),
            )
            if p
        )
        _upsert_item(
            source_type="quality_record",
            source_id=qr.id,
            content=txt,
            external_reference=qr.external_reference,
            campno=camp_code,
            manufacturer_name=mfr_name,
            part_number=part_num,
            component_name=comp_name,
            incident_date=qr.incident_date,
            source_row=src_row,
            metadata_json={"record_type": qr.record_type, "date_status": qr.date_status},
        )

    # 4. Extracted PDF / DOCX Document Pages
    pages = (
        db.execute(
            select(DocumentPage, Document)
            .join(Document, DocumentPage.document_id == Document.id)
            .where(
                DocumentPage.organization_id == organization_id,
                DocumentPage.char_count > 0,
            )
        )
        .all()
    )
    camp_match_re = re.compile(r"\b(\d{2}[EFVCT]\d{3}(?:000)?)\b", re.IGNORECASE)
    for page, doc in pages:
        m_camp = camp_match_re.search(doc.original_filename)
        inferred_camp = m_camp.group(1).upper() if m_camp else None
        if inferred_camp and len(inferred_camp) == 6:
            inferred_camp = f"{inferred_camp}000"
        _upsert_item(
            source_type="document_page",
            source_id=page.id,
            content=f"{doc.original_filename} (Page {page.page_number}) | {page.extracted_text}",
            external_reference=doc.original_filename,
            campno=inferred_camp,
            document_id=doc.id,
            page_number=page.page_number,
            metadata_json={"filename": doc.original_filename, "sha256": doc.sha256},
        )

    db.flush()

    # Chunk any new or updated items cleanly
    existing_chunks = (
        db.execute(select(DocumentChunk).where(DocumentChunk.organization_id == organization_id))
        .scalars()
        .all()
    )
    chunks_by_item: dict[uuid.UUID, list[DocumentChunk]] = {}
    for ch in existing_chunks:
        chunks_by_item.setdefault(ch.evidence_item_id, []).append(ch)

    chunks_created = 0
    for item in by_source.values():
        if item.id in chunks_by_item and item not in dirty_items:
            continue
        if item.id in chunks_by_item:
            for old_ch in chunks_by_item[item.id]:
                db.delete(old_ch)
            db.flush()
            chunks_by_item[item.id] = []
        for idx, (c_start, c_end, c_txt) in enumerate(_chunk_text(item.content)):
            ch = DocumentChunk(
                organization_id=organization_id,
                evidence_item_id=item.id,
                chunk_index=idx,
                chunk_text=c_txt,
                token_count=len(c_txt.split()),
                char_start=c_start,
                char_end=c_end,
            )
            db.add(ch)
            chunks_by_item.setdefault(item.id, []).append(ch)
            chunks_created += 1

    db.flush()

    # Embed any chunks lacking an embedding for provider.model_name
    existing_emb_chunk_ids = set(
        db.execute(
            select(DocumentEmbedding.chunk_id).where(
                DocumentEmbedding.organization_id == organization_id,
                DocumentEmbedding.model_name == provider.model_name,
            )
        )
        .scalars()
        .all()
    )
    all_chunks = (
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.organization_id == organization_id)
            .order_by(DocumentChunk.evidence_item_id.asc(), DocumentChunk.chunk_index.asc())
        )
        .scalars()
        .all()
    )
    missing_chunks = [c for c in all_chunks if c.id not in existing_emb_chunk_ids]

    embeddings_created = 0
    if missing_chunks:
        texts = [c.chunk_text for c in missing_chunks]
        vectors = provider.embed_passages(texts)
        for ch, vec in zip(missing_chunks, vectors, strict=True):
            db.add(
                DocumentEmbedding(
                    organization_id=organization_id,
                    chunk_id=ch.id,
                    model_name=provider.model_name,
                    embedding=vec,
                )
            )
            embeddings_created += 1
        db.flush()

    return IndexCorpusResponse(
        evidence_items_created=created_items,
        evidence_items_updated=updated_items,
        chunks_created=chunks_created,
        embeddings_created=embeddings_created,
        embedding_model=provider.model_name,
        total_evidence_items=len(by_source),
        total_chunks=len(all_chunks),
        total_embeddings=len(existing_emb_chunk_ids) + embeddings_created,
    )


def _filter_sql_clauses(filters: SearchFilters, params: dict[str, Any]) -> str:
    clauses = ["ei.organization_id = :org_id"]
    if filters.manufacturer:
        clauses.append("ei.manufacturer_name ILIKE :f_mfr")
        params["f_mfr"] = f"%{filters.manufacturer.strip()}%"
    if filters.part_number:
        clauses.append("ei.part_number ILIKE :f_part")
        params["f_part"] = f"%{filters.part_number.strip()}%"
    if filters.campno:
        clauses.append("ei.campno ILIKE :f_camp")
        params["f_camp"] = f"%{filters.campno.strip()}%"
    if filters.source_type:
        clauses.append("ei.source_type = :f_stype")
        params["f_stype"] = filters.source_type.strip()
    if filters.date_from:
        clauses.append("ei.incident_date >= :f_dfrom")
        params["f_dfrom"] = filters.date_from
    if filters.date_to:
        clauses.append("ei.incident_date <= :f_dto")
        params["f_dto"] = filters.date_to
    return " AND ".join(clauses)


def _exact_candidates(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    filters: SearchFilters,
    limit: int = 40,
) -> dict[uuid.UUID, float]:
    ids = [m.group(0).upper().replace("-", "") for m in IDENTIFIER_RE.finditer(query)]
    raw_tokens = [m.group(0).upper() for m in IDENTIFIER_RE.finditer(query)]
    q_trim = query.strip()

    params: dict[str, Any] = {"org_id": organization_id, "limit": limit}
    where_base = _filter_sql_clauses(filters, params)

    patterns = list(dict.fromkeys(raw_tokens + ids))
    if not patterns:
        # Still check numeric record IDs (>= 5 digits) or short explicit filter queries
        num_tokens = re.findall(r"\b\d{5,9}\b", q_trim)
        patterns = num_tokens

    has_filters = any(
        [
            filters.manufacturer,
            filters.part_number,
            filters.campno,
            filters.source_type,
            filters.date_from,
            filters.date_to,
        ]
    )
    if not patterns and not has_filters:
        # Allow short exact query string match against metadata fields
        if len(q_trim) <= 40:
            params["q_exact"] = q_trim
            params["q_like"] = f"%{q_trim}%"
            sql = text(
                f"""
                SELECT ei.id,
                    CASE
                        WHEN UPPER(COALESCE(ei.external_reference, '')) = UPPER(:q_exact)
                          OR UPPER(COALESCE(ei.campno, '')) = UPPER(:q_exact) THEN 1.0
                        WHEN COALESCE(ei.part_number, '') ILIKE :q_like THEN 0.9
                        WHEN COALESCE(ei.manufacturer_name, '') ILIKE :q_like
                          OR COALESCE(ei.component_name, '') ILIKE :q_like THEN 0.75
                        ELSE 0.0
                    END AS exact_score
                FROM evidence_items ei
                WHERE {where_base}
                  AND (
                      UPPER(COALESCE(ei.external_reference, '')) = UPPER(:q_exact)
                      OR UPPER(COALESCE(ei.campno, '')) = UPPER(:q_exact)
                      OR COALESCE(ei.part_number, '') ILIKE :q_like
                      OR COALESCE(ei.manufacturer_name, '') ILIKE :q_like
                      OR COALESCE(ei.component_name, '') ILIKE :q_like
                  )
                ORDER BY exact_score DESC,
                    CASE ei.source_type
                        WHEN 'investigation' THEN 0
                        WHEN 'recall_campaign' THEN 1
                        WHEN 'document_page' THEN 2
                        ELSE 3
                    END ASC,
                    ei.evidence_code ASC
                LIMIT :limit
                """
            )
            return {r[0]: float(r[1]) for r in db.execute(sql, params).all()}
        return {}

    if not patterns and has_filters:
        sql = text(
            f"""
            SELECT ei.id, 0.8::float AS exact_score
            FROM evidence_items ei
            WHERE {where_base}
            ORDER BY ei.incident_date DESC NULLS LAST, ei.evidence_code ASC
            LIMIT :limit
            """
        )
        return {r[0]: float(r[1]) for r in db.execute(sql, params).all()}

    params["exact_vals"] = patterns
    like_clauses: list[str] = []
    for idx, pat in enumerate(patterns[:6]):
        pname = f"pat_{idx}"
        params[pname] = f"%{pat}%"
        like_clauses.append(
            f"(COALESCE(ei.external_reference, '') ILIKE :{pname} "
            f"OR COALESCE(ei.campno, '') ILIKE :{pname} "
            f"OR COALESCE(ei.part_number, '') ILIKE :{pname} "
            f"OR ei.content ILIKE :{pname})"
        )
    match_expr = " OR ".join(like_clauses)
    sql = text(
        f"""
        SELECT ei.id,
            CASE
                WHEN UPPER(COALESCE(ei.external_reference, '')) = ANY(:exact_vals)
                  OR UPPER(COALESCE(ei.campno, '')) = ANY(:exact_vals) THEN 1.0
                WHEN UPPER(REPLACE(COALESCE(ei.part_number, ''), '-', '')) = ANY(:exact_vals)
                  OR UPPER(COALESCE(ei.part_number, '')) = ANY(:exact_vals) THEN 0.95
                ELSE 0.8
            END AS exact_score
        FROM evidence_items ei
        WHERE {where_base} AND ({match_expr})
        ORDER BY exact_score DESC,
            CASE ei.source_type
                WHEN 'investigation' THEN 0
                WHEN 'recall_campaign' THEN 1
                WHEN 'document_page' THEN 2
                ELSE 3
            END ASC,
            ei.evidence_code ASC
        LIMIT :limit
        """
    )
    return {r[0]: float(r[1]) for r in db.execute(sql, params).all()}


def _keyword_candidates(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    filters: SearchFilters,
    limit: int = 40,
) -> dict[uuid.UUID, float]:
    or_query = _build_or_tsquery(query)
    if not or_query:
        return {}
    params: dict[str, Any] = {
        "org_id": organization_id,
        "or_q": or_query,
        "phrase_q": query.strip(),
        "limit": limit,
    }
    where_base = _filter_sql_clauses(filters, params)
    sql = text(
        f"""
        SELECT ei.id,
            (
                ts_rank_cd(ei.tsv, to_tsquery('english', :or_q))
                + 0.5 * ts_rank_cd(ei.tsv, phraseto_tsquery('english', :phrase_q))
            ) AS kw_score
        FROM evidence_items ei
        WHERE {where_base}
          AND ei.tsv @@ to_tsquery('english', :or_q)
        ORDER BY kw_score DESC, ei.evidence_code ASC
        LIMIT :limit
        """
    )
    return {r[0]: float(r[1]) for r in db.execute(sql, params).all()}


def _dense_candidates(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    filters: SearchFilters,
    embedding_provider_override: str | None = None,
    limit: int = 40,
) -> tuple[dict[uuid.UUID, float], str]:
    provider = get_embedding_provider(embedding_provider_override)
    q_vec = provider.embed_query(query)
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in q_vec) + "]"

    params: dict[str, Any] = {
        "org_id": organization_id,
        "model_name": provider.model_name,
        "q_vec": vec_literal,
        "limit": limit,
    }
    where_base = _filter_sql_clauses(filters, params)
    sql = text(
        f"""
        SELECT ei.id,
               MAX(1.0 - (de.embedding <=> CAST(:q_vec AS vector))) AS cos_sim
        FROM document_embeddings de
        JOIN document_chunks dc ON de.chunk_id = dc.id
        JOIN evidence_items ei ON dc.evidence_item_id = ei.id
        WHERE {where_base}
          AND de.model_name = :model_name
        GROUP BY ei.id
        ORDER BY cos_sim DESC
        LIMIT :limit
        """
    )
    rows = db.execute(sql, params).all()
    return {r[0]: float(r[1]) for r in rows}, provider.model_name


def _expand_via_graph(
    db: Session,
    *,
    organization_id: uuid.UUID,
    seed_items: list[EvidenceItem],
    base_scores: dict[uuid.UUID, float],
    max_expanded: int = 15,
) -> tuple[dict[uuid.UUID, float], dict[uuid.UUID, list[SearchGraphPath]]]:
    """Expand top hybrid hits 1-2 hops over verified/structural graph_edges."""
    if not seed_items:
        return {}, {}

    allowed_rels = (
        "INVESTIGATION_HAS_CAMPAIGN",
        "SUPERSEDES",
        "RELATED_TO",
        "SUPPORTED_BY",
        "HAS_RECALL_REMEDY",
        "CONFIRMED_AS",
    )

    seed_pairs: list[tuple[str, uuid.UUID, uuid.UUID]] = []
    for item in seed_items[:8]:
        if item.source_type in {"investigation", "recall_campaign", "quality_record"}:
            seed_pairs.append((item.source_type, item.source_id, item.id))

    if not seed_pairs:
        return {}, {}

    edges = (
        db.execute(
            select(GraphEdge).where(
                GraphEdge.organization_id == organization_id,
                GraphEdge.relationship_type.in_(allowed_rels),
                GraphEdge.verification_status != "rejected",
            )
        )
        .scalars()
        .all()
    )

    adj: dict[tuple[str, uuid.UUID], list[GraphEdge]] = {}
    for e in edges:
        adj.setdefault((e.source_type, e.source_id), []).append(e)
        adj.setdefault((e.target_type, e.target_id), []).append(e)

    # Load document page -> EvidenceItem map and source -> EvidenceItem map
    all_items = (
        db.execute(select(EvidenceItem).where(EvidenceItem.organization_id == organization_id))
        .scalars()
        .all()
    )
    item_by_source = {(it.source_type, it.source_id): it for it in all_items}
    items_by_doc: dict[uuid.UUID, list[EvidenceItem]] = {}
    for it in all_items:
        if it.document_id:
            items_by_doc.setdefault(it.document_id, []).append(it)

    expanded_scores: dict[uuid.UUID, float] = {}
    paths_by_item: dict[uuid.UUID, list[SearchGraphPath]] = {}

    for s_type, s_id, seed_item_id in seed_pairs:
        seed_score = base_scores.get(seed_item_id, 0.02)
        first_hop = adj.get((s_type, s_id), [])
        frontier: list[tuple[str, uuid.UUID, GraphEdge]] = []
        for edge in first_hop:
            n_type, n_id = (
                (edge.target_type, edge.target_id)
                if (edge.source_type, edge.source_id) == (s_type, s_id)
                else (edge.source_type, edge.source_id)
            )
            frontier.append((n_type, n_id, edge))
            # Allow 2nd hop traversal from recall_campaign -> SUPPORTED_BY / SUPERSEDES
            if n_type == "recall_campaign":
                for edge2 in adj.get((n_type, n_id), []):
                    n2_type, n2_id = (
                        (edge2.target_type, edge2.target_id)
                        if (edge2.source_type, edge2.source_id) == (n_type, n_id)
                        else (edge2.source_type, edge2.source_id)
                    )
                    if (n2_type, n2_id) != (s_type, s_id):
                        frontier.append((n2_type, n2_id, edge2))

        for target_type, target_id, edge in frontier:
            path_obj = SearchGraphPath(
                source_label=edge.source_label,
                relationship_type=edge.relationship_type,
                target_label=edge.target_label,
                verification_status=edge.verification_status,
                is_causal=edge.is_causal,
                evidence_excerpt=edge.evidence_excerpt,
            )
            matched_targets: list[EvidenceItem] = []
            if target_type == "document":
                matched_targets.extend(items_by_doc.get(target_id, [])[:2])
            else:
                it = item_by_source.get((target_type, target_id))
                if it:
                    matched_targets.append(it)

            for m_item in matched_targets:
                paths_by_item.setdefault(m_item.id, [])
                if path_obj not in paths_by_item[m_item.id]:
                    paths_by_item[m_item.id].append(path_obj)
                if m_item.id not in base_scores:
                    boost = seed_score * (0.90 if edge.relationship_type == "SUPERSEDES" else 0.78)
                    if boost > expanded_scores.get(m_item.id, 0.0):
                        expanded_scores[m_item.id] = boost

    # Cap expanded nodes cleanly
    if len(expanded_scores) > max_expanded:
        top_exp = sorted(expanded_scores.items(), key=lambda kv: kv[1], reverse=True)[:max_expanded]
        expanded_scores = dict(top_exp)
    return expanded_scores, paths_by_item


def search_organization_evidence(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    mode: SearchMode = "hybrid_graph_rerank",
    top_k: int = 10,
    filters: SearchFilters | None = None,
    include_graph_paths: bool = True,
    embedding_provider_override: str | None = None,
    reranker_provider_override: str | None = None,
) -> SearchResponse:
    """Execute tenant-scoped search across E1-E6 modes cleanly inside RLS."""
    t0 = time.perf_counter()
    flt = filters or SearchFilters()

    exact_scores: dict[uuid.UUID, float] = {}
    kw_scores: dict[uuid.UUID, float] = {}
    dense_scores: dict[uuid.UUID, float] = {}
    embed_model: str | None = None
    rerank_model: str | None = None

    if mode == "exact":
        exact_scores = _exact_candidates(
            db, organization_id=organization_id, query=query, filters=flt, limit=top_k
        )
        fused = dict(exact_scores)
    elif mode == "keyword":
        kw_scores = _keyword_candidates(
            db, organization_id=organization_id, query=query, filters=flt, limit=top_k
        )
        fused = dict(kw_scores)
    elif mode == "dense":
        dense_scores, embed_model = _dense_candidates(
            db,
            organization_id=organization_id,
            query=query,
            filters=flt,
            embedding_provider_override=embedding_provider_override,
            limit=top_k,
        )
        fused = dict(dense_scores)
    else:
        # Hybrid RRF (exact + keyword + dense)
        exact_scores = _exact_candidates(
            db, organization_id=organization_id, query=query, filters=flt, limit=40
        )
        kw_scores = _keyword_candidates(
            db, organization_id=organization_id, query=query, filters=flt, limit=40
        )
        dense_scores, embed_model = _dense_candidates(
            db,
            organization_id=organization_id,
            query=query,
            filters=flt,
            embedding_provider_override=embedding_provider_override,
            limit=40,
        )

        rrf_k = 60.0
        fused = {}
        for weight, ranked_map in (
            (1.4, exact_scores),
            (1.0, kw_scores),
            (1.0, dense_scores),
        ):
            ordered = sorted(ranked_map.items(), key=lambda kv: kv[1], reverse=True)
            for rank_idx, (eid, _) in enumerate(ordered, start=1):
                fused[eid] = fused.get(eid, 0.0) + (weight / (rrf_k + rank_idx))

    graph_paths_map: dict[uuid.UUID, list[SearchGraphPath]] = {}
    if mode in {"hybrid_graph", "hybrid_graph_rerank"} and fused:
        ranked_seed = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:8]
        top_seed_ids = [eid for eid, _ in ranked_seed]
        seed_items = (
            db.execute(
                select(EvidenceItem).where(
                    EvidenceItem.organization_id == organization_id,
                    EvidenceItem.id.in_(top_seed_ids),
                )
            )
            .scalars()
            .all()
        )
        seed_map = {it.id: it for it in seed_items}
        ordered_seeds = [seed_map[sid] for sid in top_seed_ids if sid in seed_map]
        exp_scores, graph_paths_map = _expand_via_graph(
            db,
            organization_id=organization_id,
            seed_items=ordered_seeds,
            base_scores=fused,
        )
        for eid, sc in exp_scores.items():
            fused[eid] = max(fused.get(eid, 0.0), sc)
    elif include_graph_paths and fused:
        # Attach connected graph_paths metadata passively when requested
        ranked_top = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        top_ids = [eid for eid, _ in ranked_top]
        top_items = (
            db.execute(
                select(EvidenceItem).where(
                    EvidenceItem.organization_id == organization_id,
                    EvidenceItem.id.in_(top_ids),
                )
            )
            .scalars()
            .all()
        )
        _, graph_paths_map = _expand_via_graph(
            db, organization_id=organization_id, seed_items=top_items, base_scores=fused
        )

    ranked_ids = [eid for eid, _ in sorted(fused.items(), key=lambda kv: kv[1], reverse=True)]
    fetch_cap = 40 if mode in {"hybrid", "hybrid_graph", "hybrid_graph_rerank"} else top_k
    candidate_ids = ranked_ids[:fetch_cap]

    if not candidate_ids:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        return SearchResponse(
            query=query,
            mode=mode,
            latency_ms=elapsed,
            embedding_model=embed_model,
            reranker_model=rerank_model,
            total_candidates_considered=0,
            results=[],
        )

    items_orm = (
        db.execute(
            select(EvidenceItem).where(
                EvidenceItem.organization_id == organization_id,
                EvidenceItem.id.in_(candidate_ids),
            )
        )
        .scalars()
        .all()
    )
    items_by_id = {it.id: it for it in items_orm}

    # Prevent duplicate FLAT_RCL/FLAT_INV quality_record trim rows of the same CAMPNO
    # from crowding out Investigations, RecallCampaigns, and graph-linked Part 573 PDFs.
    diverse_primary = candidate_ids
    overflow_dupes: list[uuid.UUID] = []
    if mode in {"hybrid", "hybrid_graph", "hybrid_graph_rerank"}:
        diverse_primary = []
        seen_qr_camp: set[str] = set()
        for eid in candidate_ids:
            it = items_by_id.get(eid)
            if not it:
                continue
            if it.source_type == "quality_record" and it.campno:
                if it.campno in seen_qr_camp:
                    overflow_dupes.append(eid)
                    continue
                seen_qr_camp.add(it.campno)
            diverse_primary.append(eid)
        candidate_ids = diverse_primary + overflow_dupes

    if mode == "hybrid_graph_rerank" and items_orm:
        rerank_pool = diverse_primary[:18] if diverse_primary else candidate_ids[:18]
        reranker = get_reranker_provider(reranker_provider_override)
        rerank_model = reranker.model_name
        pool_valid = [eid for eid in rerank_pool if eid in items_by_id]
        passages = [items_by_id[eid].content[:1400] for eid in pool_valid]
        raw_logits = reranker.score_pairs(query, passages)
        logit_by_id: dict[uuid.UUID, float] = {}
        if raw_logits:
            lo = min(raw_logits)
            hi = max(raw_logits)
            span = (hi - lo) if hi > lo else 1.0
            for eid, logit in zip(pool_valid, raw_logits, strict=True):
                logit_by_id[eid] = float(logit)
                norm_ce = (logit - lo) / span
                exact_bonus = 0.25 if eid in exact_scores else 0.0
                graph_bonus = 0.22 if eid in graph_paths_map else 0.0
                fused[eid] = round(0.65 * norm_ce + exact_bonus + graph_bonus + fused[eid], 6)
        ranked_ids = list(pool_valid)
        ranked_ids.sort(key=lambda eid: fused[eid], reverse=True)

        # Principled cross-encoder precision gate: drop unlinked low-relevance noise
        if rerank_model != "deterministic-overlap-v1" and logit_by_id:
            top_logit = max(logit_by_id.values())
            has_exact_or_graph = any(
                (eid in exact_scores or eid in graph_paths_map) for eid in ranked_ids
            )
            if top_logit < -6.0 and not has_exact_or_graph:
                ranked_ids = []
            else:
                pruned: list[uuid.UUID] = []
                for eid in ranked_ids:
                    lg = logit_by_id.get(eid, -99.0)
                    if eid in exact_scores:
                        pruned.append(eid)
                    elif eid in graph_paths_map:
                        if top_logit >= 7.0:
                            if lg >= 3.0 or (top_logit - lg) <= 5.5:
                                pruned.append(eid)
                        elif lg >= -7.5:
                            pruned.append(eid)
                    elif top_logit >= 7.0:
                        if lg >= 0.0 and ((top_logit - lg) <= 5.5 or lg >= 4.0):
                            pruned.append(eid)
                    elif top_logit >= 3.0:
                        if lg >= 0.0:
                            pruned.append(eid)
                    elif (top_logit - lg) <= 5.5:
                        pruned.append(eid)
                if not pruned and ranked_ids and top_logit >= -6.0:
                    pruned = [ranked_ids[0]]
                ranked_ids = pruned
    else:
        ranked_ids = [eid for eid in candidate_ids if eid in items_by_id]

    final_ids = ranked_ids[:top_k]
    results: list[SearchResultItem] = []
    for eid in final_ids:
        it = items_by_id.get(eid)
        if not it:
            continue
        signals: list[str] = []
        if eid in exact_scores:
            signals.append("exact")
        if eid in kw_scores:
            signals.append("keyword")
        if eid in dense_scores:
            signals.append("dense")
        if eid in graph_paths_map:
            signals.append("graph")
        if mode == "hybrid_graph_rerank":
            signals.append("reranked")

        snippet = it.content[:380] + ("..." if len(it.content) > 380 else "")
        results.append(
            SearchResultItem(
                evidence_item_id=it.id,
                evidence_code=it.evidence_code,
                source_type=it.source_type,
                source_id=it.source_id,
                document_id=it.document_id,
                page_number=it.page_number,
                source_row=it.source_row,
                external_reference=it.external_reference,
                campno=it.campno,
                manufacturer_name=it.manufacturer_name,
                part_number=it.part_number,
                component_name=it.component_name,
                incident_date=it.incident_date,
                score=round(fused[eid], 6),
                match_signals=signals,
                snippet=snippet,
                graph_paths=graph_paths_map.get(eid, [])[:5] if include_graph_paths else [],
                metadata=it.metadata_json or {},
            )
        )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    return SearchResponse(
        query=query,
        mode=mode,
        latency_ms=elapsed,
        embedding_model=embed_model,
        reranker_model=rerank_model,
        total_candidates_considered=len(fused),
        results=results,
    )
