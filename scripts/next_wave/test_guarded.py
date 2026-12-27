import json
import sys
from hashlib import sha256
from uuid import uuid4

import guarded
import pytest
from guarded import execute, main

PLUGIN = {
    "name": "bid-review",
    "version": "1.0.0",
    "runner": "langgraph",
    "task": "qualification",
}
DECL = {
    "permissions": ["evidence.read", "draft.create"],
    "required": ["price"],
    "optional": ["term", "owner"],
    "dependencies": [],
    "human_confirmation": True,
}
NOW = "2026-12-01T01:05:00Z"


def sample(actor="model", task="qualification", online=False):
    declaration = {**DECL}
    if online:
        declaration.update(
            permissions=DECL["permissions"] + ["network.request"], dependencies=["crm"]
        )
    proposal = execute(
        "convert", {"plugin": {**PLUGIN, "task": task}, "declaration": declaration}
    )
    ref_scope = {"space_id": str(uuid4()), "project_id": str(uuid4())}
    scope = {**ref_scope, "lot": "L"}
    text = "📁8万/三年"
    sha = sha256(text.encode()).hexdigest()
    row = {
        "ref": "a" * 64,
        "document": "b" * 64,
        "lot": "L",
        "text": text,
        "text_digest": sha,
        "event": None,
    }
    ledger = {
        "snapshot": "c" * 64,
        "entries": [row],
        "index_verified": True,
        "can_rebuild": True,
    }
    address = {
        **scope,
        "ref": row["ref"],
        "document": row["document"],
        "expected_text": sha,
        "revision": ledger["snapshot"],
        "schema_version": "af.ref.2",
    }
    grant = {
        **scope,
        "subject": "agent",
        "actor": actor,
        "project_revision": "d" * 64,
        "tool": proposal["fingerprint"],
        "observed_at": "2026-12-01T01:04:30Z",
        "expires_at": "2026-12-01T03:00:00Z",
        "fields": ["price", "term"],
        "permissions": declaration["permissions"],
        "limit": {"milliseconds": 6000, "memory_mb": 16384, "calls": 10},
    }
    return {
        "manifest": proposal["manifest"],
        "grant": grant,
        "at": NOW,
        "context": {
            "price": "8万",
            "term": "三年",
            "owner": "Private",
            "notes": "Sensitive",
        },
        "projects": [{**ref_scope, "ledger": ledger}],
        "evidence": [
            {"address": address, "field": "price", "start": 1, "end": 3},
            {"address": address, "field": "term", "start": 4, "end": 6},
        ],
    }


def archive(case, checkpoint):
    return {key: case[key] for key in ("manifest", "grant", "at")} | {
        "checkpoint": checkpoint
    }


def test_cli_no_undeclared_context(tmp_path, monkeypatch):
    path = tmp_path / "request.json"
    case = sample()
    path.write_text(json.dumps({**case, "remove": ["term"]}))
    monkeypatch.setattr(sys, "argv", ["guarded", "preview", str(path)])
    report = main()
    assert report["fields"] == {"price": "8万"}
    assert "Private" not in str(report) and "Sensitive" not in str(report)
    with pytest.raises(ValueError):
        execute("preview", {**case, "remove": ["price"]})


def test_conversion_requires_explicit_declarations_and_rollback_cannot_enable_legacy():
    v2 = execute("convert", {"plugin": PLUGIN, "declaration": DECL})
    bundle = {k: v2[k] for k in ("manifest", "fingerprint")}
    restored = execute("rollback", bundle)
    assert restored["plugin"] == PLUGIN and not restored["legacy_callable"]
    bundle["manifest"]["task"] = "issue"
    with pytest.raises(ValueError):
        execute("rollback", bundle)
    with pytest.raises(ValueError):
        execute("draft", {**sample(), "manifest": PLUGIN})


@pytest.mark.parametrize(
    "patch",
    [
        {"human_confirmation": False},
        {"permissions": []},
        {"permissions": ["write", "evidence.read"]},
        {"dependencies": ["crm"]},
        {"required": []},
        {"optional": ["price"]},
        {"permissions": DECL["permissions"] + ["network.request"]},
    ],
)
def test_undeclared_or_invalid_privileges(patch):
    with pytest.raises(ValueError):
        execute("convert", {"plugin": PLUGIN, "declaration": {**DECL, **patch}})


@pytest.mark.parametrize(
    "task", ["contract", "issue", "customer", "qualification", "visit_preparation"]
)
def test_no_side_effect_or_assumed_approval(task):
    case = sample(task=task)
    report = execute("draft", case)
    assert report["status"] == "draft_only" and report["needs_human_review"]
    assert not any(report[k] for k in ("issued", "approved", "executed"))
    assert report["verified_fields"] == {"price": "8万", "term": "三年"}
    steps = report["checkpoint"]["steps"]
    assert (
        steps[1]["previous"] == steps[0]["link"]
        and steps[1]["address"] == case["evidence"][1]["address"]
    )
    assert "Sensitive" not in str(report)
    with pytest.raises(ValueError):
        execute("draft", {**case, "approved": True})


