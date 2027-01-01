"""Measure only the warm offline search function on published synthetic inputs.

From a source clone containing both pinned Git objects, use its 3.11 test venv:
  backend/.venv311/bin/python -I -B scripts/benchmark_finder24.py --out finder24.json
Add --samples timings.json to save per-call nanoseconds in the order of each pass.
No remote fetch, checkout, DB, account, model service, HTTP server or worker pool.
"""

import argparse
import gc
import hashlib
import io
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import tarfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

REVISIONS = {
    "baseline": "0246fd503fe7ab9ca06f58a5c2ff57dd29ab9c45",
    "candidate": "aaac3365d37f0ebb002f540ba6ac10db41748d6d",
}
WAVE = "scripts/next_wave"
SEED = 2413
ORDERS = ("AB", "BA", "BA", "AB")
COHORTS = (
    ("event-wave", "seal", 492),
    ("logic-wave", "seal", 144),
    ("logic-wave", "confirm", 96),
    ("logic-wave", "audit", 96),
)


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def unpack(revision, target, include_inputs):
    paths = [WAVE, "backend/app/__init__.py", "backend/app/review"]
    if include_inputs:
        paths.extend(["docs/event-wave", "docs/logic-wave"])
    archive = subprocess.check_output(
        ["git", "archive", "--format=tar", revision, *paths]
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith(
                (".py", ".json", ".sha256")
            ):
                continue
            if (
                member.name.startswith("docs/")
                and "/questions/" not in member.name
                and not member.name.endswith(".sha256")
            ):
                continue
            dest = (target / member.name).resolve()
            if not dest.is_relative_to(target):
                raise ValueError("unexpected archive path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(member).read())


def inputs(snapshot):
    # Mirror enterprise_event_trial.load and enterprise_logic_trial.questions.
    # No IDs, answers, amounts or labels are passed separately to search.
    roles = sorted(["交付", "销售", "售前", "服务"])
    pairs = []
    kinds = Counter()
    for wave, lock, count in COHORTS:
        folder = snapshot / "docs" / wave
        seals = (folder / (lock + ".sha256")).read_text().splitlines()
        start = len(pairs)
        for name, expected in sorted(line.split()[::-1] for line in seals):
            raw = (folder / "questions" / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("changed fixtures")
            for i, row in enumerate(json.loads(raw)):
                role = roles[i % 4] if row["kind"] == "num" else row["role"]
                pairs.append((row["text"], role))
                kinds[row["kind"]] += 1
        if len(pairs) - start != count:
            raise ValueError("cohort size changed")
    if len({text for text, _ in pairs}) != len(pairs):
        raise ValueError("duplicate question")
    return pairs, dict(kinds)


@contextmanager
def activate(snapshot, cache):
    """Switch the engine's absolute imports between snapshots outside timed blocks."""
    folder = snapshot / WAVE
    names = {p.stem for p in folder.glob("*.py")}
    if names.intersection(sys.modules) or "app" in sys.modules:
        raise RuntimeError("run as a standalone script with -I -B")
    sys.path[:0] = [str(folder), str(snapshot / "backend")]
    sys.modules.update(cache)
    try:
        import enterprise_finder
        import enterprise_structured

        if Path(enterprise_structured.__file__).parent != folder:
            raise RuntimeError("source mismatch")
        yield enterprise_finder.search
    finally:
        del sys.path[:2]
        for name in list(sys.modules):
            if name in names or name == "app" or name.startswith("app."):
                mod = sys.modules.pop(name)
                if not Path(mod.__file__).is_relative_to(snapshot):
                    raise RuntimeError("mixed source trees")
                cache[name] = mod


def measure(search, pairs, order):
    durations = []
    answers = [None] * len(pairs)
    rejected = 0
    timer = time.perf_counter_ns
    for index in order:
        text, role = pairs[index]
        context = {"_generation": 20}
        t0 = timer()
        try:
            result = search(context, text, role)
        except ValueError as exc:
            if str(exc) != "invalid_or_out_of_scope":
                raise
            result = None
            rejected += 1
        durations.append(timer() - t0)
        answers[index] = result
    return durations, digest(answers), rejected


def summarize(ns):
    ordered = sorted(ns)
    return {
        "n": len(ns),
        "median_ms": round(statistics.median(ns) / 1e6, 6),
        "p95_ms": round(ordered[math.ceil(len(ns) * 0.95) - 1] / 1e6, 6),
    }


def cpu_name():
    if sys.platform == "darwin":
        return subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    return platform.processor() or platform.machine()


def run(root):
    sources = {arm: root / arm for arm in REVISIONS}
    for arm, snapshot in sources.items():
        unpack(REVISIONS[arm], snapshot, arm == "candidate")
    pairs, kinds = inputs(sources["candidate"])
    env = {
        "cpu": cpu_name(),
        "logical_cpus": os.cpu_count(),
        "arch": platform.machine(),
        "system": platform.system(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "processes": 1,
        "concurrent_queries": 1,
        "cpu_pinned": False,
        "gc": gc.isenabled(),
    }
    caches = {arm: {} for arm in sources}
    outputs, samples = {}, []
    for i, sequence in enumerate(("AB", *ORDERS)):
        order = list(range(len(pairs)))
        random.Random(SEED + i).shuffle(order)
        block = {"order": sequence, "seed": SEED + i}
        for letter in sequence:
            arm = "baseline" if letter == "A" else "candidate"
            with activate(sources[arm], caches[arm]) as search:
                gc.collect()
                ns, fingerprint, rejected = measure(search, pairs, order)
            if i == 0:
                outputs[arm] = {"sha256": fingerprint, "rejections": rejected}
            elif fingerprint != outputs[arm]["sha256"]:
                raise ValueError("search results drifted between passes")
            block[arm] = ns
        if i:
            samples.append(block)
    total = {
        arm: summarize([t for block in samples for t in block[arm]]) for arm in sources
    }
    delta = {
        k: round((total["candidate"][k] / total["baseline"][k] - 1) * 100, 2)
        for k in ("median_ms", "p95_ms")
    }
    report = {
        "scope": "enterprise_finder.search, generation 20, empty project, offline, warm",
        "excludes": [
            "startup",
            "HTTP",
            "browser",
            "database",
            "external models",
            "human time",
        ],
        "synthetic": True,
        "production": False,
        "human_participants": 0,
        "source_commits": REVISIONS,
        "environment": env,
        "inputs": {
            "unique": len(pairs),
            "by_kind": kinds,
            "cohorts": COHORTS,
            "sha256": digest(pairs),
        },
        "method": {
            "clock": "perf_counter_ns",
            "p95": "nearest rank",
            "pooling": "all timed calls, including rejections, no outlier trimming",
            "warmup_full_passes_per_arm": 1,
            "warmup_seed": SEED,
            "timed_full_passes_per_arm": len(ORDERS),
            "A": "baseline",
            "B": "candidate",
            "order": "paired blocks; same seeded shuffle in both arms of each round",
        },
        "stable_outputs": outputs,
        "rounds": [
            {k: summarize(v) if k in sources else v for k, v in b.items()}
            for b in samples
        ],
        "pooled": total,
        "candidate_latency_change_percent": delta,
        "samples_sha256": digest(samples),
    }
    return report, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--samples", type=Path)
    args = parser.parse_args()
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        AF_ENTERPRISE_TEST="1",
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
    )
    for key in ("AF_FINDER_BGE_DIR", "AF_ORDER_ENABLED"):
        os.environ.pop(key, None)
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    with TemporaryDirectory() as directory:
        report, samples = run(Path(directory).resolve())
    if args.samples:
        with args.samples.open("x", encoding="utf-8") as stream:
            json.dump(samples, stream, separators=(",", ":"))
            stream.write("\n")
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(report["pooled"], indent=2))


if __name__ == "__main__":
    main()
