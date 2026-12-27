"""Reproduce the main study and a later, held-out sixth-page check from sanitized rows."""
from collections import Counter
from pathlib import Path
import hashlib
import json

from recount import ROOT, evaluate


def study(minutes=4, hourly=120):
    original = json.loads((ROOT / "sample.json").read_bytes())
    more = json.loads((ROOT / "extension.json").read_bytes())
    extra = more["unique_extra_rows"]
    rows = original["rows"] + extra
    assert sum(s["read"] for s in more["sources"]) == len(extra) + len(more["overlap"])
    assert set(more["overlap"]) <= {r["url"] for r in original["rows"]}
    assert len(rows) == len({r["url"] for r in rows}) == len({r["sha256"] for r in rows})
    config = ROOT.parents[2] / "src" / "components" / "commercial"
    for name, digest in (("ai-software", original["versions"]["new_vocabulary"]),
                         ("infrastructure", more["additional_profile_sha256"])):
        assert hashlib.sha256((config / (name + "-track.json")).read_bytes()).hexdigest() == digest
    hits = {h["url"] for h in more["infrastructure_hits_on_all"]}
    assert hits <= {r["url"] for r in rows}
    for r in rows:
        r["combined"] = bool(r["new"]) or r["url"] in hits
    result = {}
    for name, pool in (("sixth_only", extra), ("full", rows)):
        result[name] = dict(counts=dict(Counter(r["verdict"] for r in pool)))
        for tag in ("old", "new", "combined"):
            result[name][tag] = evaluate(pool, tag, minutes, hourly)
    return dict(simulated_minutes_per_notice=minutes, simulated_CNY_per_hour=hourly, study=result)


if __name__ == "__main__":
    print(json.dumps(study(), indent=2, ensure_ascii=False))
