"""Screen *training* pages for projected copy and test the resulting layout bias.

This finds structural candidates for visual review, not examples of good taste.
The private shortlist refers to the original catalog and must stay offline.
To review, match each id in private/review.json to the source file SHA-256 and
inspect the indicated physical slide number. Copy the queue, change only
choice (approve/reject/pending), confirm at the top, and pass that copy via
--verdicts with the original catalog, pilot filter and a new output directory.
New queues carry previous decisions. Set a choice back to pending to withdraw.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .catalog import atomic, save
from .model import (
    LAYOUTS,
    _loss,
    _observations,
    _prob,
    bucket,
    family_split,
    table_loop,
    token,
    train,
)

# Fixed in advance. The two font measurements are optional in the extractor;
# unknown inherited values cannot establish readability for this shortlist.
RULES = {
    "body_pt": [14, 28],
    "title_pt": [20, 52],
    "title_body_ratio": [1.2, 3.4],
    "margin": [0.018, 0.22],
    "ink": [0.14, 0.80],
    "chars": [12, 420],
    "blocks": [2, 38],
}
MAX_PER_DECK_CELL = 3
MIN_DECKS_PER_CELL = 5


def _reasons(page):
    values = {key: page[key] for key in RULES if key != "title_body_ratio"}
    if not all(math.isfinite(v) for v in values.values()):
        return ["invalid_measurement"]
    if not values["body_pt"] or not values["title_pt"]:
        return ["unmeasured_type"]
    values["title_body_ratio"] = values["title_pt"] / values["body_pt"]
    return [
        key
        for key, value in values.items()
        if not RULES[key][0] <= value <= RULES[key][1]
    ]


def _cell(page):
    return (page["kind"], bucket(page["chars"]))


def _summary(pages):
    counts = Counter(_cell(p) for p in pages)
    return {k: [counts[k, i] for i in range(3)] for k in LAYOUTS}


def screen(training):
    """Among readable pages keep varied compositions within each length / layout cell."""
    _, rows = _observations(training)
    labelled = {id(p) for p in rows}
    reasons = Counter()
    pool = []
    for d in training:
        for p in d["data"]:
            if id(p) not in labelled:
                continue
            issues = _reasons(p)
            if issues:
                reasons.update(issues)
                continue
            # Prefer comfortable type and whitespace when collapsing close
            # structural variants. No arbitrary cross-class quality score.
            priority = (
                -min(p["body_pt"], 18),
                abs(p["ink"] - 0.45),
                abs(p["margin"] - 0.06),
            )
            pool.append((priority, d["id"], p["page"], p))

    kept = defaultdict(list)
    seen = set()
    support = defaultdict(set)
    within = Counter()
    dropped = Counter()
    private = []
    for _, key, number, p in sorted(pool, key=lambda row: row[:3]):
        cell = _cell(p)
        shape = (
            cell,
            p["blocks"],
            p["pictures"],
            p["charts"],
            p["shapes"],
            round(p["ink"], 2),
            round(p["margin"], 2),
            round(p["title_pt"]),
            round(p["body_pt"]),
        )
        if shape in seen:
            dropped["repeated_geometry"] += 1
            continue
        if within[key, cell] >= MAX_PER_DECK_CELL:
            dropped["deck_cap"] += 1
            continue
        seen.add(shape)
        support[cell].add(key)
        within[key, cell] += 1
        kept[key].append(p)
        private.append(
            {
                "id": key,
                "page": number,
                "kind": cell[0],
                "bin": cell[1],
                **{k: p[k] for k in RULES if k != "title_body_ratio"},
            }
        )
    selected = [{"id": k, "data": kept[k]} for k in sorted(kept)]
    eligible = [p for _, _, _, p in pool]
    picked = [p for deck in selected for p in deck["data"]]
    return (
        selected,
        private,
        {
            "rules": RULES,
            "max_per_deck_layout_bin": MAX_PER_DECK_CELL,
            "minimum_decks_to_adjust": MIN_DECKS_PER_CELL,
            "train_pages": sum(len(d["data"]) for d in training),
            "labelled": len(rows),
            "eligible": len(pool),
            "excluded_reasons_overlapping": dict(reasons),
            "diversity_exclusions": dict(dropped),
            "selected": len(private),
            "selected_decks": len(selected),
            "labelled_bins": _summary(rows),
            "eligible_bins": _summary(eligible),
            "selected_bins": _summary(picked),
            "deck_support": {
                k: [len(support[k, i]) for i in range(3)] for k in LAYOUTS
            },
        },
    )


def _review_queue(shortlist, verdicts):
    """Issue a few distinct decks per cell and keep earlier explicit answers.

    A content binding detects stale or edited references. Confirmation is a
    self-declaration by the reviewer, not verification of the person's identity.
    """

    def key(row):
        return (row["id"], row["page"])

    by_page = {key(row): row for row in shortlist}
    if len(by_page) != len(shortlist) or any(
        type(n) is not int or n < 1 for _, n in by_page
    ):
        raise ValueError("duplicate or invalid page")
    binding = token(shortlist)
    queue = {
        "format": "af-design-review-1",
        "catalog": binding,
        "batch": None,
        "confirmed_by_person": False,
        "items": [],
    }
    answers = {}
    if verdicts is not None:
        if (
            not isinstance(verdicts, dict)
            or set(verdicts) != set(queue)
            or verdicts["format"] != queue["format"]
            or verdicts["catalog"] != binding
            or verdicts["confirmed_by_person"] is not True
            or not isinstance(verdicts["items"], list)
        ):
            raise ValueError("expected a confirmed matching review")
        for item in verdicts["items"]:
            if (
                not isinstance(item, dict)
                or set(item) != {"id", "page", "kind", "bin", "choice"}
                or type(item["page"]) is not int
                or type(item["bin"]) is not int
                or not isinstance(item["id"], str)
                or item["choice"] not in ("approve", "reject", "pending")
            ):
                raise ValueError("invalid response")
            ref = key(item)
            src = by_page.get(ref)
            if (
                ref in answers
                or not src
                or src["kind"] != item["kind"]
                or src["bin"] != item["bin"]
            ):
                raise ValueError("unknown, repeated or relabelled page")
            answers[ref] = item["choice"]
        if verdicts["batch"] != token(list(answers)):
            raise ValueError("changed review batch")

    # Keep prior decisions for correction or withdrawal. Prioritize three
    # distinct documents per layout / length cell for the next review.
    seen = defaultdict(set)
    for row in shortlist:
        choice = answers.get(key(row), "pending")
        cell = (row["kind"], row["bin"])
        if choice == "pending":
            if len(seen[cell]) >= 3 or row["id"] in seen[cell]:
                continue
            seen[cell].add(row["id"])
        queue["items"].append(
            {k: row[k] for k in ("id", "page", "kind", "bin")} | {"choice": choice}
        )
    queue["batch"] = token([key(row) for row in queue["items"]])
    approved = [row for row in shortlist if answers.get(key(row)) == "approve"]
    return (
        queue,
        approved,
        {
            "submitted": verdicts is not None,
            "approved": len(approved),
            "rejected": sum(v == "reject" for v in answers.values()),
            "next_batch": sum(len(ids) for ids in seen.values()),
        },
    )


def _evaluate(counts, prior, points):
    probs = _prob(prior, points)
    hit = np.argmax(probs, axis=1)[:, None] == np.arange(len(LAYOUTS))
    return {
        "weighted_top1": round(float(counts[hit].sum() / counts.sum()), 5),
        "weighted_log_loss": round(_loss(counts, probs), 6),
    }


def _improved(scores):
    orig, new = scores["original"], scores["screened"]
    return (
        new["weighted_top1"] >= orig["weighted_top1"]
        and new["weighted_log_loss"] + 0.0001 < orig["weighted_log_loss"]
    )


def curate(decks, assets, pilot=None, verdicts=None):
    """Fit once with the original split. Never regroup decks after screening."""
    ids = {d["id"] for d in decks}
    if len(ids) != len(decks) or (
        pilot is not None and (not pilot or not pilot <= ids)
    ):
        raise ValueError("duplicate records or incomplete pilot coverage")
    (training, dev, test), n = family_split(decks, pilot)
    selected, private, audit = screen(training)
    queue, approved, review = _review_queue(private, verdicts)
    if verdicts is not None:
        # The historical baseline is unchanged. Only pages explicitly approved
        # are allowed to contribute to a reviewer-conditioned challenger.
        by_id = defaultdict(set)
        for row in approved:
            by_id[row["id"]].add(row["page"])
        selected = [
            {
                "id": d["id"],
                "data": [p for p in d["data"] if p["page"] in by_id[d["id"]]],
            }
            for d in selected
            if d["id"] in by_id
        ]
    fit, _ = _observations(training)
    tune, devrows = _observations(dev)
    # Select the correction table without seeing a test observation. For
    # underrepresented cells keep the existing deployed correction. Reuse
    # the full training prior for both arms to avoid changing the benchmark.
    support = Counter(cell for d in selected for cell in {_cell(p) for p in d["data"]})
    candidate = None
    if selected:
        freq, _ = _observations(selected)
        candidate, _ = table_loop(freq, tune, tune)
    control, metrics = train(decks, assets, pilot=pilot)
    prior = (fit.sum(axis=0) + 1) / (fit.sum() + len(LAYOUTS))
    original = control["points"]
    proposed = [
        [
            candidate[i][j]
            if candidate and support[k, i] >= MIN_DECKS_PER_CELL
            else original[i][j]
            for j, k in enumerate(LAYOUTS)
        ]
        for i in range(3)
    ]
    hold, testrows = _observations(test)
    scores = {
        name: {
            arm: _evaluate(counts, prior, points)
            for arm, points in (("original", original), ("screened", proposed))
        }
        for name, counts in (("validation", tune), ("test", hold))
    }
    # This is the same acceptance split already used by the earlier model.
    # Do not report a second, independent benchmark or a human quality score.
    if not private:
        reason = "empty_shortlist"
    elif not selected:
        reason = "no_approved_pages"
    elif max(support.values()) < MIN_DECKS_PER_CELL:
        reason = "insufficient_decks"
    elif proposed == original:
        reason = "no_change"
    elif not _improved(scores["validation"]):
        reason = "validation_gate"
    elif not _improved(scores["test"]):
        reason = "test_gate"
    else:
        reason = "accepted"
    report = {
        "format": "af-structural-review-1",
        "scope": "training_only",
        "weak_labels_only": True,
        "distinct_families": n,
        "pilot_exclusions": len(pilot or ()),
        "splits": metrics["splits"],
        "screen": audit,
        "review": review,
        "challenger_bins": _summary([p for d in selected for p in d["data"]]),
        "top_layout_by_length": {
            arm: [LAYOUTS[i] for i in _prob(prior, pts).argmax(axis=1)]
            for arm, pts in (("original", original), ("screened", proposed))
        },
        "validation_bins": _summary(devrows),
        "test_bins": _summary(testrows),
        "original_points": original,
        "screened_points": proposed,
        "scores": scores,
        "decision": reason,
        "applied": reason == "accepted",
    }
    # Font size and palette are unchanged: filtering by size before fitting
    # those same targets would truncate the dependent variable.
    if report["applied"]:
        control = {**control, "points": proposed}
        metrics["points_before_feedback"] = proposed
    metrics["curation"] = {
        "applied": report["applied"],
        "decision": reason,
        "scores": scores,
    }
    return (
        control,
        metrics,
        report,
        {"shortlist": private, "review": queue, "approved": approved},
    )


def _read(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("invalid input file")
    return path.read_text(encoding="utf-8")


def _strict_fields(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("ambiguous response")
    return values


def run(work, out, pilot_path=None, verdicts_path=None):
    if work.is_symlink() or not work.is_dir() or out.is_symlink() or out.exists():
        raise ValueError("need a feature folder and a fresh output path")

    def rows(name):
        return [json.loads(s) for s in _read(work / name, 512 * 1024**2).splitlines()]

    decks = rows("pages.jsonl")
    assets = rows("assets.jsonl") if (work / "assets.jsonl").exists() else []
    pilot = None
    if pilot_path is not None:
        prior = json.loads(_read(pilot_path, 16 * 1024**2))
        if not isinstance(prior, list):
            raise ValueError("expected pilot ids")
        pilot = set(prior)
    if any(not re.fullmatch("[0-9a-f]{64}", d["id"]) for d in decks):
        raise ValueError("expected local identifiers")
    verdicts = None
    if verdicts_path is not None:
        verdicts = json.loads(
            _read(verdicts_path, 16 * 1024**2), object_pairs_hook=_strict_fields
        )
        if not isinstance(verdicts, dict):
            raise ValueError("invalid review file")
    profile, metrics, report, private = curate(decks, assets, pilot, verdicts)
    out.mkdir(parents=True, mode=0o700)
    for name in ("shortlist", "approved"):
        atomic(
            out / "private" / (name + ".jsonl"),
            "".join(json.dumps(r, allow_nan=False) + "\n" for r in private[name]),
        )
    save(out / "private" / "review.json", private["review"])
    save(out / "curation.json", report)
    save(out / "metrics.json", metrics)
    save(out / "style.json", profile)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--exclude-from-test", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--verdicts",
        type=Path,
        help="Copy private/review.json, set each choice to approve, reject or pending, then set confirmed_by_person to true. Only explicit approvals train this arm.",
    )
    args = parser.parse_args()
    os.umask(0o077)
    try:
        report = run(args.work, args.out, args.exclude_from_test, args.verdicts)
    except Exception as exc:  # noqa: BLE001 -- do not print local paths and catalog contents
        parser.error(
            "Check input catalog, pilot ids or output directory ("
            + type(exc).__name__
            + ")."
        )
    print(
        json.dumps(
            {
                "decision": report["decision"],
                "selected": report["screen"]["selected"],
                "scores": report["scores"],
            }
        )
    )


if __name__ == "__main__":
    main()
