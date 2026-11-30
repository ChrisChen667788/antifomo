"""Classify an offline discovery snapshot and emit observations for r10_trial_scorecard."""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_track_candidates import (
    _identity,
    canonical_notice_url,
    classify_candidates,
)


def replay(snapshot, aliases=()):
    hits = snapshot["hits"]
    terms_by_track = {name: list(terms) for name, terms in snapshot["terms"].items()}
    for option in aliases:
        track, separator, term = option.partition("=")
        if not separator or track not in terms_by_track or not term.strip():
            raise ValueError(
                "Supply an existing track and a nonempty term as TRACK=TERM"
            )
        if term.strip() not in terms_by_track[track]:
            terms_by_track[track].append(term.strip())
    originals = defaultdict(list)
    for hit in hits:
        url = canonical_notice_url(hit.get("url"))
        if url:
            body = (
                hit.get("source_text", "") if hit.get("verified_detail") is True else ""
            )
            lot = _identity(body, hit.get("title", "")).get("package_id")
            originals[(url, lot)].append(hit)
    found = []
    for track, terms in terms_by_track.items():
        for item in classify_candidates(hits, terms=terms, as_of=snapshot["as_of"]):
            peers = originals[(item["url"], item.get("package_id"))]
            original = min(
                peers,
                key=lambda h: datetime.fromisoformat(
                    h["first_seen_at"].replace("Z", "+00:00")
                ),
            )
            found.append(
                {
                    "track": track,
                    "source": original["source"],
                    "url": item["url"],
                    "lot": item.get("package_id"),
                    "first_seen_at": original["first_seen_at"],
                    "disposition": item["disposition"],
                }
            )
    return {
        "window_id": snapshot["window_id"],
        "as_of": snapshot["as_of"],
        "terms": terms_by_track,
        "notices": found,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--alias", action="append", default=[], metavar="TRACK=TERM")
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(
            replay(json.loads(args.snapshot.read_text()), args.alias),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
