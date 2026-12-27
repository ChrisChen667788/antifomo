"""Synthetic team HTTP workflows; candidates read the same migrated scratch DB."""

import base64
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from app.services import commercial_intelligence as intel
from app.services.commercial_formal_candidates import collect
from app.services.commercial_identity import Principal
from app.services.commercial_runtime import digest
from fastapi import HTTPException
from test_commercial_r7_radar import ok, ref, restrict
from test_commercial_r12_bid import split_and_review, workflow  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r12_radar import db_factory

FIELDS = {
    "source_kind",
    "legacy_key",
    "document_digest",
    "text_digest",
    "locator_digest",
    "reason",
}


def read(w, actor="admin"):
    with db_factory()() as db:
        rows = collect(db, Principal(UUID(w["people"][actor])), UUID(w["op"]["id"]))
        assert not db.new and not db.dirty and not db.deleted
    for row in rows:
        assert set(row) == FIELDS
        for field in ("legacy_key", "document_digest", "text_digest", "locator_digest"):
            if row["reason"] and field != "legacy_key":
                assert row[field] == ""
            else:
                assert re.fullmatch(r"[a-f0-9]{64}", row[field])
    assert len(rows) == len({r["legacy_key"] for r in rows})
    return {r["source_kind"]: r for r in rows}


def test_live_criterion_and_independent_evidence(workflow):  # noqa: F811
    w = workflow
    assert read(w) == {}
    cid = w["send"]("split", **w["clause"])["criteria"][0]["id"]
    before = read(w)
    assert before["formal_proof"]["reason"] == "missing_proof"
    clause = before["formal_clause"]
    assert clause["reason"] == ""
    notice = w["notice"]
    span = next(s for s in notice["spans"] if w["text"] in s["text"])
    start = span["char_start"] + span["text"].index(w["text"])
    assert clause["document_digest"] == notice["content_sha256"]
    assert clause["text_digest"] == sha256(w["text"].encode()).hexdigest()
    assert clause["locator_digest"] == digest(
        [
            "signal",
            notice["id"],
            notice["revision_id"],
            span["id"],
            span.get("page_no"),
            start,
            start + len(w["text"]),
        ]
    )
    w["send"]("assess", target=cid, result="full", note="内评保密", use_row_proof=True)
    reviewed = w["send"](
        "review", actor="admin", target=cid, decision="accept", reason="一致"
    )
    after = read(w)
    assert after["formal_clause"] == clause
    proof = after["formal_proof"]
    assert proof["legacy_key"] == before["formal_proof"]["legacy_key"]
    assert (
        not proof["reason"] and proof["document_digest"] == w["proof"]["content_sha256"]
    )
    assert proof["text_digest"] == intel.sha(ref(w["proof"], "已实测")["quote"])
    assert after == read(w, "editor")
    assert w["read"]()["revision"] == reviewed["revision"]
    assert all(
        value not in str(after)
        for value in (w["text"], "内评保密", "内部资料保密", w["op"]["id"])
    )
    restrict(w["req"], w["supplier"])
    with pytest.raises(HTTPException) as exc:
        read(w, "editor")
    assert exc.value.status_code == 403


def test_bad_document_or_span_blocks_only_the_affected_candidate(workflow, monkeypatch):  # noqa: F811
    w = workflow
    split_and_review(w)
    baseline = read(w)
    original = intel.get_evidence
    for mode, reason in (("raw", "conflict_document"), ("offset", "conflict_location")):

        def changed(db, actor, revision_id, mode=mode):
            value = original(db, actor, revision_id)
            if str(revision_id) == w["proof"]["revision_id"]:
                if mode == "raw":
                    value["raw_text"] += "tampered"
                else:
                    value["spans"][0]["char_start"] += 1
            return value

        monkeypatch.setattr(intel, "get_evidence", changed)
        actual = read(w)
        assert actual["formal_proof"]["reason"] == reason
        assert actual["formal_clause"] == baseline["formal_clause"]


def test_formal_attachment_is_bound_to_its_own_version_and_page(workflow):  # noqa: F811
    w = workflow
    req, src, signal = w["req"], w["src"], w["notice"]
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            {
                **src["config"],
                "readable_scope": "body_and_attachments",
                "expected_revision": src["revision"],
            },
        )
    )
    text = "交付明细：需提供验收表。"
    raw = ("首页\f" + text).encode()
    body = {
        "revision_id": signal["revision_id"],
        "url": src["config"]["entry_url"] + "response.txt",
        "filename": "response.txt",
        "expected_version": 0,
        "page_no": 2,
        "content_base64": base64.b64encode(raw).decode(),
    }
    path = "/api/intelligence/signals/" + signal["id"] + "/attachments"
    file = ok(req("admin", "POST", path, body))
    package = w["change_bid"](
        "/requirements",
        {
            "label": "交付明细",
            "category": "document",
            "quote": text,
            "attachment_id": file["id"],
            "page_no": 2,
        },
    )
    rid = package["data"]["rows"][-1]["id"]
    key = next(r for r in w["read"]()["rows"] if r["id"] == rid)["source_keys"][0]
    w["send"](
        "split",
        row_id=rid,
        source_key=key,
        quote="提供验收表",
        check="准备验收表",
        obligation="required",
    )
    clause = read(w)["formal_clause"]
    assert not clause["reason"] and clause["document_digest"] == sha256(raw).hexdigest()
    start = text.index("提供验收表")
    assert clause["locator_digest"] == digest(
        ["attachment", file["id"], 1, 2, start, start + len("提供验收表")]
    )
    ok(
        req(
            "admin",
            "POST",
            path,
            {
                **body,
                "expected_version": 1,
                "content_base64": base64.b64encode(raw + b" changed").decode(),
            },
        )
    )
    assert read(w)["formal_clause"]["reason"] == "source_changed"


def test_proof_can_reference_reviewed_project_knowledge(workflow):  # noqa: F811
    w = workflow
    cid = w["send"]("split", **w["clause"])["criteria"][0]["id"]
    root = "/api/commercial/knowledge-entries"
    common = {"space_id": w["people"]["space"], "opportunity_id": w["op"]["id"]}
    entry = ok(
        w["req"](
            "editor",
            "POST",
            root,
            {
                **common,
                "expected_revision": 0,
                "idempotency_key": str(uuid4()),
                "title": "可审计能力",
                "scenario": "售前选型",
                "body": "提供验收样张",
                "product_version": "合成版本",
                "usage_scope": "project",
                "expires_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
                "sources": [ref(w["proof"], "已实测")],
            },
        )
    )
    reviewed = ok(
        w["req"](
            "admin",
            "POST",
            root + "/" + entry["id"] + "/review",
            {
                **common,
                "expected_revision": entry["revision"],
                "idempotency_key": str(uuid4()),
                "decision": "approve",
                "reason": "完成资料核对",
            },
        )
    )
    w["send"](
        "assess",
        target=cid,
        result="full",
        note="验收样张",
        entry_id=reviewed["id"],
        entry_revision=reviewed["revision"],
    )
    proof = read(w)["formal_proof"]
    assert (
        proof["reason"] == ""
        and proof["document_digest"] == w["proof"]["content_sha256"]
    )
