"""FastAPI authentication, tenant-context, and RBAC dependencies."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import Role, decode_access_token
from app.db.session import get_db, set_tenant_context, set_user_context
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.services.audit import record_audit_event

bearer_scheme = HTTPBearer(auto_error=False)
security_logger = logging.getLogger("sqip.security")


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization: Organization
    membership: Membership
    role: Role


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        security_logger.warning("auth.invalid_token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc

    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.is_active:
        security_logger.warning("auth.inactive_or_missing_user user_id=%s", user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account inactive or not found",
        )
    set_user_context(db, user.id)
    return user


def get_org_context(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    x_organization_id: Annotated[str | None, Header(alias="X-Organization-Id")] = None,
) -> OrgContext:
    if not x_organization_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Organization-Id header is required for workspace-scoped endpoints",
        )
    try:
        org_id = UUID(x_organization_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Organization-Id must be a valid UUID",
        ) from exc

    membership = db.execute(
        select(Membership).where(
            Membership.organization_id == org_id,
            Membership.user_id == current_user.id,
            Membership.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        security_logger.warning(
            "authz.cross_tenant_or_inactive_denied user_id=%s target_org=%s path=%s",
            current_user.id,
            org_id,
            request.url.path,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for the requested organization workspace",
        )

    set_tenant_context(db, org_id)
    organization = db.execute(
        select(Organization).where(Organization.id == org_id)
    ).scalar_one_or_none()
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization workspace unavailable",
        )

    return OrgContext(
        user=current_user,
        organization=organization,
        membership=membership,
        role=Role(membership.role),
    )


def require_roles(*allowed_roles: Role) -> Callable[[Request, OrgContext, Session], OrgContext]:
    allowed = set(allowed_roles)

    def _guard(
        request: Request,
        ctx: Annotated[OrgContext, Depends(get_org_context)],
        db: Annotated[Session, Depends(get_db)],
    ) -> OrgContext:
        if ctx.role not in allowed:
            record_audit_event(
                db,
                organization_id=ctx.organization.id,
                actor_id=ctx.user.id,
                event_type="authz.permission_denied",
                resource_type="endpoint",
                resource_id=f"{request.method} {request.url.path}",
                details={"role": ctx.role.value, "allowed": sorted(r.value for r in allowed)},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this operation",
            )
        return ctx

    return _guard
