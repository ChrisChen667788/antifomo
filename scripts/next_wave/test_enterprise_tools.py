"""The af.tool.2 team boundary, distinct from the standalone guarded CLI."""

import json
from copy import deepcopy
from hashlib import sha256
from itertools import count
from uuid import uuid4

import enterprise_tools as tools
import guarded
import pytest


@pytest.fixture
def admin():
    owner, member, editor = (str(uuid4()) for _ in range(3))
    source = {
        "revision": 8,
        "title": "仓储系统升级 📦",
        "stage": "资格复核",
        "next_action": "向负责团队核对交期",
        "private": "非授权字段",
    }
    return {
        "actor": owner,
        "admins": [owner],
        "editors": [owner, member, editor],
        "space": str(uuid4()),
        "project": str(uuid4()),
        "region": "SG",
        "basis": guarded.digest(source),
        "_source": source,
        "_tickets": {k: guarded.digest([k, "editor"]) for k in (owner, member, editor)},
        "now": "2026-12-30T00:00:00+00:00",
        "rev": 0,
    }


@pytest.fixture
def author(admin):
    return {**admin, "actor": admin["editors"][1]}


def command(ctx, state, action):
    return deepcopy(
        next(
            row["cmd"]
            for row in tools.examples(ctx, state)
            if row["cmd"]["action"] == action
        )
    )


def reject(ctx, state, cmd):
    before = deepcopy(state)
    with pytest.raises((ValueError, KeyError)):
        tools.run(ctx, state, cmd)
    assert state == before


def install(admin, *, task="visit_preparation", version="1.0.0", limits=None):
    cmd = command(admin, {}, "install")
    cmd["plugin"].update(task=task, version=version)
    cmd["budget"].update(limits or {})
    state = {}
    tools.run(admin, state, cmd)
    return state


def test_549_plugin_inventory_does_not_grant_or_execute(admin):
    state = {}
    request = command(admin, state, "inventory")
    result = tools.run(admin, state, request)
    assert result["blocked"] == 1 and not result["executed"] and not state
    row = result["rows"][0]
    assert not row["access_granted"] and "unsupported_old_effect" in row["issues"]
    request["inventory"]["plugins"][0]["observed"]["effects"].remove("issue.send")
    result = tools.run(admin, state, request)
    assert result["rows"][0]["status"] == "manual_review"
    assert not result["rows"][0]["access_granted"] and not state
    reject(admin, state, {**request, "execute": True})


def test_600_admin_conversion_and_manual_rollback(admin, author):
    state = {}
    cmd = command(admin, state, "install")
    reject(author, state, cmd)
    reject(admin, state, {"action": "install", "plugin": cmd["plugin"]})
    converted = tools.run(admin, state, cmd)
    assert converted["manifest"]["protocol"] == "af.tool.2"
    assert converted["fingerprint"] == guarded.digest(converted["manifest"])
    rollback = command(admin, state, "rollback")
    reject(admin, state, dict(rollback, fingerprint="a" * 64))
    reject(author, state, rollback)
    result = tools.run(admin, state, rollback)
    assert result["plugin"] == cmd["plugin"] and not result["legacy_callable"]
    assert (
        "active" not in state
        and state["retired"][0]["fingerprint"] == converted["fingerprint"]
    )
    reject(admin, state, {"action": "preview", "remove": []})


@pytest.mark.parametrize(
    "bad",
    [
        {"permissions": ["evidence.read", "issue.sign"]},
        {"optional": ["private"]},
        {"required": ["title", "title"]},
        {"human_confirmation": False},
        {"dependencies": ["crm"]},
    ],
)
def test_600_undeclared_fields_rights_or_approval_rejected(admin, bad):
    cmd = command(admin, {}, "install")
    cmd["declaration"].update(bad)
    reject(admin, {}, cmd)


def test_601_preview_has_no_hidden_context_and_cannot_remove_required(admin, author):
    state = install(admin)
    before = deepcopy(state)
    preview = command(author, state, "preview")
    full = tools.run(author, state, preview)
    assert set(full["fields"]) == {"title", "stage", "next_action"}
    assert "非授权字段" not in str(full) and state == before
    selected = tools.run(author, state, dict(preview, remove=["next_action"]))
    assert set(selected["fields"]) == {"title", "stage"}
    for bad in (
        {"remove": ["stage"]},
        {"remove": ["next_action", "next_action"]},
        {"remove": ["private"]},
        {"context": {"title": "换题"}},
        {"grant": {"offline": False}},
    ):
        reject(author, state, {**preview, **bad})
    reject({**author, "_source": {"title": "缺少阶段"}}, state, preview)


