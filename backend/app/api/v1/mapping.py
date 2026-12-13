"""Configurable schema mapping, suggestion, and versioned template endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.api.v1.uploads import _build_batch_detail
from app.core.security import Role
from app.db.session import get_db
from app.models.import_batch import ImportBatch
from app.models.mapping_template import MappingTemplate
from app.schemas.mapping import (
    CanonicalFieldDef,
    ConfirmBatchMappingRequest,
    ConfirmMappingResponse,
    MappingSuggestionsResponse,
    MappingTemplateResponse,
)
from app.services.mapping import (
    CANONICAL_FIELDS,
    confirm_batch_mapping,
    suggest_mappings_for_batch,
)

router = APIRouter(tags=["onboarding-mapping"])


@router.get("/mapping/canonical-fields", response_model=list[CanonicalFieldDef])
def list_canonical_fields(
    _ctx: Annotated[OrgContext, Depends(get_org_context)],
) -> list[CanonicalFieldDef]:
    return list(CANONICAL_FIELDS)


@router.get("/mapping-templates", response_model=list[MappingTemplateResponse])
def list_mapping_templates(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MappingTemplateResponse]:
    templates = (
        db.execute(
            select(MappingTemplate)
            .where(MappingTemplate.organization_id == ctx.organization.id)
            .order_by(MappingTemplate.name.asc(), MappingTemplate.version.desc())
        )
        .scalars()
        .all()
    )
    return [MappingTemplateResponse.model_validate(t, from_attributes=True) for t in templates]


@router.get(
    "/import-batches/{batch_id}/mapping-suggestions",
    response_model=MappingSuggestionsResponse,
)
def get_mapping_suggestions(
    batch_id: UUID,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    template_id: Annotated[UUID | None, Query()] = None,
) -> MappingSuggestionsResponse:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    return suggest_mappings_for_batch(db, batch=batch, template_id=template_id)


@router.post(
    "/import-batches/{batch_id}/mapping",
    response_model=ConfirmMappingResponse,
)
def save_batch_mapping(
    batch_id: UUID,
    payload: ConfirmBatchMappingRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> ConfirmMappingResponse:
    batch = db.execute(
        select(ImportBatch).where(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == ctx.organization.id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")

    updated_batch, saved_template = confirm_batch_mapping(
        db,
        batch=batch,
        actor_id=ctx.user.id,
        req=payload,
    )
    batch_detail = _build_batch_detail(db, updated_batch)
    template_resp = (
        MappingTemplateResponse.model_validate(saved_template, from_attributes=True)
        if saved_template is not None
        else None
    )
    db.commit()
    return ConfirmMappingResponse(batch=batch_detail, template=template_resp)
