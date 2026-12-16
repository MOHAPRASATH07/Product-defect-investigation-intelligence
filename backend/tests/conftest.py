"""Pytest session enforcement helpers (fail CI when required live DB tests are skipped)."""

from __future__ import annotations

import os

import pytest


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if os.getenv("SQIP_REQUIRE_LIVE_DB_TESTS", "0") != "1":
        return
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    if tr is None:
        return
    skipped = tr.stats.get("skipped", [])
    if skipped:
        tr.write_sep(
            "=",
            f"ERROR: SQIP_REQUIRE_LIVE_DB_TESTS=1 forbids skipped tests (skipped={len(skipped)})",
        )
        if exitstatus == 0:
            session.exitstatus = 1
