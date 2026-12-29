"""Exercise authenticated business actions, including stale and withdrawn decisions."""

import json
from copy import deepcopy
from uuid import UUID

import pytest
from enterprise_capacity import examples, run, visible

OWNER, PEER, OPS, SPACE, PROJECT, OTHER = (str(UUID(int=i)) for i in range(1, 7))
NOW = "2031-01-18T11:00:03+00:00"


@pytest.fixture
def ctx():
    return {
        "actor": OWNER,
        "project": PROJECT,
        "region": "LOCAL",
        "basis": "a" * 64,
        "space": SPACE,
        "editors": [OWNER, PEER, OPS],
        "_tickets": {who: "membership-" + who for who in (OWNER, PEER, OPS)},
        "admins": [OPS],
        "now": NOW,
        "rev": 0,
    }


def call(ctx, state, action, **fields):
    result = run(ctx, state, {"action": action, **fields})
    assert json.loads(json.dumps(state, allow_nan=False)) == state
    return result


def denied(ctx, state, action, **fields):
    old = deepcopy(state)
    with pytest.raises(ValueError):
        call(ctx, state, action, **fields)
    assert state == old


def cmd(ctx, state, action):
    return next(
        row["cmd"] for row in examples(ctx, state) if row["cmd"]["action"] == action
    )


@pytest.fixture
def active(ctx):
    data = {}
    call(ctx, data, "demo")
    return data


def test_530_skill_match_escalation_accept_and_release(ctx, active):
    s = active
    offered = cmd(ctx, s, "accept")["slot"]
    assert offered["person"] == OWNER and offered["id"] == "urgent"
    assert s["alerts"] == {"urgent": {"owner": PEER, "since": NOW}}
    denied(dict(ctx, actor=PEER), s, "accept", slot=offered)
    denied(ctx, s, "accept", slot=dict(offered, share=1))
    denied(dict(ctx, now="2031-01-18T12:01:00Z"), s, "accept", slot=offered)
    call(ctx, s, "accept", slot=offered)
    assert not s["alerts"] and not s["report"]["support"]
    assert s["accepted"]["urgent"]["alert"]["owner"] == PEER
    denied(ctx, s, "accept", slot=offered)
    denied(ctx, s, "calendar", calendar=dict(s["calendar"], bookings=[]))
    denied(dict(ctx, actor=PEER), s, "release", id="urgent")
    denied(dict(ctx, now="2031-01-18T13:00:00Z"), s, "release", id="urgent")
    call(ctx, s, "release", id="urgent")
    assert s["alerts"]["urgent"]["since"] == NOW and len(s["released"]) == 1
    call(dict(ctx, actor=OPS, editors=[OPS]), s, "refresh")
    assert not s["report"]["support"][0]["proposal"]
    assert s["alerts"]["urgent"]["owner"] is None


def test_531_capacity_collision_and_external_alias(ctx, active):
    s = active
    conflict = s["report"]["conflicts"]
    assert len(conflict) == 1 and conflict[0]["over_pct"] == 10
    assert conflict[0]["start"] == "2031-01-18T14:30:00+00:00"
    assert conflict[0]["end"] == "2031-01-18T15:00:00+00:00"
    plan = deepcopy(s["calendar"])
    plan["bookings"][1]["project"] = OTHER
    denied(ctx, s, "calendar", calendar=plan)
    plan["bookings"][1].update(project="busy-2", start=conflict[0]["end"])
    denied(dict(ctx, actor=PEER), s, "calendar", calendar=plan)
    call(ctx, s, "calendar", calendar=plan)
    assert not s["report"]["conflicts"]
    plan["people"][0]["id"] = OTHER
    denied(ctx, s, "calendar", calendar=plan)


def test_532_delivery_delta_and_blocked_dependencies(ctx, active):
    s = active

    def milestones():
        return s["report"]["delivery_assuming_support_holds"]

    first = milestones()
    assert (
        first["from_as_of_minutes"][PROJECT]["baseline"]
        > first["from_as_of_minutes"][PROJECT]["proposed"]
    )
    assert first["milestones"][0]["delta_minutes"] < 0
    plan = deepcopy(s["calendar"])
    plan["stages"][0].update(skill="missing")
    call(ctx, s, "calendar", calendar=plan)
    assert all(not r["after"] for r in milestones()["milestones"])
    plan["stages"][0].update(after=["accept"])
    denied(ctx, s, "calendar", calendar=plan)


