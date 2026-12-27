"""End-to-end synthetic PDFs through authenticated API and the database."""

# ruff: noqa: F811
import json
from uuid import uuid4

import pytest
from test_commercial_v3_volumes import channel, desk, reader, team  # noqa: F401
from test_commercial_v3_volumes_access import member, policy


@pytest.fixture()
def check(reader):
    reader.new("Alpha budget", "Beta training")
    url = reader.desk.url.replace("/bidroom", "/review-lab/evidence")

    def run(action=None, status=200, user="admin", **kw):
        body = (
            {"action": action, "lot": "A", "revision": run.revision, **kw}
            if action
            else None
        )
        res = reader.desk.req(user, "POST" if action else "GET", url, body)
        assert res.status_code == status, res.text[:300]
        assert "no-store" in res.headers["cache-control"]
        return res.json()

    run.revision = run()["lots"][0]["revision"]
    return run


def test_resolve_and_reject_forgery(check):
    hit = check("search", terms=["Alpha"])["hits"][0]
    a = hit["address"]
    assert check("open", address=a)["source"]["text"] == "Alpha budget"
    assert check("locate", anchor=hit["anchor"])["location"]["status"] == "exact"
    for key in (
        "document",
        "revision",
        "ref",
        "expected_text",
        "space_id",
        "project_id",
        "lot",
    ):
        v = str(uuid4()) if key.endswith("id") else "0" * 64
        check("open", address={**a, key: v}, status=409)
    check("open", address={"ref": a["ref"]}, status=422)
    check("open", revision="f" * 64, address=a, status=409)


def test_ambiguous_and_exact_migration(check):
    m = check("manifest")["manifest"]
    assert "Alpha" not in json.dumps(m)
    a = m["citations"][0]
    report = check(
        "convert",
        legacy=[
            {"document": a["document"]},
            {"document": a["document"], "ref": a["ref"]},
        ],
    )["conversion"]
    assert report["blocked"] == 1 and report["rows"][0]["state"] == "ambiguous"
    assert report["rows"][1]["address"] == a and not report["applied"]
    result = check("compare", hashes={a["ref"]: "0" * 64})["difference"]
    assert result["changed"] == [a["ref"]] and len(result["added"]) == 1


def test_calibration_and_filters(check):
    words = ["alpha", "BETA"]
    result = check("search", terms=words)
    assert result["status"] == "filter_conflict" and result["suggested_any"] == 2
    assert check("search", terms=words, mode="any")["total"] == 2
    assert check("search", terms=["absent"])["status"] == "no_match"
    check("search", terms=[" "], status=422)
    hit = check("search", terms=["Alpha"])["hits"][0]
    assert (
        check("evaluate", terms=["alpha"], relevant=[hit["address"]["ref"]])[
            "calibration"
        ]["hit_at_5"]["keyword"]
        == 1
    )


def test_dictionary_preview_cas_and_rollback(check):
    cmd = {"terms": ["training"], "aliases": {"training": ["Alpha"]}}
    result = check("preview", **cmd)["preview"]
    assert result["added"] == 1
    check("preview", terms=["alpha"], aliases={"a": ["A"], "b": ["a"]}, status=422)
    check("save", **cmd, idempotency_key=uuid4().hex, status=409)
    check(
        "save", **cmd, idempotency_key=uuid4().hex, confirmation=result["confirmation"]
    )
    assert check("search", terms=cmd["terms"])["total"] == 2
    assert check("search", terms=cmd["terms"], role="service")["total"] == 1
    assert check("search", terms=cmd["terms"], user="editor")["total"] == 1
    check("rollback", idempotency_key=uuid4().hex, expected=1)
    assert check("search", terms=cmd["terms"])["total"] == 1


def test_resume_replay_and_switch(check, monkeypatch):
    from app.services import commercial_wave_evidence as evidence

    monkeypatch.setattr(evidence, "CHUNK", 1)
    key = uuid4().hex
    for _ in range(2):
        assert check("build", idempotency_key=key)["index"]["complete"] == 1
    check("activate", expected=1, idempotency_key=uuid4().hex, status=409)
    check("build", idempotency_key=uuid4().hex, status=409)
    assert check("list")["total"] == 2
    check("build", expected=1, idempotency_key=uuid4().hex)
    assert check("activate", expected=2, idempotency_key=uuid4().hex)["index"]["active"]
    assert check("search", terms=["Beta"])["total"] == 1
    assert not check("undo", expected=3, idempotency_key=uuid4().hex)["index"]["active"]
    check("undo", expected=4, idempotency_key=uuid4().hex, status=409)


def test_lot_revocation_removes_search_and_open(reader, check):
    reader.new("Other text", lot="B")
    target = check(user="editor")["lots"][0]
    a = check("list", user="editor", revision=target["revision"])["hits"][0]["address"]
    policy(reader, member(reader, "B"))
    assert [l["lot"] for l in check(user="editor")["lots"]] == ["B"]
    for mode in ("open", "manifest", "list", "build", "search"):
        data = check(
            mode, status=403, user="editor", address=a, idempotency_key=uuid4().hex
        )
        assert "Alpha" not in json.dumps(data)
