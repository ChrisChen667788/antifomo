from pathlib import Path

import admission as gate
import pytest

DOC = Path(__file__).resolve().parents[2] / "docs/acceptance/evidence"


@pytest.fixture
def receipts():
    return gate.load(DOC / "mixed-100.json"), gate.load(DOC / "boolean-shape.json")


def test_observed_deficits_do_not_change_defaults(receipts):
    report = gate.summarize(*receipts)
    assert report["critical_cases"] == ["D01"]
    assert report["fallback_requests"] == 100
    assert report["model_exact"] == 1 and report["native_exact"] == 7
    assert report["extra_predictions"] == 19
    assert not report["production_approved"] and not report["automatic_use"]
    assert report["p95_ms"] == {"short": 7601, "long": 2868}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a, b: a["records"].pop(),
        lambda a, b: a["records"][8].update(native_fallback=False),
        lambda a, b: a["records"][0].update(n=True),
        lambda a, b: b.update(model="other"),
        lambda a, b: b["rows"][0].update(case="S02"),
        lambda a, b: b["rows"][0].update(extra=1),
        lambda a, b: b.update(model_exact=8),
        lambda a, b: b.update(automatic_use=True),
        lambda a, b: b["rows"][2].update(extra=False),
    ],
)
def test_reject_missing_and_inconsistent_evidence(receipts, mutate):
    mutate(*receipts)
    with pytest.raises(ValueError):
        gate.summarize(*receipts)
