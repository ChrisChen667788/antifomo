import json
import subprocess
import sys
from pathlib import Path

import pytest
from capacity import Snapshot, review, sample


@pytest.fixture
def data():
    return sample()


def inspect(data):
    return review(Snapshot.model_validate(data))


def test_support_conflicts_and_simulation(data):
    result = inspect(data)
    assert not result["write_allowed"]
    assert result["conflicts"] == [
        {
            "person": "a",
            "start": "2030-05-10T10:30:00+00:00",
            "end": "2030-05-10T11:00:00+00:00",
            "over_pct": 10,
            "projects": ["p1", "p2"],
            "bookings": ["event1", "event2"],
        }
    ]
    suggestion = result["support"][0]
    assert (
        suggestion["proposal"]["person"] == "b" and suggestion["escalate_to"] == "lead"
    )
    delivery = result["delivery_assuming_support_holds"]
    assert delivery["from_as_of_minutes"]["p1"] == {"baseline": 300, "proposed": 240}
    assert delivery["milestones"][0]["after"]["start"].endswith("10:00:00+00:00")
    assert delivery["milestones"][-1]["delta_minutes"] == -60


def test_adjacent_allocation_and_proposals(data):
    data["bookings"][1]["start"] = data["bookings"][0]["end"]
    data["requests"].append(dict(data["requests"][0], id="urgent2"))
    result = inspect(data)
    first, second = result["support"]
    assert first["proposal"]["end"] == second["proposal"]["start"]
    assert result["conflicts"] == []


def test_no_skill_or_slot(data):
    data["people"][1]["skills"] = ["ocr"]
    data["requests"][0]["minutes"] = 420
    result = inspect(data)
    assert (
        result["support"][0]["proposal"] is None
        and result["support"][0]["escalate_to"] == "lead"
    )
    schedule = result["delivery_assuming_support_holds"]
    assert schedule["from_as_of_minutes"]["p1"]["proposed"] is None
    assert all(m["late"] is None for m in schedule["milestones"])


def test_fractional_shifts_and_no_early_escalation(data):
    data["people"][1]["limit"] = 80
    data["requests"][0].update(respond_by="2030-05-10T09:01:00Z", share=40)
    data["requests"].append(dict(data["requests"][0], id="second"))
    result = inspect(data)
    a, b = result["support"]
    assert a["proposal"]["start"] == b["proposal"]["start"] and a["escalate_to"] is None


def test_timezone_equivalence(data):
    old = inspect(data)
    data["bookings"][0]["end"] = "2030-05-10T19:00:00+08:00"
    assert old == inspect(data)


def test_gap_between_shifts_is_not_contiguous(data):
    data["people"][1]["shifts"] = [
        {"start": "2030-05-10T09:00:00Z", "end": "2030-05-10T09:40:00Z"},
        {"start": "2030-05-10T10:00:00Z", "end": "2030-05-10T10:40:00Z"},
    ]
    assert inspect(data)["support"][0]["proposal"] is None


@pytest.mark.parametrize(
    "modify",
    [
        lambda d: d["people"][0]["shifts"].append(d["people"][0]["shifts"][0]),
        lambda d: d["stages"][0].update(after=["accept"]),
        lambda d: d["stages"][1].update(after=["x"]),
        lambda d: d["requests"][0].update(id="event2"),
        lambda d: d["bookings"][0].update(project="missing"),
        lambda d: d["bookings"][0].update(person="missing"),
        lambda d: d["bookings"][0].update(start="2030-05-10T09:00:00"),
        lambda d: d.update(as_of="2030-05-10T09:00:30Z"),
        lambda d: d.update(zone="No/Zone"),
        lambda d: d["requests"][0].update(share=True),
        lambda d: d["projects"][0]["expenses"][0].update(fixed_minor=10),
        lambda d: d["projects"][0]["expenses"][1].update(minutes=30),
        lambda d: d["projects"][0]["expenses"][0].update(incurred="2040-01-01"),
        lambda d: d["projects"][1]["expenses"].append(d["projects"][0]["expenses"][0]),
        lambda d: d["projects"][0]["changes"][0].update(revenue_delta_minor=-2000000),
        lambda d: d["study"].update(hourly_low_minor=999999),
        lambda d: d["study"]["rows"].append(dict(d["study"]["rows"][0], id="extra")),
        lambda d: d["study"]["rows"][0].update(seconds=-5),
    ],
)
def test_invalid(data, modify):
    modify(data)
    with pytest.raises(ValueError):
        inspect(data)


