"""Synthetic protocol replays. The answer key is a test oracle, never given to an API user."""

from uuid import uuid4
from copy import deepcopy
import json
from pathlib import Path
import pytest
from fastapi import HTTPException
from test_commercial_pilot import checked, pilot_payload, prepare, trial  # noqa: F401
from app.services import commercial_paired_trials as pair
from app.services.commercial_pilot import ROLES

MATERIAL = json.loads(
    (Path(__file__).resolve().parents[2] / "scripts/fixtures/r15_pilot_pairs.json").read_text()
)
KEYS = {x["task_ref"]: x for p in MATERIAL["pairs"] for x in p["variants"]}


def people(i):
    return {r: f"actor-{i}-{r}" for r in ROLES}


def sample(i):
    data = pilot_payload(people(i), [str(uuid4()) for _ in range(3)], "rehearsal")
    data["worklogs"] = []
    experience = {
        r: (
            "new"
            if r in ("sales", "sa") and i < 4 or r in ("delivery", "service") and i % 2 == 1
            else "experienced"
        )
        for r in ROLES
    }
    return pair.new_set(data, str(uuid4()), experience, "sample", i), data


def advance(record, r, action, t, **other):
    return pair.transition(
        record,
        r,
        pair.Command(
            action=action, idempotency_key=str(uuid4()), expected_revision=1, task_ref=t["task_ref"], **other
        ),
    )


def run_sample(i):
    record, data = sample(i)
    for j, t in enumerate(record["tasks"]):
        role = t["role"]
        key = KEYS[t["task_ref"]]
        text = "，".join(key["answer"].values())
        advance(record, role, "submit", t, lot=key["lot"], product=text, outcome="completed", help_count=0)
        receiver, *judges = pair.reviewers(role)
        advance(record, receiver, "retell", t, **key["answer"])
        for reviewer in judges:
            advance(record, reviewer, "score", t, verdict="pass", reason="四项均符合")
        m = 6 if i >= {"sales": 3, "sa": 2}.get(role, 99) else 5
        data["worklogs"].append(
            dict(
                id=str(uuid4()),
                actor_id=data["participants"][role],
                role=role,
                provenance="rehearsal",
                opportunity_id=t["opportunity_id"],
                pair_id=t["pair_id"],
                arm=t["arm"],
                task_ref=t["task_ref"],
                proficiency=t["experience"],
                start=j * 10,
                end=j * 10 + m,
                phase="work",
                hourly_fen=6000,
                difficulty=t["difficulty"],
                outcome="qualified",
            )
        )
    return record, data


def test_four_pilots_and_additional_experienced_group():
    samples = [run_sample(i) for i in range(4)]
    result = pair.summary(samples)
    assert result["assigned"] == result["completed"] == result["qualified"] == 96
    assert result["pairs"] == 48 and result["people"] == 16 and result["real_confirmed"] == 0
    assert result["novices"]["sales"] == dict(qualified=3, people=4)
    assert result["novices"]["sa"] == dict(qualified=2, people=4)
    assert len({rec["tasks"][0]["arm"] for rec, _ in samples}) == 2
    assert len({rec["tasks"][0]["task_ref"] for rec, _ in samples}) == 2
    assert pair.summary([*samples, run_sample(4)])["novices"]["sales"] == dict(qualified=3, people=4)
    unmeasured = deepcopy(samples)
    unmeasured[0][1]["worklogs"].clear()
    assert pair.summary(unmeasured)["novices"]["sales"]["qualified"] == 2
    # Re-enrolling a participant never increases the independent headcount.
    assert pair.summary([*samples, run_sample(0)])["people"] == 16


def test_all_allocations_count_even_when_reviews_disagree_or_task_abandoned():
    rec, data = sample(0)
    rec["tasks"] = rec["tasks"][:8]
    for i, t in enumerate(rec["tasks"]):
        role = t["role"]
        key = KEYS[t["task_ref"]]
        if i == 0:
            advance(
                rec,
                role,
                "submit",
                t,
                lot=key["lot"],
                product="需补材料",
                outcome="returned",
                reason="缺依据",
                help_count=1,
            )
        advance(
            rec,
            role,
            "submit",
            t,
            lot=key["lot"],
            product="合成交付物",
            outcome="failed" if i == 6 else "abandoned" if i == 7 else "completed",
            reason="演练分支",
            help_count=0,
        )
        if i >= 6:
            continue
        receiver, a, b = pair.reviewers(role)
        advance(rec, receiver, "retell", t, **key["answer"])
        advance(rec, a, "score", t, verdict="pass", reason="齐备")
        advance(rec, b, "score", t, verdict="fail" if i == 0 else "pass", reason="独立意见")
    result = pair.summary([(rec, data)])
    assert [result[k] for k in ("assigned", "completed", "failed", "abandoned", "disputed", "qualified")] == [
        8,
        6,
        1,
        1,
        1,
        5,
    ]
    assert result["returned"] == 1 and result["help_count"] == 1
    with pytest.raises(HTTPException):
        advance(rec, b, "score", rec["tasks"][0], verdict="pass", reason="改写")


def start(trial, env="rehearsal"):
    req, ids, sid, _, _ = trial
    _, oids = prepare(trial)
    root = f"/api/commercial/spaces/{sid}/pilot"
    instance = checked(req("sales", "POST", root, pilot_payload(ids, oids, env)))
    url = f"{root}/{instance['id']}"
    for i, r in enumerate(ROLES):
        checked(
            req(
                r,
                "POST",
                url + "/confirm",
                dict(expected_revision=i + 1, idempotency_key=r, attestation="rehearsal", note="仅合成"),
            )
        )
    return url


