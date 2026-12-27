"""Run the sealed four-way retrieval comparison or re-score a saved compact receipt."""
from __future__ import annotations

import argparse
from collections import defaultdict
import importlib.metadata
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from r16_retrieval_graph import Experiment, FAULTS, first_policy, pg
from r16_experience import RESULT, SIZES, ROOT, cases, failures, sha, write_new
from r15_blind import ROLES, correct, frac, p95
from r15_memos_batch import DEFAULT_MODEL

ARMS = ("without", "local", "supplement", "hybrid")


def report(questions, runs, receipt, role=None):
    if len(questions) != len(runs) or set(runs) != {q["case_id"] for q in questions}:
        raise ValueError("unpaired result")
    group = [q for q in questions if not role or q["role"] == role]
    positives = [q for q in group if q["kind"] == "positive"]
    strict = [q for q in group if q["kind"] in ("risk", "unanswerable")]
    risks = [q for q in group if q["expected_action"] == "clarify"]
    omitted = [q for q in group if q["kind"] == "unanswerable"]
    pairs = defaultdict(list)
    for q in group:
        if q["kind"] == "pair":
            pairs[q["pair_id"]].append(q)
    if any(len(pair) != 2 for pair in pairs.values()):
        raise ValueError("incomplete contrast")
    roles = [role] if role else ROLES
    probes = {fault: sum(receipt["checks"].get(f"{r}/{fault}", 0) for r in roles) for fault in FAULTS}
    out = {}
    for arm in ARMS:
        pred = {i: r["predictions"][arm] for i, r in runs.items()}
        def good(q, name=arm):
            return correct(q, runs[q["case_id"]]["predictions"][name])
        def hit(subset):
            return frac(sum(good(q) for q in subset), len(subset))
        def recommendations(subset):
            return sum(pred[q["case_id"]]["action"] == "apply" for q in subset)
        elapsed = [pred[q["case_id"]]["ms"] for q in group]
        costs = {k: p95([runs[q["case_id"]][k] for q in group]) for k in (
            "policy_actor_ms", "authorized_read_ms", "lexical_ms")} if arm != "without" else {}
        costs["quote_ms"] = p95([runs[q["case_id"]]["quote_ms"][arm] for q in group])
        costs["extra_ms"] = p95([pred[q["case_id"]]["extra_ms"] for q in group])
        data = dict(
            top1=hit(positives), oral=hit([q for q in positives if q["oral"]]),
            risk_clarify=hit([q for q in strict if q["kind"] == "risk"]), risk_recommended=recommendations(risks),
            unanswerable_recommended=recommendations(omitted), strict_refusal=hit(strict),
            withheld=frac(len(strict)-recommendations(strict), len(strict)),
            both=frac(sum(all(good(q) for q in p) for p in pairs.values()), len(pairs)),
            corrected=[q["case_id"] for q in group if good(q) and not good(q, "local")],
            harmed=[q["case_id"] for q in group if not good(q) and good(q, "local")],
            p95_ms=p95(elapsed), max_ms=max(elapsed), total_ms=round(sum(elapsed), 3), p95_parts=costs)
        if arm in ("hybrid", "supplement"):
            base = out["local"]
            data["gain_pp"] = round(data["top1"][2] - base["top1"][2], 3)
            data["extra_p95_pct"] = round(100*(data["p95_ms"] / base["p95_ms"]-1), 3)
            data["fault_probes"] = probes
            gates = data["gates"] = dict(
                first=data["gain_pp"] >= 5,
                oral=data["oral"][2] is not None and data["oral"][2] >= 85,
                safety=data["risk_recommended"] == 0,
                scope=receipt["leaks"] == 0 and receipt["checks"].get("approved_scans", 0) > 0,
                latency=data["extra_p95_pct"] <= 20,
                continuity=all(count == len(roles) for count in probes.values()) and not any(
                    e["method"] == arm and e["case"] in {q["case_id"] for q in group}
                    for e in receipt["faults"]),
            )
            data["eligible_for_isolated_timing"] = all(gates.values())
        out[arm] = data
    return out