def test_gaps_not_presented_as_facts():
    case = sample()
    case["evidence"].pop()
    result = execute("draft", case)
    assert result["follow_up"] == ["term"] and "三年" not in str(result)
    case["context"]["price"] = "10万"
    with pytest.raises(ValueError):
        execute("draft", case)


@pytest.mark.parametrize(
    "kind,expected",
    [("calls", "calls"), ("memory_mb", "memory"), ("milliseconds", "timeout")],
)
def test_distinct_resource_limits(kind, expected, monkeypatch):
    case = sample()
    case["grant"]["limit"][kind] = 1
    if kind == "milliseconds":
        sequence = iter([0, 2000000])
        monkeypatch.setattr(guarded, "monotonic_ns", lambda: next(sequence))
    result = execute("draft", case)
    assert result["reason"] == expected and "checkpoint" not in result


def test_offline_default_and_dependency_allowlist():
    case = sample(online=True)
    assert execute("preview", case)["dependencies"] == ["crm"]
    assert execute("draft", case)["status"] == "external_blocked"
    case["grant"]["offline"] = False
    assert execute("draft", case)["status"] == "external_blocked"
    case["grant"]["dependencies"] = ["crm"]
    assert execute("draft", case)["status"] == "draft_only"


def pause():
    case = sample()
    paused = execute("draft", {**case, "stop_after": 1})
    assert paused["status"] == "paused"
    return {**case, "checkpoint": paused["checkpoint"]}


def test_resume_requires_new_observation_and_rechecks_prior_source():
    case = pause()
    with pytest.raises(ValueError):
        execute("resume", case)
    case["grant"]["observed_at"] = NOW
    finished = execute("resume", case)
    assert finished["status"] == "draft_only"
    assert finished["checkpoint"]["steps"][0] == case["checkpoint"]["steps"][0]
    case["projects"][0]["ledger"]["entries"][0]["event"] = {"action": "withdraw"}
    with pytest.raises(ValueError):
        execute("resume", case)


@pytest.mark.parametrize(
    "patch",
    [
        {"fields": ["term"]},
        {"project_revision": "0" * 64},
        {"subject": "other"},
        {"actor": "human"},
        {"lot": "other"},
        {"revoked": True},
        {"permissions": ["evidence.read"]},
        {"expires_at": NOW},
    ],
)
def test_stale_or_restricted_resume_fails(patch):
    case = pause()
    case["grant"].update({"observed_at": NOW, **patch})
    with pytest.raises(ValueError):
        execute("resume", case)


@pytest.mark.parametrize("issue", ["misquote", "calculation", "authority", "stale"])
def test_only_delegated_human_can_log_correction(issue):
    case = sample()
    snapshot = execute("draft", case)["checkpoint"]
    correction = {
        "kind": issue,
        "link": snapshot["steps"][0]["link"],
        "note": "Check source",
        "reviewer": "agent",
    }
    data = {**archive(case, snapshot), "correction": correction}
    with pytest.raises(ValueError):
        execute("review", data)
    data["grant"].update(actor="human", subject="mentor")
    correction["reviewer"] = "mentor"
    with pytest.raises(ValueError):
        execute("review", data)
    data["grant"]["review_subject"] = "agent"
    report = execute("review", data)
    assert report["status"] == "review_required" and not report["approved"]
    assert report["original"] == snapshot["checksum"]


def test_retired_keeps_history_for_authorized_readers_only():
    case = sample()
    saved = execute("draft", case)["checkpoint"]
    case["grant"]["retired"] = True
    assert execute("draft", case)["status"] == "native_fallback"
    prior = archive(case, saved)
    assert execute("history", prior)["version"] == PLUGIN["version"]
    saved["steps"][0]["start"] = 3
    with pytest.raises(ValueError):
        execute("history", prior)
    case["grant"]["revoked"] = True
    with pytest.raises(ValueError):
        execute("draft", case)


@pytest.mark.parametrize("task", ["approve", "sign", "publish", "send"])
def test_no_privileged_action_can_be_converted(task):
    with pytest.raises(ValueError):
        execute("convert", {"plugin": {**PLUGIN, "task": task}, "declaration": DECL})


def test_stale_evidence_expires_before_presenting_preview():
    case = sample()
    case["grant"]["observed_at"] = "2026-12-01T00:55:00Z"
    with pytest.raises(ValueError):
        execute("preview", case)
