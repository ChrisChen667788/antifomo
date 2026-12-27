"""The signer recommendation is an advisory read, never an authority check."""

from itertools import product

from app.services.commercial_review_plan import review_plan, shortage
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


def test_all_three_person_four_role_graphs_against_assignment_oracle():
    pools = [{i for i in range(3) if bits & 1 << i} for bits in range(8)]
    for options in product(pools, repeat=4):
        maximum = max(
            len(set(assignment))
            for assignment in product(*(pool or {None} for pool in options))
        ) - int(any(not p for p in options))
        missing, group = shortage(dict(enumerate(options)))
        assert 4 - maximum == missing
        assert len(group) - len(set().union(*(options[k] for k in group))) == missing


def test_person_with_two_jobs_can_leave_one_role_without_a_signer():
    jobs = {
        "author": {"legal"},
        "reviewer": {"legal", "finance"},
        "other": {"finance"},
        "director": {"manager"},
    }
    data = {"proposal": {"author": "author"}}
    plan = review_plan(jobs, "reviewer", data, "review", {}, ["legal", "finance"])
    assert plan["preserve"] == ["legal"] and plan["avoid"] == ["finance"]
    del jobs["other"]
    plan = review_plan(jobs, "reviewer", data, "review", {}, ["legal", "finance"])
    assert plan["missing"] == 1 and plan["bottleneck"] == ["legal", "finance"]
    for state in ["stale", "issued", "blocked", "empty"]:
        assert review_plan(jobs, "author", data, state, {}, ["legal"]) is None
    data["handoff"] = {"status": "accepted"}
    assert review_plan(jobs, "author", data, "review", {}, ["legal"]) is None


def test_live_office_reassignment_and_author_conflict(office):  # noqa: F811
    w = office
    assert w["read"]()["review_plan"] is None
    w["grant"]("admin", "legal")
    plan = w["send"]("submit")["review_plan"]
    assert plan["counts"]["legal"] == 1 and not plan["preserve"]
    w["grant"]("legal", "finance")
    plan = w["read"]("legal")["review_plan"]
    assert plan["avoid"] == ["finance"]
    w["grant"]("finance", "finance", "deny")
    plan = w["read"]()["review_plan"]
    assert plan["missing"] == 1 and set(plan["bottleneck"]) == {"finance", "legal"}
    w["grant"]("finance", "finance")
    w["approve"]()
    assert w["read"]("manager")["review_plan"]["counts"] == {"manager": 1}
    assert w["send"]("issue", "manager")["review_plan"] is None