def test_533_monthly_expense_provenance_and_labour_bounds(ctx, active):
    s = active
    before = s["report"]["projects"][0]["monthly_minor"]["2031-01"]
    line = {
        "id": "job2",
        "category": "labour",
        "person": OWNER,
        "incurred": "2031-01-17",
        "minutes": 240,
        "day_rate_minor": 50001,
    }
    denied(dict(ctx, actor=PEER), s, "expense", line=line)
    call(ctx, s, "expense", line=line)
    denied(ctx, s, "expense", line=line)
    denied(ctx, s, "expense", line=dict(line, id="more", minutes=1440))
    denied(ctx, s, "expense", line=dict(line, id="later", incurred="2031-01-19"))
    p = s["report"]["projects"][0]
    assert len(s["report"]["projects"]) == 1 and p["project"] == PROJECT
    assert p["monthly_minor"]["2031-01"] - before == 25000
    assert s["cost_authors"]["job2"]["by"] == OWNER
    assert {r["category"] for r in p["cost_lines"]} == {
        "labour",
        "travel",
        "outsourcing",
    }


def test_534_independent_attestation_without_amending_contract(ctx, active):
    s = active

    def gross():
        return {
            k: v["gross_minor"]
            for k, v in s["report"]["projects"][0]["margin_scenarios"].items()
        }

    assert gross() == {"original": 832000, "signed": 857000, "with_pending": 842000}
    change = {
        "id": "c",
        "status": "pending",
        "revenue_delta_minor": 200,
        "cost_delta_minor": 50,
    }
    denied(ctx, s, "propose", change=dict(change, status="signed"))
    call(ctx, s, "propose", change=change)
    assert gross() == {"original": 832000, "signed": 857000, "with_pending": 842150}
    rec = {"id": "c", "receipt": "doc-1", "outcome": "signed"}
    denied(ctx, s, "attest", **rec)
    peer = dict(ctx, actor=PEER)
    call(peer, s, "attest", **rec)
    assert gross() == {"original": 832000, "signed": 857150, "with_pending": 842150}
    denied(peer, s, "attest", **rec)
    denied(peer, s, "attest", **dict(rec, id="change2"))
    assert s["job"]["original_minor"] == 1000000


def signal(**changes):
    return {
        "kind": "incident",
        "outcome": "open",
        "authorized": True,
        "verified": False,
        "id": "case",
        "observed_at": "2031-01-17T00:00:00Z",
        **changes,
    }


def test_535_health_split_and_independent_verification(ctx, active):
    s = active
    denied(ctx, s, "signal", signal=signal(authorized=False))
    denied(ctx, s, "signal", signal=signal(verified=True))
    call(ctx, s, "signal", signal=signal())
    denied(ctx, s, "verify", id="case")
    assert not s["report"]["projects"][0]["health"]["incident"]
    call(dict(ctx, actor=PEER), s, "verify", id="case")
    p = s["report"]["projects"][0]
    assert p["health"]["incident"][0]["id"] == "case"
    assert p["health"]["acceptance"][0]["id"] == "e2"
    assert p["health"]["feedback"][0]["id"] == "e1"
    assert p["open_delivery_issues"] == ["case"] and not p["expansion_candidates"]


def test_536_renewal_owners_require_ack_again_on_new_evidence(ctx, active):
    s = active
    assert [x["due"] for x in s["report"]["projects"][0]["renewal"]] == [
        "2030-12-24",
        "2031-01-23",
        "2031-02-22",
    ]
    denied(ctx, s, "assign", role="commercial", owner=OTHER)
    call(ctx, s, "assign", role="delivery", owner=OWNER)
    denied(dict(ctx, actor=PEER), s, "complete", role="delivery", receipt="rec")
    call(ctx, s, "complete", role="delivery", receipt="rec")
    assert s["done"]["delivery"]["by"] == OWNER
    call(ctx, s, "signal", signal=signal())
    call(dict(ctx, actor=PEER), s, "verify", id="case")
    assert not s["done"]
    call(dict(ctx, actor=OPS, editors=[OPS]), s, "refresh")
    assert all(r["unassigned"] for r in s["report"]["projects"][0]["renewal"])


