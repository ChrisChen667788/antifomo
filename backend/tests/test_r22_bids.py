"""Bid desk checks against isolated projects and synthetic FTS responses."""

from datetime import timedelta
from hashlib import sha256
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from app.services import commercial_bidroom as bids
from app.services import commercial_bidroom_fts as fts
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import (  # noqa: F401
    OCID,
    STAMP,
    channel,
    notice,
    ok,
    restrict,
    uk,
)

DUE = "2026-06-14T05:00:00Z"
EDITION = {
    "title": "Schedule B, rev. 3",
    "page": 7,
    "text": "We must provide training.",
    "lot": "A",
    "deadline": "2026-10-12T17:00:00Z",
    "confirmation": "Original checked 1.3",
}
REPLY = {
    "response": "Training in person",
    "quote": "Six sessions included",
    "reference": "P-77 §1",
    "variance": False,
    "valid_to": "2026-09-01T00:00:00Z",
}


class Desk:
    def __init__(self, c):
        self.c = c
        self.url = c["url"].replace("/channels", "/bidroom")
        self.req = c["req"]
        self.refresh()

    def refresh(self, actor="admin"):
        response = self.req(actor, "GET", self.url)
        assert "no-store" in response.headers["cache-control"]
        self.data = ok(response)
        return self.data

    def send(self, action, actor="admin", code=200, **fields):
        args = {
            "action": action,
            "basis": self.data["basis"],
            "expected_revision": self.data["revision"],
            "idempotency_key": uuid4().hex,
        }
        if action not in ("edition", "probe"):
            args["edition"] = self.book["id"]
            if action not in ("decide", "verify"):
                args["line"] = 1
        args.update(fields)
        r = self.req(actor, "POST", self.url, args)
        assert r.status_code == code, r.text[:600]
        if code == 200:
            self.data = r.json()
        return r.json()

    @property
    def book(self):
        return self.data["books"][0]

    @property
    def row(self):
        return self.book["rows"][0]

    def link(self):
        if not self.data["market"]:
            self.c["cmd"]("region", market="GB")
        p = ok(self.req("admin", "GET", self.c["preview"]))
        self.c["cmd"]("link", ocid=OCID, fingerprint=p["fingerprint"])
        self.refresh()

    def edition(self, **kwargs):
        return self.send("edition", **dict(EDITION, **kwargs))

    def assign(self, **kwargs):
        return self.send(
            "assign",
            **dict(
                {"category": "required", "owner": self.c["ids"]["editor"], "due": DUE},
                **kwargs,
            ),
        )

    def answer(self, **kwargs):
        return self.send("reply", "editor", **dict(REPLY, **kwargs))

    def approve(self, **kwargs):
        return self.send(
            "review", **dict({"allow": True, "reason": "Verified proof"}, **kwargs)
        )

    def decide(self, **kwargs):
        return self.send(
            "decide",
            **dict({"proceed": True, "reason": "Submit to final review"}, **kwargs),
        )


@pytest.fixture
def desk(channel, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bids, "clock", lambda: STAMP)
    monkeypatch.setattr(fts, "_retry", None)
    channel["staff"]("admin", "manager")
    return Desk(channel)


def test_253_probe_rate_limit_and_retry(desk, monkeypatch):
    desk.link()
    count = []

    def limited(key):
        count.append(key)
        raise HTTPError("", 429, "slow", {"Retry-After": "180"}, None)

    monkeypatch.setattr(uk, "capture_process", limited)
    x = desk.send("probe", idempotency_key="abc")
    assert x["probe"]["state"] == "limited" and x["feed"]["block"] == "check_feed"
    assert x["probe"]["retry"] == (STAMP + timedelta(seconds=180)).isoformat()
    assert desk.send("probe", idempotency_key="abc", expected_revision=0) == x
    desk.send("probe", code=429)
    assert count == [OCID]
    assert fts.wait_until("Mon, 01 Jun 2026 00:02:00 GMT", STAMP) == STAMP + timedelta(
        minutes=2
    )
    assert fts.wait_until("invalid", STAMP) == STAMP + timedelta(minutes=15)


