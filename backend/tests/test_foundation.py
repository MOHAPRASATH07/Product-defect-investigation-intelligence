"""Milestone 0 foundation tests: FastAPI startup, role isolation, and live DB check."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import SessionLocal, get_db
from app.main import app


def test_app_boots_and_openapi_registered() -> None:
    client = TestClient(app)
    resp = client.get("/api/v1/openapi.json")
    assert resp.status_code == 200
    assert "/api/v1/health" in resp.json()["paths"]


def test_health_degraded_when_db_unavailable() -> None:
    def _broken_db():
        class BrokenSession:
            def execute(self, *_args, **_kwargs):
                raise RuntimeError("simulated connection failure")

        yield BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    try:
        client = TestClient(app)
        resp = client.get("/api/v1/health")
        assert resp.status_code == 503
        body = resp.json()
        assert body["status"] == "degraded"
        assert body["database_connected"] is False
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify live DB",
)
def test_live_postgres_pgvector_roles_and_health() -> None:
    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["status"] == "ok"
    assert payload["database_connected"] is True
    assert payload["database_role"] == "sqip_app"
    assert payload["pgvector_version"] is not None
    assert payload["alembic_revision"] in {
        "0001_milestone0_foundation",
        "0002_milestone1_auth_rbac_rls",
    }

    with SessionLocal() as db:
        role_flags = db.execute(
            text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        assert role_flags.rolsuper is False
        assert role_flags.rolbypassrls is False

        table_owner = db.execute(
            text(
                "SELECT tableowner FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename = 'organizations'"
            )
        ).scalar_one()
        assert table_owner == "sqip_migrator"

        # Fail-closed check: without SET LOCAL app.current_organization_id, sqip_app sees 0 rows
        rows = db.execute(text("SELECT count(*) FROM organizations")).scalar_one()
        assert rows == 0

        # Set transaction-local tenant GUC and return connection to pool
        db.execute(
            text("SELECT set_config('app.current_organization_id', :org_id, true)"),
            {"org_id": "11111111-1111-1111-1111-111111111111"},
        )
        db.commit()

    # Re-checkout pooled connection (exercises pool_pre_ping + RESET ALL + rollback)
    resp2 = client.get("/api/v1/health")
    assert resp2.status_code == 200
    with SessionLocal() as db2:
        leaked_guc = db2.execute(
            text("SELECT NULLIF(current_setting('app.current_organization_id', true), '')")
        ).scalar_one()
        assert leaked_guc is None