def test_monthly_cost_and_changes(data):
    p = inspect(data)["projects"][0]
    assert p["monthly_minor"] == {"2030-04": 40000, "2030-05": 128000}
    margins = p["margin_scenarios"]
    assert [
        margins[k]["gross_minor"] for k in ("original", "signed", "with_pending")
    ] == [832000, 857000, 842000]
    assert margins["signed"]["change_ids"] == ["change1"]
    assert margins["with_pending"]["gross_pct"] == "79.43"


def test_half_even_line_and_zero_revenue(data):
    data["projects"][0]["expenses"][0].update(day_rate_minor=5)
    data["projects"][0].update(original_minor=0)
    p = inspect(data)["projects"][0]
    assert p["cost_lines"][0]["amount_minor"] == 2
    assert p["margin_scenarios"]["original"]["gross_pct"] is None


def test_public_evidence_and_assignment(data):
    result = inspect(data)
    p = result["projects"][0]
    assert not p["health"]["incident"]
    assert p["expansion_candidates"] == [{"gap": "reporting", "basis": "e1"}]
    assert "hidden" not in json.dumps(result)
    assert {x["role"] for x in p["renewal"]} == {"delivery", "commercial", "service"}
    assert [x["past_due"] for x in p["renewal"]] == [True, False, False]


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(expires="2030-01-01"),
        lambda p: p["evidence"][0].update(verified=False),
        lambda p: p["evidence"][0].update(authorized=False),
        lambda p: p["evidence"][1].update(outcome="negative"),
        lambda p: p["evidence"][1].update(verified=False),
        lambda p: p["evidence"].append(
            dict(p["evidence"][0], id="i1", kind="incident")
        ),
    ],
)
def test_expansion_gates(data, change):
    change(data["projects"][0])
    data["projects"][0]["owners"].pop("delivery")
    p = inspect(data)["projects"][0]
    assert p["expansion_candidates"] == [] and p["renewal"][1]["unassigned"]


def test_paired_scenarios(data):
    study = inspect(data)["labour_scenarios"]
    assert study["complete_only"]["matched"] == 1
    assert study["complete_only"]["net_bounds_minor"] == [1900, 3900]
    assert study["including_missing"]["net_bounds_minor"] == [-9533, 14467]
    assert study["excluded"] == [
        {"pair": "m2", "reason": "unmatched", "fields": ["seniority"]}
    ]
    assert not study["cash_return_verified"]


def test_both_missing_and_negative_increment(data):
    rows = data["study"]["rows"]
    rows[0].update(seconds=None, tooling_minor=1000)
    rows[1].update(seconds=None)
    output = inspect(data)["labour_scenarios"]
    assert output["complete_only"] is None and all(
        r["net_pct"] is None for r in output["including_missing"]["cases"]
    )
    assert output["including_missing"]["cases"][0]["seconds_saved"] == -8400


def test_missing_arm_and_empty_matched_set(data):
    data["study"]["rows"] = data["study"]["rows"][:1]
    output = inspect(data)["labour_scenarios"]
    assert (
        output["complete_only"] is None
        and output["including_missing"] is None
        and output["excluded"][0]["reason"] == "missing_arm"
    )


def test_cli(tmp_path, data):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(data))
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-E",
            str(Path(__file__).with_name("capacity.py").resolve()),
            "review",
            str(path),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert (
        result.returncode == 0
        and json.loads(result.stdout)["kind"] == "synthetic"
        and list(tmp_path.iterdir()) == [path]
    )


def test_contradictory_feedback_blocks_expansion(data):
    source = data["projects"][0]["evidence"]
    source.append(dict(source[0], id="positive", outcome="positive"))
    assert not inspect(data)["projects"][0]["expansion_candidates"]


def test_unauthorized_duplicate_not_disclosed(data):
    expected = inspect(data)
    source = data["projects"][0]["evidence"]
    source.append(dict(source[0], authorized=False))
    assert inspect(data) == expected