def test_253_change_needs_new_channels_link(desk):
    desk.link()
    desk.edition(lot="Lot 1", deadline=None)
    desk.c["rows"].append(notice(2, "tenderUpdate"))
    x = desk.send("probe")
    assert x["probe"]["new"] == ["000002-2026"]
    assert desk.book["block"] == "check_feed"
    desk.assign(code=409)
    desk.link()
    assert desk.book["block"] == "edition_changed" and not desk.book["rows"]
    desk.assign(code=409)


def test_254_opaque_lot_requires_original_match(desk):
    ref = "This is a deliberately long reference, spanning over forty characters"
    t = desk.c["rows"][0]["tender"]
    t["lots"][0]["id"] = ref
    t["items"][0]["relatedLot"] = ref
    desk.link()
    lot = desk.data["feed"]["lots"][0]["lot"]
    assert lot.startswith("~")
    desk.edition(lot=lot, deadline=None, code=422)
    desk.edition(lot=lot, deadline=None, official_reference="wrong", code=422)
    x = desk.edition(lot=lot, deadline=None, official_reference=ref)
    assert ref not in str(x) and desk.book["deadline"] == t["tenderPeriod"]["endDate"]
    desk.edition(lot="manual", code=409)


def test_255_atomic_replacement_and_retry(desk):
    x = desk.edition(idempotency_key="key")
    assert desk.edition(idempotency_key="key", expected_revision=0) == x
    desk.edition(idempotency_key="key", text="other", expected_revision=0, code=409)
    desk.edition(code=409)
    old = desk.book["id"]
    desk.assign()
    desk.edition(replace=old, text="Replacement must be signed")
    assert desk.book["supersedes"]["id"] == old and desk.row["status"] == "unassigned"
    desk.assign(edition=old, code=409)


def test_256_exact_offsets_and_controls(desk):
    text = "\n Page one\r\n\n\f\nMust include plan\nMust include plan\n"
    desk.edition(text=text)
    assert [(r["line"], r["page"], r["number"]) for r in desk.book["rows"]] == [
        (1, 7, 2),
        (2, 8, 2),
        (3, 8, 3),
    ]
    assert (
        desk.book["sha256"] == sha256(text.replace("\r\n", "\n").encode()).hexdigest()
    )
    for invalid in ("x" * 1201, "bad\x00file", "a\n" * 81, "bad\u202eorder"):
        desk.edition(replace=desk.book["id"], text=invalid, code=422)


def test_257_entire_matrix_coverage(desk):
    desk.edition(text="必须提供证明\n10 points for maintenance\nTime and place")
    assert desk.book["counts"] == {"unassigned": 3}
    assert [r["hint"] for r in desk.book["rows"]] == ["required", "scored", "unknown"]
    desk.assign(category="scored", code=422)
    desk.assign(line=2, category="information", code=422)
    desk.assign()
    desk.answer()
    desk.approve()
    assert not desk.book["ready"] and desk.book["counts"]["accepted"] == 1
    desk.decide(code=409)


def test_258_assignment_ownership_and_deadline(desk, monkeypatch):
    desk.edition()
    desk.assign(due="2026-06-03T07:00", code=422)
    desk.assign(due="2026-11-01T00:00:00Z", code=422)
    desk.assign(owner=str(uuid4()), code=403)
    desk.assign()
    desk.send("reply", code=403, **REPLY)
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(days=20))
    desk.refresh()
    assert desk.row["status"] == "overdue"


def test_259_proof_expiration_blocks_existing_decision(desk, monkeypatch):
    desk.edition()
    desk.assign()
    desk.answer(valid_to="2026-05-01T00:00:00Z", code=422)
    desk.answer()
    desk.approve()
    desk.decide()
    assert desk.book["decision_live"]
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(days=95))
    desk.refresh()
    assert not desk.book["decision_live"] and not desk.book["checksum"]
    assert desk.row["status"] == "expired"


def test_260_clarification_reopens_and_prohibits_late_questions(desk, monkeypatch):
    desk.link()
    desk.edition(lot="2", deadline=None)
    desk.assign()
    desk.answer()
    desk.send("ask", "editor", question="Is on-site training required?")
    assert "response" not in desk.row and desk.row["status"] == "clarify"
    desk.answer(code=422)
    desk.send("resolve", answer="Yes, in person.", source="Q-12")
    desk.answer()
    assert desk.row["status"] == "review"
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(days=45))
    assert desk.refresh()["feed"]["block"] == "refresh"
    desk.send("probe")
    desk.send("ask", "editor", question="Question after cut-off", code=409)


