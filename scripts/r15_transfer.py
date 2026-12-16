"""Second, previously unused synthetic cohort. No calendar, reviewer or production writes."""

from pathlib import Path
import sys, json, os, time, tempfile, subprocess, shutil
from collections import Counter
import r15_blind as blind
from r15_inheritance import fixture
from r15_memos_batch import local_filter

PIN = "ea21e36e826563e06bbb2b89da47cd06852c3eb2715c8d5292983bd22a10479c"


def cohort():
    path = blind.Q.with_name("r15_feedback.json")
    if blind.sha(path) != PIN:
        raise ValueError("cohort changed")
    cases = json.loads(path.read_bytes())["cases"]
    blind.audit(cases)
    if {r["query"] for r in cases} & {r["query"] for r in blind.cases()}:
        raise ValueError("prior item")
    return cases


def prepare(out, tmp, step):
    questions = cohort()
    if step == "local":
        (out / "native.json").write_text(json.dumps(blind.freeze(questions, PIN)))
    elif step == "dense":
        from r15_blind_vectors import run

        run(out / "dense.json", holdout=(questions, PIN), matrices=tmp)
    else:
        raise ValueError(step)


def plugin_group(tmp, out, plugin, gguf, size, limit=None):
    import numpy as np

    questions = cohort()
    queries = [q["query"] for q in questions]
    vectors = np.fromfile(tmp / f"vectors-{size}.f32", dtype="<f4").reshape((size + len(queries), 1024))
    cards = fixture(size)["cards"]
    if limit:
        queries = queries[:limit]
    for i, c in enumerate(cards):
        c.update(
            months=(i % 36) + 1,
            project="prior-" + str(i % 4),
            stage=c["title"],
            trace=c["content"],
            world=c["title"],
        )
    batch = dict(
        cards=cards,
        queries=queries,
        cycle={"paired": True, "approved": [r["id"] for r in cards], "destination": "next"},
    )
    root = plugin.resolve()
    loader = root.parents[1] / "node_modules/tsx/dist/loader.mjs"
    with tempfile.TemporaryDirectory(dir=tmp) as private:
        sandbox = Path(private)
        (sandbox / "input.json").write_text(json.dumps(batch, ensure_ascii=False))
        np.concatenate([vectors[: size + len(queries)], np.repeat(vectors[:size], 3, axis=0)]).astype(
            "<f4"
        ).tofile(sandbox / "vectors.f32")
        env = {"HOME": private, "TMPDIR": private, "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8"}
        with local_filter(gguf, sandbox, env) as port:
            subprocess.run(
                [
                    shutil.which("node"),
                    "--import",
                    str(loader.resolve()),
                    str(Path(__file__).with_name("r15_memos_batch.mjs").resolve()),
                    str(root),
                    private,
                    "1024",
                    port,
                ],
                cwd=private,
                env=env,
                check=True,
            )
        result = json.loads((sandbox / "plugin.json").read_bytes())
    if [x["query"] for x in result["results"]] != queries:
        raise ValueError("query order")
    result.update(freeze=PIN, model=blind.sha(gguf) if gguf else None)
    dest = tmp / "smoke.json" if limit else out / f"plugin-{size}.json"
    dest.write_text(json.dumps(result, ensure_ascii=False))
    print(size, result["cycle"]["changes"], result["cycle"]["llm_valid"], flush=True)


def change(q, before, after):
    if q["expected_action"] == "apply" and not after["first"]:
        return "omitted"
    a, b = blind.correct(q, before), blind.correct(q, after)
    return "improved" if b and not a else "regressed" if a and not b else "unchanged"


def recommendation(hybrid, enhanced, base_cost=None, enhanced_cost=None, verified_minutes=None):
    equal = all(
        hybrid[k] == enhanced[k] for k in ("top1", "oral", "risk_clarified", "unanswerable_false", "both")
    )
    cheaper = base_cost is not None and enhanced_cost is not None and base_cost <= enhanced_cost
    return {
        "keep": "hybrid" if equal and cheaper else "local",
        "review": "pending" if verified_minutes is None else "needs_separate_approval",
        "confirmed_minutes": verified_minutes,
        "activate_roles": [],
    }


