"""Guardrails for the synthetic comparison. Does not boot PostgreSQL or the model."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from r16_experience import RESULT, cases, checked_questions
from r16_retrieval import ARMS, report
from r16_retrieval_graph import FAULTS, with_fallback
from r16_retrieval_revision import revised
from r15_blind import rrf


def test_independent_banks_and_unmodified_questions():
    seal = json.loads((RESULT / "protocol.json").read_bytes())
    original = cases(seal)
    followup, _, _ = revised("second")
    assert len(original) == len(followup) == 72
    changed = deepcopy(seal)
    changed["rrf"]["k"] = 30
    with pytest.raises(ValueError):
        cases(changed)
    with pytest.raises(ValueError):
        checked_questions(original[:-1])
    duplicate = deepcopy(followup)
    duplicate[0]["query"] = duplicate[1]["query"] + "？"
    with pytest.raises(ValueError):
        checked_questions(duplicate)


@pytest.mark.parametrize("error", list(FAULTS))
def test_local_fallback_preserves_the_current_approved_order(error):
    local = ["a", "b"]
    calls = []
    def failure():
        calls.append(1)
        raise FAULTS[error]()
    assert with_fallback(failure, local) == (local, "runtime_failure")
    assert calls == [1]


def test_equal_rrf_cutoff_is_for_each_input_ranking():
    ids = [f"s{i}" for i in range(51)]
    assert rrf(ids, [ids[1]])[:2] == ["s1", "s0"]
    assert ids[-1] not in rrf(ids, [])
    assert rrf(["z"], ["a"]) == ["a", "z"]


def test_no_recommendation_and_correct_clarification_remain_distinct():
    questions = cases(json.loads((RESULT / "protocol.json").read_bytes()))
    rows = {
        q["case_id"]: dict(
            predictions={name: dict(first=None, action="clarify", ms=3, extra_ms=0) for name in ARMS},
            quote_ms={name: 0 for name in ARMS}, policy_actor_ms=1, authorized_read_ms=1, lexical_ms=1,
        ) for q in questions
    }
    receipt = dict(checks={}, faults=[], leaks=0)
    values = report(questions, rows, receipt)["hybrid"]
    assert values["strict_refusal"][:2] == [8, 16]
    assert values["withheld"][:2] == [16, 16]
    assert values["both"][:2] == [0, 8]
    assert not values["eligible_for_isolated_timing"] and not values["gates"]["scope"]
    assert not values["gates"]["continuity"]
    rows.pop(questions[-1]["case_id"])
    with pytest.raises(ValueError):
        report(questions, rows, receipt)
