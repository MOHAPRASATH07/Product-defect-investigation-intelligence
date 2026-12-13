"""Audit event query endpoint with role-based scope."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_org_context
from app.core.security import Role
from app.db.session import get_db
from app.models.audit_event import AuditEvent
from app.models.user import User
from app.schemas.organization import AuditEventResponse

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=list[AuditEventResponse])
def list_audit_events(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AuditEventResponse]:
    stmt = (
        select(AuditEvent, User.email)
        .outerjoin(User, AuditEvent.actor_id == User.id)
        .where(AuditEvent.organization_id == ctx.organization.id)
    )
    # Per Phase 2 RBAC matrix: Quality Engineers see only their own activity.
    if ctx.role == Role.QUALITY_ENGINEER:
        stmt = stmt.where(AuditEvent.actor_id == ctx.user.id)

    rows = db.execute(stmt.order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return [
        AuditEventResponse(
            id=ev.id,
            organization_id=ev.organization_id,
            actor_id=ev.actor_id,
            actor_email=actor_email,
            event_type=ev.event_type,
            resource_type=ev.resource_type,
            resource_id=ev.resource_id,
            details_json=ev.details_json,
            created_at=ev.created_at,
        )
        for ev, actor_email in rows
    ]
