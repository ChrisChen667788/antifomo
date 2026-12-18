from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.commercial_r9_weekly import ZONE, weekly
from app.services.commercial_weekly_agenda import classify
from test_commercial_business import ctx  # noqa: F401
from test_r15_weekly_plan import create, link


def test_owner_rollup_across_pages_and_stale_check(ctx):
    db, sid, (owner, sales, *_), *_ = ctx
    rows, _ = create(ctx)
    urgent = weekly(sid, db, owner, plan=True, focus="urgent")
    assert {str(row.id) for row in rows} <= {r["id"] for r in urgent["items"]}
    initial = weekly(sid, db, owner, plan=True)
    assert initial["agenda"]["counts"]["urgent"] == urgent["total"]
    assert initial["agenda"]["rows"] == initial["total"]
    link(ctx, rows[0], rows[1])
    view = weekly(sid, db, owner, plan=True, limit=1, focus="dependency")
    item = view["agenda"]
    assert len(view["items"]) == item["rows"] == 1
    assert item["counts"]["dependency"] == 1
    assert view["items"][0]["id"] == str(rows[1].id)
    assert "agenda_rows" not in view
    args = dict(plan=True, focus="dependency", brief_digest=item["fingerprint"])
    report = weekly(sid, db, owner, **args)
    assert report["external_actions"] == 0 and report["groups"][0]["issue"] == "blocked"
    for private in (str(rows[1].id), str(rows[1].owner_id), "乙联调", "合成协调决定"):
        assert private not in str(report)
    with pytest.raises(HTTPException) as exc:
        weekly(sid, db, sales, **args)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        weekly(sid, db, owner, **args, export=True)
    assert exc.value.status_code == 422
    link(ctx, rows[0], rows[2])
    with pytest.raises(HTTPException) as exc:
        weekly(sid, db, owner, **args)
    assert exc.value.status_code == 409
    next_page = weekly(sid, db, owner, plan=True, limit=1, offset=1, focus="dependency")
    assert next_page["agenda"]["counts"]["dependency"] == next_page["total"] == 2
    assert len(next_page["items"]) == 1


def test_urgent_includes_boundary_not_completed_or_abandoned():
    now = datetime.now(ZONE)
    task = SimpleNamespace(status="open", owner_id=None, due_at=now + timedelta(days=2))
    assert classify(task, "returned", now.date()) == ["urgent", "owner", "handoff"]
    task.due_at += timedelta(days=1)
    assert classify(task, "blocked", now.date()) == ["owner", "dependency"]
    assert classify(task, "abandoned", now.date()) == []
    task.status = "completed"
    assert not classify(task, "pending", now.date())
