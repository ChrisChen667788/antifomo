"""Real users, synthetic PDF, read conflicts and pinned in-process publications."""

# ruff: noqa: F401,F811
import copy
from threading import Event, Thread
from uuid import uuid4

import index_team as index
import pytest
from candidate_acceptance import auth, client, evidence_app
from fastapi import HTTPException
from test_commercial_v3_volumes import channel, desk, reader, team


def test_publish_read_restore_and_edit(reader):
    reader.new("Invoice reference", "Service or invoice")
    route = reader.desk.url.removesuffix("/bidroom") + "/review-lab/"
    with client(evidence_app) as c:
        a = auth(reader.desk.req("admin", "GET", route + "evidence"))
        b = auth(reader.desk.req("editor", "GET", route + "evidence"))
        rev = c.get(route + "evidence", headers=a).json()["lots"][0]["revision"]
        body = {
            "lot": "A",
            "revision": rev,
            "tree": {"all": ["REFERENCE", {"any": ["invoice", "payment"]}]},
        }

        def call(action, **kw):
            return c.post(
                route + "index", headers=a, json={**body, "action": action, **kw}
            )

        assert call("search", tree="missing").json()["status"] == "index_pending"
        live = call("search").json()
        assert live["read_from"] == "live_fallback" and len(live["refs"]) == 1
        edit = {
            "base": live["base"],
            "path": [0],
            "expect": "REFERENCE",
            "replace": "service",
        }
        edited = call("edit", change=edit).json()
        assert len(edited["refs"]) == 1 and edited["refs"] != live["refs"]
        assert (
            call("edit", tree=edited["tree"], change=edited["undo"]).json()["tree"]
            == body["tree"]
        )
        assert call("edit", change={**edit, "base": "e" * 64}).status_code == 422
        first = call("stage").json()
        assert first["rebuilding"] and first["refs"] == live["refs"]
        assert call("activate").status_code == 409
        second = call("activate", generation=first["generation"]).json()
        assert second["read_from"] == "active" and second["refs"] == live["refs"]
        assert call("search", tree="missing").json()["status"] == "no_match"
        assert (
            call("search", tree={"all": ["service", "reference"]}).json()["status"]
            == "filter_conflict"
        )
        hidden = c.post(route + "index", headers=b, json={**body, "action": "search"})
        assert (
            hidden.json()["generation"] == ""
            and hidden.json()["read_from"] == "live_fallback"
        )
        staged = call("stage", generation=second["generation"]).json()
        assert call("search").json()["read_from"] == "active"
        swapped = call("activate", generation=staged["generation"]).json()
        assert swapped["can_undo"]
        restored = call("undo", generation=swapped["generation"]).json()
        assert not restored["can_undo"] and restored["refs"] == live["refs"]
        assert call("undo", generation=restored["generation"]).status_code == 409
        assert (
            call("discard", generation=restored["generation"]).json()["generation"]
            == ""
        )
        assert call("search", tree={"not": ["x"]}).status_code == 422


@pytest.mark.parametrize("removed", [True, False])
def test_concurrent_snapshot_change_never_serves_stale_hits(
    reader, monkeypatch, removed
):
    reader.new("Invoice reference", "Service or invoice")
    route = reader.desk.url.removesuffix("/bidroom") + "/review-lab/"
    with client(evidence_app) as c:
        a = auth(reader.desk.req("admin", "GET", route + "evidence"))
        rev = c.get(route + "evidence", headers=a).json()["lots"][0]["revision"]
        original = index.evidence.snapshot
        reads = []

        def changed(*args):
            latest = original(*args)
            reads.append(1)
            if len(reads) == 2:
                if removed:
                    return {}
                _, rows = latest["A"]
                rows[1]["status"] = "reassigned"
                latest["A"] = ("e" * 64, rows)
            return latest

        monkeypatch.setattr(index.evidence, "snapshot", changed)
        r = c.post(
            route + "index",
            headers=a,
            json={"action": "stage", "lot": "A", "revision": rev, "tree": "Invoice"},
        )
        assert r.status_code == (403 if removed else 409)
        assert not c.app.state.index_catalog.slots
        if not removed:
            diff = r.json()["detail"]["changes"]
            assert (
                len(diff["changed"]) == 1 and not diff["added"] and not diff["removed"]
            )


def test_tampering_and_reader_pinning():
    rows = [{"text": "一期验收 A", "ref": "1"}, {"text": "二期验收 B", "ref": "2"}]
    part = index.Partition.build("a" * 64, rows)
    assert part.verify(rows)
    broken = copy.deepcopy(part)
    broken.postings.pop(next(iter(broken.postings)))
    cmd = index.Input(action="activate", revision="a" * 64, lot="A", tree="验收")
    with pytest.raises(HTTPException):
        index.view(cmd, {}, rows, index.Slot(shadow=broken))
    ready, go = Event(), Event()
    catalog = index.Catalog()
    slot = catalog.publish("A", index.Slot(), index.Slot(active=part))
    seen = []

    def reader_job():
        pinned = catalog.read("A")
        ready.set()
        go.wait(3)
        seen.append(index.query(rows, "一期", pinned.active))

    thread = Thread(target=reader_job)
    thread.start()
    assert ready.wait(3)
    fresh = index.Partition.build("b" * 64, [{"ref": "3", "text": "三期验收"}])
    catalog.publish("A", slot, index.Slot(active=fresh))
    with pytest.raises(HTTPException):
        catalog.publish("A", slot, None)
    go.set()
    thread.join(5)
    assert seen == [{"refs": ["1"], "status": "matched"}]
    assert catalog.read("A").active is fresh