@pytest.mark.parametrize(
    ("key", "reason"),
    [("calls", "calls"), ("milliseconds", "timeout"), ("memory_mb", "memory")],
)
def test_602_budget_stops_with_no_partial_delivery(
    admin, author, key, reason, monkeypatch
):
    cmd = command(admin, {}, "install")
    cmd["budget"][key] = tools.BUDGET[key] + 1
    reject(admin, {}, cmd)
    state = install(admin, limits={key: 1})
    if key == "milliseconds":
        clock = count(0, 2_000_000)
        monkeypatch.setattr(guarded, "monotonic_ns", lambda: next(clock))
    if key == "memory_mb":
        monkeypatch.setattr(guarded, "memory_bytes", lambda: 1024 * 1024 + 1)
    draft = command(author, state, "draft")
    before = deepcopy(state)
    result = tools.run(author, state, dict(draft, stop_after=3))
    assert result["status"] == "limited" and result["reason"] == reason
    assert not ({"checkpoint", "verified_fields", "job"} & set(result))
    assert state == before


def test_602_resume_cannot_reset_call_budget(admin, author):
    state = install(admin, limits={"calls": 1})
    paused = tools.run(author, state, command(author, state, "draft"))
    assert paused["status"] == "paused"
    before = deepcopy(state)
    later = {**author, "now": "2026-12-30T00:00:01Z"}
    limited = tools.run(later, state, command(later, state, "resume"))
    assert limited["status"] == "limited" and limited["reason"] == "calls"
    assert state == before


def test_603_declared_external_dependency_is_blocked_offline(admin, author):
    state = {}
    cmd = command(admin, state, "install")
    cmd["declaration"]["permissions"].append("network.request")
    cmd["declaration"]["dependencies"] = ["catalogue"]
    tools.run(admin, state, cmd)
    for action in ("preview", "draft"):
        attempt = command(author, state, action)
        result = tools.run(author, state, attempt)
        assert result["status"] == "external_blocked" and result["dependencies"] == [
            "catalogue"
        ]
        assert "fields" not in result and "runs" not in state
        reject(author, state, {**attempt, "offline": False})


@pytest.mark.parametrize("task", ["issue", "customer", "contract"])
def test_604_sensitive_actions_only_create_reviewable_drafts(admin, author, task):
    state = install(admin, task=task)
    request = dict(command(author, state, "draft"), stop_after=3)
    for forbidden in ("approve", "send", "sign"):
        reject(author, state, dict(request, action=forbidden))
    result = tools.run(author, state, request)
    assert result["status"] == "draft_only" and result["task"] == task
    assert (
        result["needs_human_review"] and not result["approved"] and not result["sent"]
    )
    assert result["checkpoint"]["actor"] == "model"
    assert author["_source"]["title"] not in str(state["runs"])


def test_605_resume_after_reload_rechecks_identity_scope_source_time_and_acl(
    admin, author
):
    state = install(admin)
    paused = tools.run(
        author, state, dict(command(author, state, "draft"), remove=["next_action"])
    )
    assert paused["status"] == "paused"
    state = json.loads(json.dumps(state))
    resume = command(author, state, "resume")
    reject(author, state, resume)  # No fresher permission observation.
    later = {**author, "now": "2026-12-30T00:01:00Z"}
    for patch in (
        {"actor": admin["actor"]},
        {"project": str(uuid4())},
        {"space": str(uuid4())},
        {"_tickets": {}},
        {"_tickets": {author["actor"]: "a" * 64}},
        {"basis": "a" * 64},
        {"_source": {**later["_source"], "title": "已修改"}},
    ):
        reject(later | patch, state, resume)
    completed = tools.run(later, state, resume)
    assert completed["job"] == paused["job"] and len(state["runs"]) == 1
    assert set(completed["verified_fields"]) == {"title", "stage"}
    assert completed["checkpoint"]["started_at"] == author["now"]
    reject(later, state, resume)


def test_605_reinstall_does_not_revive_same_manifest_generation(admin, author):
    state = install(admin)
    tools.run(author, state, command(author, state, "draft"))
    resume = command(author, state, "resume")
    old = state["active"]["generation"]
    tools.run(admin, state, command(admin, state, "rollback"))
    tools.run(admin, state, command(admin, state, "install"))
    assert state["active"]["generation"] != old
    for reader in (author, admin):
        assert not any("job" in entry["cmd"] for entry in tools.examples(reader, state))
    reject({**author, "now": "2026-12-30T00:01:00Z"}, state, resume)


