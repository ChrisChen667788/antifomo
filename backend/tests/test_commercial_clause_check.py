"""Only isolated data and in-process doubles. Never contacts an inference host."""

import json
from types import SimpleNamespace

import pytest
from app.services import commercial_clause_check as check
from app.services import commercial_local_inference as local
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401

MODEL = "sample:1b"
DIGEST = "a" * 64


def reply(hits):
    return {
        "model": MODEL,
        "done": True,
        "done_reason": "stop",
        "message": {"content": json.dumps(hits)},
    }


def installed(monkeypatch, response):
    log = []
    monkeypatch.setattr(local, "configured", lambda: (MODEL, DIGEST))

    def api(path, payload=None):
        log.append((path, payload))
        if path == "/api/tags":
            return {
                "models": [
                    {"name": MODEL, "digest": DIGEST, "details": {"format": "gguf"}}
                ]
            }
        if path == "/api/show":
            return {"model_info": {"sample.context_length": 4096}}
        assert path == "/api/chat"
        return response

    monkeypatch.setattr(local, "_request", api)
    return log


@pytest.mark.parametrize(
    "model,digest",
    [
        ("", DIGEST),
        ("cost:cloud", DIGEST),
        ("http://foo:80", DIGEST),
        ("a:1", "a"),
        ("foo/bar:1b", DIGEST),
    ],
)
def test_model_must_be_explicitly_pinned(monkeypatch, model, digest):
    monkeypatch.setattr(
        local,
        "get_settings",
        lambda: SimpleNamespace(
            commercial_local_model=model, commercial_local_digest=digest
        ),
    )
    monkeypatch.setattr(
        local,
        "_request",
        lambda *a: pytest.fail("disabled models must not send requests"),
    )
    assert check.analyse("验收后付款", "local")["reason"] == "disabled"


@pytest.mark.parametrize(
    "data,code",
    [
        (reply({"-1": ["service"]}), "invalid"),
        (reply({"1": [True]}), "invalid"),
        (reply({"1": ["sign"]}), "invalid"),
        (reply({"1": ["acceptance"], "quote": "fabricated"}), "invalid"),
        (
            reply({"1": ["payment"]}) | {"done_reason": "length"},
            "incomplete",
        ),
        (reply([]) | {"message": {"content": "not json"}}, "invalid"),
        (
            reply([]) | {"message": {"content": "{}", "tool_calls": ["approve"]}},
            "invalid",
        ),
    ],
)
def test_bad_results_never_replace_rules(monkeypatch, data, code):
    installed(monkeypatch, data)
    result = check.analyse("验收后付款", "local")
    assert result["reason"] == code and result["mode"] == "rules"
    assert {m["topic"] for m in result["matches"]} == {"acceptance", "payment"}


def test_slots_and_context_do_not_truncate(monkeypatch):
    log = installed(monkeypatch, reply([]))
    assert check.analyse("付款。" * 25, "local")["reason"] == "budget"
    assert check.analyse("甲" * 1100, "local")["reason"] == "budget"
    with local._slots:
        assert check.analyse("付款", "local")["reason"] == "busy"
    assert log == []


def test_model_changed_before_or_after_generation(monkeypatch):
    for index in (1, 2):
        log = installed(monkeypatch, reply({"1": ["payment"]}))
        native = local._request

        def changed(path, payload=None, native=native, log=log, index=index):
            obj = native(path, payload)
            if path == "/api/tags" and len([r for r, _ in log if r == path]) == index:
                obj["models"][0]["remote_host"] = "unavailable"
            return obj

        monkeypatch.setattr(local, "_request", changed)
        result = check.analyse("X", "local")
        assert result["reason"] == "model_changed" and not result["matches"]
        assert any(path == "/api/chat" for path, _ in log) == (index == 2)


def test_live_scoped_route_has_no_write_or_prompt_surface(office, monkeypatch):  # noqa: F811
    w = office
    log = installed(
        monkeypatch, reply([]) | {"message": {"content": '{"1":[], "2":["payment"]}'}}
    )
    b = w["send"]("submit")
    url = w["endpoint"] + "/clause-check"
    body = {
        "expected_revision": b["revision"],
        "signal_revision": b["signal"]["revision_id"],
        "mode": "local",
    }

    def call(person, **extra):
        return w["request"](person, "POST", url, body | extra)

    assert call("external").status_code in (403, 404)
    assert call("admin", quote="secret").status_code == 422
    assert call("admin", expected_revision=b["revision"] + 1).status_code == 409
    assert call("admin", mode="rules").json()["mode"] == "rules"
    assert not log
    res = call("legal")
    assert res.status_code == 200 and "no-store" in res.headers["cache-control"]
    result = res.json()
    assert result["mode"] == "local" and result["review_required"]
    assert result["matches"][1]["text"] == "Payment within thirty days."
    assert result["matches"][1]["model"] and result["matches"][1]["rule"]
    inputs = json.dumps(next(obj for path, obj in log if path == "/api/chat"))
    assert "Payment within thirty days" in inputs
    assert all(
        w["terms"][k] not in inputs for k in ("amount", "quote_ref", "scope", "clause")
    )
    assert w["read"]()["revision"] == b["revision"] and not w["read"]()["reviews"]


def test_midflight_revocation_discards_suggestions(office, monkeypatch):  # noqa: F811
    w = office
    b = w["send"]("submit")

    def revoke(*_):
        w["grant"]("legal", "legal", "deny")
        return {(1, "scope")}, {"model": MODEL}

    monkeypatch.setattr(local, "classify", revoke)
    result = w["request"](
        "legal",
        "POST",
        w["endpoint"] + "/clause-check",
        {
            "expected_revision": b["revision"],
            "signal_revision": b["signal"]["revision_id"],
            "mode": "local",
        },
    )
    assert result.status_code in (403, 409)
    assert "matches" not in result.text