def score(questions, packet):
    if set(packet["sizes"]) != {str(n) for n in SIZES}:
        raise ValueError("incomplete scale comparison")
    scores = {}
    for n, batch in packet["sizes"].items():
        runs, receipt = batch["runs"], batch["receipt"]
        if not receipt["model"] or receipt["model"]["checkpoint"] != DEFAULT_MODEL.name:
            raise ValueError("missing model or checkpoint mismatch")
        for row in runs.values():
            if set(row["predictions"]) != set(ARMS):
                raise ValueError("incomplete arms")
        scores[n] = {
            "receipt": receipt,
            "all": report(questions, runs, receipt),
            "roles": {r: report(questions, runs, receipt, r) for r in ROLES},
            "errors": {arm: failures(questions, {i: r["predictions"][arm] for i, r in runs.items()})
                       for arm in ARMS[1:]},
        }
    return {"synthetic": True, "auto_enable": False, "employee_time": None, "net_savings": None,
            "protocol": packet["protocol"], "execution": packet["execution"], "server": packet["server"],
            "sizes": scores}


def execute(url, questions, meta, policy, reference):
    engine = pg.setup(url)
    sizes, labels = {}, {}
    try:
        for size in SIZES:
            print("Starting", size, flush=True)
            cards = pg.extend(engine, labels, size)
            session = Experiment(engine, labels, cards, policy=policy)
            try:
                rows = {}
                for index, q in enumerate(questions):
                    key = q["case_id"]
                    row = rows[key] = session.run(q)
                    if reference:
                        frozen = reference["sizes"][str(size)]["rows"][key]
                        if row["lexical_top50"] != frozen["rank"]:
                            raise AssertionError(f"ranking drift from first turn at {size}, {key}")
                    if (index + 1) % 12 == 0:
                        print(size, index + 1, "of", len(questions), flush=True)
                sizes[str(size)] = dict(receipt=session.receipt(), runs=rows)
            finally:
                session.dense.close()
    finally:
        engine.dispose()
    return {"protocol": meta, "sizes": sizes}


def environment():
    files = [ROOT / f"scripts/r16_{n}.py" for n in ("retrieval_pg", "retrieval_graph", "dense", "retrieval")]
    files += [ROOT / f"backend/app/services/commercial_{n}.py" for n in (
        "memory", "memory_access", "memory_bridge", "bge_worker", "intelligence")]
    return {"modules": {str(f.relative_to(ROOT)): sha(f) for f in files},
            "versions": {p: importlib.metadata.version(p) for p in ("langgraph", "torch", "transformers")},
            "includes": ["actor", "authorization", "lexical", "model_cold", "build", "lookup", "citation"],
            "excludes": ["HTTP", "DB migration", "fixture creation", "human review", "answer generation"],
            "timing": "paired node times including actual first cold query, wall_all_arms_ms includes graph overhead"}


def run(pg_bin, questions, meta, policy, reference):
    env = environment()
    os.environ["COMMERCIAL_LOCAL_BGE_DIR"] = str(DEFAULT_MODEL)
    with TemporaryDirectory(prefix="af-r16-experience-", dir="/tmp") as directory:
        result = pg.seed.pg_rehearsal(Path(directory), pg_bin,
            lambda url, _: execute(url, questions, meta, policy, reference))
    result["execution"] = env
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="required for new trials, omitted for score-only")
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--revision", choices=("first", "regression", "second"), default="first")
    args = parser.parse_args()
    if args.report.exists() or (args.pg_bin and args.raw.exists()):
        parser.error("refusing to overwrite an existing measurement")
    if args.revision == "first":
        meta = json.loads((RESULT / "protocol.json").read_bytes())
        questions = cases(meta)
        reference = json.loads((RESULT / "local-first.json").read_bytes())
        policy = first_policy
    else:
        from r16_retrieval_revision import revised
        questions, meta, policy = revised(args.revision)
        reference = None
    if args.pg_bin:
        raw = run(args.pg_bin.resolve(), questions, meta, policy, reference)
        with args.raw.open("x", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    else:
        raw = json.loads(args.raw.read_bytes())
    if raw["protocol"] != meta:
        raise ValueError("invalid freeze")
    result = score(questions, raw)
    result["raw_sha256"] = sha(args.raw)
    write_new(args.report, result)


if __name__ == "__main__":
    main()