def test_537_expansion_rechecks_status_expiry_and_revoked_approver(ctx, active):
    s = active
    denied(ctx, s, "nominate", id="e3")
    later = dict(ctx, now="2031-07-20T10:00:00Z")
    denied(later, s, "nominate", id="e1")
    call(ctx, s, "nominate", id="e1")
    call(ctx, s, "withdraw", id="e1")
    assert not s["nominations"]
    with_gap = signal(kind="feedback", gap="assist")
    call(ctx, s, "signal", signal=with_gap)
    denied(ctx, s, "nominate", id="case")
    call(dict(ctx, actor=PEER), s, "verify", id="case")
    call(ctx, s, "nominate", id="case")
    call(dict(ctx, editors=[OWNER, OPS]), s, "refresh")
    assert not s["nominations"] and "case" in s["withdrawn"]
    denied(ctx, s, "signal", signal=with_gap)


def test_538_registered_pair_requires_similar_projects_and_no_overwrite(ctx):
    s = {}
    run(ctx, s, cmd(ctx, s, "open"))
    pair = cmd(ctx, s, "register")
    run(ctx, s, pair)
    denied(ctx, s, **pair)
    call(ctx, s, "observe", id=pair["native"]["id"], seconds=3600)
    assert not s["report"]["labour_scenarios"]["complete_only"]
    denied(ctx, s, "observe", id=pair["native"]["id"], seconds=10)
    call(ctx, s, "observe", id=pair["local"]["id"], seconds=2700)
    for attr in ("seniority", "scale", "job", "work"):
        other = cmd(ctx, s, "register")
        other["native"][attr] = "different"
        run(ctx, s, other)
    study = s["report"]["labour_scenarios"]
    assert (
        study["complete_only"]["matched"] == 1
        and study["pairs"][0]["seconds_saved"] == 900
    )
    assert {row["fields"][0] for row in study["excluded"]} == {
        "seniority",
        "scale",
        "job",
        "work",
    }


def test_539_recompute_bounds_without_state_change(ctx, active):
    s = active
    initial = deepcopy(s)
    result = run(ctx, s, examples(ctx, s)[0]["cmd"])
    assert result["including_missing"]["net_bounds_minor"] == [-19700, 16300]
    assert not result["cash_return_verified"] and s == initial
    bad = cmd(ctx, s, "sensitivity")
    bad["hourly_low_minor"] = 20000
    denied(ctx, s, **bad)
    bad["hourly_low_minor"] = False
    denied(ctx, s, **bad)


def test_failed_open_and_cross_scope_calls_are_atomic(ctx, active):
    denied(ctx, active, "demo")
    denied(dict(ctx, actor=OTHER), active, "refresh")
    denied(dict(ctx, space=OTHER), active, "refresh")
    denied(dict(ctx, project=OTHER), active, "refresh")
    opening = cmd(ctx, {}, "open")
    opening["rates"]["hourly_low_minor"] = -1
    denied(ctx, {}, **opening)
    denied(ctx, {}, "demo", actor=PEER)


@pytest.mark.parametrize("actor", [OWNER, PEER, OPS])
def test_samples_are_scoped_and_replayable(ctx, active, actor):
    caller = dict(ctx, actor=actor)
    for state in ({}, active):
        previous = deepcopy(state)
        for row in examples(caller, state):
            run(caller, deepcopy(state), row["cmd"])
        assert state == previous


def test_role_scoped_single_calendar_edits(ctx, active):
    s = active
    requester = dict(ctx, actor=PEER)
    request = cmd(requester, s, "request")
    run(requester, s, request)
    assert s["calendar"]["requests"][-1]["project"] == PROJECT
    denied(requester, s, **dict(request, id="other", project=OTHER))
    busy = cmd(requester, s, "busy")
    denied(requester, s, **dict(busy, person=OWNER))
    run(requester, s, busy)
    assert s["calendar"]["bookings"][-1]["person"] == PEER
    stage = cmd(ctx, s, "stage")
    denied(requester, s, **stage)
    run(ctx, s, stage)
    assert (
        s["report"]["delivery_assuming_support_holds"]["milestones"][-1]["id"]
        == stage["id"]
    )


