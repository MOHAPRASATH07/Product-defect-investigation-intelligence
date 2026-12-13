"""Pydantic schemas for organizations, members, settings, and audit events."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.security import Role


class CreateOrganizationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    is_test_tenant: bool = False
    retention_days: int = Field(default=365, ge=30, le=3650)


class UpdateOrganizationSettingsRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    retention_days: int | None = Field(default=None, ge=30, le=3650)


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    is_test_tenant: bool
    retention_days: int
    created_at: datetime
    current_user_role: Role | None = None


class AddMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: Role


class UpdateMemberRequest(BaseModel):
    role: Role | None = None
    status: str | None = Field(default=None, pattern=r"^(active|inactive)$")


class MemberResponse(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    email: str
    full_name: str
    role: Role
    status: str
    created_at: datetime


class AuditEventResponse(BaseModel):
    id: UUID
    organization_id: UUID
    actor_id: UUID | None
    actor_email: str | None = None
    event_type: str
    resource_type: str
    resource_id: str
    details_json: dict[str, Any]
    created_at: datetime
