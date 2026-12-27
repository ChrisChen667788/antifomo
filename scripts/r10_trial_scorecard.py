"""Compare radar decisions with a separately labelled notice window, without network access."""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from hashlib import sha256
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_track_candidates import canonical_notice_url


def instant(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("All timestamps must include a timezone")
    return stamp


def key(row):
    url = canonical_notice_url(row["url"])
    if not url:
        raise ValueError("A valid notice URL is required")
    return row["track"], url, row.get("lot") or ""


def keyed(rows):
    result = {}
    for row in rows:
        ident = key(row)
        if ident in result:
            raise ValueError(f"Duplicate track/URL/lot: {ident}")
        result[ident] = row
    return result


def verdict(row):
    votes = row.get("reviews", [])
    by_role = {}
    reviewers = set()
    for vote in votes:
        role = vote["role"]
        if (
            role not in {"sales", "presales"}
            or role in by_role
            or not vote["reviewer"].strip()
            or vote["reviewer"] in reviewers
        ):
            raise ValueError(
                "Separate, identifiable sales and presales votes are required"
            )
        if vote["label"] not in {"actionable", "related", "unrelated"}:
            raise ValueError("Unknown review label")
        by_role[role] = vote["label"]
        reviewers.add(vote["reviewer"])
    if len(by_role) < 2:
        return "unreviewed"
    if by_role["sales"] != by_role["presales"]:
        return "disputed"
    return by_role["sales"]


def metric(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "ratio": round(numerator / denominator, 4) if denominator else None,
    }


def timing(values):
    values = sorted(values)

    def nearest(p):
        return round(values[ceil(p * len(values)) - 1], 2) if values else None

    return {
        "sample_count": len(values),
        "p50_hours": nearest(0.5),
        "p90_hours": nearest(0.9),
    }


def summarize(keys, labels, found):
    count = Counter()
    discovery, followup = [], []
    misses = []
    for ident in sorted(keys):
        reference = labels.get(ident)
        observed = found.get(ident)
        label = verdict(reference) if reference else "outside_reference"
        count[label] += 1
        if reference and label in {"actionable", "related"}:
            count["relevant"] += 1
            if observed:
                count["detected_relevant"] += 1
            else:
                misses.append({"url": ident[1], "lot": ident[2]})
        if observed and observed["disposition"] == "priority_review":
            count["priority"] += 1
            if label in {"actionable", "related", "unrelated"}:
                count["judged_priority"] += 1
                count["correct_priority"] += label == "actionable"
            if reference and reference.get("ineligible") is True:
                count["ineligible_priority"] += 1
        if observed and reference:
            seen = instant(observed["first_seen_at"])
            elapsed = (seen - instant(reference["published_at"])).total_seconds() / 3600
            if elapsed < 0:
                raise ValueError("Discovery predates publication")
            discovery.append(elapsed)
            if observed.get("first_action_at"):
                elapsed = (
                    instant(observed["first_action_at"]) - seen
                ).total_seconds() / 3600
                if elapsed < 0:
                    raise ValueError("Action predates discovery")
                followup.append(elapsed)
    return {
        "notices_in_reference": len(keys & labels.keys()),
        "surfaced": len(keys & found.keys()),
        "disputed": count["disputed"],
        "missing_review": count["unreviewed"],
        "outside_reference": count["outside_reference"],
        "priority_judgement_coverage": metric(
            count["judged_priority"], count["priority"]
        ),
        "precision_among_judged_priority": metric(
            count["correct_priority"], count["judged_priority"]
        ),
        "known_relevant_recall": metric(count["detected_relevant"], count["relevant"]),
        "ineligible_priority": count["ineligible_priority"],
        "missed_reference": misses,
        "publication_to_discovery": timing(discovery),
        "discovery_to_action": timing(followup),
    }


def evaluate(reference, observations):
    labels, found = keyed(reference["notices"]), keyed(observations["notices"])
    if (
        not reference.get("window_id")
        or reference["window_id"] != observations["window_id"]
    ):
        raise ValueError("Both inputs must describe the same frozen window")
    start, end = instant(reference["start"]), instant(reference["end"])
    if start >= end:
        raise ValueError("Invalid measurement window")
    tracks = reference["tracks"]
    sources = reference["sources"]
    if (
        not tracks
        or not sources
        or len(set(tracks)) != len(tracks)
        or len(set(sources)) != len(sources)
    ):
        raise ValueError("Declare distinct tracks and sources")
    keys = labels.keys() | found.keys()
    for ident in keys:
        for index in (labels, found):
            row = index.get(ident)
            if row and (ident[0] not in tracks or row["source"] not in sources):
                raise ValueError("Undeclared track or source")
        if ident in labels:
            if not start <= instant(labels[ident]["published_at"]) < end:
                raise ValueError("Reference publication outside window")
            if ident in found and labels[ident]["source"] != found[ident]["source"]:
                raise ValueError("Source mismatch")
        if ident in found and not start <= instant(found[ident]["first_seen_at"]) < end:
            raise ValueError("Discovery outside window")
    return {
        "window_id": reference["window_id"],
        "start": reference["start"],
        "end": reference["end"],
        "sample_kind": reference["sample_kind"],
        "all": summarize(keys, labels, found),
        "tracks": {
            t: summarize({k for k in keys if k[0] == t}, labels, found) for t in tracks
        },
        "sources": {
            s: summarize(
                {k for k in keys if (labels.get(k) or found[k])["source"] == s},
                labels,
                found,
            )
            for s in sources
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "observations", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    raw = [p.read_bytes() for p in (args.reference, args.observations)]
    report = evaluate(*(json.loads(data) for data in raw))
    report["input_sha256"] = {
        key: sha256(data).hexdigest()
        for key, data in zip(("reference", "observations"), raw)
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
