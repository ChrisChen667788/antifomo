"""HTTP integration over isolated team fixtures. No external provider calls."""

import json
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from app.services import commercial_ted_search as ted
from app.services import commercial_wave_radar as radar
from fastapi import HTTPException
from test_commercial_r7_radar import capture, ok, restrict
from test_commercial_ted_search import ROW
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r15_trial import Trial


def call(team, action, params=None, actor="admin", status=200):
    req, ids = team
    res = req(
        actor,
        "POST",
        f"/api/commercial/spaces/{ids['space']}/review-lab/radar",
        {"action": action, "params": params or {}},
    )
    assert res.status_code == status, res.text[:300]
    if status == 200:
        assert "no-store" in res.headers["cache-control"]
    return res.json()


def version(revision, **kwargs):
    return {"revision": revision, "idempotency_key": uuid4().hex, **kwargs}


def plan(**kwargs):
    return {
        "countries": ["FRA", "DEU"],
        "start": "2025-02-06",
        "end": "2025-02-07",
        "skip_dates": ["2025-02-07"],
        "cpv": "72000000",
        "pages": 2,
        "limit": 1,
        **kwargs,
    }


def fake(clock, *rows):
    replies = iter(rows)
    requests = []

    def fetch(query):
        requests.append(query)
        total, notices = next(replies)
        return json.dumps(
            {"notices": notices, "totalNoticeCount": total, "timedOut": False}
        ).encode()

    clock.setattr(ted, "fetch", fetch)
    clock.setattr(ted, "COOLDOWN_SECONDS", 0)
    return requests


def test_queue_ownership_explicit_approval_paging_and_local_code_selection(
    team, monkeypatch
):
    contents = [
        ROW,
        {
            **ROW,
            "publication-number": "4-2025",
            "classification-cpv": ["72300000", "81000000"],
        },
    ]
    requests = fake(monkeypatch, (2, contents[:1]), (0, []), (2, contents[1:]))
    call(team, "queue", actor="external", status=403)
    assert call(team, "queue") == {"revision": 0, "batch": None}
    for bad in (
        {"budget": 3},
        {"confirmed": False},
        {"confirmed": 1},
        {"plan": plan(countries=["FRA", "FRA"])},
    ):
        call(
            team,
            "plan",
            {**version(0, plan=plan(), confirmed=True, budget=4), **bad},
            status=422,
        )
    created = call(team, "plan", version(0, plan=plan(), confirmed=True, budget=4))
    assert created["revision"] == 1 and created["batch"]["pending"] == "FRA/2025-02-06"
    assert created["batch"]["days"]["2025-02-07"]["status"] == "skipped"
    assert not requests and not call(team, "queue", actor="editor")["batch"]
    first = version(1, confirmed=True)
    call(team, "advance", version(1, confirmed=False), status=422)
    a = call(team, "advance", first)
    assert a["batch"]["pending"] == "DEU/2025-02-06"
    call(team, "advance", first, status=409)
    paused = call(team, "pause", version(a["revision"]))
    assert call(team, "queue") == paused
    call(team, "advance", version(paused["revision"], confirmed=True), status=409)
    resumed = call(team, "resume", version(paused["revision"]))
    b = call(team, "advance", version(resumed["revision"], confirmed=True))
    assert b["batch"]["calendar"]["2025-02-06"]["DEU"]["status"] == "empty"
    assert b["batch"]["pending"] == "FRA/2025-02-06"
    c = call(team, "advance", version(b["revision"], confirmed=True))
    assert c["batch"]["pending"] is None and c["batch"]["distinct_notice_numbers"] == 2
    assert [t["page"] for t in requests] == [1, 1, 2]
    f = {"revision": c["revision"], "include": ["72200000"], "exclude": ["81000000"]}
    result = call(team, "filter", f)["batch"]
    assert [a["decision"] for a in result["notices"]] == ["candidate", "excluded"]
    assert [s["code"] for s in result["observed_subcode_preview"]] == [
        "72200000",
        "72300000",
    ]
    for codes in (["81000000"], ["72312345"]):
        call(team, "filter", {**f, "include": codes}, status=422)
    assert len(requests) == 3


def test_failed_read_pauses_for_explicit_retry(team, monkeypatch):
    q = call(
        team, "plan", version(0, plan=plan(countries=["FRA"]), confirmed=True, budget=2)
    )

    def failed(*args):
        raise HTTPException(502, {"code": "limited"})

    with monkeypatch.context() as m:
        m.setattr(ted, "search", failed)
        r = call(team, "advance", version(q["revision"], confirmed=True))
    assert r["batch"]["days"]["2025-02-06"]["status"] == "failed"
    assert r["batch"]["retry"] and not r["batch"]["pending"]
    call(team, "advance", version(r["revision"], confirmed=True), status=409)
    hits = fake(monkeypatch, (0, []))
    fixed = call(team, "retry", version(r["revision"], confirmed=True))
    assert (
        not fixed["batch"]["retry"]
        and fixed["batch"]["attempts"] == 2
        and len(hits) == 1
    )


def test_provider_lease_and_changed_page_are_never_silent(team, monkeypatch):
    hit = fake(monkeypatch, (2, [ROW]), (3, [ROW]))
    monkeypatch.setattr(ted, "COOLDOWN_SECONDS", 60)
    call(
        team, "plan", version(0, plan=plan(countries=["FRA"]), confirmed=True, budget=2)
    )
    r = call(team, "advance", version(1, confirmed=True))
    call(team, "advance", version(r["revision"], confirmed=True), status=429)
    assert len(hit) == 1 and call(team, "queue") == r
    monkeypatch.setattr(ted.lease, "describe", lambda *args, **kwargs: None)
    monkeypatch.setattr(ted.lease, "reserve", lambda *args, **kwargs: "isolated")
    last = call(team, "advance", version(r["revision"], confirmed=True))["batch"]
    assert len(hit) == 2 and last["cells"]["changed"] == 1 and not last["pending"]


