"""Training-only selection, safe fallback and catalog separation."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from .curate import _improved, curate, run, screen
from .model import family_split, train
from .review import valid_profile


def _page(i, **kw):
    return dict(
        {
            "page": i,
            "chars": 95,
            "blocks": 4,
            "pictures": 1,
            "shapes": i,
            "charts": 0,
            "kind": "journey",
            "ink": 0.35,
            "margin": 0.05,
            "body_pt": 18,
            "title_pt": 32,
            "accent": "0B65CC",
        },
        **kw,
    )


def _corpus():
    return [
        {
            "id": f"{i:064x}",
            "data": [
                _page(j, pictures=i, kind=label, chars=chars)
                for j, (label, chars) in enumerate(
                    [("brief", 45), ("brief", 157), ("journey", 234), ("evidence", 60)],
                    1,
                )
            ],
        }
        for i in range(1, 46)
    ]


def test_gate_reasons_and_unobserved_fonts():
    pages = [
        _page(1),
        _page(2, body_pt=0),
        _page(3, title_pt=0),
        _page(4, ink=0.99),
        _page(5, title_pt=20),
        _page(6, chars=700, blocks=55),
        _page(7, body_pt=12),
        _page(8, margin=0.0),
        _page(9, kind="cover"),
        _page(10, ink=float("nan")),
    ]
    _, private, report = screen([{"id": "x", "data": pages}])
    assert [r["page"] for r in private] == [1]
    assert report["train_pages"] == 10 and report["labelled"] == 9
    assert report["excluded_reasons_overlapping"] == {
        "unmeasured_type": 2,
        "ink": 1,
        "title_body_ratio": 1,
        "chars": 1,
        "blocks": 1,
        "body_pt": 1,
        "margin": 1,
        "invalid_measurement": 1,
    }


def test_repeated_geometries_cap_by_deck_and_bucket():
    first = [_page(i) for i in range(1, 10)]
    second = [_page(1), _page(2, kind="layers"), _page(3, chars=110)]
    rows = [{"id": "a", "data": first}, {"id": "b", "data": second}]
    selected, private, report = screen(rows)
    assert (selected, private, report) == screen(rows[::-1])
    assert report["diversity_exclusions"] == {"deck_cap": 6, "repeated_geometry": 1}
    assert report["selected_bins"]["journey"] == [3, 1, 0]
    assert report["selected_bins"]["layers"] == [1, 0, 0]
    assert report["deck_support"]["journey"] == [1, 1, 0]


def test_same_frozen_families_no_repartition_after_filtering():
    raw = _corpus()
    pilot = {d["id"] for d in raw[:34]}
    (training, validation, test), _ = family_split(raw, pilot)
    for d in training[::3]:
        for p in d["data"]:
            p["chars"] = 450
    original = deepcopy(raw)
    profile, metrics, report, shortlist = curate(raw, [], pilot)
    assert original == raw
    assert valid_profile(profile)
    available = {r["id"] for r in shortlist["shortlist"]}
    assert available and available < {d["id"] for d in training}
    assert available.isdisjoint(d["id"] for d in validation + test)
    base, prior = train(raw, [], pilot=pilot)
    assert report["splits"] == prior["splits"]
    assert report["original_points"] == base["points"]
    assert (
        report["scores"]["test"]["original"]
        == prior["fit"]["candidate" if prior["fit"]["enabled"] else "baseline"]
    )
    assert metrics["typography"] == prior["typography"]
    assert metrics["palette"] == prior["palette"]
    assert (
        profile["points"]
        == report["screened_points" if report["applied"] else "original_points"]
    )


def test_empty_shortlist_retains_original_rank_and_palette():
    rows = _corpus()
    for d in rows:
        for p in d["data"]:
            p["body_pt"] = 11
    profile, _, report, private = curate(rows, [])
    assert profile == train(rows, [])[0]
    assert not private["shortlist"] and report["decision"] == "empty_shortlist"
    assert not report["applied"]


@pytest.mark.parametrize(
    ("top", "loss", "allowed"),
    [(0.8, 0.85, True), (0.79, 0.84, False), (0.85, 0.97, False), (0.8, 0.95, False)],
)
def test_approval_requires_both_metrics(top, loss, allowed):
    assert (
        _improved(
            {
                "original": {"weighted_top1": 0.8, "weighted_log_loss": 0.95},
                "screened": {"weighted_top1": top, "weighted_log_loss": loss},
            }
        )
        is allowed
    )


def test_no_silent_pilot_removal_or_duplicate_decks():
    rows = _corpus()
    with pytest.raises(ValueError):
        curate(rows, [], set())
    with pytest.raises(ValueError):
        curate(rows, [], {"missing"})
    with pytest.raises(ValueError):
        curate(rows + [rows[1]], [])


def test_private_records_are_never_in_aggregate_receipts(tmp_path):
    rows = _corpus()
    for d in rows:
        d["data"][0]["custom"] = "not-for-serialization"
    (tmp_path / "pages.jsonl").write_text("".join(json.dumps(d) + "\n" for d in rows))
    out = tmp_path / "run"
    report = run(tmp_path, out)
    raw = (out / "private/shortlist.jsonl").read_text()
    assert report["screen"]["selected"] == len(raw.splitlines()) > 0
    assert "not-for-serialization" not in raw
    for name in ("style", "metrics", "curation"):
        contents = (out / (name + ".json")).read_text()
        assert "not-for-serialization" not in contents
        assert all(d["id"] not in contents for d in rows)
    with pytest.raises(ValueError):
        run(tmp_path, out)


def test_confirmation_is_required_and_only_explicit_approvals_can_train():
    rows = _corpus()
    before, _, report, files = curate(rows, [])
    assert not report["review"]["submitted"] and not files["approved"]
    queue = files["review"]
    assert not queue["confirmed_by_person"] and len(queue["items"]) == 12
    assert len({(t["kind"], t["bin"], t["id"]) for t in queue["items"]}) == 12
    queue["items"][0]["choice"] = "approve"
    queue["items"][1]["choice"] = "reject"
    with pytest.raises(ValueError):
        curate(rows, [], verdicts=queue)
    queue["confirmed_by_person"] = True
    prof, _, report, files = curate(rows, [], verdicts=queue)
    assert report["review"] == {
        "submitted": True,
        "approved": 1,
        "rejected": 1,
        "next_batch": 12,
    }
    assert report["decision"] == "insufficient_decks" and prof == before
    assert sum(sum(x) for x in report["challenger_bins"].values()) == 1
    assert files["approved"][0]["id"] == queue["items"][0]["id"]
    update = files["review"]
    assert len(update["items"]) == 14 and not update["confirmed_by_person"]
    update["confirmed_by_person"] = True
    for item in update["items"]:
        if item["choice"] == "approve":
            item["choice"] = "pending"
    prof, _, report, files = curate(rows, [], verdicts=update)
    assert not files["approved"] and prof == before
    assert (
        report["decision"] == "no_approved_pages" and report["review"]["rejected"] == 1
    )


@pytest.mark.parametrize(
    "change",
    [
        "stale",
        "repeated",
        "reordered",
        "unknown",
        "relabelled",
        "invalid",
        "unissued",
        "ambiguous",
    ],
)
def test_changed_batches_and_ambiguous_verdicts_fail_closed(change, tmp_path):
    rows = _corpus()
    (tmp_path / "pages.jsonl").write_text("".join(json.dumps(d) + "\n" for d in rows))
    fields = curate(rows, [])[3]
    queue = fields["review"]
    queue["confirmed_by_person"] = True
    items = queue["items"]
    if change == "stale":
        queue["catalog"] = "wrong"
    elif change == "repeated":
        items.append(items[0])
    elif change == "reordered":
        items.reverse()
    elif change == "unknown":
        items[0]["page"] = -1
    elif change == "relabelled":
        items[0]["bin"] = True
    elif change == "invalid":
        items[0]["choice"] = "autopick"
    elif change == "unissued":
        first = items[0]
        seen = {item["id"] for item in items}
        other = next(
            r
            for r in fields["shortlist"]
            if r["id"] not in seen
            and r["kind"] == first["kind"]
            and r["bin"] == first["bin"]
        )
        first["id"], first["page"] = other["id"], other["page"]
    contents = json.dumps(queue)
    if change == "ambiguous":
        contents = contents.replace(
            '"choice": "pending"', '"choice":"reject","choice":"approve"', 1
        )
    verdicts = tmp_path / "vote.json"
    verdicts.write_text(contents)
    with pytest.raises(ValueError):
        run(tmp_path, tmp_path / "bad", verdicts_path=verdicts)
    assert not (tmp_path / "bad").exists()
