"""Milestone 2 Step 3 tests: schema mapping suggestions, human confirmation, versioning, RLS."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import Role
from app.db.session import SessionLocal, set_tenant_context
from app.main import app
from app.services.mapping import _suggest_single_column


def test_deterministic_alias_rules_enforce_phase0_separations() -> None:
    mfg = _suggest_single_column("MFGNAME", "text", ["Kia America, Inc."], "nhtsa")
    assert mfg.suggested_field == "manufacturer_name"
    assert mfg.requires_confirmation is True

    remedy_nhtsa = _suggest_single_column("CORRECTIVE_ACTION", "text", ["Inspect hinge"], "nhtsa")
    assert remedy_nhtsa.suggested_field == "recall_remedy_text"
    assert remedy_nhtsa.confidence == "high"
    assert remedy_nhtsa.is_ambiguous is False

    remedy_co = _suggest_single_column(
        "CORRECTIVE_ACTION", "text", ["Replace jig"], "company_export"
    )
    assert remedy_co.suggested_field == "capa_action_text"
    assert remedy_co.is_ambiguous is True
    assert remedy_co.confidence == "medium"

    odate = _suggest_single_column("ODATE", "date_yyyymmdd", ["20230406"], "nhtsa")
    assert odate.is_ambiguous is True

    unknown = _suggest_single_column("WEIRD_INTERNAL_COL", "text", ["abc"], "company_export")
    assert unknown.suggested_field is None
    assert unknown.confidence == "unmatched"
    assert unknown.is_ambiguous is True


@pytest.mark.skipif(
    os.getenv("SQIP_RUN_LIVE_DB_TESTS", "0") != "1",
    reason="Set SQIP_RUN_LIVE_DB_TESTS=1 with Docker PostgreSQL running to verify Step 3",
)
def test_live_schema_mapping_human_confirmation_versioning_and_rls(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path / "step3_storage"))
    migrator_engine = create_engine(settings.migrator_database_url, future=True)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    alpha_email = f"map.alpha.{suffix}@test-tenant.local"
    eng_email = f"map.eng.{suffix}@test-tenant.local"
    beta_email = f"map.beta.{suffix}@test-tenant.local"
    pw = "MapTestPass!2026"

    created_org_ids: list[str] = []
    created_emails = [alpha_email, eng_email, beta_email]

    try:
        alpha_tok = client.post(
            "/api/v1/auth/register",
            json={"email": alpha_email, "password": pw, "full_name": "Map Alpha Admin"},
        ).json()["access_token"]
        beta_tok = client.post(
            "/api/v1/auth/register",
            json={"email": beta_email, "password": pw, "full_name": "Map Beta Admin"},
        ).json()["access_token"]

        org_a_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {alpha_tok}"},
            json={
                "name": f"Map Alpha {suffix}",
                "slug": f"map-a-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_a_id)

        org_b_id = client.post(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {beta_tok}"},
            json={
                "name": f"Map Beta {suffix}",
                "slug": f"map-b-{suffix}",
                "is_test_tenant": True,
            },
        ).json()["id"]
        created_org_ids.append(org_b_id)

        client.post(
            "/api/v1/members",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "email": eng_email,
                "full_name": "Map Engineer",
                "password": pw,
                "role": Role.QUALITY_ENGINEER.value,
            },
        )
        eng_tok = client.post(
            "/api/v1/auth/login", json={"email": eng_email, "password": pw}
        ).json()["access_token"]

        # 1. Canonical fields list reachable by member
        cf_resp = client.get(
            "/api/v1/mapping/canonical-fields",
            headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
        )
        assert cf_resp.status_code == 200
        cf_names = {f["name"] for f in cf_resp.json()}
        assert {"manufacturer_name", "supplier_name", "recall_remedy_text", "capa_action_text"} <= (
            cf_names
        )

        # 2. Upload NHTSA-shaped TSV sample
        tsv_bytes = (
            b"CAMPNO\tMFGNAME\tMFR_COMP_PTNO\tCORRECTIVE_ACTION\tBGMAN\tODATE\tEXTRA_COL\n"
            b"23V236000\tKia America, Inc.\t83870-R0004\t"
            b"Dealers will update\t20210101\t20230410\tx\n"
        )
        up1 = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("nhtsa_sample.tsv", tsv_bytes, "text/tab-separated-values")},
        )
        assert up1.status_code == 201
        batch1_id = up1.json()["batch"]["id"]

        # Suggestions blocked before inspection (400)
        assert (
            client.get(
                f"/api/v1/import-batches/{batch1_id}/mapping-suggestions",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 400
        )

        # Inspect batch
        assert (
            client.post(
                f"/api/v1/import-batches/{batch1_id}/inspect",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 200
        )

        # Engineer denied mapping suggestions (403)
        assert (
            client.get(
                f"/api/v1/import-batches/{batch1_id}/mapping-suggestions",
                headers={"Authorization": f"Bearer {eng_tok}", "X-Organization-Id": org_a_id},
            ).status_code
            == 403
        )

        # Admin fetches suggestions (200)
        sugg_resp = client.get(
            f"/api/v1/import-batches/{batch1_id}/mapping-suggestions",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert sugg_resp.status_code == 200
        suggestions = sugg_resp.json()["tabular_files"][0]["suggestions"]
        by_col = {s["source_column"]: s for s in suggestions}
        assert by_col["CAMPNO"]["suggested_field"] == "campaign_number"
        assert by_col["CORRECTIVE_ACTION"]["suggested_field"] == "recall_remedy_text"
        assert by_col["ODATE"]["is_ambiguous"] is True
        assert by_col["EXTRA_COL"]["confidence"] == "unmatched"
        assert all(s["requires_confirmation"] is True for s in suggestions)

        valid_cols = [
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
                "source_column": "MFR_COMP_PTNO",
                "action": "map",
                "canonical_field": "part_number_raw",
                "confirmed_by_human": True,
            },
            {
                "source_column": "CORRECTIVE_ACTION",
                "action": "map",
                "canonical_field": "recall_remedy_text",
                "confirmed_by_human": True,
            },
            {
                "source_column": "BGMAN",
                "action": "map",
                "canonical_field": "mfg_begin_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "ODATE",
                "action": "map",
                "canonical_field": "opened_date",
                "confirmed_by_human": True,
            },
            {
                "source_column": "EXTRA_COL",
                "action": "ignore",
                "ignore_reason": "Internal tag not needed in canonical model",
                "confirmed_by_human": True,
            },
        ]

        # 3. Guardrail rejections: unconfirmed, missing ignore_reason, omitted column, duplicate
        unconfirmed = [
            dict(c, confirmed_by_human=False) if i == 0 else c
            for i, c in enumerate(valid_cols)
        ]
        assert (
            client.post(
                f"/api/v1/import-batches/{batch1_id}/mapping",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"preserve_unmapped_in_raw_payload": True, "columns": unconfirmed},
            ).status_code
            == 400
        )

        no_reason = [
            {"source_column": "EXTRA_COL", "action": "ignore", "confirmed_by_human": True}
            if c["source_column"] == "EXTRA_COL"
            else c
            for c in valid_cols
        ]
        assert (
            client.post(
                f"/api/v1/import-batches/{batch1_id}/mapping",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"preserve_unmapped_in_raw_payload": True, "columns": no_reason},
            ).status_code
            == 400
        )

        assert (
            client.post(
                f"/api/v1/import-batches/{batch1_id}/mapping",
                headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
                json={"preserve_unmapped_in_raw_payload": True, "columns": valid_cols[:-1]},
            ).status_code
            == 400
        )

        # 4. Confirm valid mapping + save template v1
        conf1 = client.post(
            f"/api/v1/import-batches/{batch1_id}/mapping",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "preserve_unmapped_in_raw_payload": True,
                "save_as_template_name": "NHTSA Recalls Test",
                "columns": valid_cols,
            },
        )
        assert conf1.status_code == 200, conf1.text
        c1_data = conf1.json()
        assert c1_data["batch"]["status"] == "mapped"
        assert c1_data["template"]["version"] == 1
        tpl1_id = c1_data["template"]["id"]
        assert c1_data["batch"]["mapping_template_id"] == tpl1_id
        assert c1_data["batch"]["mapping_snapshot"]["preserve_unmapped_in_raw_payload"] is True

        # 5. Second batch uses template v1 & creates immutable template v2
        up2 = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("nhtsa_sample_2.tsv", tsv_bytes, "text/tab-separated-values")},
        )
        batch2_id = up2.json()["batch"]["id"]
        client.post(
            f"/api/v1/import-batches/{batch2_id}/inspect",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        sugg2 = client.get(
            f"/api/v1/import-batches/{batch2_id}/mapping-suggestions",
            params={"template_id": tpl1_id},
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        )
        assert sugg2.status_code == 200
        assert sugg2.json()["applied_template_version"] == 1
        sugg2_by_col = {
            s["source_column"]: s for s in sugg2.json()["tabular_files"][0]["suggestions"]
        }
        assert sugg2_by_col["EXTRA_COL"]["suggested_action"] == "ignore"
        assert sugg2_by_col["ODATE"]["suggested_field"] == "opened_date"

        conf2 = client.post(
            f"/api/v1/import-batches/{batch2_id}/mapping",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
            json={
                "preserve_unmapped_in_raw_payload": True,
                "save_as_template_name": "NHTSA Recalls Test",
                "columns": valid_cols,
            },
        )
        assert conf2.status_code == 200
        assert conf2.json()["template"]["version"] == 2

        tpls = client.get(
            "/api/v1/mapping-templates",
            headers={"Authorization": f"Bearer {alpha_tok}", "X-Organization-Id": org_a_id},
        ).json()
        assert [t["version"] for t in tpls] == [2, 1]

        # 6. Cross-tenant & PostgreSQL FORCE RLS on mapping_templates
        assert (
            client.get(
                "/api/v1/mapping-templates",
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).json()
            == []
        )

        # Beta tries creating a batch and borrowing Alpha's template_id -> 404
        up_b = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            data={"source_domain": "nhtsa"},
            files={"file": ("b.tsv", tsv_bytes, "text/tab-separated-values")},
        ).json()
        b_batch_id = up_b["batch"]["id"]
        client.post(
            f"/api/v1/import-batches/{b_batch_id}/inspect",
            headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
        )
        assert (
            client.get(
                f"/api/v1/import-batches/{b_batch_id}/mapping-suggestions",
                params={"template_id": tpl1_id},
                headers={"Authorization": f"Bearer {beta_tok}", "X-Organization-Id": org_b_id},
            ).status_code
            == 404
        )

        with SessionLocal() as db:
            assert db.execute(text("SELECT count(*) FROM mapping_templates")).scalar_one() == 0
            set_tenant_context(db, uuid.UUID(org_b_id))
            assert (
                db.execute(
                    text("SELECT count(*) FROM mapping_templates WHERE organization_id = :aid"),
                    {"aid": org_a_id},
                ).scalar_one()
                == 0
            )
    finally:
        with migrator_engine.begin() as conn:
            for oid in created_org_ids:
                conn.execute(text("DELETE FROM organizations WHERE id = :oid"), {"oid": oid})
            for email in created_emails:
                conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})
        migrator_engine.dispose()
