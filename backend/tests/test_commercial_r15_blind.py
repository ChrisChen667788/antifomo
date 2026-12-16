import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import r15_blind as b


def test_frozen_holdout_and_failure_modes(tmp_path):
    questions = b.cases()
    b.audit(questions)
    bad = tmp_path / "new.json"
    bad.write_bytes(b.Q.read_bytes() + b" ")
    with pytest.raises(ValueError):
        b.cases(bad)
    with pytest.raises(ValueError):
        b.audit(questions[:-1])
    duplicate = [dict(q) for q in questions]
    duplicate[-1]["pair_id"] = duplicate[-3]["pair_id"]
    with pytest.raises(ValueError):
        b.audit(duplicate)
    assert b.diff(b.frac(36, 40), b.frac(34, 40)) == 5 and b.frac(21, 24)[2] == 87.5
    assert b.frac(1, 0)[2] is None
    preds = {
        q["case_id"]: b.prediction(
            [q["target"]] if q["expected_action"] == "apply" else [],
            "clarify" if q["expected_action"] == "clarify" else "no_match",
            5,
        )
        for q in questions
    }
    wrong = next(q["case_id"] for q in questions if q["kind"] == "pair" and q["expected_action"] == "apply")
    preds[wrong]["first"] = None
    stats = b.metrics(questions, preds)
    assert stats["base"] == [56, 56, 100] and stats["both"] == [7, 8, 87.5]
    preds.pop(wrong)
    with pytest.raises(ValueError):
        b.metrics(questions, preds)


def test_missing_arms_and_changed_ids():
    q = b.cases()
    frozen = {
        "freeze": b.PIN,
        "sizes": {str(n): {x["case_id"]: dict(rank=[], choice="no_match", ms=0) for x in q} for n in b.SIZES},
    }
    result = b.score(q, frozen)
    assert not result["auto_enable"] and result["employee_time"] is None
    assert all("hybrid" not in group["metrics"] for group in result["sizes"].values())
    frozen["sizes"]["100"].pop(q[0]["case_id"])
    with pytest.raises(ValueError):
        b.score(q, frozen)
    assert b.rrf(["c", "b"], ["b", "a"])[0] == "b"
