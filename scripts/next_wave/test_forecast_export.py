"""Manual integration test against a migrated scratch owner workspace.

Activate with AF_FORECAST_EXPORT_TEST=1, from backend with its pytest environment.
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

if os.getenv("AF_FORECAST_EXPORT_TEST") != "1":
    pytest.skip("requires backend scratch database fixtures", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "tests"))
from forecast_review import report
from forecast_silence import silence
from test_r15_frozen_pipeline import (  # noqa: F401
    api,
    fixture,
    ok,
    portfolio_archive,
    team,
)


def test_owner_exports(team, monkeypatch):  # noqa: F811
    req, ids = team
    root, source, _, add, snapshot, fact, _ = fixture(team)
    now = datetime.now(api.ZONE)

    class Clock:
        days = 4

        @classmethod
        def now(cls, zone):
            return now - timedelta(days=cls.days)

    monkeypatch.setattr(api, "datetime", Clock)
    deal = add("合成测试", "预计签约额 80 CNY。")
    forecast = fact(
        deal, "forecast", "预计签约额", currency="CNY", value="80", confidence="likely"
    )
    base = ok(snapshot("frozen-a", forecast))["id"]
    Clock.days = 0
    ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{source}/imports",
            {
                "title": "合成测试",
                "url": "https://rfp.example/new/合成测试",
                "body": "未中标。",
                "authorization_ref": "owned-sample",
                "idempotency_key": "update-frozen-b",
            },
        )
    )
    decline = fact(deal, "declined", "未中标")
    final = ok(snapshot("frozen-b", decline))["id"]
    archived = portfolio_archive(req, ids)
    first = archived[base]
    data = report(
        first,
        archived[final],
        space=ids["space"],
        baseline=base,
        cutoff=first["data"]["as_at"],
    )
    assert data["loss_counts"] == {"unknown_reason": 1}
    assert data["amounts"][0]["forecast_minus_signed"] == "80.00"
    current = ok(req("admin", "GET", root + "/pipeline"))
    projects = [r["opportunity_id"] for r in current["items"]]
    overview = silence(
        current,
        {"space_id": ids["space"], "rows": [], "plans": []},
        space=ids["space"],
        projects=projects,
        captured_at=now.isoformat(),
    )
    assert len(overview["items"]) == len(projects)
