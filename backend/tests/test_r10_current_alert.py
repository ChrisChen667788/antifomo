from datetime import UTC, datetime, timedelta

from test_r5_commercial_journey import team
from test_commercial_r7_radar import capture, ok, restrict, source
from test_commercial_r8_radar import BODY

from app.services import commercial_track_subscriptions as tracks


def test_health_alert_uses_current_authorized_revision_after_historical_runs(team, monkeypatch):
    req, ids = team
    src = source(team, "procurement")
    origin = capture(req, src, "采购公告", "origin", BODY)
    root = f"/api/commercial/spaces/{ids['space']}"
    track = ok(req("editor", "POST", root + "/tracks", dict(name="软件", terms=["软件"], source_ids=[src["id"]], idempotency_key="watch")))
    health = root + "/tracks/" + track["id"] + "/health"
    ok(req("editor", "POST", root + "/radar-work/signals/" + origin["id"] + "/actions",
           dict(action="claim", expected_revision=0, idempotency_key="claim")))
    change = capture(req, src, "第一版更正公告", "change", BODY + "\n修订一", "r1")
    later = capture(req, src, "再次更正公告", "change", BODY + "\n修订二", "r2")

    # The public run reader supplies immutable revisions newest first. After these
    # observations, a different authorized intake publishes a third revision of the same notice.
    now = datetime.now(UTC)
    runs = []
    for offset, captured in enumerate((later, change)):
        at = now - timedelta(minutes=offset)
        runs.append(dict(status="succeeded", errors=[], coverage="covered", sources=[{"status":"succeeded"}], queries=[],
                         created_at=at, updated_at=at, candidates=[dict(signal_id=captured["id"], stage="correction",
                         revision_id=captured["revision_id"], title=captured["title"])]))
    monkeypatch.setattr(tracks, "history", lambda *args: {"items":runs})
    current = capture(req, src, "当前终止公告", "change", BODY + "\n终止", "r3")
    alerts = ok(req("editor", "GET", health))["alerts"]
    assert alerts == [dict(claimed_signal_id=origin["id"], owner_id=ids["editor"], stage="termination",
                          signal_id=current["id"], revision_id=current["revision_id"], title=current["title"])]
    restrict(req, src)
    assert not ok(req("editor", "GET", health))["alerts"]
