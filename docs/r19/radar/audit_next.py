"""Verify a sealed holdout with Python's standard library. No network calls or scoring on default path."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LOCAL = ROOT / "output/r19/radar/next"
URL = re.compile(
    r"https://www\.ccgp\.gov\.cn/cggg/(?:dfgg|zygg)/gkzb/\d{6}/t\d{8}_\d+\.htm"
)
VERDICTS = {"valid", "invalid", "uncertain", "expired", "intent", "policy"}
STAGES = ("first", "first_and_rescue", "priority")


def read(path):
    return json.loads(path.read_bytes())


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def digest(data):
    return sha256(dump(data).encode()).hexdigest()


def write_once(path, data):
    with path.open("x", encoding="utf-8") as out:
        out.write(dump(data))


def stamp():
    return datetime.now(UTC).isoformat()


def known():
    return (
        read(HERE / "../../r18/radar/public.json")["rows"]
        + read(HERE / "fresh.json")["rows"]
    )


def frozen():
    values = {}
    for line in (LOCAL / "frozen.sha256").read_text().splitlines():
        expected, file = line.split()
        if sha256((ROOT / file).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Changed file: {file}")
        values[file] = expected
    return values


def dedup(rows):
    prior = known()
    assert len(prior) == 351
    urls = {r["url"] for r in prior}
    hashes = {r["sha256"] for r in prior}
    for row in rows:
        url, sha = row["url"], row["sha256"]
        assert URL.fullmatch(url) and re.fullmatch(r"[0-9a-f]{64}", sha)
        duplicate = []
        if url in urls:
            duplicate.append("url")
        if sha in hashes:
            duplicate.append("sha256")
        urls.add(url)
        hashes.add(sha)
        yield duplicate


def manifest():
    sources, rows = [], []
    for group in read(LOCAL / "originals.json"):
        sources.append(
            {
                "entry": group["entry"],
                "status": group["status"],
                "read": len(group["pages"]),
                "available": group.get("available"),
            }
        )
        for p in group["pages"]:
            assert p["digest"] == sha256(p["body"].encode()).hexdigest()
            rows.append(
                {"url": p["url"], "observed": p["observed"], "sha256": p["digest"]}
            )
    for row, duplicate in zip(rows, dedup(rows), strict=True):
        row["duplicate"] = duplicate
    return {
        "frozen": frozen(),
        "freeze_utc": (LOCAL / "frozen.utc").read_text().strip(),
        "sources": sources,
        "rows": rows,
    }


def verify_manifest(doc):
    baseline = known()
    assert [r["duplicate"] for r in doc["rows"]] == list(dedup(doc["rows"]))
    assert len(doc["rows"]) == sum(source["read"] for source in doc["sources"])
    assert len(baseline) == 351
    for path in ["docs/r18/radar/public.json", "docs/r19/radar/fresh.json"]:
        assert sha256((ROOT / path).read_bytes()).hexdigest() == doc["frozen"][path]
    return [r for r in doc["rows"] if not r["duplicate"]]


def check_labels(doc, labels):
    assert {r["sha256"] for r in verify_manifest(doc)} == set(labels)
    assert set(labels.values()) <= VERDICTS


def score_once():
    doc = manifest()
    sealed = read(LOCAL / "sealed.json")
    assert sealed["manifest_sha256"] == digest(doc)
    labels = sealed["labels"]
    check_labels(doc, labels)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "scripts"))
    import r18_radar_study as engine
    from app.services.commercial_track_followup import scope_warning

    start = stamp()
    rules = list(engine.configs())
    pages = [p for group in read(LOCAL / "originals.json") for p in group["pages"]]
    rows = []
    for p, r in zip(pages, doc["rows"], strict=True):
        if r["duplicate"]:
            continue
        score = engine.replay(p, rules)
        assert all(score[k] == r[k] for k in ["url", "sha256", "observed"])
        score["secondary"] = bool(scope_warning(p["title"], p["body"].splitlines()))
        score["priority"] = score["first_and_rescue"] and not score["secondary"]
        rows.append(score)
    assert frozen() == doc["frozen"]
    data = {
        "manifest": doc,
        "sealed": sealed,
        "sealed_sha256": digest(sealed),
        "score_started_utc": start,
        "scores": rows,
    }
    data["counts"] = recount(data)
    write_once(LOCAL / "next.json", data)
    print(dump(data["counts"]))


def counts(rows, stage):
    outcomes = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "outside": 0}
    for r in rows:
        if r["verdict"] == "valid":
            outcomes["tp" if r[stage] else "fn"] += 1
        elif r["verdict"] == "invalid":
            outcomes["fp" if r[stage] else "tn"] += 1
        else:
            outcomes["outside"] += 1
    outcomes["read"] = sum(r[stage] for r in rows)
    return outcomes


def recount(data):
    doc = data["manifest"]
    sealed = data["sealed"]
    labels = sealed["labels"]
    assert digest(doc) == sealed["manifest_sha256"]
    assert digest(sealed) == data["sealed_sha256"]
    check_labels(doc, labels)
    ordered = [
        doc["freeze_utc"],
        *(row["observed"] for row in doc["rows"]),
        sealed["manifest_utc"],
        sealed["sealed_utc"],
        data["score_started_utc"],
    ]
    times = [datetime.fromisoformat(t) for t in ordered]
    assert sorted(times) == times
    joined = []
    for r, score in zip(verify_manifest(doc), data["scores"], strict=True):
        assert all(score[k] == r[k] for k in ["url", "sha256", "observed"])
        assert score["first_and_rescue"] == (score["first"] or score["rescue"])
        assert score["priority"] == (
            score["first_and_rescue"] and not score["secondary"]
        )
        joined.append({**score, "verdict": labels[r["sha256"]]})
    return {
        "labels": dict(Counter(labels.values())),
        "duplicates": len(doc["rows"]) - len(joined),
        **{stage: counts(joined, stage) for stage in STAGES},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        nargs="?",
        choices=["check", "manifest", "seal", "score"],
        default="check",
    )
    args = parser.parse_args()
    if args.action == "manifest":
        doc = manifest()
        meta = {"manifest_utc": stamp(), "manifest_sha256": digest(doc)}
        write_once(LOCAL / "manifest.json", doc)
        write_once(LOCAL / "manifest-meta.json", meta)
        print(meta, len(doc["rows"]), len(verify_manifest(doc)))
    elif args.action == "seal":
        doc = manifest()
        meta = read(LOCAL / "manifest-meta.json")
        assert meta["manifest_sha256"] == digest(doc)
        labels = read(LOCAL / "labels.json")
        check_labels(doc, labels)
        sealed = {**meta, "sealed_utc": stamp(), "labels": labels}
        write_once(LOCAL / "sealed.json", sealed)
        print(digest(sealed), Counter(labels.values()))
    elif args.action == "score":
        score_once()
    else:
        data = read(HERE / "next.json")
        assert data["counts"] == recount(data)
        print(dump(data["counts"]))


if __name__ == "__main__":
    main()