def test_edition_and_deadline_review_does_not_persist_or_echo_xml(team, monkeypatch):
    import subprocess
    import sys

    cli = Path(__file__).resolve().parents[2] / "scripts/next_wave/notices.py"

    def example(key):
        return subprocess.check_output(
            [sys.executable, "-B", str(cli), "example", key]
        ).decode()

    raw = example("xml")
    form = json.loads(example("plan"))

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return datetime(2026, 4, 10, tzinfo=UTC)

    monkeypatch.setattr(radar, "datetime", Clock)
    result = call(team, "dossier", {"files": [raw], "plan": form})
    assert result["corrections"][0]["parent"] == form["original"]
    assert result["translations"][0]["alignment"] == "candidate"
    first = result["lots"][0]
    assert first["checks"][0]["appointment"].startswith("2026-05-10")
    assert first["checks"][0]["proposed"].startswith("2026-05-13")
    assert first["bidders"][0]["criteria"][0]["issues"] == ["coverage_gap"]
    assert first["bidders"][1]["criteria"][0]["issues"] == ["missing_evidence"]
    assert all(b["eligibility"] is None for b in first["bidders"])
    assert not result["appointments_changed"] and not result["automatic_bid"]
    bad = call(
        team, "dossier", {"files": ["private raw value"], "plan": form}, status=422
    )
    assert "private raw" not in str(bad)

    def changed(before, after):
        altered = raw.replace(before, after, 1)
        adjusted = deepcopy(form)
        for entry in adjusted["publications"]:
            entry["source"]["xml_sha256"] = sha256(altered.encode()).hexdigest()
        return call(team, "dossier", {"files": [altered], "plan": adjusted})

    assert "translation_conflict" in changed("BUYER-A", "BUYER-B")["blockers"]
    assert "correction_unresolved" in changed("DEMO-01", "DEMO-03")["blockers"]
    assert call(team, "queue")["revision"] == 0


def test_daily_costing_requires_two_reviewers_current_manifest_and_sources(team):
    t = Trial(team)
    meta = call(team, "trials")["trials"][0]
    assert not meta["ready"] and "totals" not in meta
    opts = {"trial_ids": [meta["id"]], "hourly_fen": 12000, "per_item_fen": 20}
    call(team, "cost", opts, status=409)
    t.review()
    result = call(team, "cost", opts)
    item = result["comparisons"][0]
    assert item["excluded"] == 1 and item["new"]["valid"] == 2
    assert item["new"]["minutes"] == 8 and item["new"]["cny_per_valid"] == "8.50"
    assert result["estimated"] and not result["combined"]
    call(team, "cost", {**opts, "trial_ids": [meta["id"]] * 2}, status=422)
    call(team, "cost", opts, actor="external", status=403)
    restrict(t.req, t.source)
    assert not call(team, "trials", actor="editor")["trials"]
    call(team, "cost", opts, status=409)


def test_ccgp_source_checks_real_grant_and_anchor_prevents_auto_rebind(
    team, monkeypatch
):
    req, ids = team
    calls = []

    def read(url, *args, **kwargs):
        calls.append(url)
        return {
            "body": "<div class='vF_detail_content'>合成测试项目软件采购公告。交付期限为六个月，质量验收由业务方组织。该项目分为三个独立标包，按预算分项核验。</div>"
        }

    monkeypatch.setattr(radar.intelligence, "http_read", read)
    root = "https://www.ccgp.gov.cn/cggg/zygg/gkzb/"
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "合成站点",
                "entry_url": root,
                "approved_domains": ["www.ccgp.gov.cn"],
                "parser_key": "ccgp",
                "path_prefixes": ["/cggg/zygg/gkzb"],
                "kind": "procurement",
                "status": "active",
                "authorization_ref": "isolated",
                "idempotency_key": "ccgp-wave",
            },
        )
    )
    doc = capture(
        req,
        src,
        "公开项目公告",
        "202612/t20261201_11111.htm",
        "合成测试项目软件采购公告。交付期限为六个月，质量验收由业务方组织。该项目分为三个独立标包，按预算分项核验。",
    )
    assert call(team, "sources")["sources"][0]["id"] == doc["id"]
    opts = {
        "signal_id": doc["id"],
        "revision_id": doc["revision_id"],
        "confirmed": True,
    }
    call(team, "recheck", {**opts, "revision_id": str(uuid4())}, status=409)
    call(team, "recheck", {**opts, "confirmed": False}, status=422)
    call(team, "recheck", {**opts, "candidate": "https://other.invalid"}, status=422)
    url = root + "202612/t20261202_22222.htm"
    call(
        team, "recheck", {**opts, "candidate": url.replace("zygg", "dfgg")}, status=422
    )
    assert not calls
    result = call(team, "recheck", {**opts, "candidate": url})
    assert (
        result["state"] == "same"
        and result["review"]
        and not result["replacement_approved"]
    )
    assert calls == [url]
    restrict(req, src)
    assert call(team, "sources", actor="editor")["sources"] == []
    call(team, "recheck", opts, actor="editor", status=403)
