"""Frozen dual review and atomic rule publication on scratch HTTP workspaces."""
from datetime import UTC, datetime, timedelta
from itertools import count

from app.services import commercial_rule_trial as trials
from test_commercial_r7_radar import capture, ok, restrict, source, today
from test_r5_commercial_journey import team as team


class Trial:
    def __init__(self, team, name="one", gap=False):
        self.req, ids = team
        self.root = "/api/commercial/spaces/" + ids["space"]
        self.source = src = source(team, "procurement")
        self.name = name
        self.counter = count()
        urls = []
        for i, phrase in enumerate(("知识库", "机器视觉", "图谱", "设备", "机器视觉")):
            text = "采购标的：" + phrase
            if i == 4:
                text += "\n投标截止时间：2020年1月1日 09:00"
            slug = f"{name}-{i}"
            capture(self.req, src, "项目采购公告", slug, text)
            urls.append(src["config"]["entry_url"] + slug)
        if gap:
            urls.append(src["config"]["entry_url"] + "missing")
        self.definition = {
            "name": name, "source_ids": [src["id"]], "terms": ["知识库"], "aliases": ["图谱"],
            "idempotency_key": name,
        }
        self.tid = self.post(self.root + "/tracks", self.definition)["id"]
        self.base = self.root + "/coverage/tracks/" + self.tid
        self.path = self.base + "/trials"
        prior = ok(self.req("admin", "GET", self.root + "/coverage-periods"))["items"]
        self.manifest = self.post(self.root + "/coverage-periods", {
            "source_id": src["id"], "start": today().isoformat(), "end": today().isoformat(),
            "manifest_ref": name, "expected_urls": urls, "idempotency_key": name,
            "expected_revision": prior[0]["revision"] if prior else 0,
        })
        self.rules = {"aliases": ["机器视觉"], "regions": [], "exclude_terms": []}
        self.freeze()

    def post(self, path, body):
        return ok(self.req("admin", "POST", path, body))

    def freeze(self):
        self.state = self.post(self.path, {
            "action": "freeze", "manifest_id": self.manifest["id"], "manifest_revision": self.manifest["revision"],
            "track_revision": 1, "rules": self.rules, "idempotency_key": "freeze-" + str(next(self.counter)),
        })
        assert self.state["summary"] is None and self.state["sample_size"] == 5

    def act(self, action, actor="admin", fail=False, **payload):
        result = self.req(actor, "POST", self.path, {
            "trial_id": self.state["id"], "action": action, "expected_revision": self.state["revision"],
            "idempotency_key": str(next(self.counter)), **payload,
        })
        if fail:
            assert result.status_code in (403, 409), result.text
        else:
            self.state = ok(result)
            return self.state

    def review(self, dispute=False, valid=True):
        for actor in ("admin", "editor"):
            for i, item in enumerate(self.state["items"]):
                answer = "yes" if valid else "no"
                if dispute and actor == "editor" and i == 0:
                    answer = "uncertain"
                self.act("vote", actor, sample_key=item["key"], contact=answer, fit="yes", minutes=2)
                if actor == "admin" and i == 0:
                    self.act("vote", actor, fail=True, sample_key=item["key"], contact="yes", fit="yes", minutes=2)
                    self.act("sign", fail=True)
            if actor == "admin":
                other = ok(self.req("editor", "GET", self.path))["items"][0]
                assert other["summary"] is None and all("change" not in i and "votes" not in i for i in other["items"])
        return self.state["summary"]


def test_20_votes_two_tracks_four_strata_expiry_gaps_and_disputes(team):
    a = Trial(team, gap=True)
    first = a.review(dispute=True, valid=False)
    assert first["dispute"] == 1 and first["read_per_gain"] is None and a.state["gaps"] == 1
    a.act("publish", fail=True, token="stale")
    a.act("resolve", "editor", fail=True, sample_key=a.state["items"][0]["key"], verdict="invalid")
    a.act("resolve", sample_key=a.state["items"][0]["key"], verdict="invalid")
    first = a.state["summary"]
    assert first["disagreements"] == 1
    b = Trial(team, "two")
    second = b.review()
    assert sum(t["votes"] for t in [first, second]) == 20
    assert sum(t["minutes"] for t in [first, second]) == 40
    assert sum(t["valid_added"] for t in [first, second]) == 1
    assert all(t[group] == 1 for t in [first, second] for group in ["added", "lost", "outside", "retained", "expired"])
    assert all(t["added_minutes"] == 4 for t in [first, second])
    assert first["false_positive"] == 2 and second["false_negative"] == 2
    assert b.req("external", "GET", b.path).status_code == 403
    # The old sample-only adoption endpoint cannot bypass manifest review.
    prev = b.post(b.base + "/preview", b.rules)
    assert b.req("admin", "POST", b.base + "/adopt", {
        "rules": b.rules, "expected_revision": 1, "token": prev["token"], "as_of": prev["as_of"],
        "idempotency_key": "legacy",
    }).status_code == 409


def test_expiry_resign_rollback_and_unchanged_votes(team, monkeypatch):
    t = Trial(team)
    totals = t.review()
    token = t.act("sign")["token"]
    later = datetime.now(UTC) + timedelta(minutes=31)
    monkeypatch.setattr(trials, "now", lambda: later)
    t.act("publish", fail=True, token=token)
    new = t.act("sign")["token"]
    assert token != new
    assert t.act("publish", token=new)["published_revision"] == 2
    assert ok(t.req("admin", "GET", t.base + "/report"))["rules"]["aliases"] == ["机器视觉"]
    assert t.act("rollback")["summary"] == totals
    latest = ok(t.req("admin", "GET", t.base + "/report"))
    assert latest["revision"] == 3 and latest["rules"]["aliases"] == ["图谱"]


def test_concurrent_edit_and_revoked_source_each_block_publishing(team):
    t = Trial(team)
    t.review()
    token = t.act("sign")["token"]
    ok(t.req("admin", "PUT", t.root + "/tracks/" + t.tid, {
        **t.definition, "name": "另一授权版本", "expected_revision": 1, "idempotency_key": "edited",
    }))
    t.act("publish", fail=True, token=token)
    t.act("sign", fail=True)
    other = Trial(team, "other")
    other.review()
    token = other.act("sign")["token"]
    restrict(other.req, other.source)
    assert ok(other.req("editor", "GET", other.path))["items"] == []
    other.act("publish", fail=True, token=token)
    other.act("sign", fail=True)


def test_revision_change_after_approval_invalidates_signature(team):
    t = Trial(team)
    t.review()
    token = t.act("sign")["token"]
    capture(t.req, t.source, "采购公告", "one-2", "采购标的：知识库，正文已变更", "modified")
    t.act("publish", fail=True, token=token)
    t.act("sign", fail=True)
