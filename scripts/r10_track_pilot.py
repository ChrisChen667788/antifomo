"""Run bounded topic discovery or replay recorded channel results without writing a production space."""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.commercial_intelligence import checked_url
from app.services.commercial_track_candidates import classify_candidates
from app.services.commercial_track_discovery import discover
from fastapi import HTTPException

ZONE = ZoneInfo("Asia/Shanghai")


def summarize(terms, domains, sources, *, as_of):
    allowed = {host.lower().strip().rstrip(".") for host in domains}
    observed = []
    channel_stats = []
    for channel, receipt in sources:
        hits = receipt["hits"]
        in_scope = []
        for hit in hits:
            if not isinstance(hit, dict) or not isinstance(hit.get("url"), str):
                continue
            try:
                checked_url(hit["url"], allowed)
            except (HTTPException, KeyError, TypeError, ValueError):
                continue
            if channel == "search_index":
                # Search results alone can never attest to the source document or dates.
                hit = {
                    k: hit[k]
                    for k in ("url", "title", "snippet", "provider", "query")
                    if k in hit
                }
            in_scope.append(hit)
        observed.extend(in_scope)
        channel_stats.append(
            {
                "channel": channel,
                "input_rows": len(hits),
                "in_scope": len(in_scope),
                "detail_rows": sum(
                    bool(h.get("verified_detail") is True and h.get("source_text"))
                    for h in in_scope
                ),
            }
        )
    candidates = classify_candidates(observed, terms=terms, as_of=as_of)
    return {
        "format": "anti-fomo-track-pilot-v1",
        "as_of": as_of.isoformat(),
        "terms": terms,
        "allowed_domains": sorted(allowed),
        "channel_counts": channel_stats,
        "candidate_count": len(candidates),
        "stage_counts": dict(Counter(c["stage"] for c in candidates)),
        "disposition_counts": dict(Counter(c["disposition"] for c in candidates)),
        "candidates": candidates,
        "production_opportunities_created": 0,
    }


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--term", dest="terms", action="append", required=True)
    parser.add_argument(
        "--domain",
        dest="domains",
        action="append",
        required=True,
        help="Exact public host allowed for candidate URLs",
    )
    parser.add_argument(
        "--index-receipt",
        type=Path,
        help="Replay public search results instead of making a network call",
    )
    parser.add_argument(
        "--save-index",
        type=Path,
        help="Save a new live index capture, including failed queries",
    )
    parser.add_argument(
        "--references",
        type=Path,
        help="Independent reference set; evaluated only after discovery",
    )
    parser.add_argument(
        "--source-receipt", type=Path, help="Add details from the public source sampler"
    )
    parser.add_argument(
        "--as-of",
        type=datetime.fromisoformat,
        help="Timezone-aware ISO timestamp for reproducible deadline decisions",
    )
    parser.add_argument("--max-queries", type=int, default=8)
    parser.add_argument("--per-query", type=int, default=6)
    parser.add_argument("--timeout", type=int, default=24)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    as_of = args.as_of or datetime.now(ZONE)
    if as_of.tzinfo is None:
        parser.error("--as-of requires a UTC offset")
    start = datetime.now(timezone.utc)
    if args.index_receipt and args.save_index:
        parser.error("--save-index requires a live run")
    if args.index_receipt:
        index = json.loads(args.index_receipt.read_text())
        if set(index["terms"]) != set(args.terms):
            parser.error("index receipt belongs to a different topic")
    else:
        index = discover(
            terms=args.terms,
            domains=args.domains,
            max_queries=args.max_queries,
            per_query=args.per_query,
            timeout_seconds=args.timeout,
        )
        index.update(
            format="track-index-observations-v1",
            started_at=start.isoformat(),
            ended_at=datetime.now(timezone.utc).isoformat(),
            terms=args.terms,
            domains=args.domains,
            max_queries=args.max_queries,
            per_query=args.per_query,
            timeout_seconds=args.timeout,
        )
        if args.save_index:
            save_json(args.save_index, index)
    sources = [("search_index", index)]
    if args.source_receipt:
        source = json.loads(args.source_receipt.read_text())
        declared_terms = source.get("terms", source.get("keywords"))
        if declared_terms is not None and set(declared_terms) != set(args.terms):
            parser.error("column receipt belongs to a different topic")
        sources.append(("registered_column", source))
    report = summarize(args.terms, args.domains, sources, as_of=as_of)
    report.update(
        started_at=start.isoformat(),
        finished_at=datetime.now(timezone.utc).isoformat(),
        index_mode="replay" if args.index_receipt else "live",
        index_queries=index["queries"],
        capture_files={
            k: v.name
            for k, v in (("index", args.index_receipt), ("source", args.source_receipt))
            if v
        },
    )
    if args.references:
        reference = json.loads(args.references.read_text())
        stages = {
            src["url"]: row["stage"]
            for row in report["candidates"]
            for src in row["sources"]
        }
        report["reference_check"] = {
            "method": reference["method"],
            "notices": [
                {
                    "url": ref["url"],
                    "expected_stage": ref["stage"],
                    "found": ref["url"] in stages,
                    "observed_stage": stages.get(ref["url"]),
                }
                for ref in reference["records"]
            ],
        }
    save_json(args.output, report)
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("candidate_count", "stage_counts", "disposition_counts")
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