def review(out):
    read = lambda p: json.loads((out / p).read_bytes())
    questions = cohort()
    native, dense = read("native.json"), read("dense.json")
    result = blind.score(questions, native, dense, PIN)
    result["component_only"] = True
    for key, group in result["sizes"].items():
        plugin = out / f"plugin-{key}.json"
        if not plugin.is_file():
            group["status"] = "missing"
            continue
        packet = read(plugin.name)
        if (
            packet["freeze"] != PIN
            or packet["card_count"] != int(key)
            or len(packet["cycle"]["pairs"]) != len(questions)
            or [r["query"] for r in packet["results"]] != [q["query"] for q in questions]
        ):
            raise ValueError("unpaired plugin observations")
        allowed = {r["id"]: blind.SimpleNamespace(**r, kind="procedure") for r in fixture(int(key))["cards"]}
        group["scan"] = dict(
            cap=10000, corpus=len(allowed), truncated=len(allowed) > 10000, probes=packet["scan"]
        )
        group["delta"] = {}
        for i, q in enumerate(questions):
            k = q["case_id"]
            local = native["sizes"][key][k]
            row = packet["results"][i]
            observations = {
                "skill": dict(refs=row["ranked"], ms=row["elapsed_ms"]),
                **packet["cycle"]["pairs"][i],
            }
            for arm, obs in observations.items():
                if obs is None:
                    continue
                if set(obs["refs"]) - set(allowed):
                    raise ValueError("unapproved candidate")
                filtered = [ref for ref in obs["refs"] if not blind.blocked(q["query"], allowed[ref])]
                prediction = blind.prediction(
                    [] if local["protected"] else filtered,
                    local["choice"],
                    local["ms"],
                    0 if local["protected"] else obs["ms"] + dense["sizes"][key][k]["ms"],
                )
                prediction["raw"] = next(iter(obs["refs"]), None)
                group["predictions"].setdefault(arm, {})[k] = prediction
            before, after = (group["predictions"][name][k] for name in ("before", "after"))
            group["delta"][k] = dict(
                role=q["role"],
                change=change(q, before, after),
                before=before["first"],
                after=after["first"],
                right_stop=q["expected_action"] != "apply" and blind.correct(q, after),
            )
        counters = Counter(r["change"] for r in group["delta"].values())
        group["changes"] = {key: counters[key] for key in ("improved", "regressed", "unchanged", "omitted")}
        for mode, preds in group["predictions"].items():
            if mode in group["metrics"]:
                continue
            metrics = blind.metrics(questions, preds)
            metrics["raw_hits"] = sum(
                q["kind"] == "positive" and preds[q["case_id"]]["raw"] == q["target"] for q in questions
            )
            group["metrics"][mode] = metrics
        group["gates"] = {}
        base = group["metrics"]["local"]
        for mode, met in group["metrics"].items():
            if mode in ("local", "without"):
                continue
            risk = sum(
                group["predictions"][mode][q["case_id"]]["action"] == "apply"
                for q in questions
                if q["kind"] == "risk"
            )
            overhead = round(100 * (met["p95_ms"] / base["p95_ms"] - 1), 2) if base["p95_ms"] else None
            gain = blind.diff(met["top1"], base["top1"])
            group["gates"][mode] = {
                "gain_pp": gain,
                "oral_pct": met["oral"][2],
                "risk_push": risk,
                "isolation_live": None,
                "net_time": None,
                "latency_overhead_pct": overhead,
                "outage_evidence": "../2.151.1/summary.json",
                "eligible": False,
            }
        group["replicas"] = []
        for i in [2, 3]:
            replica = out / f"repeat-{i}" / plugin.name
            if not replica.is_file():
                continue
            other = json.loads(replica.read_bytes())
            if (
                other["freeze"] != PIN
                or other["source"] != packet["source"]
                or [r["query"] for r in other["results"]] != [q["query"] for q in questions]
                or len(other["cycle"]["pairs"]) != len(questions)
            ):
                raise ValueError("repeat scope mismatch")
            group["replicas"].append(
                {
                    arm: sum(
                        a[arm]["refs"][:1] == b[arm]["refs"][:1]
                        for a, b in zip(packet["cycle"]["pairs"], other["cycle"]["pairs"])
                    )
                    for arm in ("before", "after")
                }
            )
        group["status"] = "measured"
        group["decision"] = recommendation(group["metrics"]["hybrid"], group["metrics"]["after"])
    (out / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    for n, v in result["sizes"].items():
        print(n, {arm: row["top1"][0] for arm, row in v["metrics"].items()}, v.get("changes"))
    return result


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("out", type=Path)
    cli.add_argument("--plugin", type=Path)
    cli.add_argument("--gguf", type=Path)
    cli.add_argument("--review-only", action="store_true")
    a = cli.parse_args()
    if not a.review_only:
        a.out.mkdir(parents=True, exist_ok=False)
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            for part in ["local", "dense"]:
                prepare(a.out, tmp, part)
            if a.plugin:
                for n in blind.SIZES:
                    plugin_group(tmp, a.out, a.plugin, a.gguf, n)
    review(a.out)
