from hashlib import sha256

import pytest
import radar_quality as q
from radar_recheck import audit


def test_blind_and_complete_rejoin():
    rows = q.notices()
    assert len(rows) == 351
    packet = q.blind(rows)
    assert all(
        set(r) == {"url", "day", "sha256", "verdict"} and not r["verdict"]
        for r in packet
    )
    for r in packet:
        r["verdict"] = "uncertain"
    assert all(r["verdict"] == "uncertain" for r in q.apply_labels(rows, packet))
    for bad in [
        packet[1:],
        packet + [packet[0]],
        packet[:-1] + [dict(packet[-1], day="wrong")],
        q.blind(rows),
    ]:
        with pytest.raises(ValueError):
            q.apply_labels(rows, bad)


def test_counts_and_separate_denominators():
    labels = ["valid", "invalid", "invalid", "uncertain", "valid", "valid", "invalid"]
    rows = [{"verdict": v, "first": i < 4} for i, v in enumerate(labels)]
    metrics = q.evaluate(rows, "first", 90, 12000, 20)
    assert metrics["precision"] == 0.333333
    assert metrics["false_positive_rate"] == 0.666667
    assert metrics["miss_rate"] == 0.666667
    assert metrics["review_minutes"] == 6
    assert metrics["estimated_cny_per_confirmed"] == "13.40"
    assert metrics["selected_excluded"] == 1
    for key in (
        "estimated_cny_per_confirmed",
        "miss_rate",
        "precision",
        "false_positive_rate",
    ):
        assert q.evaluate(rows[3:4], "first", 0, 0, 0)[key] is None


@pytest.mark.parametrize("v", [False, -1, 0.1, 10**10])
def test_costs_are_whole_and_nonnegative(v):
    with pytest.raises(ValueError):
        q.evaluate([], "first", 1, v, 1)


def test_recheck_keeps_no_body_and_never_implies_withdrawal():
    row = dict(q.notices()[0], sha256=sha256(b"A").hexdigest())

    def read(*args, **kwargs):
        return {"body": "A"}

    def parse(body, *args, **kwargs):
        return {"document": {"body": body}}

    assert audit(row, read, parse, {})["state"] == "same"
    assert audit(dict(row, sha256="1" * 64), read, parse, {})["review"]
    assert audit(row, lambda *a, **k: {"error": "failed"}, parse, {}) == {
        "state": "unavailable",
        "review": True,
    }
    with pytest.raises(ValueError):
        audit(dict(row, url="https://invalid.example/"), read, parse, {})


def test_relocated_text_still_requires_human_confirmation():
    from radar_recheck import relocated

    a, b = q.notices()[:2]
    receipt = relocated(
        {**a, "sha256": sha256(b"moved").hexdigest()},
        b["url"],
        lambda *a, **k: {"body": "moved"},
        lambda text, *a, **k: {"document": {"body": text}},
        {},
    )
    assert (
        receipt["state"] == "same"
        and receipt["review"]
        and not receipt["replacement_approved"]
    )
    for wrong in [a["url"], "https://wrong.example/"]:
        with pytest.raises(ValueError):
            relocated(a, wrong, None, None, {})
