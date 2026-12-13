"""Milestone 1 tests: Authentication, RBAC, audit scope, seed idempotency, and FORCE RLS."""

from __future__ import annotations

import os
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.core.config import get_settings
from app.core.security import Role, create_access_token, hash_password, verify_password
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from scripts.seed_dev_tenants import seed_test_tenants


def test_password_hashing_and_jwt_validation() -> None:
    hashed = hash_password("StrongTestPass!99")
    assert hashed != "StrongTestPass!99"
    assert verify_password("StrongTestPass!99", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    client = TestClient(app)
    expired = create_access_token(
        user_id=uuid.uuid4(),
        email="expired@test.local",
        expires_delta=timedelta(minutes=-5),
    )
    assert (
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )
    assert (
        client.get("/api/v1/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
    )
    assert client.get("/api/v1/me").status_code == 401

    import jwt as pyjwt

    wrong_sig = pyjwt.encode(
        {"sub": str(uuid.uuid4()), "email": "x@test.local"},
        "wrong-signing-secret",
        algorithm="HS256",
    )
    assert (
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {wrong_sig}"}).status_code
        == 401
    )


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Milestone 1",
)
def test_auth_rbac_audit_and_cross_tenant_rls() -> None:
    settings = get_settings()
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"alpha.admin.{suffix}@test-tenant.local"
    eng_email = f"alpha.eng.{suffix}@test-tenant.local"
    mgr_email = f"alpha.mgr.{suffix}@test-tenant.local"
    beta_email = f"beta.admin.{suffix}@test-tenant.local"
    alpha_slug = f"test-alpha-{suffix}"
    beta_slug = f"test-beta-{suffix}"
    pw = "StrongTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, mgr_email, beta_email]

    try:
        # 1. Register Alpha Admin & Beta Admin
        r_alpha = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "Alpha Admin"},
        )
        assert r_alpha.status_code == 201, r_alpha.text
        alpha_token = r_alpha.json()["access_token"]

        r_beta = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "Beta Admin"},
        )
        assert r_beta.status_code == 201, r_beta.text
        beta_token = r_beta.json()["access_token"]

        # 2. Create two labeled test organizations
        org_a_resp = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_token}"},
            json={"name": f"Test Org Alpha {suffix}", "slug": alpha_slug, "is_test_tenant": True},
        )
        assert org_a_resp.status_code == 201, org_a_resp.text
        org_a_id = org_a_resp.json()["id"]
        created_org_ids.append(org_a_id)

        org_b_resp = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_token}"},
            json={"name": f"Test Org Beta {suffix}", "slug": beta_slug, "is_test_tenant": True},
        )
        assert org_b_resp.status_code == 201, org_b_resp.text
        org_b_id = org_b_resp.json()["id"]
        created_org_ids.append(org_b_id)

        # 3. Admin adds Quality Engineer and Quality Manager to Org A
        add_eng = client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "Alpha Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        assert add_eng.status_code == 201, add_eng.text
        eng_member_id = add_eng.json()["id"]

        add_mgr = client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
            json={
                "email": mgr_email,
                "full_name": "Alpha Manager",
                "password": pw,
                "role": Role.QUALITY_MANAGER.value,
            },
        )
        assert add_mgr.status_code == 201, add_mgr.text

        # Last active org_admin cannot demote self
        members_list = client.get(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
        ).json()
        admin_member = next(m for m in members_list if m["email"] == alpha_email)
        demote_self = client.patch(
            f"/api/v1/members/{admin_member['id']}",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
            json={"role": Role.QUALITY_ENGINEER.value},
        )
        assert demote_self.status_code == 400

        # 4. Login as Engineer and Manager; verify RBAC matrix
        eng_token = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]
        mgr_token = client.post(
            "/api/v1/auth/login", json={"email": mgr_email, "password": pw}
        ).json()["access_token"]

        # Engineer denied member management and org settings
        assert (
            client.get(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {eng_token}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/organizations/current/settings",
                headers={"Authorization": f"Bearer {eng_token}", "X-Organization-Id": org_a_id},
                json={"retention_days": 180},
            ).status_code
            == 403
        )

        # Manager can view members, denied adding members or changing settings
        assert (
            client.get(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {mgr_token}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/members",
                headers={"Authorization": f"Bearer {mgr_token}", "X-Organization-Id": org_a_id},
                json={
                    "email": f"blocked.{suffix}@test-tenant.local",
                    "full_name": "Blocked",
                    "password": pw,
                    "role": Role.QUALITY_ENGINEER.value,
                },
            ).status_code
            == 403
        )

        # Engineer sees only own audit events (2 authz.permission_denied rows), not admin events
        eng_audit = client.get(
            "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {eng_token}", "X-Organization-Id": org_a_id},
        )
        assert eng_audit.status_code == 200
        eng_events = eng_audit.json()
        assert len(eng_events) == 2
        assert all(ev["event_type"] == "authz.permission_denied" for ev in eng_events)

        admin_audit = client.get(
            "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
        )
        assert admin_audit.status_code == 200
        assert len(admin_audit.json()) >= 5

        # Deactivate engineer membership; same still-valid JWT must lose org access immediately
        patch_eng = client.patch(
            f"/api/v1/members/{eng_member_id}",
            headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_a_id},
            json={"status": "inactive"},
        )
        assert patch_eng.status_code == 200
        assert patch_eng.json()["status"] == "inactive"

        assert (
            client.get(
                "/api/v1/organizations/current",
                headers={"Authorization": f"Bearer {eng_token}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/audit-events",
                headers={"Authorization": f"Bearer {eng_token}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )
        eng_me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {eng_token}"})
        assert eng_me.status_code == 200
        assert eng_me.json()["memberships"] == []

        # 5. Cross-tenant API isolation: Alpha user supplies Beta UUID directly
        for path in ("/api/v1/organizations/current", "/api/v1/members", "/api/v1/audit-events"):
            cross = client.get(
                path,
                headers={"Authorization": f"Bearer {alpha_token}", "X-Organization-Id": org_b_id},
            )
            assert cross.status_code == 403, f"Expected 403 for {path}, got {cross.status_code}"

        # 6. Direct PostgreSQL FORCE RLS enforcement under sqip_app (SELECT, INSERT, UPDATE, DELETE)
        with SessionLocal() as db:
            # Fail-closed without context
            assert db.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == 0
            assert db.execute(text("SELECT count(*) FROM workflow_templates")).scalar_one() == 0
            assert db.execute(text("SELECT count(*) FROM memberships")).scalar_one() == 0

        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_a_id))

            # SELECT sees zero Beta rows
            beta_workflows_seen = db.execute(
                text("SELECT count(*) FROM workflow_templates WHERE organization_id = :bid"),
                {"bid": org_b_id},
            ).scalar_one()
            assert beta_workflows_seen == 0

            # UPDATE targeting Beta modifies zero rows
            upd = db.execute(
                text("UPDATE workflow_templates SET name = 'hijack' WHERE organization_id = :bid"),
                {"bid": org_b_id},
            )
            assert upd.rowcount == 0

            # DELETE targeting Beta deletes zero rows
            dele = db.execute(
                text("DELETE FROM audit_events WHERE organization_id = :bid"),
                {"bid": org_b_id},
            )
            assert dele.rowcount == 0

            # INSERT targeting Beta raises RLS InsufficientPrivilege
            with pytest.raises(ProgrammingError) as exc_info:
                db.execute(
                    text(
                        "INSERT INTO audit_events "
                        "(id, organization_id, event_type, resource_type, "
                        "resource_id, details_json) "
                        "VALUES (:id, :bid, 'rls.probe', 'test', '1', '{}'::jsonb)"
                    ),
                    {"id": str(uuid.uuid4()), "bid": org_b_id},
                )
            assert isinstance(exc_info.value.orig, InsufficientPrivilege)
            db.rollback()

        # 7. Idempotency of controlled test-tenant seed script under sqip_app + FORCE RLS
        with SessionLocal() as db:
            first_seed = seed_test_tenants(db)
        with SessionLocal() as db:
            second_seed = seed_test_tenants(db)
        assert first_seed == second_seed
        assert "test-org-alpha" in first_seed
        assert "test-org-beta" in first_seed
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