def assignment():
    return dict(
        expected_revision=0,
        idempotency_key="assign",
        action="assign",
        cohort_id="alpha",
        experience={r: "new" for r in ROLES},
    )


def test_cannot_turn_rehearsal_into_real_observation(trial):
    req = trial[0]
    url = start(trial, "internal") + "/paired-tasks"
    assert req("sales", "POST", url, assignment()).status_code == 409


def test_assignment_review_privacy_replay_and_stop(trial):
    req = trial[0]
    url = start(trial) + "/paired-tasks"
    assert req("another", "GET", url).status_code == 403
    assert req("delivery", "POST", url, assignment()).status_code == 403
    first = checked(req("sales", "POST", url, assignment()))
    assert first == checked(req("sales", "POST", url, assignment()))
    assert first["summary"]["assigned"] == 24 and first["revision"] == 1
    item = first["items"][0]
    key = KEYS[item["task_ref"]]
    assert key["answer"]["next_action"] not in str(first)
    assert len(first["items"]) == 3
    common = dict(task_ref=item["task_ref"])
    command = dict(
        **common,
        expected_revision=1,
        idempotency_key="submit",
        action="submit",
        outcome="completed",
        lot=key["lot"],
        product="合成产物",
        help_count=1,
    )
    assert req("sa", "POST", url, command).status_code == 403
    assert req("sales", "POST", url, dict(command, actor_id="someone")).status_code == 422
    second = checked(req("sales", "POST", url, command))
    assert second["revision"] == 2 and second["summary"]["completed"] == 1

    def read(who):
        record = checked(req(who, "GET", url))
        return next(t for t in record["items"] if t["task_ref"] == item["task_ref"])

    receiver, a, b = pair.reviewers("sales")
    handoff = read(receiver)
    assert handoff["product"] == "合成产物" and not {
        "standard",
        "lot",
        "arm",
        "brief",
        "answer",
    }.intersection(handoff)
    assert "standard" in read(a) and "arm" not in read(a)
    review = dict(
        **common,
        expected_revision=2,
        idempotency_key="grade",
        action="score",
        verdict="pass",
        reason="独立的第一份意见",
    )
    checked(req(a, "POST", url, review))
    assert review["reason"] not in str(read(b)) and review["reason"] not in str(read("sales"))
    assert (
        req(a, "POST", url, dict(review, expected_revision=3, idempotency_key="rewrite")).status_code == 409
    )
    assert req(b, "POST", url, review).status_code == 409
    checked(req(b, "POST", url, dict(review, expected_revision=3, reason="另一意见")))
    assert len(read(a)["reviews"]) == 2
    retell = dict(**common, expected_revision=4, idempotency_key="retell", action="retell", **key["answer"])
    assert req("sales", "POST", url, retell).status_code == 403
    checked(req(receiver, "POST", url, retell))
    after = checked(req("sales", "GET", url))
    assert after["summary"]["qualified"] == 1
    other = next(t for t in after["items"] if not t["done"])
    wrong = dict(command, task_ref=other["task_ref"], idempotency_key="mix", lot="Z00", expected_revision=5)
    locked = checked(req("sales", "POST", url, wrong))
    assert locked["paused"] and locked["summary"]["pairs"] == 0
    assert (
        req("sales", "POST", url, dict(wrong, idempotency_key="retry", expected_revision=6)).status_code
        == 409
    )
    assert "独立的第一份意见" not in str(
        checked(req("sales", "GET", url.split("/paired-tasks")[0].rsplit("/", 1)[0]))
    )


def test_no_blind_recommendation_on_incomplete_retell_or_wrong_order():
    rec, data = sample(0)
    first, second = rec["tasks"][:2]
    with pytest.raises(HTTPException) as future:
        advance(
            rec,
            second["role"],
            "submit",
            second,
            lot=second["lot"],
            outcome="completed",
            product="先偷看下一份",
        )
    assert future.value.status_code == 409
    advance(
        rec,
        first["role"],
        "submit",
        first,
        lot=first["lot"],
        outcome="completed",
        product="有信息但条件已变化",
    )
    receiver, a, b = pair.reviewers(first["role"])
    advance(rec, receiver, "retell", first, **dict(first["answer"], stop_condition="误认已承诺"))
    advance(rec, a, "score", first, verdict="pass", reason="评审 1")
    assert pair.summary([(rec, data)])["unjudged"] == 1
    advance(rec, b, "score", first, verdict="pass", reason="评审 2")
    assert list(first["retell"]["matched"].values()).count(False) == 1
    assert pair.summary([(rec, data)])["qualified"] == 0
    with pytest.raises(HTTPException):
        advance(rec, receiver, "retell", first, **first["answer"])


@pytest.mark.parametrize("mistake", ["proxy", "scope", "wrong_lot"])
def test_confirmed_critical_mistake_quarantines_the_pilot(mistake):
    rec, data = sample(0)
    t = rec["tasks"][0]
    advance(rec, t["role"], "submit", t, lot=t["lot"], outcome="completed", product="待评")
    _, a, _ = pair.reviewers(t["role"])
    advance(rec, a, "score", t, verdict=mistake, reason="关键风险")
    assert rec["paused"] and rec["incident"]["code"] == mistake
    assert pair.summary([(rec, data)])["qualified"] == 0
