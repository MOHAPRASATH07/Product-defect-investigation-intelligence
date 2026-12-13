"""Authentication endpoints: register, login, and /me."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import Role, create_access_token, hash_password, verify_password
from app.db.session import get_db, set_user_context
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    MembershipSummary,
    MeResponse,
    RegisterRequest,
    UserSummary,
)

router = APIRouter(tags=["auth"])


def _fetch_user_memberships(db: Session, user: User) -> list[MembershipSummary]:
    rows = db.execute(
        select(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Organization.name.asc())
    ).all()
    return [
        MembershipSummary(
            membership_id=m.id,
            organization_id=org.id,
            organization_name=org.name,
            organization_slug=org.slug,
            is_test_tenant=org.is_test_tenant,
            role=Role(m.role),
            status=m.status,
        )
        for m, org in rows
    ]


@router.post(
    "/auth/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    normalized_email = payload.email.strip().lower()
    existing = db.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        user=UserSummary.model_validate(user, from_attributes=True),
        memberships=[],
    )


@router.post("/auth/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    normalized_email = payload.email.strip().lower()
    user = db.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    set_user_context(db, user.id)
    memberships = _fetch_user_memberships(db, user)
    token = create_access_token(user_id=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        user=UserSummary.model_validate(user, from_attributes=True),
        memberships=memberships,
    )


@router.get("/me", response_model=MeResponse)
def read_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MeResponse:
    memberships = _fetch_user_memberships(db, current_user)
    return MeResponse(
        user=UserSummary.model_validate(current_user, from_attributes=True),
        memberships=memberships,
    )
