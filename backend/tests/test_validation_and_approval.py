"""Milestone 2 Step 4 tests: validation engine, CSV export, idempotent approval, and RLS."""

from __future__ import annotations

import os
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.services.validation import is_anomalous_part_string, parse_source_date


def test_date_classification_and_prose_part_detection() -> None:
    assert parse_source_date("20210101") == ("valid", date(2021, 1, 1))
    assert parse_source_date("2023-04-06") == ("valid", date(2023, 4, 6))
    assert parse_source_date("20210230") == ("invalid", None)
    assert parse_source_date("not-a-date") == ("invalid", None)
    assert parse_source_date("9999") == ("missing", None)
    assert parse_source_date("") == ("missing", None)

    assert is_anomalous_part_string("83870-R0004") is False
    assert is_anomalous_part_string("Refer to Appendix A attached to report 22V796000") is True


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Step 4",
)
def test_live_validation_csv_export_idempotent_approval_and_rls(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "step4_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"val.alpha.{suffix}@test-tenant.local"
    eng_email = f"val.eng.{suffix}@test-tenant.local"
    beta_email = f"val.beta.{suffix}@test-tenant.local"
    pw = "ValidateTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "Val Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "Val Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"Val Alpha {suffix}",
                "slug": f"val-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"Val Beta {suffix}",
                "slug": f"val-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "Val Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]

        # Explicitly labeled test input modeled on Phase 0 NHTSA anomalies:
        # Row 2: clean recall row
        # Row 3: inverted BGMAN > ENDMAN + prose part string
        # Row 4: invalid calendar date 20210230
        # Row 5: structural column-count mismatch
        tsv_lines = [
            "RECORD_ID\tCAMPNO\tMFGNAME\tCOMPNAME\tMFR_COMP_PTNO\tBGMAN\tENDMAN\t"
            "CORRECTIVE_ACTION\tDESC_DEFECT\tUNMAPPED_TAG",
            "1001\t23V236000\tKia America, Inc.\tSLIDING DOOR\t83870-R0004\t"
            "20210101\t20230301\tUpdate latch software\tSliding door latch issue\tkeep_me_1",
            "1002\t10V610000\tKia America, Inc.\tSTEERING\t"
            "Refer to Appendix A attached to this filing\t"
            "20220501\t20210101\tInspect shaft\tSteering gear defect\t=FORMULA_KEEP",
            "1003\t22V000001\tKia America, Inc.\tBRAKES\tBRK-99\t"
            "20210230\t20220101\tReplace hose\tInvalid calendar date case\tkeep_me_3",
            "229132\tONLY_FOUR_COLS\tBROKEN\tROW",
        ]
        tsv_bytes = ("\n".join(tsv_lines) + "\n").encode("utf-8")

        up = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("nhtsa_anomalies_fixture.tsv", tsv_bytes, "text/tab-separated-values")},
        )
        assert up.status_code == 201
        batch_id = up.json()["batch"]["id"]

        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        cols = [
            {
                "source_column": "RECORD_ID",
                "action": "map",
                "canonical_field": "source_record_id",
                "confirmed_by_human": True,
            },
            {
                "source_column": "CAMPNO",
                "action": "map",
                "canonical_field": "campaign_number",
                "confirmed_by_human": True,
            },
            {
                "source_column": "MFGNAME",
                "action": "map",
                "canonical_field": "manufacturer_name",
                "confirmed_by_human": True,
            },
            {
                "source_column": "COMPNAME",
                "action": "map",
                "canonical_field": "component_name",
                "confirmed_by_human": True,
            },
            {
                "source_column": "MFR_COMP_PTNO",
                "action": "map",
                "canonical_field": "part_number_raw",
                "confirmed_by_human": True,
            },
            {
                "source_column": "BGMAN",
                "action": "map",
                "canonical_field": "mfg_begin_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "ENDMAN",
                "action": "map",
                "canonical_field": "mfg_end_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "CORRECTIVE_ACTION",
                "action": "map",
                "canonical_field": "recall_remedy_text",
                "confirmed_by_human": True,
            },
            {
                "source_column": "DESC_DEFECT",
                "action": "map",
                "canonical_field": "defect_description",
                "confirmed_by_human": True,
            },
            {
                "source_column": "UNMAPPED_TAG",
                "action": "ignore",
                "ignore_reason": "Preserved only inside raw_payload JSONB provenance",
                "confirmed_by_human": True,
            },
        ]
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/mapping",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"preserve_unmapped_in_raw_payload": True, "columns": cols},
            ).status_code
            == 200
        )

        # Engineer denied running validation (403)
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/validate",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )

        # Admin runs validation -> catches 2 errors & 2 warnings (row 3 date range + prose part)
        val_resp = client.post(
            f"/api/v1/import-batches/{batch_id}/validate",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert val_resp.status_code == 200, val_resp.text
        v_batch = val_resp.json()
        assert v_batch["status"] == "validation_failed"
        v_sum = v_batch["validation_summary"]
        assert v_sum["total_rows"] == 4
        assert v_sum["error_rows"] == 2
        assert v_sum["warning_rows"] == 1
        assert v_sum["valid_rows"] == 1
        assert v_sum["issues_by_type"]["column_mismatch"] == 1
        assert v_sum["issues_by_type"]["invalid_date"] == 1
        assert v_sum["issues_by_type"]["inconsistent_date_range"] == 1
        assert v_sum["issues_by_type"]["unusual_source_value"] == 1

        # Engineer CAN read validation issues + download CSV report
        issues_resp = client.get(
            f"/api/v1/import-batches/{batch_id}/validation-issues",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert issues_resp.status_code == 200
        assert issues_resp.json()["total"] == 4

        csv_resp = client.get(
            f"/api/v1/import-batches/{batch_id}/validation-issues",
            params={"export": "csv"},
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert csv_resp.status_code == 200
        assert csv_resp.headers.get("x-content-type-options") == "nosniff"
        assert "inconsistent_date_range" in csv_resp.text

        # Retry safely resets validation_failed -> mapped, re-validate works cleanly
        retry_resp = client.post(
            f"/api/v1/import-batches/{batch_id}/retry",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert retry_resp.status_code == 200
        assert retry_resp.json()["status"] == "mapped"
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/validate",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        # Approval blocked without exclude_error_rows (400)
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/approve",
                headers={
                    "Authorization": f"Bearer {alpha_tok}",
                    "X-Organization-Id": org_a_id,
                    "Idempotency-Key": f"idem-{suffix}",
                },
                json={"acknowledge_warnings": True, "exclude_error_rows": False},
            ).status_code
            == 400
        )

        # Approval blocked without acknowledge_warnings (400)
        assert (
            client.post(
                f"/api/v1/import-batches/{batch_id}/approve",
                headers={
                    "Authorization": f"Bearer {alpha_tok}",
                    "X-Organization-Id": org_a_id,
                    "Idempotency-Key": f"idem-{suffix}",
                },
                json={"acknowledge_warnings": False, "exclude_error_rows": True},
            ).status_code
            == 400
        )

        # Valid idempotent approval commits 2 accepted rows & excludes 2 invalid rows
        app1 = client.post(
            f"/api/v1/import-batches/{batch_id}/approve",
            headers={
                "Authorization": f"Bearer {alpha_tok}",
                "X-Organization-Id": org_a_id,
                "Idempotency-Key": f"idem-{suffix}",
            },
            json={"acknowledge_warnings": True, "exclude_error_rows": True},
        )
        assert app1.status_code == 200, app1.text
        a1 = app1.json()
        assert a1["already_approved"] is False
        assert a1["batch"]["status"] == "approved"
        assert a1["batch"]["approval_summary"]["records_accepted"] == 2
        assert a1["batch"]["approval_summary"]["records_excluded"] == 2

        # Repeated approval with same Idempotency-Key returns already_approved=True, 0 duplicates
        app2 = client.post(
            f"/api/v1/import-batches/{batch_id}/approve",
            headers={
                "Authorization": f"Bearer {alpha_tok}",
                "X-Organization-Id": org_a_id,
                "Idempotency-Key": f"idem-{suffix}",
            },
            json={"acknowledge_warnings": True, "exclude_error_rows": True},
        )
        assert app2.status_code == 200
        assert app2.json()["already_approved"] is True

        # Verify persisted Alpha rows under PostgreSQL RLS context
        with SessionLocal() as db:
            set_tenant_context(db, uuid.UUID(org_a_id))
            assert db.execute(text("SELECT count(*) FROM source_provenance")).scalar_one() == 2
            assert db.execute(text("SELECT count(*) FROM quality_records")).scalar_one() == 2
            assert db.execute(text("SELECT count(*) FROM recall_campaigns")).scalar_one() == 2
            assert db.execute(text("SELECT count(*) FROM recall_remedies")).scalar_one() == 2

            anom_parts = db.execute(
                text("SELECT count(*) FROM parts WHERE is_anomalous_part_string = true")
            ).scalar_one()
            assert anom_parts == 1

            date_warns = db.execute(
                text("SELECT count(*) FROM recall_campaigns WHERE date_range_warning = true")
            ).scalar_one()
            assert date_warns == 1

            raw_unmapped = db.execute(
                text(
                    "SELECT raw_payload->>'UNMAPPED_TAG' FROM source_provenance "
                    "WHERE source_row = 3"
                )
            ).scalar_one()
            assert raw_unmapped == "=FORMULA_KEEP"

        # Verify FORCE RLS blocks unauthenticated & Beta queries across all Step 4 tables
        assert (
            client.get(
                f"/api/v1/import-batches/{batch_id}/validation-issues",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )
        step4_tables = (
            "validation_issues",
            "source_provenance",
            "manufacturers",
            "components",
            "parts",
            "recall_campaigns",
            "recall_remedies",
            "quality_records",
        )
        with SessionLocal() as db:
            for tbl in step4_tables:
                assert db.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one() == 0
            set_tenant_context(db, uuid.UUID(org_b_id))
            for tbl in step4_tables:
                cnt = db.execute(
                    text(f"SELECT count(*) FROM {tbl} WHERE organization_id = :aid"),
                    {"aid": org_a_id},
                ).scalar_one()
                assert cnt == 0
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
