"""Organization member management endpoints with RBAC and audit logging."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import OrgContext, require_roles
from app.core.security import Role, hash_password
from app.db.session import get_db
from app.models.membership import Membership
from app.models.user import User
from app.schemas.organization import AddMemberRequest, MemberResponse, UpdateMemberRequest
from app.services.audit import record_audit_event

router = APIRouter(prefix="/members", tags=["members"])


@router.get("", response_model=list[MemberResponse])
def list_members(
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN, Role.QUALITY_MANAGER))],
    db: Annotated[Session, Depends(get_db)],
) -> list[MemberResponse]:
    rows = db.execute(
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(Membership.organization_id == ctx.organization.id)
        .order_by(Membership.created_at.asc())
    ).all()
    return [
        MemberResponse(
            id=m.id,
            organization_id=m.organization_id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=Role(m.role),
            status=m.status,
            created_at=m.created_at,
        )
        for m, u in rows
    ]


@router.post("", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def add_member(
    payload: AddMemberRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    normalized_email = payload.email.strip().lower()
    user = db.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if user is None:
        if not payload.full_name or not payload.password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="full_name and password are required when creating a new user account",
            )
        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            is_active=True,
        )
        db.add(user)
        db.flush()

    existing_membership = db.execute(
        select(Membership).where(
            Membership.organization_id == ctx.organization.id,
            Membership.user_id == user.id,
        )
    ).scalar_one_or_none()
    if existing_membership is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already has a membership in this organization",
        )

    membership = Membership(
        organization_id=ctx.organization.id,
        user_id=user.id,
        role=payload.role.value,
        status="active",
    )
    db.add(membership)
    db.flush()

    record_audit_event(
        db,
        organization_id=ctx.organization.id,
        actor_id=ctx.user.id,
        event_type="member.added",
        resource_type="membership",
        resource_id=str(membership.id),
        details={"member_email": user.email, "role": payload.role.value},
    )
    db.flush()
    response = MemberResponse(
        id=membership.id,
        organization_id=membership.organization_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=Role(membership.role),
        status=membership.status,
        created_at=membership.created_at,
    )
    db.commit()
    return response


@router.patch("/{member_id}", response_model=MemberResponse)
def update_member(
    member_id: UUID,
    payload: UpdateMemberRequest,
    ctx: Annotated[OrgContext, Depends(require_roles(Role.ORG_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    row = db.execute(
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(
            Membership.id == member_id,
            Membership.organization_id == ctx.organization.id,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    membership, user = row

    # Guard against removing or demoting the last active org_admin
    demoting_admin = (
        membership.role == Role.ORG_ADMIN.value
        and membership.status == "active"
        and (
            (payload.role is not None and payload.role != Role.ORG_ADMIN)
            or payload.status == "inactive"
        )
    )
    if demoting_admin:
        active_admins = db.execute(
            select(func.count(Membership.id)).where(
                Membership.organization_id == ctx.organization.id,
                Membership.role == Role.ORG_ADMIN.value,
                Membership.status == "active",
            )
        ).scalar_one()
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove or demote the last active organization admin",
            )

    changes: dict[str, object] = {}
    if payload.role is not None and payload.role.value != membership.role:
        changes["previous_role"] = membership.role
        membership.role = payload.role.value
        changes["new_role"] = membership.role
    if payload.status is not None and payload.status != membership.status:
        changes["previous_status"] = membership.status
        membership.status = payload.status
        changes["new_status"] = membership.status

    if changes:
        record_audit_event(
            db,
            organization_id=ctx.organization.id,
            actor_id=ctx.user.id,
            event_type="member.updated",
            resource_type="membership",
            resource_id=str(membership.id),
            details={"member_email": user.email, **changes},
        )
        db.flush()
        response = MemberResponse(
            id=membership.id,
            organization_id=membership.organization_id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=Role(membership.role),
            status=membership.status,
            created_at=membership.created_at,
        )
        db.commit()
        return response

    return MemberResponse(
        id=membership.id,
        organization_id=membership.organization_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=Role(membership.role),
        status=membership.status,
        created_at=membership.created_at,
    )