def test_606_linked_evidence_history_and_stale_content_suppression(admin, author):
    state = install(admin, version="2.4.1")
    created = tools.run(
        author, state, dict(command(author, state, "draft"), stop_after=3)
    )
    trace = command(admin, state, "trace")
    before = deepcopy(state)
    report = tools.run(admin, state, trace)
    assert report["version"] == "2.4.1" and report["status"] == "historical"
    prior = created["checkpoint"]["input_digest"]
    for step in report["steps"]:
        source = admin["_source"][step["field"]]
        assert step["previous"] == prior and step["text"] == source
        assert step["address"]["expected_text"] == sha256(source.encode()).hexdigest()
        assert step["address"]["schema_version"] == "af.ref.2"
        assert (
            step["address"]["project_id"] == admin["project"]
            and step["address"]["revision"] == admin["basis"]
        )
        assert (step["start"], step["end"]) == (0, len(source))
        prior = step["link"]
    stale = tools.run({**admin, "basis": "f" * 64}, state, trace)
    assert stale["stale"] and all("text" not in step for step in stale["steps"])
    assert state == before
    reject(
        {**admin, "_source": {**admin["_source"], "title": "错误原文"}}, state, trace
    )
    state["runs"][0]["checkpoint"]["steps"][0]["end"] = 500
    reject(admin, state, trace)


def test_607_review_identity_is_server_controlled_no_self_review(admin, author):
    state = install(admin)
    draft = command(author, state, "draft")
    reject(author, state, dict(draft, actor="human"))
    tools.run(author, state, draft)
    correct = command(admin, state, "correct") | {"note": "请重核"}
    reject(author, state, correct)
    reject(admin, state, dict(correct, reviewer=author["actor"]))
    reject(admin, state, dict(correct, approved=True))
    own = install(admin)
    tools.run(admin, own, draft)
    job = own["runs"][0]
    reject(
        admin,
        own,
        dict(correct, job=job["id"], link=job["checkpoint"]["steps"][0]["link"]),
    )


@pytest.mark.parametrize(
    ("kind", "response"),
    [
        ("misquote", "reselect_source"),
        ("calculation", "recompute_from_inputs"),
        ("authority", "return_to_owner"),
        ("stale", "refresh_snapshot"),
    ],
)
def test_608_correct_once_per_source_and_category(admin, author, kind, response):
    state = install(admin)
    result = tools.run(author, state, command(author, state, "draft"))
    resume = command(author, state, "resume")
    cmd = command(admin, state, "correct") | {"kind": kind, "note": "重核本步骤依据"}
    for bad in ({"note": " "}, {"link": "a" * 64}, {"kind": "other"}):
        reject(admin, state, cmd | bad)
    reject({**admin, "basis": "a" * 64}, state, cmd)
    review = tools.run(admin, state, cmd)
    assert review["status"] == "review_required" and review["next"] == response
    assert review["original"] == result["checkpoint"]["checksum"]
    assert review["issue"]["reviewer"] == "u" + admin["actor"]
    job = state["runs"][0]
    assert len(job["reviews"]) == 1 and job["status"] == "needs_revision"
    assert job["checkpoint"] == result["checkpoint"]
    reject(admin, state, cmd)
    reject({**author, "now": "2026-12-30T00:01:00Z"}, state, resume)


def test_609_archive_fallback_and_native_receipt(admin, author, monkeypatch):
    state = install(admin)
    old = command(author, state, "draft")
    draft = tools.run(author, state, old)
    assert draft["status"] == "paused"
    resume = command(author, state, "resume")
    tools.run(admin, state, command(admin, state, "rollback"))
    archive = command(author, state, "history")
    assert tools.run(author, state, archive)["retired"]
    changed = {**author, "basis": "c" * 64}
    stale = tools.run(changed, state, archive)
    assert stale["stale"] and all("text" not in s for s in stale["steps"])
    reject(author, state, resume)

    def blocked(*args):
        raise AssertionError("retired tool called")

    monkeypatch.setattr(guarded, "operate", blocked)
    first = tools.run(author, state, old)
    assert first["status"] == "native_fallback" and not first["sent"]
    assert first == tools.run(author, state, old)
    assert (
        len(state["native"]) == 1
        and "ticket" not in tools.visible(admin, state)["native"][0]
    )
    finish = command(author, state, "complete_native")
    reject(author, state, finish)
    finish["receipt"] = "5" * 64
    reject(admin, state, finish)
    reject(changed, state, finish)
    reject({**author, "_tickets": {author["actor"]: "new"}}, state, finish)
    assert not tools.run(author, state, finish)["approved"]
    reject(author, state, finish)
    assert tools.run(author, state, old)["progress"] == "recorded"


def test_609_retired_history_is_pinned_to_original_installation(admin, author):
    state = install(admin)
    tools.run(author, state, command(author, state, "draft"))
    trace = command(author, state, "trace")
    resume = command(author, state, "resume")
    upgrade = command(admin, state, "install")
    upgrade["plugin"]["version"] = "1.1.0"
    tools.run(admin, state, upgrade)
    report = tools.run(author, state, trace)
    assert report["retired"] and report["version"] == "1.0.0"
    reject(author, state, resume)
    reject(author, state, {**trace, "job": "unknown"})
    reject(dict(author, region="GB", project=str(uuid4())), state, trace)
    state["runs"][0]["checkpoint"]["version"] = "1.1.0"
    reject(author, state, trace)
