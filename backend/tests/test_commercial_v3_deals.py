"""HTTP rehearsal. Synthetic, disposable team and project data only."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from app.services import commercial_dealroom as deals
from app.services import commercial_v3_deals as v3
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401
from test_r22_deals import future, room  # noqa: F401


@pytest.fixture
def work(room):  # noqa: F811
    def submit(kind, actor="admin", status=200, rev=None, **values):
        body = {"expected_revision": rev} if rev is not None else {}
        data = room["send"](
            "decision", actor, status, change={"kind": kind, **values}, **body
        )
        return data["decision"] if status == 200 else data

    def person(*seats, alias="Ada", org="HQ", direct=True):
        return submit("person", seats=seats, org=org, alias=alias, direct=direct)[
            "people"
        ][-1]["id"]

    def matter(lot="A"):
        return submit("matter", topic="Budget", lot=lot, org="HQ")["matters"][-1]["id"]

    def grant(mid, p, right="decide", **kw):
        return submit(
            "grant", matter=mid, person=p, right=right, until=future(4), **kw
        )["grants"][-1]["id"]

    def observe(mid, p, value="yes", actor="admin"):
        return submit("observe", actor, matter=mid, person=p, opinion=value)

    def task(auth, *depends, days=1, gate="all", **kw):
        return submit(
            "task",
            authority=auth,
            assignee=room["w"]["ids"]["admin"],
            role="sales",
            depends=depends,
            gate=gate,
            due=future(days),
            customer_task="Check sample",
            **kw,
        )

    def panel(mid, *members, minimum=1, required=()):
        return submit(
            "panel",
            matter=mid,
            members=members,
            minimum=minimum,
            required=required,
            clause="independent verification",
        )

    def detail(task, opinion="yes", quote="verification"):
        return {
            "item": task["id"],
            "person": task["person"],
            "matter": task["matter"],
            "quote": quote,
            "opinion": opinion,
        }

    return type("Journey", (), locals())


def test_320_321_people_org_direction_and_legacy_replacement(work):
    w = work
    w.room["contact"]("technical", "Ada")
    p = w.person("technical", "economic")
    q = w.person("technical", org="Sub")
    assert p != q

    def link(origin, target, relation="parent", **kw):
        return w.submit(
            "relation",
            origin=origin,
            target=target,
            relation=relation,
            until=future(),
            **kw,
        )

    view = link("HQ", "Sub")
    assert len(view["people"]) == 3 and view["people"][0]["legacy"]
    link("Sub", "HQ", status=422)
    view = link("Sub", "HQ", "procures_for")
    assert not view["grants"] and view["links"][-1]["target"] == "HQ"
    mid = w.matter()
    w.grant(mid, view["people"][0]["id"])
    assert not w.room["contact"]("technical", "New")["decision"]["grants"][0]["active"]


def test_322_323_committees_scope_and_veto(work):
    w = work
    a = w.person("technical", "economic")
    b = w.person("security")
    c = w.person("legal")
    mid = w.matter()
    w.grant(mid, a)
    w.grant(mid, b, "recommend")
    w.grant(mid, c, "speak")
    w.panel(mid, a, b, c, minimum=2, required=["legal"])
    w.observe(mid, a)
    first = w.observe(mid, b)["matters"][0]
    assert set(first["yes"]) == {a, b} and first["missing"] == ["legal"]
    ok = w.observe(mid, c)
    assert not ok["matters"][0]["missing"] and len(ok["matters"][0]["yes"]) == 2
    assert all(i["reason"] != "quorum" for i in ok["blockers"])
    x = w.matter("B")
    v = w.panel(x, c)
    assert not v["matters"][1]["deciders"]
    w.submit(
        "panel",
        matter=mid,
        members=[a, a],
        minimum=2,
        required=[],
        clause="fake",
        status=422,
    )
    w.grant(x, c, "veto")
    assert w.observe(x, c, "no")["matters"][1]["veto"]


def test_324_325_delegation_contradiction_and_expiry(work, monkeypatch):
    w = work
    a, b = w.person("economic"), w.person("legal")
    mid = w.matter()
    g = w.grant(mid, a, transferable=True)
    d = w.submit(
        "delegate",
        person=b,
        authority=g,
        starts=future(-0.01),
        until=future(1),
        status=422,
    )
    assert d
    d = w.submit("delegate", person=b, authority=g, starts=future(0), until=future(1))[
        "grants"
    ][-1]
    w.submit(
        "delegate",
        person=a,
        authority=d["id"],
        starts=future(0),
        until=future(0.2),
        status=422,
    )
    t = w.task(d["id"], days=0.5)["tasks"][-1]
    w.submit("minutes", items=[w.detail(t)])
    yes = w.observe(mid, b)["opinions"][0]["observations"][0]
    assert w.observe(mid, b, "no", "editor")["opinions"][0]["conflict"]
    v = w.submit("resolve", "manager", matter=mid, person=b, selected=yes["id"])
    assert v["opinions"][0]["opinion"] == "yes"
    assert w.observe(mid, b)["opinions"][0]["conflict"]
    monkeypatch.setattr(deals, "now", lambda: datetime.now(UTC) + timedelta(days=2))
    expired = w.room["read"]()["decision"]
    assert (
        expired["tasks"][0]["state"] == "waiting"
        and expired["receipts"][0]["quote"] == "verification"
    )
    assert not expired["grants"][1]["active"] and expired["grants"][0]["active"]
    w.task(d["id"], days=3, status=422)


def test_326_route_removal_is_readonly(work):
    w = work
    a, b = w.person("economic"), w.person("technical")
    c = w.person("legal", direct=False)
    d = w.person("sponsor", direct=False)
    for origin, target in [(a, c), (b, c), (c, d)]:
        w.submit(
            "relation",
            origin=origin,
            target=target,
            relation="introduces",
            until=future(),
        )
    view = w.room["read"]()
    assert view["decision"]["routes"][d]["independent"] == 1
    assert view["decision"]["routes"][c]["independent"] == 2
    simulated = w.room["w"]["request"](
        "admin", "GET", w.room["url"] + "?excluded=" + c
    ).json()
    assert d not in simulated["decision"]["simulation"]["routes"]
    assert w.room["read"]()["revision"] == view["revision"]
    _, cut = v3.route_summary(
        [{"id": str(i), "active": True, "direct": True} for i in range(65)], []
    )
    assert cut


def test_327_328_329_parallel_atomic_shift_and_minutes(work):
    w = work
    w.room["contact"]()
    old = w.room["plan"]()["next_id"]
    w.room["send"]("done", item=old)
    mid = w.matter()
    g = w.grant(mid, w.person("technical"))
    a = w.task(g, old, days=1.1)["tasks"][-1]
    b = w.task(g)["tasks"][-1]
    w.task(g, "missing", status=422)
    c = w.task(g, a["id"], b["id"], days=3)["tasks"][-1]
    items = [{"item": a["id"], "due": future(2)}, {"item": b["id"], "due": future(3.5)}]
    w.submit("move", items=items, status=422)
    assert w.room["read"]()["decision"]["tasks"][1]["due"] == a["due"]
    rev = w.room["read"]()["revision"]
    w.task(g, a["id"], b["id"], days=3, gate="any")
    w.submit("move", items=items[:1], rev=rev, status=409)
    after = w.submit("move", items=items[:1])["tasks"]
    assert (
        v3.dt(after[1]["due"]) == v3.dt(items[0]["due"]) and after[2]["due"] == b["due"]
    )
    w.submit("minutes", items=[w.detail(c)], status=422)
    w.submit(
        "minutes", items=[w.detail(a), w.detail(b, quote="fabricated")], status=422
    )
    minutes = w.submit(
        "minutes", items=[w.detail(a), w.detail(b, "unknown", "Payment")]
    )
    assert [t["state"] for t in minutes["tasks"]] == [
        "done",
        "done",
        "pending",
        "waiting",
        "open",
    ]
    w.submit("move", items=items[:1], status=409)
    w.submit("minutes", items=[w.detail(b)])
    assert w.submit("minutes", items=[w.detail(c)])["tasks"][3]["state"] == "done"
    states = w.submit("retract", receipt=minutes["receipts"][0]["id"])["tasks"]
    assert (
        states[2]["state"] == "done"
        and states[3]["state"] == "waiting"
        and states[4]["state"] == "open"
    )


def test_330_target_compatibility_and_retest(work):
    w = work
    mid = w.matter()
    env = {
        "hardware": "A",
        "batch": "batch A",
        "concurrency": 500,
        "duration_seconds": 300,
        "error_method": "p95",
    }
    metrics = [
        {
            "label": "latency",
            "unit": "ms",
            "value": 20,
            "threshold": 25,
            "error": 1,
            "tolerance": 2,
            "direction": "max",
        },
        {
            "label": "throughput",
            "unit": "qps",
            "value": 50,
            "threshold": 49,
            "error": 1,
            "tolerance": 1,
            "direction": "min",
        },
    ]
    fields = {
        "matter": mid,
        "target": "production",
        "tested": {**env, "concurrency": 50},
        "required": env,
        "metrics": metrics,
    }
    w.submit("trial", status=403, **fields)
    first = w.submit("trial", "editor", **fields)["trials"][0]
    assert first["gaps"] == ["concurrency"]
    fields.update(follows=first["id"], tested=env)
    metrics[1]["error"] = 2
    second = w.submit("trial", "editor", **fields)["trials"][0]
    assert second["gaps"] == ["throughput"]
    fields.update(follows=second["id"])
    metrics[1]["error"] = 1
    assert not w.submit("trial", "editor", **fields)["trials"][0]["retest"]


def test_331_332_commit_revocation_handoff_and_diff(work, monkeypatch):
    from app.models.commercial_business import CommercialOpportunity
    from sqlalchemy.orm import Session

    w = work
    room = w.room  # noqa: F811
    room["ready"]()
    room["w"]["issued"]()
    with Session(room["w"]["engine"]) as db:
        opp = db.get(CommercialOpportunity, UUID(room["w"]["opp"]["id"]))
        opp.stage = "qualified"
        opp.revision += 1
        db.commit()
    mid = w.matter()
    a = w.person("economic")
    g = w.submit("grant", matter=mid, person=a, right="decide", until=future(1))[
        "grants"
    ][0]["id"]
    w.panel(mid, a)
    w.observe(mid, a)
    t = w.task(g, days=0.5)["tasks"][-1]
    room["send"]("forecast", category="commit", closes=future(3), status=409)
    w.submit("minutes", items=[w.detail(t)])
    room["send"]("forecast", category="commit", closes=future(3))
    room["send"]("check_forecast", "manager", decision="accept")
    h = w.submit("transfer", recipient=room["w"]["ids"]["editor"], role="sa")
    assert not h["changes"]
    args = {"transfer": h["handoffs"][0]["id"], "snapshot": h["fingerprint"]}
    w.submit("ack", status=403, **args)
    assert w.submit("ack", "editor", **args)["handoffs"][0]["confirmed"]
    assert room["read"]()["ledger"]["forecast"]["accepted"]
    monkeypatch.setattr(deals, "now", lambda: datetime.now(UTC) + timedelta(days=1.2))
    result = room["read"]("editor")
    assert (
        not result["ledger"]["forecast"]["current"]
        and "commit" not in result["categories"]
    )
    diff = result["decision"]
    assert "authority" in diff["changes"] and not diff["handoffs"][0]["confirmed"]
    assert (
        "authority" in diff["handoffs"][0]["changes"]
        and not result["external_action_authorized"]
    )
    w.submit("ack", "editor", status=409, **args)
    room["w"]["grant"]("editor", "sa", "deny")
    assert room["w"]["request"]("editor", "GET", room["url"]).status_code == 403
    assert not room["read"]()["decision"]["handoffs"]


def test_324_restore_same_mandate_and_recheck_dependants(work, monkeypatch):
    w = work
    principal, deputy, reviewer = (
        w.person("economic"),
        w.person("legal"),
        w.person("technical"),
    )
    mid, other = w.matter(), w.matter("B")
    original = w.grant(mid, principal, transferable=True)
    deputy_grant = w.submit(
        "delegate", person=deputy, authority=original, starts=future(0), until=future(1)
    )["grants"][-1]["id"]
    unrelated = w.grant(other, principal)
    lower_right = w.grant(mid, reviewer, "recommend")
    first = w.task(deputy_grant, days=0.2)["tasks"][-1]
    moved = w.submit("move", items=[{"item": first["id"], "due": future(0.7)}])[
        "tasks"
    ][0]
    follower = w.task(lower_right, first["id"], days=3)["tasks"][-1]
    parallel = w.task(unrelated, days=3)["tasks"][-1]
    w.submit("minutes", items=[w.detail(first)])
    observed = w.submit(
        "minutes", items=[w.detail(follower), w.detail(parallel, quote="Payment")]
    )
    assert all(task["state"] == "done" for task in observed["tasks"])
    uid = w.room["w"]["ids"]
    request = {
        "item": first["id"],
        "authority": original,
        "assignee": uid["admin"],
        "role": "sales",
    }
    # Accidental edits to a still valid contact cannot discard a valid receipt.
    w.submit("reconnect", status=422, **request)
    monkeypatch.setattr(deals, "now", lambda: datetime.now(UTC) + timedelta(days=2))
    expired = w.room["read"]()
    assert expired["decision"]["tasks"][0]["can_reconnect"]
    assert not w.room["read"]("editor")["decision"]["tasks"][0]["can_reconnect"]
    w.submit("reconnect", actor="editor", status=403, **request)
    w.submit("reconnect", status=422, **dict(request, authority=deputy_grant))
    w.submit("reconnect", status=422, **dict(request, authority=unrelated))
    w.submit("reconnect", status=422, **dict(request, authority=lower_right))
    w.submit(
        "reconnect", status=403, **dict(request, assignee=uid["editor"], role="sa")
    )
    assert w.room["read"]()["revision"] == expired["revision"]
    recovered = w.submit("reconnect", **request)
    assert [t["state"] for t in recovered["tasks"]] == ["late", "waiting", "done"]
    renewed = recovered["tasks"][0]
    assert renewed["person"] == principal and renewed["due"] == moved["due"]
    assert renewed["changes"][0]["previous_person"] == deputy
    assert renewed["changes"][0]["previous_source"] == first["span_id"]
    assert recovered["receipts"][0]["historical"]
    assert recovered["receipts"][0]["authority"] == deputy_grant
    w.submit("reconnect", status=409, rev=expired["revision"], **request)
    w.submit("retract", receipt=observed["receipts"][0]["id"], status=422)
    w.submit("minutes", items=[w.detail(first)], status=422)
    w.submit("move", items=[{"item": first["id"], "due": future(2.3)}])
    fresh = w.submit("minutes", items=[w.detail(renewed)])
    assert [t["state"] for t in fresh["tasks"]] == ["done", "recheck", "done"]
    assert fresh["receipts"][-1]["connection"] == renewed["connection"]
    rechecked = w.submit("minutes", items=[w.detail(follower)])
    assert all(t["state"] == "done" for t in rechecked["tasks"])
    assert rechecked["receipts"][1]["historical"]
    w.submit("retract", receipt=observed["receipts"][1]["id"], status=422)
    back = w.submit("retract", receipt=rechecked["receipts"][-1]["id"])
    assert back["tasks"][1]["state"] == "open"


def test_324_manager_reassigns_revoked_owner_without_reusing_prior_receipt(work):
    w = work
    uid = w.room["w"]["ids"]
    grant = w.grant(w.matter(), w.person("technical"))
    before = w.submit(
        "task",
        authority=grant,
        assignee=uid["editor"],
        role="sa",
        depends=[],
        gate="all",
        due=future(1),
        customer_task="Verify pilot",
    )["tasks"][0]
    w.submit("minutes", actor="editor", items=[w.detail(before)])
    w.room["w"]["grant"]("editor", "sa", "deny")
    item = w.room["read"]("manager")["decision"]["tasks"][0]
    assert item["can_reconnect"] and not item["supported"]
    change = {
        "item": before["id"],
        "authority": grant,
        "assignee": uid["admin"],
        "role": "sales",
    }
    w.submit("reconnect", status=403, **change)
    w.submit(
        "reconnect",
        actor="manager",
        status=403,
        **dict(change, assignee=uid["editor"], role="sa"),
    )
    result = w.submit("reconnect", actor="manager", **change)
    assert result["tasks"][0]["state"] == "open"
    assert result["tasks"][0]["changes"][0]["previous_assignee"] == uid["editor"]
    assert result["receipts"][0]["historical"]
    assert w.submit("minutes", items=[w.detail(before)])["tasks"][0]["state"] == "done"


def test_329_repeated_excerpts_require_explicit_unicode_offset():
    from fastapi import HTTPException

    doc = "📑技术同意，费用同意。"
    item = v3.Detail(item="a", person="p", matter="m", quote="同意", opinion="yes")
    with pytest.raises(HTTPException):
        v3.locate_quote(doc, item)
    assert v3.locate_quote(doc, item.model_copy(update={"offset": 8})) == 8
    with pytest.raises(HTTPException):
        v3.locate_quote(doc, item.model_copy(update={"offset": 9}))


def test_329_wrong_quote_position_rejects_whole_minutes_batch(work):
    grant = work.grant(work.matter(), work.person("technical"))
    a, b = work.task(grant)["tasks"][0], work.task(grant)["tasks"][1]
    x = dict(work.detail(a), offset=29)
    y = dict(work.detail(b, quote="Payment"), offset=0)
    work.submit("minutes", items=[x, y], status=422)
    assert not work.room["read"]()["decision"]["receipts"]
    y["offset"] = 43
    renewed = work.submit("minutes", items=[x, y])
    assert [r["offset"] for r in renewed["receipts"]] == [29, 43]
