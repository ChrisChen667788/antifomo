import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from r10_trial_scorecard import evaluate


def test_scorecard_preserves_misses_unknown_disputes_and_empty_sources():
    meta = {
        "window_id": "isolated",
        "tracks": ["AI", "数字化"],
        "sources": ["采购", "高校"],
        "sample_kind": "synthetic",
        "start": "2026-11-01T00:00:00Z",
        "end": "2026-11-08T00:00:00Z",
    }
    row = {
        "track": "AI",
        "source": "采购",
        "url": "https://notice.example/1",
        "lot": "01",
    }
    votes = [
        {"role": "sales", "reviewer": "s", "label": "actionable"},
        {"role": "presales", "reviewer": "p", "label": "actionable"},
    ]
    base = dict(row, reviews=votes, published_at=meta["start"])
    found = dict(
        row, first_seen_at="2026-11-01T01:00:00Z", disposition="priority_review"
    )
    ref = dict(
        meta,
        notices=[
            base,
            dict(base, lot="02"),
            dict(base, lot="03", reviews=[votes[0], dict(votes[1], label="related")]),
        ],
    )
    obs = dict(meta, notices=[found, dict(found, lot="03"), dict(found, lot="04")])
    report = evaluate(ref, obs)
    assert report["all"]["known_relevant_recall"]["ratio"] == 0.5
    assert report["all"]["priority_judgement_coverage"]["denominator"] == 3
    assert report["all"]["priority_judgement_coverage"]["numerator"] == 1
    assert report["all"]["disputed"] == report["all"]["outside_reference"] == 1
    assert report["sources"]["高校"]["precision_among_judged_priority"]["ratio"] is None
    assert report["all"]["publication_to_discovery"]["p90_hours"] == 1
    assert report["all"]["discovery_to_action"]["p50_hours"] is None
    assert report["all"]["missed_reference"] == [{"url": row["url"], "lot": "02"}]
    with pytest.raises(ValueError, match="Duplicate"):
        evaluate(ref, dict(obs, notices=[found, found]))
    with pytest.raises(ValueError, match="reviewer|identifiable"):
        evaluate(
            dict(
                meta,
                notices=[dict(base, reviews=[votes[0], dict(votes[1], reviewer="s")])],
            ),
            obs,
        )
    with pytest.raises(ValueError, match="outside window"):
        evaluate(ref, dict(obs, notices=[dict(found, first_seen_at=meta["end"])]))


def test_reference_joins_tracking_links_but_keeps_fragment_routes_and_lots_distinct():
    from r10_trial_scorecard import key

    anchor = {
        "track": "采购",
        "url": "https://portal.example/?utm_source=a#/notice/3",
        "lot": "01",
    }
    assert key(anchor) == key({**anchor, "url": "https://portal.example/#/notice/3"})
    assert key(anchor) != key({**anchor, "url": "https://portal.example/#/notice/4"})
    assert key(anchor) != key({**anchor, "lot": "02"})
