"""Idempotent seed script for clearly labeled test-tenant identities ONLY.

Strict Data Policy:
- Creates ONLY two isolated test tenant identities (`test_org_alpha`, `test_org_beta`)
  and test user accounts for RBAC and cross-tenant security verification.
- Creates ZERO synthetic suppliers, parts, incidents, investigations, or CAPA records.
- Obeys PostgreSQL FORCE ROW LEVEL SECURITY cleanly (sets user/tenant GUC per entity).
- Safe to run repeatedly (idempotent).

Usage:
    cd backend
    .\\.venv\\Scripts\\python.exe scripts/seed_dev_tenants.py
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Role, hash_password
from app.db.session import SessionLocal, set_tenant_context, set_user_context
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.services.audit import record_audit_event

DEFAULT_TEST_PASSWORD = os.getenv("SQIP_TEST_USER_PASSWORD", "TestTenantPass!2026")

TEST_TENANTS = [
    {
        "org_name": "Test Tenant Alpha (Security QA)",
        "org_slug": "test-org-alpha",
        "users": [
            {
                "email": "alpha.admin@test-tenant.local",
                "full_name": "Alpha Test Admin",
                "role": Role.ORG_ADMIN,
            },
            {
                "email": "alpha.engineer@test-tenant.local",
                "full_name": "Alpha Test Engineer",
                "role": Role.QUALITY_ENGINEER,
            },
            {
                "email": "alpha.manager@test-tenant.local",
                "full_name": "Alpha Test Quality Manager",
                "role": Role.QUALITY_MANAGER,
            },
        ],
    },
    {
        "org_name": "Test Tenant Beta (Security QA)",
        "org_slug": "test-org-beta",
        "users": [
            {
                "email": "beta.admin@test-tenant.local",
                "full_name": "Beta Test Admin",
                "role": Role.ORG_ADMIN,
            },
        ],
    },
]


def _get_or_create_user(db: Session, *, email: str, full_name: str) -> User:
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        user = User(
            email=email,
            password_hash=hash_password(DEFAULT_TEST_PASSWORD),
            full_name=full_name,
            is_active=True,
        )
        db.add(user)
        db.flush()
    return user


def seed_test_tenants(db: Session) -> dict[str, str]:
    """Idempotently seed labeled test tenant identities under FORCE ROW LEVEL SECURITY."""
    org_ids: dict[str, uuid.UUID] = {}

    for tenant in TEST_TENANTS:
        primary_spec = tenant["users"][0]
        primary_user = _get_or_create_user(
            db,
            email=primary_spec["email"],
            full_name=primary_spec["full_name"],
        )
        set_user_context(db, primary_user.id)

        existing_org = db.execute(
            select(Organization).where(Organization.slug == tenant["org_slug"])
        ).scalar_one_or_none()

        if existing_org is not None:
            org_id = existing_org.id
        else:
            org_id = uuid.uuid4()
            set_tenant_context(db, org_id)
            org = Organization(
                id=org_id,
                name=tenant["org_name"],
                slug=tenant["org_slug"],
                is_test_tenant=True,
                retention_days=365,
            )
            db.add(org)
            db.flush()

        org_ids[tenant["org_slug"]] = org_id
        set_tenant_context(db, org_id)

        for user_spec in tenant["users"]:
            u = _get_or_create_user(
                db,
                email=user_spec["email"],
                full_name=user_spec["full_name"],
            )
            set_user_context(db, u.id)
            membership = db.execute(
                select(Membership).where(
                    Membership.organization_id == org_id,
                    Membership.user_id == u.id,
                )
            ).scalar_one_or_none()
            if membership is None:
                membership = Membership(
                    organization_id=org_id,
                    user_id=u.id,
                    role=user_spec["role"].value,
                    status="active",
                )
                db.add(membership)
                db.flush()
                record_audit_event(
                    db,
                    organization_id=org_id,
                    actor_id=u.id,
                    event_type="test_tenant.seeded",
                    resource_type="membership",
                    resource_id=str(membership.id),
                    details={"email": u.email, "role": user_spec["role"].value},
                )
        db.flush()

    db.commit()
    return {slug: str(oid) for slug, oid in org_ids.items()}


def main() -> int:
    settings = get_settings()
    if settings.app_env.lower() not in {"development", "test"}:
        print(
            f"Refusing to seed dev test tenants when APP_ENV={settings.app_env!r}. "
            "Set APP_ENV=development for local security QA only.",
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as db:
        result = seed_test_tenants(db)
    print("Seeded test tenants (idempotent):", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
