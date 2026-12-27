"""Role practices use two synthetic projects. No external memory or model services."""

from uuid import uuid4

from app.services.commercial_v4_methods import flags
from test_commercial_r7_radar import capture, ok
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r21_lessons import observe, submit
from test_r21_promises import office as office  # noqa: PLC0414


def test_446_redaction():
    assert flags(
        {
            "question": "Visit https://private.example at 8",
            "handoff": "Please check ABC-123",
            "stop": "提前核对华东信息",
        },
        ["华东信息"],
    ) == ["question", "handoff", "stop"]
    assert not flags({"condition": "未确认实际验收人时"}, ["华东信息"])


def test_445_458_explicit_review_scope_and_retirement(office):
    w = office
    req = w["request"]
    ids = w["ids"]
    path = w["path"] + "/lessons/methods"
    entry = submit(w, "admin", **observe(w))["entries"][0]["id"]

    def call(action, revision=0, actor="admin", url=path, **fields):
        return req(
            actor,
            "POST",
            url,
            {
                "action": action,
                "expected_revision": revision,
                "idempotency_key": str(uuid4()),
                **fields,
            },
        )

    template = {
        "entry": entry,
        "condition": "未确认验收角色",
        "question": "谁对验收结果负责",
        "stop": "项目已签收",
        "handoff": "列出待确认问题",
        "verify": "请实际负责人确认",
        "stage": "lead",
        "region": "CN",
        "days": 30,
        "audience": [ids["admin"]],
    }
    assert call("draft", **template).status_code == 409
    submit(w, "manager", action="approve", expected_revision=1, entry=entry)
    assert call("draft", **{**template, "audience": []}).status_code == 422
    item = ok(call("draft", **{**template, "condition": "https://private.example"}))
    mid = item["id"]
    assert (
        call("publish", 1, actor="manager", entry=entry, reason="reviewed").status_code
        == 422
    )
    ok(call("rewrite", 1, **template))
    assert call("publish", 2, entry=entry, reason="reviewed").status_code == 403
    ok(call("publish", 2, actor="manager", entry=entry, reason="reviewed"))
    assert not ok(req("admin", "GET", path))["suggestions"]
    assert call("simulate", method_id=mid, version=3).status_code == 409
    assert (
        ok(call("simulate", method_id=mid, version=3, consent=True))["status"]
        == "local_replay"
    )
    assert ok(call("stop", 1, method_id=mid, version=3))["status"] == "stopped"
    notice = capture(
        w["req"],
        w["src"],
        "Training service",
        "second",
        "Confirm the training timetable.",
    )
    other = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": w["opp"]["account_id"],
                "signal_id": notice["id"],
                "title": "Second project",
                "owner_id": ids["editor"],
                "next_action": "Check dates",
                "reason": "Different notice",
                "idempotency_key": "second-opp",
            },
        )
    )
    url = "/api/commercial/opportunities/" + other["id"] + "/lessons/methods"
    assert not ok(req("editor", "GET", url))["suggestions"]
    assert not ok(req("admin", "GET", url + "?region=SG"))["suggestions"]
    hints = ok(req("admin", "GET", url))["suggestions"]
    assert len(hints) == 1 and hints[0]["fields"]["verify"] == template["verify"]
    assert w["opp"]["id"] not in str(hints) and w["signal"]["title"] not in str(hints)
    use = {"method_id": mid, "version": 3, "region": "CN"}
    ok(call("select", url=url, **use))
    ok(call("verify", 1, url=url, outcome="rework", **use))
    assert call("review", 2, url=url, outcome="rework", **use).status_code == 403
    ok(call("withdraw", 3, entry=entry, reason="outdated"))
    assert call("select", url=url, **use).status_code == 404
    current = ok(req("admin", "GET", url))
    assert current["uses"][0]["status"] == "recheck" and not current["suggestions"]
    assert (
        call("simulate", 2, method_id=mid, version=3, consent=True).status_code == 409
    )


