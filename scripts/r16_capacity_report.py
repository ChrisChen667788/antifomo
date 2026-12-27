"""Read-only validation and CSV summary for R16 2.158 A/B captures."""
from __future__ import annotations

import argparse
import csv
from functools import lru_cache
from hashlib import sha256
from itertools import chain
from math import ceil
import json
from pathlib import Path
from statistics import median
import sys

LEVELS = (1, 4, 10)
SIZES = (1, 4, 16, 64, 10000)


def percentile(rows, metric):
    return median(r[metric] for r in rows)


@lru_cache(maxsize=128)
def expected_digest(size, actor, *, target=None, top=None):
    # Independent reconstruction of the synthetic set, without importing the application.
    assert actor in ("owner", "peer")
    if target is not None:
        assert 1 <= target <= size
    indices = [target] if target else range(1, size + 1)
    readable = [i for i in indices if actor == "owner" or i % 7]
    return sha256(b"".join(((14702 << 96) + (6 << 64) + i).to_bytes(16, "big")
                          for i in readable[:top])).hexdigest()


def check_reads(rows, size):
    full_expected = {role: expected_digest(size, role) for role in ("owner", "peer")}
    for r in rows:
        assert r["status"] == 200 and not r["duplicates"] and not r["leaked"] and not r["missing"]
        assert r["first"]["sha256"] == r["expected_sha256"]
        if "wrong_order" in r:
            assert r["result_sha256"] == expected_digest(size, r["actor"], top=50)
            assert r["ok"] and full_expected[r["actor"]] == r["first"]["sha256"]
        else:
            assert r["result_sha256"] == expected_digest(size, r["actor"], target=r["target"])
            assert not r["target_error"] and (r["ok"] or r["timeout"])
            if "full_expected_sha256" in r:
                assert r["full_expected_sha256"] == full_expected[r["actor"]]
                assert r["result_sha256"] == r["expected_sha256"]
            else:
                assert r["expected_sha256"] == full_expected[r["actor"]]


def key_rows(rows):
    return [(r["actor"], r["target"], r["status"], r["result_sha256"]) for r in rows]


def collect(directory, name):
    warm, cold = [json.loads((directory / (name + suffix)).read_text()) for suffix in (".json", "-cold.json")]
    assert warm["source"] == cold["source"] and warm["seed"] == cold["seed"] == 14702
    assert len(warm["trials"]) == len(cold["trials"]) == 3
    results = {}
    identity = {}
    controls = []
    for trial, seals in zip(warm["trials"], cold["trials"], strict=True):
        assert trial["trial"] == seals["trial"] and trial["server"] == seals["server"] == warm["pg_version"]
        assert trial["interleaved"]["ok"]
        assert [r["status"] for r in trial["interleaved"]["checks"]] == [200, 401, 200, 200, 403]
        assert [s["size"] for s in trial["samples"]] == list(SIZES)
        for old, new in zip(trial["samples"], seals["samples"], strict=True):
            size = old["size"]
            assert size == new["size"] == old["sources"] == old["documents"] == old["reviews"]
            assert len(new["full"]) == 2 and {r["actor"] for r in new["full"]} == {"owner", "peer"}
            assert old["expected_sets"] == {role: expected_digest(size, role) for role in ("owner", "peer")}
            check_reads(new["full"], size)
            for control in new["full"]:
                controls.append((size, control["actor"], control["expected_sha256"], control["result_sha256"]))
            for phase, sets in (
                ("首读", old["batches"][:1]),
                ("冷启动单波", new["waves"]),
                ("稳态", old["batches"][1:]),
            ):
                assert sorted(x["concurrency"] for x in sets) == ([1] if phase == "首读" else list(LEVELS))
                for sample in sets:
                    level, rows = sample["concurrency"], sample["rows"]
                    assert sample["n"] == len(rows) == (20 if phase == "稳态" else level)
                    values = sorted(r["ms"] for r in rows)
                    assert sample["p50_ms"] == median(values)
                    assert sample["p95_ms"] == values[ceil(.95 * len(rows)) - 1]
                    assert sample["failed"] == sum(not r["ok"] for r in rows)
                    check_reads(rows, size)
                    results.setdefault((size, phase, level), []).append(sample)
                    identity[(trial["trial"], size, phase, level)] = key_rows(rows)
    return results, controls, identity


def report(directory, names, stream):
    writer = csv.writer(stream)
    writer.writerow(["构建", "卡数", "测量", "并发", "请求总数", "P50_ms", "P95_ms", "三轮P95_ms",
                     "SELECT中位数", "初筛与授权_ms", "读行_ms", "排序_ms", "返回复核_ms", "复核次数",
                     "超45秒", "对照P95降幅百分比"])
    original = None
    for name in names:
        current = collect(directory, name)
        if original is None:
            original = current
        assert original[1:] == current[1:], "inputs, full sets or published IDs differ"
        for key, samples in current[0].items():
            rows = list(chain.from_iterable(s["rows"] for s in samples))
            latency = percentile(samples, "p95_ms")
            fields = [name, *key, len(rows), percentile(samples, "p50_ms"), latency,
                      " / ".join(str(s["p95_ms"]) for s in samples),
                      percentile(rows, "selects"), median(r["first"]["ms"] for r in rows),
                      (median(r["open_ms"] + r["fetch_ms"] for r in rows)
                       if key[1] == "冷启动单波" else ""),
                      percentile(rows, "ranking_ms"), median(r.get("return_check_ms", 0) for r in rows),
                      sum("return_check_ms" in r for r in rows), sum(r["timeout"] for r in rows),
                      (100 * (1 - latency / percentile(original[0][key], "p95_ms"))
                       if current is not original else "")]
            writer.writerow([round(x, 3) if isinstance(x, float) else x for x in fields])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("names", nargs="+")
    options = parser.parse_args()
    report(options.directory, options.names, sys.stdout)
