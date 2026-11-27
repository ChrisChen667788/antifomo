"""Produce the small reproducible, offline comparison summary served by the quality dashboard."""

from argparse import ArgumentParser
from collections import defaultdict
from datetime import UTC, datetime
import hashlib
import json
import math
from pathlib import Path


def build(harness_path, memory_path):
    h, m = (json.loads(p.read_text()) for p in (harness_path, memory_path))
    assert h["result"] == "passed" and h["external_requests"] == m["model_calls"] == 0
    summaries = defaultdict(list)
    for row in h["observations"]:
        summaries[row["runner"]].append(row)
    engines = []
    for name, rows in summaries.items():
        times = sorted(r["seconds"] * 1000 for r in rows)
        engines.append(
            {
                "name": name,
                "cases": len(rows),
                "p95_ms": round(times[math.ceil(0.95 * len(times)) - 1], 1),
                "tool_calls": sum(r["tool_calls"] for r in rows),
                "provider_spend": sum(r["provider_spend"] for r in rows),
            }
        )
    memories = []
    for name, run in m["runs"].items():
        cases = run["cases"]
        memories.append(
            {
                "name": name,
                "cases": len(cases),
                "expected": sum(c["expected"] for c in cases),
                "matched": sum(c["matched"] for c in cases),
                "irrelevant": sum(c["irrelevant"] for c in cases),
                "provider_search_calls": run["provider_search_calls"],
            }
        )
    return {
        "environment": "offline_protocol",
        "human_raters": 0,
        "live_provider_requests": 0,
        "candidate_default_enabled": h["candidate_default_enabled"],
        "measured_on": datetime.now(UTC).date().isoformat(),
        "harness_package": h["candidate_package"],
        "langgraph_version": h["langgraph_version"],
        "memory_result_limit": m["per_query_limit"],
        "harness": engines,
        "memory": memories,
        "receipt_sha256": [hashlib.sha256(p.read_bytes()).hexdigest() for p in (harness_path, memory_path)],
    }


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("harness", type=Path)
    p.add_argument("memory", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.write_text(json.dumps(build(args.harness, args.memory), ensure_ascii=False, indent=2) + "\n")