def test_456_458_no_acceptance_without_readback_and_stop_blocks_retries():
    import pytest
    from app.services.commercial_runtime import digest
    from app.services.commercial_v4_memory_trial import FIELDS, Rehearsal

    box = Rehearsal()
    body = {
        "fields": {k: "通用方法" for k in FIELDS},
        "job": "sales",
        "region": "CN",
        "stage": "lead",
        "purpose": "discovery",
        "expires": "2030-01-02",
        "scope": "authorized",
        "version": 1,
    }
    with pytest.raises(PermissionError):
        box.accept(body)
    token = box.accept(body, enabled=True, consent=True)
    assert token == box.accept(body, enabled=True, consent=True)
    expected = digest(body["fields"])
    assert box.status(token, "authorized", expected) == "accepted_only"
    with pytest.raises(PermissionError):
        box.index(token, "authorized", current=False)
    box.index(token, "authorized", current=True)
    assert (
        box.status(token, "authorized", expected) == "verified_locally"
        and box.status(token, "other", expected) == "unverified"
    )
    assert box.stop(token)["external"] == "not_connected"
    with pytest.raises(PermissionError):
        box.accept(body, enabled=True, consent=True)


def test_459_separate_synthetic_and_field_paired_observations():
    from app.services.commercial_v4_memory_trial import compare, order

    rows = [
        {
            "arm": arm,
            "role": "sales",
            "project": "demo",
            "task": "first",
            "kind": "synthetic",
            "independent": True,
            "seconds": 12,
            "cost_minor": 1,
            "misses": 0,
            "obsolete": 0,
            "unauthorized": False,
            "can_stop": True,
        }
        for arm in order(1)
    ]
    human = {**rows[0], "kind": "human", "can_stop": False}
    result = compare([*rows, human])
    assert result[0]["matched"] == 0 and result[0]["decision"] == "blocked"
    assert result[1]["matched"] == 1 and result[1]["decision"] == "keep_local"


