"""Offline regression of the opt-in model screen. No model or credentials required."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_local_clauses as bench


def test_offline_pilot_is_a_fixed_regression_not_a_perfect_score(monkeypatch):
    monkeypatch.setattr(
        bench.local, "classify", lambda *args: pytest.fail("offline must not generate")
    )
    report = bench.run(False, pilot=True)
    assert len(report["samples"]) == 16
    assert report["combined"] == report["rules"]
    assert report["rules"]["tp"] + report["rules"]["fn"] == 26
    assert bench.recommendation(report)["decision"] == "not_evaluated"


def report():
    return {
        "model_requested": True,
        "suite": "pilot-v1",
        "count": 2,
        "model_usable": 2,
        "combined": {"tp": 2, "fp": 0},
        "rules": {"tp": 0, "fp": 0},
        "samples": [
            {
                "id": lang + "-a",
                "reason": "",
                "elapsed_ms": 15000,
                "combined": {"missed": []},
                "rules": {"missed": [[1, "scope"]]},
            }
            for lang in ["zh", "en"]
        ],
    }


def test_gains_only_permit_a_manual_review_at_cost_boundary():
    assert bench.recommendation(report())["decision"] == "manual_pilot_review"


@pytest.mark.parametrize(
    "issue",
    [
        "latency_above_15s",
        "additional_false_positives",
        "incomplete_model_coverage",
        "zh_no_gain",
        "en_no_gain",
        "no_incremental_recall",
    ],
)
def test_every_gate_can_stop_a_recommendation(issue):
    r = report()
    if issue == "latency_above_15s":
        r["samples"][0]["elapsed_ms"] += 1
    if issue == "additional_false_positives":
        r["combined"]["fp"] = 1
    if issue == "incomplete_model_coverage":
        r["model_usable"] = 1
        r["samples"][0]["reason"] = "timeout"
    if issue in ("zh_no_gain", "en_no_gain"):
        r["samples"][int(issue == "en_no_gain")]["combined"]["missed"] = [[1, "scope"]]
    if issue == "no_incremental_recall":
        r["combined"]["tp"] = 0
    result = bench.recommendation(r)
    assert result["decision"] == "keep_rules" and issue in result["reasons"]
