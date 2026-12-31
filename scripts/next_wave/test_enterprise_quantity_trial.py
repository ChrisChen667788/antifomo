"""Use fabricated rows and an exported legacy cohort only. Never load the new exam."""

import json
import os

import enterprise_quantity_trial as trial
import pytest


def record(index, gold, status, routes, correct):
    return {
        "group": "ledger",
        "index": index,
        "gold": gold,
        "role": "销售",
        "status": status,
        "routes": routes,
        "correct": correct,
    }


def arm(*rows):
    return {
        "inputs_sha256": "input",
        "peers_sha256": "consents",
        "rows": rows,
        "summary": {},
    }


def test_false_stable_even_when_both_wrong_and_net_zero():
    old = arm(
        record(1, "ambiguous", "absent", [], False),
        record(2, "different", "equal", ["stable"], False),
        record(3, "equal", "equal", ["stable"], True),
        record(4, "different", "different", [], True),
    )
    new = arm(
        record(1, "ambiguous", "equal", ["stable"], False),
        record(2, "different", "different", [], True),
        record(3, "equal", "equal", ["stable"], True),
        record(4, "different", "equal", [], False),
    )
    result = trial.compare(old, new, False)
    assert result["counts"] == {
        "gains": 1,
        "regressions": 1,
        "removed_false_stable": 1,
        "new_false_stable": 1,
        "removed_false_equal_status": 1,
        "new_false_equal_status": 2,
    }
    assert result["new_false_stable"][0]["index"] == 1
    assert result["ledger_false_stable"]["different"]["new_false_stable"] == 0
    assert result["ledger_false_stable"]["ambiguous"]["new_false_stable"] == 1


@pytest.mark.parametrize(
    "field", ["inputs_sha256", "peers_sha256", "index", "gold", "role"]
)
def test_reject_mismatched_order_labels_and_consent(field):
    row = record(1, "equal", "equal", ["stable"], True)
    old, new = arm(row), arm(row.copy())
    if field in row:
        new["rows"][0][field] = "changed"
    else:
        new[field] = "changed"
    with pytest.raises(ValueError):
        trial.compare(old, new, False)


def test_history_uses_whole_sets():
    old = {
        "source": "sample",
        "index": 1,
        "gold": ["reuse"],
        "routes": ["reuse"],
        "correct": True,
    }
    change = trial.compare(
        arm(old), arm({**old, "routes": ["reuse", "stable"], "correct": False}), True
    )
    assert change["counts"]["regressions"] == change["counts"]["new_false_stable"] == 1
    assert not trial.false_stable(
        {**old, "routes": ["reuse", "stable"], "gold": ["stable"]}
    )


@pytest.mark.skipif(not os.getenv("AF_BASE_PYTHONPATH"), reason="needs 889af2c export")
def test_legacy_only_roundtrip():
    report = trial.run("holdout")
    assert report["baseline"]["engine_sha256"] == trial.BASE_ENGINE
    assert report["baseline"]["inputs_sha256"] == report["candidate"]["inputs_sha256"]
    for k in ("baseline", "candidate"):
        assert len(report[k]["rows"]) == 280
        assert report[k]["summary"]["false_stable"] == sum(
            report[k]["summary"]["false_stable_by_gold"].values()
        )
        assert all(
            not ({"question", "text", "query", "path"} & set(row))
            for row in report[k]["rows"]
        )
    assert str(trial.HERE) not in json.dumps(report)
