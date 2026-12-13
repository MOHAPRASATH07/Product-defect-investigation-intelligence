"""Organization workspace endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, get_current_user, get_org_context, require_roles
from app.core.security import Role
from app.db.session import get_db, set_tenant_context
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.models.workflow_template import WorkflowTemplate
from app.schemas.organization import (
    CreateOrganizationRequest,
    OrganizationResponse,
    UpdateOrganizationSettingsRequest,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: CreateOrganizationRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrganizationResponse:
    normalized_slug = payload.slug.strip().lower()
    org_id = uuid.uuid4()
    set_tenant_context(db, org_id)

    org = Organization(
        id=org_id,
        name=payload.name.strip(),
        slug=normalized_slug,
        is_test_tenant=payload.is_test_tenant,
        retention_days=payload.retention_days,
    )
    db.add(org)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization slug is already in use",
        ) from exc

    membership = Membership(
        organization_id=org.id,
        user_id=current_user.id,
        role=Role.ORG_ADMIN.value,
        status="active",
    )
    db.add(membership)

    default_workflow = WorkflowTemplate(
        organization_id=org.id,
        name="Default 8D Investigation Workflow",
        config_json={
            "stages": ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"],
            "d4_requires_manager_approval": True,
            "d8_requires_manager_approval": True,
        },
        version=1,
        is_active=True,
    )
    db.add(default_workflow)

    record_audit_event(
        db,
        organization_id=org.id,
        actor_id=current_user.id,
        event_type="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
        details={"slug": org.slug, "is_test_tenant": org.is_test_tenant},
    )
    db.flush()
    org_snapshot = OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        is_test_tenant=org.is_test_tenant,
        retention_days=org.retention_days,
        created_at=org.created_at,
        current_user_role=Role.ORG_ADMIN,
    )
    db.commit()
    return org_snapshot


@router.get("/current", response_model=OrganizationResponse)
def get_current_organization(
    ctx: Annotated[OrgContext, Depends(get_org_context)],
) -> OrganizationResponse:
    return OrganizationResponse(
        id=ctx.organization.id,
        name=ctx.organization.name,
        slug=ctx.organization.slug,
        is_test_tenant=ctx.organization.is_test_tenant,
        retention_days=ctx.organization.retention_days,
        created_at=ctx.organization.created_at,
        current_user_role=ctx.role,
    )


@router.patch("/current/settings", response_model=OrganizationResponse)
def update_current_organization_settings(
    payload: UpdateOrganizationSettingsRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> OrganizationResponse:
    changes: dict[str, object] = {}
    if payload.name is not None:
        ctx.organization.name = payload.name.strip()
        changes["name"] = ctx.organization.name
    if payload.retention_days is not None:
        ctx.organization.retention_days = payload.retention_days
        changes["retention_days"] = ctx.organization.retention_days

    if changes:
        record_audit_event(
            db,
            organization_id=ctx.organization.id,
            actor_id=ctx.user.id,
            event_type="organization.settings_updated",
            resource_type="organization",
            resource_id=str(ctx.organization.id),
            details=changes,
        )
        db.flush()
        snapshot = OrganizationResponse(
            id=ctx.organization.id,
            name=ctx.organization.name,
            slug=ctx.organization.slug,
            is_test_tenant=ctx.organization.is_test_tenant,
            retention_days=ctx.organization.retention_days,
            created_at=ctx.organization.created_at,
            current_user_role=ctx.role,
        )
        db.commit()
        return snapshot

    return OrganizationResponse(
        id=ctx.organization.id,
        name=ctx.organization.name,
        slug=ctx.organization.slug,
        is_test_tenant=ctx.organization.is_test_tenant,
        retention_days=ctx.organization.retention_days,
        created_at=ctx.organization.created_at,
        current_user_role=ctx.role,
    )
