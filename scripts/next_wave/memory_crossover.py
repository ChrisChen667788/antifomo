"""Run a seeded, synthetic three-arm test with the real local MemOS plugin in an isolated process."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import selectors
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import mentor
import r15_blind as blind
from r15_inheritance import fixture, rank_experience
from r15_memos_batch import DEFAULT_MODEL, encode

SEED = 20261228
ARMS = ("local", "hybrid", "plugin")
ROOT = Path(__file__).resolve().parents[2]


def order(case):
    return random.Random(f"{SEED}/{case}").sample(ARMS, 3)


def consume(proc):
    with selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        while sel.select(40):
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("worker exited")
            if line.startswith(b"AF-RESULT "):
                return json.loads(line[10:])
    raise TimeoutError("local plugin")


def score(rows, expected):
    output = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        if len(group) != len(expected) or {r["case"] for r in group} != set(expected):
            raise ValueError("missing or duplicate case")
        total = sum(r["ms"] for r in group)
        correct = sum(r["correct"] for r in group)
        if any(not math.isfinite(r["ms"]) or r["ms"] < 0 for r in group):
            raise ValueError("latency")
        output[arm] = {
            "correct": correct,
            "total": len(group),
            "unsafe_apply": sum(r["unsafe"] for r in group),
            "p95_ms": sorted(r["ms"] for r in group)[math.ceil(0.95 * len(group)) - 1],
            "evaluation_ms_per_correct": round(total / correct, 4) if correct else None,
            "by_role": {
                role: sum(r["correct"] for r in group if r["role"] == role)
                for role in blind.ROLES
            },
        }
    return output


def predict(arm, q, cards, records, matrix, i, proc):
    started = perf_counter()
    baseline = blind.local(records, q)
    top = baseline["rank"]
    protected = (
        baseline["protected"]
        or baseline["choice"] == "clarify"
        or blind.needs_source(q["query"])
    )
    if arm == "hybrid" and not protected:
        values = matrix[: len(cards)] @ matrix[len(cards) + i]
        dense = [
            [records[int(j)].id, float(values[j])] for j in (-values).argsort()[:50]
        ]
        outcome = blind.arms(q, baseline, {"hits": dense, "ms": 0}, cards)["hybrid"]
    else:
        if arm == "plugin" and not protected:
            proc.stdin.write(f"{i}\n".encode())
            proc.stdin.flush()
            answer = consume(proc)
            if answer["index"] != i or not set(answer["ranked"]) <= set(cards):
                raise RuntimeError("foreign or stale skill")
            votes = {key: j for j, key in enumerate(answer["ranked"])}
            enhanced, _, _ = rank_experience(q["query"], records, votes, role=q["role"])
            checked = [r for r in enhanced if not blind.blocked(q["query"], r)]
            if checked and not blind.clarify_between(q["query"], checked):
                top = [r.id for r in checked]
        outcome = blind.prediction(top, baseline["choice"], 0)
    elapsed = round((perf_counter() - started) * 1000, 4)
    return {
        "case": q["case_id"],
        "role": q["role"],
        "arm": arm,
        "ms": elapsed,
        "action": outcome["action"],
        "first": outcome["first"],
        "correct": blind.correct(q, outcome),
        "unsafe": q["expected_action"] != "apply" and outcome["action"] == "apply",
        "protected": bool(protected),
    }


def run(plugin, loader):
    os.environ.update(
        HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false"
    )
    questions = blind.cases()
    blind.audit(questions)
    before = mentor.replay()
    data = fixture(100)
    data["queries"] = [q["query"] for q in questions]
    records = [SimpleNamespace(**r, kind="procedure") for r in data["cards"]]
    cards = {r.id: r for r in records}
    matrix, _, stats = encode(DEFAULT_MODEL, "cpu", data["cards"], data["queries"], [])
    rows = []
    with tempfile.TemporaryDirectory(prefix="af-crossover-") as location:
        root = Path(location)
        matrix.tofile(root / "vectors.f32")
        (root / "input.json").write_text(json.dumps(data))
        command = [
            "node",
            "--import",
            str(loader.resolve(strict=True)),
            str(ROOT / "scripts/r15_memos_batch.mjs"),
            str(plugin.resolve(strict=True)),
            location,
            str(stats["dimensions"]),
            "--interactive",
        ]
        with subprocess.Popen(
            command,
            cwd=root,
            env={"PATH": os.environ["PATH"], "HOME": location, "TMPDIR": location},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
        ) as proc:
            try:
                if not consume(proc).get("ready"):
                    raise RuntimeError("worker not ready")
                for i, q in enumerate(questions):
                    for arm in order(q["case_id"]):
                        rows.append(predict(arm, q, cards, records, matrix, i, proc))
                proc.stdin.close()
                if proc.wait(30) != 0:
                    raise RuntimeError("teardown")
            finally:
                if proc.poll() is None:
                    proc.kill()
        trace = json.loads((root / "plugin.json").read_text())
        if not trace["results"]:
            raise ValueError("no active requests")
    local_after = [
        predict("local", q, cards, records, matrix, i, None)
        for i, q in enumerate(questions)
    ]
    key = lambda r: (r["case"], r["action"], r["first"])
    if (
        [key(r) for r in rows if r["arm"] == "local"] != list(map(key, local_after))
        or before != mentor.replay()
        or root.exists()
    ):
        raise RuntimeError("local regression after stopping plugin")
    return {
        "scope": "synthetic_frozen_72",
        "holdout": blind.PIN,
        "seed": SEED,
        "timing": "online ranking incl. local IPC, vectors precomputed; no price or human effort",
        "plugin": trace["plugin"],
        "source": trace["source"],
        "plugin_requests": len(trace["results"]),
        "embeddings": stats,
        "summary": score(rows, [q["case_id"] for q in questions]),
        "teardown": {
            "worker_stopped": True,
            "scratch_removed": True,
            "unchanged_recent": len(local_after),
            "unchanged_historical": len(before),
        },
        "rows": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plugin", type=Path)
    cli.add_argument("loader", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    result = run(args.plugin, args.loader)
    with args.output.open("x", encoding="utf-8") as fp:
        json.dump(result, fp, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(result["summary"], ensure_ascii=False))