def test_261_variance_and_separation(desk):
    desk.edition(text="Delivery scores additional points.")
    desk.assign(category="scored")
    desk.answer(variance=True)
    desk.approve(code=409)
    desk.send("exception", allow=True, reason="Accept", code=403)
    desk.c["staff"]("admin", "legal")
    desk.send("exception", allow=True, reason="In scope")
    desk.approve(code=403)
    desk.assign(correction_reason="The amendment makes delivery mandatory")
    desk.answer(variance=True)
    assert desk.row["status"] == "noncompliant"
    desk.send("exception", allow=True, reason="Accept", code=409)


def test_262_reviewer_cannot_approve_own_or_reuse_authority(desk):
    desk.edition()
    desk.assign()
    desk.answer()
    desk.approve(actor="editor", code=403)
    desk.approve(allow=False)
    assert desk.row["status"] == "returned"
    desk.answer()
    desk.approve()
    desk.c["staff"]("admin", "manager", "deny")
    desk.c["staff"]("admin", "manager")
    desk.refresh()
    assert not desk.book["ready"] and not desk.book["checksum"]


def test_263_lot_isolation_and_reopening(desk):
    desk.edition()
    desk.edition(lot="B")
    desk.decide(proceed=False)
    assert desk.book["decision_live"] and not desk.book["packet"]
    assert not desk.data["books"][1]["decision_live"]
    desk.assign()
    assert not desk.book["decision_live"]
    desk.decide(actor="editor", code=403)


def test_264_internal_bundle_and_access(desk):
    desk.edition()
    desk.assign()
    desk.answer()
    desk.approve()
    desk.decide()
    key = desk.book["checksum"]
    assert len(key) == 64 and not desk.data["external_action_authorized"]
    assert "We must" not in str(desk.book["packet"])
    desk.send("verify", checksum=key, code=403)
    desk.send("verify", "editor", checksum="f" * 64, code=409)
    desk.send("verify", "editor", checksum=key)
    assert desk.book["receipt"]["checksum"] == key
    desk.answer()
    assert not desk.book["receipt"] and not desk.book["checksum"]
    desk.send("verify", "editor", checksum=key, code=409)
    assert desk.req("external", "GET", desk.url).status_code in (403, 404)
    restrict(desk.req, desk.c["source"])
    assert desk.req("editor", "GET", desk.url).status_code in (403, 404)


def test_255_signal_anchor_checks_characters_and_page(desk):
    anchor = desk.data["spans"][0]
    desk.edition(
        span=anchor["id"],
        page=anchor["page"],
        text=anchor["text"] + " changed",
        code=409,
    )
    desk.edition(span=anchor["id"], page=anchor["page"], text=anchor["text"])
    assert desk.book["anchor"] == {k: v for k, v in anchor.items() if k != "text"}


def test_258_bulk_assign_is_scoped_to_open_hint(desk):
    desk.edition(text="Mandatory requirement A\nMandatory B\nMandatory C\n20 points")
    desk.assign(owner=desk.c["ids"]["admin"])
    desk.assign(line=2, same_hint=True)
    rows = desk.book["rows"]
    assert [r["owner"]["actor"] for r in rows[:3]] == [
        desk.c["ids"][a] for a in ("admin", "editor", "editor")
    ]
    assert "owner" not in rows[3]
    desk.assign(same_hint=True, code=409)


def test_264_source_change_hides_packet_and_old_text(desk):
    from test_commercial_r7_radar import capture

    desk.edition()
    desk.assign()
    desk.answer()
    desk.approve()
    desk.decide()
    old = desk.data["basis"]
    capture(
        desk.req,
        desk.c["source"],
        "测试投标",
        "published",
        "修改后的第六项资格要求。",
        "amended",
    )
    desk.refresh()
    assert desk.data["basis"] != old
    assert desk.book["block"] == "edition_changed"
    assert "Six sessions included" not in str(desk.data)
    assert "packet" not in desk.book
    desk.assign(basis=old, code=409)


def test_253_manifest_does_not_expose_attachment_urls(desk):
    desk.c["rows"][0]["tender"]["documents"] = [
        {"url": "https://example.invalid/attachment/private-abc"}
    ]
    desk.link()
    result = desk.send("probe")
    assert result["probe"]["state"] == "match"
    assert result["probe"]["documents"] == 1
    assert "private-abc" not in str(result)
