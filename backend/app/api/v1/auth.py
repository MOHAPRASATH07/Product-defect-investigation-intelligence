"""Authentication endpoints: register, login, and /me."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import auth_rate_limiter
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
security_logger = logging.getLogger("sqip.security")


def _extract_client_ip(request: Request) -> str:
    # Do not trust raw X-Forwarded-For without a configured trusted proxy allowlist
    # to avoid trivial client-header spoofing of rate-limit buckets.
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(key: str, *, max_attempts: int, window_seconds: int, route: str) -> None:
    allowed, retry_after = auth_rate_limiter.check_and_consume(
        key,
        max_attempts=max_attempts,
        window_seconds=window_seconds,
    )
    if not allowed:
        security_logger.warning("auth.rate_limited route=%s key=%s", route, key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please retry later.",
            headers={"Retry-After": str(retry_after)},
        )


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
    request: Request,
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    _enforce_rate_limit(
        f"register:ip:{client_ip}",
        max_attempts=settings.auth_register_ip_rate_limit_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
        route="register",
    )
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
    request: Request,
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    normalized_email = payload.email.strip().lower()
    _enforce_rate_limit(
        f"login:ip:{client_ip}",
        max_attempts=settings.auth_login_ip_rate_limit_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
        route="login_ip",
    )
    _enforce_rate_limit(
        f"login:acct:{client_ip}:{normalized_email}",
        max_attempts=settings.auth_login_account_rate_limit_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
        route="login_account",
    )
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

    auth_rate_limiter.reset_key(f"login:acct:{client_ip}:{normalized_email}")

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
