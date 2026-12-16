from copy import deepcopy
import pytest
from test_commercial_paired_trials import run_sample, sample, advance
from app.services import commercial_paired_trials as pair
from app.services.commercial_trial_audit import audit


@pytest.mark.parametrize(
    "incident", ["false_signature", "wrong_version", "wrong_lot", "proxy", "scope"]
)
def test_incident_blocks_entire_round(incident):
    r, d = sample(0)
    t = r["tasks"][0]
    advance(
        r, t["role"], "submit", t, lot=t["lot"], product="合成产物", outcome="completed"
    )
    advance(
        r, pair.reviewers(t["role"])[1], "score", t, verdict=incident, reason="独立评审"
    )
    report = audit([(r, d)])
    assert r["paused"] and report["incidents"] == {incident: 1}
    assert not report["eligible_for_release"] and report["human_result"] is None


def test_protocol_is_independent_of_old_summary_and_tampering():
    samples = [run_sample(i) for i in range(4)]
    check = audit(samples)
    assert check["novice"]["sales"] == dict(people=4, qualified=3, meets=True)
    assert not check["novice"]["sa"]["meets"] and not check["blockers"]
    assert sum(x["complete"] for x in check["handoffs"]) == 96
    assert sum(x["first"] for x in check["groups"]) == 48
    bad = deepcopy(samples)
    bad[0][0]["tasks"][0]["difficulty"] = "easier"
    assert not audit(bad)["novice"]["sales"]["meets"]
    assert audit(samples + samples[:1])["blockers"] == ["重复试点"]
    r, d = samples[0]
    t = next(t for t in r["tasks"] if t["role"] == "sales" and t["arm"] == "local")
    t["retell"]["values"]["owner"] = "错人"
    assert audit(samples)["novice"]["sales"]["qualified"] == 2
    assert "错人" not in str(audit(samples))


def test_synthetic_reports_reconcile_and_keep_negative_cases(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from r16_trial_cycle import exercise
    from r16_recount import recount

    raw, report = exercise()
    assert recount(raw, report) == dict(
        tasks=192, groups=16, comparable=5, actual_roi=None
    )
    assert any(r["saving_pct"] == -12.5 for r in report["costs"]["comparisons"])
    assert all(
        r["saving_pct"] is None
        for r in report["costs"]["comparisons"]
        if r["arm"] == "enhanced"
    )
    altered = deepcopy(report)
    altered["costs"]["groups"][0]["total_fen"] += 1
    with pytest.raises(ValueError, match="aggregate_mismatch"):
        recount(raw, altered)
    with pytest.raises(ValueError, match="source_digest"):
        recount(raw[:-1], report)
