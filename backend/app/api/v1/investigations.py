"""Milestone 4 API endpoints: Suppliers, 8D Investigations, Root Causes, & CAPA."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db
from app.schemas.investigations import (
    AddActionRequest,
    AddHypothesisRequest,
    AddRecurrenceRequest,
    AddVerificationRequest,
    ApproveHypothesisRequest,
    CandidateSupplierResponse,
    ConfirmSupplierRequest,
    CreateInvestigationRequest,
    InvestigationDetail,
    InvestigationsPageResponse,
    RecurrenceEventResponse,
    StageTransitionRequest,
    VerificationResponse,
)
from app.services.investigations import (
    add_corrective_action,
    add_hypothesis,
    add_recurrence_event,
    add_verification,
    approve_hypothesis,
    confirm_candidate_supplier,
    create_investigation,
    get_investigation_detail,
    list_candidate_suppliers,
    list_investigations,
    transition_investigation_stage,
)

router = APIRouter(tags=["investigations"])


@router.get("/suppliers/candidates", response_model=list[CandidateSupplierResponse])
def get_candidate_suppliers(
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
    verification_status: Annotated[str | None, Query()] = None,
) -> list[CandidateSupplierResponse]:
    return list_candidate_suppliers(
        db,
        organization_id=ctx.organization.id,
        status_filter=verification_status,
    )


@router.post(
    "/suppliers/candidates/{supplier_id}/confirm",
    response_model=CandidateSupplierResponse,
)
def post_confirm_candidate_supplier(
    supplier_id: UUID,
    payload: ConfirmSupplierRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CandidateSupplierResponse:
    supplier = confirm_candidate_supplier(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        supplier_id=supplier_id,
        payload=payload,
    )
    db.commit()
    return supplier


@router.post(
    "/investigations",
    response_model=InvestigationDetail,
    status_code=status.HTTP_201_CREATED,
)
def post_create_investigation(
    payload: CreateInvestigationRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    detail = create_investigation(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        payload=payload,
    )
    db.commit()
    return detail


@router.get("/investigations", response_model=InvestigationsPageResponse)
def get_investigations(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query()] = None,
    source_type: Annotated[str | None, Query()] = None,
    stage: Annotated[str | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InvestigationsPageResponse:
    return list_investigations(
        db,
        organization_id=ctx.organization.id,
        q=q,
        source_type=source_type,
        stage=stage,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/investigations/{investigation_id}", response_model=InvestigationDetail)
def get_investigation(
    investigation_id: UUID,
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    return get_investigation_detail(
        db,
        organization_id=ctx.organization.id,
        investigation_id=investigation_id,
    )


@router.post(
    "/investigations/{investigation_id}/stage-transition",
    response_model=InvestigationDetail,
)
def post_stage_transition(
    investigation_id: UUID,
    payload: StageTransitionRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    detail = transition_investigation_stage(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        investigation_id=investigation_id,
        payload=payload,
    )
    db.commit()
    return detail


@router.post(
    "/investigations/{investigation_id}/hypotheses",
    response_model=InvestigationDetail,
    status_code=status.HTTP_201_CREATED,
)
def post_add_hypothesis(
    investigation_id: UUID,
    payload: AddHypothesisRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    detail = add_hypothesis(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        investigation_id=investigation_id,
        payload=payload,
    )
    db.commit()
    return detail


@router.post(
    "/investigations/{investigation_id}/hypotheses/{hypothesis_id}/approve",
    response_model=InvestigationDetail,
)
def post_approve_hypothesis(
    investigation_id: UUID,
    hypothesis_id: UUID,
    payload: ApproveHypothesisRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    detail = approve_hypothesis(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        investigation_id=investigation_id,
        hypothesis_id=hypothesis_id,
        payload=payload,
    )
    db.commit()
    return detail


@router.post(
    "/investigations/{investigation_id}/actions",
    response_model=InvestigationDetail,
    status_code=status.HTTP_201_CREATED,
)
def post_add_action(
    investigation_id: UUID,
    payload: AddActionRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> InvestigationDetail:
    detail = add_corrective_action(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        investigation_id=investigation_id,
        payload=payload,
    )
    db.commit()
    return detail


@router.post(
    "/actions/{action_id}/verifications",
    response_model=VerificationResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_add_verification(
    action_id: UUID,
    payload: AddVerificationRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> VerificationResponse:
    verification = add_verification(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        action_id=action_id,
        payload=payload,
    )
    db.commit()
    return verification


@router.post(
    "/actions/{action_id}/recurrences",
    response_model=RecurrenceEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_add_recurrence(
    action_id: UUID,
    payload: AddRecurrenceRequest,
    ctx: Annotated[
        OrgContext,
        Depends(require_roles(Role.QUALITY_ENGINEER, Role.QUALITY_MANAGER)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RecurrenceEventResponse:
    event = add_recurrence_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        action_id=action_id,
        payload=payload,
    )
    db.commit()
    return event
