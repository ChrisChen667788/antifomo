"""Summarize the three matched R14-book runs, preserving repeated-question denominators."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "docs/r14/load"


def p95(samples, level):
    return {arm: median(row["p95_ms"] for sample in samples for row in sample["batches"]
                        if row["name"] == "16_" + arm and row["concurrency"] == level)
            for arm in ("local", "plugin")}


def summary(folder):
    paths = [folder / f"plugin-{index}.json" for index in (1, 2, 3)]
    samples = [json.loads(p.read_text()) for p in paths]
    reference = [json.loads((REFERENCE / p).read_text()) for p in ("plugin.json", "plugin-2.json", "plugin-3.json")]
    fallback = json.loads((folder / "fallback.json").read_text())
    book = ROOT / "docs/r14/questions.json"
    questions = [question for role in json.loads(book.read_text())["questions"].values() for question in role]
    repeated = Counter()
    timings = {}
    for sample in samples:
        assert len(sample["batches"]) == 6
        assert sample["select_counts_single_query"] == samples[0]["select_counts_single_query"]
        for row in sample["batches"]:
            assert row["http"] == {"200": 48} and row["matched"] == row["n"] == len(row["outcomes"]) == 48
            answers = row["outcomes"]
            assert sorted([r["kind"], r["expected"], r["query"]] for r in answers) == sorted(questions)
            repeated[(row["name"], row["concurrency"])] += 1
    assert len(repeated) == 6 and set(repeated.values()) == {3}
    for level in (1, 4, 10):
        current = p95(samples, level)
        overhead = 100 * (current["plugin"] / current["local"] - 1)
        timings[str(level)] = {"r14": p95(reference, level), "r15": current,
                               "plugin_overhead_percent": round(overhead, 2), "within_20_percent": overhead <= 20}
    quality = {}
    for arm in ("local", "plugin"):
        batches = [b for s in samples for b in s["batches"] if b["name"] == "16_" + arm]
        counts = Counter()
        for batch in batches:
            for r in batch["outcomes"]:
                if r["actual"] == r["expected"]:
                    counts[r["kind"]] += 1
        quality[arm] = {k: {"correct_mean_per_batch": round(counts[k] / len(batches), 3), "questions": n}
                        for k, n in Counter(q[0] for q in questions).items()}
        quality[arm]["first_of_40_mean"] = sum(b["correct_first_of_40"] for b in batches) / len(batches)
        quality[arm]["downstream_queries"] = sum(b["plugin_requests"] for b in batches)
    return {
        "scope": "Regression only. Same 48 questions in each batch. Tier-1 plugin, not Python Product.",
        "source_sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in [book, *paths, folder / "fallback.json"]},
        "postgresql": samples[0]["server"], "plugin": samples[0]["plugin"]["upstream"]["version"],
        "batches": sum(repeated.values()), "http_200": sum(repeated.values()) * 48, "quality": quality,
        "p95_ms_median_of_three_batches": timings,
        "selects": {"r14": reference[0]["select_counts_single_query"], "r15": samples[0]["select_counts_single_query"]},
        "product_http_double": {k: v for k, v in fallback.items() if k not in ("checks", "server")},
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enforce the input checks.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory with plugin-{1,2,3}.json and fallback.json")
    args = parser.parse_args()
    print(json.dumps(summary(args.folder), ensure_ascii=False, indent=2))
