"""No external memory or providers. Native role/permission and opportunity fixtures."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import sample_opportunity
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r21_lessons import observe, submit
from test_r21_promises import office as office  # noqa: PLC0414


@pytest.fixture
def api(team):
    req, _ = team
    _, opp = sample_opportunity(team)
    path = f"/api/commercial/opportunities/{opp['id']}/review-lab/coach"
    return lambda body=None, actor="admin": req(
        actor, "GET" if body is None else "POST", path, body
    )


def test_practice_access_and_disconnected_replay(api):
    resp = api()
    assert "no-store" in resp.headers["cache-control"]
    assert len(ok(resp)["practice"]["hints"]) == 2
    assert api({}, "external").status_code == 403
    assert api({"action": "train", "answers": ["XX"]}).status_code == 422
    wrong = ok(api({"action": "train", "answers": ["S1", "S2"]}))
    assert wrong["retry"] and wrong["accepted"] == ["S1"] and wrong["stage"] == 2
    path = ["S1", "S3", "P1", "P3", "D1", "C3"]
    for n in range(1, 7):
        p = ok(api({"action": "train", "answers": path[:n]}))
        if n == 6:
            assert p["complete"] and len(p["handoff"]) == 6
        else:
            assert len(p["hints"]) == 2 - n // 2
    drill = ok(api({"action": "exit"}))
    assert drill["unchanged"] and drill["before"] == drill["after"]
    assert drill["rows"] == 52 and drill["rehearsal"]["state"] == "stopped"
    assert not drill["auto_enable"] and drill["provider"] == "disconnected"


@pytest.fixture
def trial():
    return {
        "kind": "synthetic",
        "seed": "ss1",
        "participants": [{"actor": "anon", "role": "销售", "days": 30}],
        "tasks": [
            {
                "task": "a",
                "project": "red",
                "origin": "blue",
                "assignment": "train",
                "role": "销售",
                "prompt": "Check the project deadline for customer bids",
            },
            {
                "task": "b",
                "project": "green",
                "origin": "green",
                "assignment": "blind",
                "role": "销售",
                "prompt": "When is renewal?",
            },
        ],
    }


@pytest.mark.parametrize(
    "patch,reason",
    [
        ({"origin": "red"}, "project"),
        ({"project": "blue"}, "project"),
        ({"prompt": "Check the project deadline for customer bids!"}, "prompt"),
        ({"prompt": "Check the project deadline for customer bid"}, "near_duplicate"),
    ],
)
def test_trial_leaks_neither_aliases_nor_blind_inputs(api, trial, patch, reason):
    trial["tasks"][1].update(patch)
    r = api({"action": "plan", "trial": trial})
    assert ok(r)["blocked"][0]["reason"] == reason and not ok(r)["schedule"]
    assert "customer" not in r.text and "anon" not in r.text


def test_assigned_arm_pairs_and_missingness(api, trial):
    plan = ok(api({"action": "plan", "trial": trial}))
    arms = plan["schedule"][0]["arms"]
    assert set(arms) == {"hybrid", "local", "optional"}
    observations = [
        {
            "actor": "anon",
            "task": "b",
            "arm": a,
            "period": i + 1,
            "completed": True,
            "hints": int(a == "optional"),
            "unsafe": False,
            "can_stop": True,
            "latency_ms": 350,
            "cost_minor": 3,
        }
        for i, a in enumerate(arms)
    ]
    body = {
        "action": "score",
        "trial": trial,
        "outcomes": {"plan_sha256": plan["plan_sha256"], "observations": observations},
    }
    score = ok(api(body))
    group = score["reports"][0]
    assert group["days"] == "30-89" and group["optional_minus"]["local"] == -1
    assert group["arms"]["local"]["per_independent_minor"] == 3
    assert group["arms"]["optional"]["per_independent_minor"] is None
    observations[0]["unsafe"] = True
    observations.pop()
    incomplete = ok(api(body))
    assert incomplete["safety_blocked"] and incomplete["reports"][0]["incomplete"] == 1
    observations.append(observations[0])
    assert api(body).status_code == 422
    trial["seed"] = "other"
    assert api(body).status_code == 409
    bad = api({"action": "plan", "trial": {"private": "secret-text"}})
    assert bad.status_code == 422 and "secret-text" not in bad.text


@pytest.fixture
def mentor(office):
    w = office
    req = w["request"]
    entry = submit(w, "admin", **observe(w))["entries"][0]["id"]
    submit(w, "manager", action="approve", expected_revision=1, entry=entry)
    template = {
        "entry": entry,
        "condition": "未确认验收角色",
        "question": "谁对验收结果负责",
        "stop": "项目已签收",
        "handoff": "列出待确认问题",
        "verify": "请实际负责人确认",
        "stage": "lead",
        "region": "CN",
        "days": 30,
        "audience": [w["ids"]["admin"]],
    }

    def write(revision=0, **fields):
        return ok(
            req(
                "admin",
                "POST",
                w["path"] + "/lessons/methods",
                {
                    **template,
                    **fields,
                    "action": "rewrite" if revision else "draft",
                    "expected_revision": revision,
                    "idempotency_key": str(uuid4()),
                },
            )
        )

    write()

    def run(body=None, actor="manager"):
        return req(
            actor,
            "GET" if body is None else "POST",
            w["path"] + "/review-lab/coach",
            body,
        )

    method = ok(run())["pool"][0]["method"]
    body = {
        "action": "check",
        "method": method,
        "industry": "digital",
        "scale": "large",
        "forbidden": ["quote"],
        "target_industry": "digital",
        "target_scale": "large",
        "target_job": "sales",
        "situation": "handoff",
    }
    return run, body, w, write


ALL = ["project", "customer", "quote", "person"]


def test_author_cannot_approve_and_failure_trace_supersedes(mentor):
    run, body, _, write = mentor
    assert not ok(run(actor="service"))["pool"]
    self_check = ok(run(body, "admin"))
    assert "separation" in self_check["blockers"]
    assert (
        run(
            {**body, "confirm": self_check["fingerprint"], "checked": ALL}, "admin"
        ).status_code
        == 403
    )
    preview = ok(
        run(
            {
                **body,
                "target_job": "sa",
                "target_scale": "small",
                "situation": "quote",
                "target_industry": "health",
            }
        )
    )
    assert set(preview["blockers"]) == {"industry", "scale", "job", "forbidden"}
    preview = ok(
        run(
            {
                **body,
                "failures": [
                    {
                        "revision": body["method"],
                        "reason": "unsafe",
                        "record": "anonymous1",
                    }
                ],
            }
        )
    )
    assert (
        "counterexample" in preview["blockers"]
        and preview["trace"][0]["reason"] == "unsafe"
    )
    assert preview["trace"][0]["record"] != "anonymous1"
    command = {**body, "aliases": {"person": ["验收角色"]}}
    r = run(command)
    assert "验收角色" not in r.text and ok(r)["redactions"][0]["category"] == "person"
    confirm = {**command, "confirm": ok(r)["fingerprint"], "checked": ALL}
    assert run({**confirm, "checked": ALL[:-1]}).status_code == 422
    checked = ok(run(confirm))
    assert checked["reviewed"] and "〔待核〕" in checked["fields"]["condition"]
    write(1, condition="Contact abc@example.org")
    assert run(confirm).status_code == 409
    command["method"] = ok(run())["pool"][0]["method"]
    risk = run(command)
    assert "abc@example.org" not in risk.text and "rewrite" in ok(risk)["blockers"]


def test_delegate_loses_access_on_revocation(mentor):
    run, body, w, _ = mentor
    ids = w["ids"]
    url = w["path"] + "/staffing"
    now = datetime.now(UTC)
    ok(
        w["request"](
            "admin",
            "POST",
            url,
            {
                "action": "delegate",
                "role": "manager",
                "from_id": ids["manager"],
                "user_id": ids["backup"],
                "start": (now - timedelta(hours=1)).isoformat(),
                "end": (now + timedelta(hours=2)).isoformat(),
                "expected_revision": ok(w["request"]("admin", "GET", url))["revision"],
                "idempotency_key": str(uuid4()),
            },
        )
    )
    token = ok(run(body, "backup"))["fingerprint"]
    confirm = {**body, "confirm": token, "checked": ALL}
    assert ok(run(confirm, "backup"))["reviewed"]
    w["grant"]("backup", "manager", "revoke")
    assert run(confirm, "backup").status_code == 409
    assert not ok(run(actor="backup"))["pool"]
