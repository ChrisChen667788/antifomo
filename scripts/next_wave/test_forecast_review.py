import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest
from forecast_review import report


def uid(i):
    return str(UUID(int=i))


START = "2026-04-15T17:00:00+08:00"
END = "2026-04-22T17:00:00+08:00"


def snapshot(n, at):
    return {
        "id": uid(n),
        "space_id": uid(1),
        "kind": "portfolio_checkpoint",
        "data": {"as_at": at, "states": {}},
    }


def pair():
    a, b = snapshot(11, START), snapshot(12, END)
    for n in range(2, 5):
        oid = uid(n)
        for doc, kind, idx in [
            (a, "forecast", 20),
            (b, "declined" if n == 2 else "signed", 50),
        ]:
            at = doc["data"]["as_at"]
            fact = {
                "opportunity_id": oid,
                "kind": kind,
                "as_of": at[:10],
                "recorded_at": at,
                "evidence": {
                    "revision_id": uid(idx + n),
                    "span_id": uid(idx + n + 100),
                    "signal_id": uid(70 + n),
                    "quote": "private",
                },
                "reason": "private",
                "confidence": "likely",
            }
            if kind != "declined":
                fact.update(
                    value="110.73" if doc is a else "50.04",
                    currency="USD" if n == 4 else "CNY",
                )
            doc["data"]["states"][oid] = {
                "opportunity_id": oid,
                "stage": "lead",
                "facts": {kind: fact},
                "title": "private",
            }
    return {
        "before": a,
        "after": b,
        "space": uid(1),
        "baseline": uid(11),
        "cutoff": START,
    }


def labels():
    return {
        "space_id": uid(1),
        "checkpoint": uid(12),
        "items": [
            {
                "opportunity_id": uid(2),
                "reason": "price",
                "revision_id": uid(52),
                "span_id": uid(152),
            }
        ],
    }


def row(data, side, n):
    return data[side]["data"]["states"][uid(n)]


def test_frozen_not_live_and_loss_buckets():
    d = pair()
    result = report(**d, reasons=labels())
    assert result["loss_counts"] == {"price": 1}
    assert result["hit_rate"] == 0.666667
    buckets = {(r["currency"], r["group"]): r for r in result["amounts"]}
    assert buckets["CNY", "price"]["forecast_minus_signed"] == "110.73"
    assert buckets["CNY", "total"]["forecast_minus_signed"] == "171.42"
    assert buckets["USD", "total"]["forecast_minus_signed"] == "60.69"
    assert "private" not in str(result) and uid(2) not in str(result)
    row(d, "after", 2).update(
        confidence="unlikely", amounts={"forecast": {"value": "9000"}}
    )
    assert report(**d, reasons=labels()) == result
    assert report(**d)["loss_counts"] == {"unknown_reason": 1}


def test_no_shared_evidence_or_same_day_label_or_earlier_outcome():
    d = pair()
    row(d, "after", 2)["facts"]["declined"]["evidence"]["revision_id"] = uid(22)
    row(d, "after", 3)["facts"]["signed"]["as_of"] = START[:10]
    row(d, "before", 4)["stage"] = "won"
    result = report(**d)
    assert result["coverage"]["shared_evidence"] == 1
    assert result["coverage"]["already_closed"] == 1
    assert result["coverage"]["decision_not_provably_later"] == 1
    assert result["hit_rate"] is None and not result["amounts"]


def test_unknown_currency_missing_and_zero_are_distinct():
    d = pair()
    row(d, "before", 2)["facts"]["forecast"]["value"] = "0"
    row(d, "after", 3)["facts"]["signed"]["value"] = None
    row(d, "after", 4)["facts"]["signed"]["currency"] = "EUR"
    result = report(**d)
    assert result["coverage"]["missing_amount"] == 1
    assert result["coverage"]["currency_mismatch"] == 1
    assert [r["forecast"] for r in result["amounts"]] == ["0.00", "0.00"]


def test_coverage_and_missing_outcomes():
    d = pair()
    row(d, "before", 2)["facts"] = {}
    row(d, "after", 3)["facts"] = {}
    del d["after"]["data"]["states"][uid(4)]
    r = report(**d)
    assert r["coverage"]["no_frozen_forecast"] == 1
    assert r["coverage"]["unresolved"] == 1
    assert r["coverage"]["not_visible_at_close"] == 1


@pytest.mark.parametrize(
    "patch",
    [
        {"reason": "private"},
        {"revision_id": uid(1)},
        {"opportunity_id": uid(4)},
        {"span_id": uid(90)},
    ],
)
def test_unbound_reason_rejected(patch):
    reasons = labels()
    reasons["items"][0].update(patch)
    with pytest.raises(ValueError):
        report(**pair(), reasons=reasons)


@pytest.mark.parametrize(
    "patch",
    [
        {"currency": "GBP"},
        {"value": True},
        {"value": "-1"},
        {"recorded_at": END},
        {"as_of": END[:10]},
    ],
)
def test_bad_forecast_rejected(patch):
    d = pair()
    row(d, "before", 2)["facts"]["forecast"].update(patch)
    with pytest.raises(ValueError):
        report(**d)


def test_lock_and_cli(tmp_path):
    d = pair()
    for patch in [
        {"baseline": uid(9)},
        {"space": uid(30)},
        {"cutoff": END},
        {"cutoff": START[:19]},
    ]:
        with pytest.raises(ValueError):
            report(**{**d, **patch})
    assert report(**{**d, "cutoff": "2026-04-15T09:00:00Z"}) == report(**d)
    a, b = tmp_path / "initial", tmp_path / "final"
    a.write_text(json.dumps(d["before"]))
    b.write_text(json.dumps(d["after"]))
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("forecast_review.py")),
        "--opening",
        str(a),
        "--closing",
        str(b),
        "--space",
        d["space"],
        "--baseline",
        d["baseline"],
        "--cutoff",
        START,
    ]
    assert json.loads(subprocess.check_output(cmd)) == report(**d)


@pytest.mark.parametrize("side,kind", [("before", "forecast"), ("after", "signed")])
def test_multiply_assigned_amounts_do_not_count_twice(side, kind):
    d = pair()
    row(d, side, 3)["facts"][kind]["evidence"] = row(d, side, 4)["facts"][kind][
        "evidence"
    ]
    result = report(**d)
    assert result["coverage"]["ambiguous_allocation"] == 2
    assert result["directional_cases"] == 1
    assert {item["currency"] for item in result["amounts"]} == {"CNY"}