def test_read_time_projection_is_current_and_never_writes(ctx, active):
    s = active
    call(ctx, s, "signal", signal=signal(kind="feedback", gap="review"))
    call(dict(ctx, actor=PEER), s, "verify", id="case")
    call(ctx, s, "nominate", id="case")
    before = deepcopy(s)
    shown = visible(dict(ctx, editors=[OWNER, OPS]), s)
    assert not shown["nominations"] and "case" in shown["withdrawn"]
    assert not any(e["id"] == "case" for e in shown["job"]["evidence"])
    later = visible(dict(ctx, now="2031-07-01T13:00:00Z"), s)
    assert not later["nominations"] and not later["report"]["support"][0]["proposal"]
    with pytest.raises(ValueError):
        visible(dict(ctx, project=OTHER), s)
    assert s == before


@pytest.mark.parametrize("who", [OWNER, PEER])
def test_535_source_or_reviewer_regrant_cannot_revive_even_without_refresh(
    ctx, active, who
):
    call(ctx, active, "signal", signal=signal(kind="feedback", gap="query"))
    call(dict(ctx, actor=PEER), active, "verify", id="case")
    call(ctx, active, "nominate", id="case")
    call(ctx, active, "complete", role="service", receipt="signed")
    before = deepcopy(active)
    for team in ([p for p in ctx["editors"] if p != who], ctx["editors"]):
        person = dict(
            ctx, actor=OPS, editors=team, _tickets={**ctx["_tickets"], who: "new"}
        )
        shown = visible(person, active)
        assert (
            "case" in shown["withdrawn"]
            and not shown["done"]
            and not shown["nominations"]
        )
        assert "case" not in shown["sources"]
        denied(person, active, "nominate", id="case")
    assert active == before
    call(person, active, "refresh")
    assert (
        "case" in active["withdrawn"]
        and not active["done"]
        and not active["nominations"]
    )


def test_536_stale_assignments_and_receipts_require_reassignment(ctx, active):
    call(ctx, active, "complete", role="service", receipt="r1")
    new = dict(ctx, _tickets={**ctx["_tickets"], OWNER: "reissued"})
    shown = visible(new, active)
    assert "service" not in shown["job"]["owners"] and not shown["done"]
    denied(new, active, "complete", role="service", receipt="r2")
    call(dict(new, actor=OPS), active, "assign", role="service", owner=OWNER)
    call(new, active, "complete", role="service", receipt="r2")
    assert visible(new, active)["done"]["service"]["receipt"] == "r2"
    expired = dict(new, now="2031-06-01T00:00:00Z")
    assert not visible(expired, active)["done"]
    denied(expired, active, "complete", role="service", receipt="r3")


def test_537_expiring_signal_checks_strict_cutoff_masks_stamps_and_expired_approvals(
    ctx, active
):
    cutoff = "2031-01-19T08:00:00+08:00"
    call(
        ctx,
        active,
        "signal",
        signal=signal(kind="feedback", gap="records", valid_until=cutoff),
    )
    call(dict(ctx, actor=PEER), active, "verify", id="case")
    call(ctx, active, "nominate", id="case")
    call(ctx, active, "complete", role="service", receipt="r1")
    shown = visible(ctx, active)
    assert "case" in shown["nominations"] and "case" in shown["sources"]
    for k in ("_author", "_reviewer", "_assignments"):
        assert json.dumps(k) not in json.dumps(shown)
    late = dict(ctx, now="2031-01-19T00:00:00Z")
    shown = visible(late, active)
    assert (
        "case" in shown["withdrawn"] and not shown["done"] and not shown["nominations"]
    )
    denied(late, active, "signal", signal=signal(id="new", valid_until=cutoff))
    denied(late, active, "nominate", id="case")


def test_537_nominator_only_revoked_and_unpinned_legacy_state_fail_closed(ctx, active):
    call(ctx, active, "signal", signal=signal(kind="feedback", gap="records"))
    call(dict(ctx, actor=PEER), active, "verify", id="case")
    call(dict(ctx, actor=OPS), active, "nominate", id="case")
    fresh = dict(ctx, _tickets={**ctx["_tickets"], OPS: "new-ticket"})
    assert not visible(fresh, active)["nominations"]
    assert "case" in visible(fresh, active)["sources"]
    del active["sources"]["case"]["_author"]
    del active["_assignments"]
    shown = visible(ctx, active)
    assert "case" in shown["withdrawn"] and not shown["job"]["owners"]