def test_448_merge_two_approved_observations_requires_exact_predecessor(office):
    w = office
    req = w["request"]
    ids = w["ids"]
    first = submit(w, "admin", **observe(w))["entries"][0]["id"]
    submit(w, "manager", action="approve", entry=first, expected_revision=1)
    initial = w["path"] + "/lessons/methods"

    def call(url, actor, action, rev, **kwargs):
        return req(
            actor,
            "POST",
            url,
            {
                "action": action,
                "expected_revision": rev,
                "idempotency_key": str(uuid4()),
                **kwargs,
            },
        )

    form = {
        "entry": first,
        "condition": "缺少验收角色",
        "question": "谁批准",
        "stop": "已验收",
        "handoff": "问题清单",
        "verify": "双人核对",
        "stage": "lead",
        "region": "CN",
        "days": 20,
        "audience": [ids["admin"]],
    }
    method = ok(call(initial, "admin", "draft", 0, **form))
    ok(call(initial, "manager", "publish", 1, entry=first, reason="reviewed"))
    notice = capture(
        w["req"],
        w["src"],
        "New system services",
        "other-project",
        "Independent testing after delivery.",
    )
    other = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": w["opp"]["account_id"],
                "signal_id": notice["id"],
                "title": "Second project",
                "owner_id": ids["editor"],
                "next_action": "Confirm evidence",
                "reason": "Second notice",
                "idempotency_key": "notice2",
            },
        )
    )
    path = "/api/commercial/opportunities/" + other["id"]
    for role in ("legal", "finance", "manager"):
        url = path + "/staffing"
        ok(
            call(
                url,
                "admin",
                "grant",
                ok(req("admin", "GET", url))["revision"],
                role=role,
                user_id=ids[role],
            )
        )
    terms = {
        **w["terms"],
        "span_id": notice["spans"][0]["id"],
        "quote": notice["spans"][0]["text"],
        "quote_ref": "Q-102",
    }
    url = path + "/promises"
    step = ok(
        call(
            url,
            "admin",
            "submit",
            0,
            signal_revision=notice["revision_id"],
            terms=terms,
        )
    )
    for action, actor in (
        ("review", "legal"),
        ("review", "finance"),
        ("review", "delivery"),
        ("issue", "manager"),
        ("offer", "admin"),
        ("receive", "delivery"),
    ):
        review = (
            {"department": actor, "decision": "approve"} if action == "review" else {}
        )
        step = ok(
            call(
                url,
                actor,
                action,
                step["revision"],
                signal_revision=notice["revision_id"],
                note="Second project",
                **review,
            )
        )
    url = path + "/lessons"
    row = ok(
        call(
            url,
            "admin",
            "observe",
            0,
            job="sales",
            impact="no_change",
            proposal_revision=step["revision"],
            source_revision=notice["revision_id"],
        )
    )["entries"][0]
    ok(call(url, "manager", "approve", 1, entry=row["id"]))
    url += "/methods"
    ok(
        call(
            url,
            "admin",
            "draft",
            0,
            **{**form, "entry": row["id"], "stop": "尚未验收", "verify": "三方确认"},
        )
    )
    current = ok(req("manager", "GET", url))["own"][0]
    assert current["comparisons"][0]["differences"] == ["stop", "verify"]
    choice = {
        "entry": row["id"],
        "reason": "reviewed",
        "resolution": "merge",
        "predecessor": method["id"],
        "rationale": "counterexample",
        "keep": ["stop"],
    }
    assert (
        call(url, "manager", "publish", 1, **choice, predecessor_revision=1).status_code
        == 409
    )
    assert ok(req("admin", "GET", initial))["own"][0]["status"] == "published"
    ok(call(url, "manager", "publish", 1, **choice, predecessor_revision=2))
    current = ok(req("manager", "GET", url))["own"][0]
    assert (
        current["current"]
        and current["fields"]["verify"] == "三方确认"
        and current["fields"]["stop"] == "已验收"
    )
    assert ok(req("admin", "GET", initial))["own"][0]["status"] == "superseded"
    submit(w, "admin", action="withdraw", entry=first, expected_revision=2)
    assert not ok(req("manager", "GET", url))["own"][0]["current"]


def test_451_453_no_cross_lot_or_superseded_schedule():
    import pytest
    from app.services import commercial_v4_method_links as links
    from fastapi import HTTPException

    row = {
        "page": 2,
        "part": 1,
        "line": 4,
        "ref": "r1",
        "needs_proof": True,
        "status": "respond",
        "required": ["authorization"],
    }
    volume = {
        "block": False,
        "lot": "2",
        "id": "v",
        "parts": [{"readable": True}],
        "rows": [row, {**row, "status": "approved"}],
    }
    book = {"volumes": [volume], "basis": "A", "revision": 1}
    targets = list(links.gaps(book))
    assert len(targets) == 1 and targets[0]["lot"] == "2"
    with pytest.raises(HTTPException):
        links.bind(list(links.gaps({**book, "revision": 2})), "sa", targets[0]["pin"])
    board = {
        "revision": 3,
        "state": "blocked",
        "signal": {"revision_id": "s"},
        "handoff": {"status": "returned", "field": "risk", "release_revision": 2},
    }
    assert links.handoff(board)[0]["field"] == "risk"
    board["ticket"] = {
        "id": "ticket",
        "contract": {"revision": 1},
        "current_revision": 1,
        "state": "open",
        "owner_id": "A",
        "pending": "B",
        "events": [],
        "sla_minutes": 45,
    }
    assert links.shift(board, "C", False) == []
    assert links.shift(board, "B", False)[0]["sla_minutes"] == 45
    board["ticket"]["current_revision"] = 2
    assert links.shift(board, "A", False) == []
