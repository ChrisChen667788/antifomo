"""Post-freeze diagnostic only. Keep related prompts grouped and blind the worker."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "structured_sets" / "diagnostic"
ROLES = ("销售", "售前", "交付", "服务")
SETS = {"contrast": 3, "handoff": 2}


def check(ok):
    if not ok:
        raise ValueError("Invalid diagnostic input or incompatible snapshot")


def questions(group):
    name = f"extra-{group}.json"
    blob = (FOLDER / name).read_bytes()
    check(
        hashlib.sha256(blob).hexdigest()
        == json.loads((FOLDER / "hashes.json").read_text())[name]
    )
    families = json.loads(blob)
    check(len(families) == 20)
    for i, case in enumerate(families):
        if group == "contrast":
            variants = [
                (case[label], label) for label in ("equal", "different", "ambiguous")
            ]
        else:
            variants = [
                (case["first"], sorted(case["before"])),
                (case["first"] + case["added"], sorted(case["after"])),
            ]
            check(variants[0][1] != variants[1][1])
            for _, labels in variants:
                check(
                    len(set(labels)) == len(labels) > 0
                    and set(labels)
                    <= {"scope", "rework", "dependency", "estimate", "reuse"}
                )
        for prompt, gold in variants:
            check(0 < len(prompt) <= 160)
            yield (i + 1, prompt, ROLES[i % 4], gold)


def worker(folder):
    sys.path[:0] = [str(folder), str(HERE.parents[1] / "backend")]
    import enterprise_finder as finder
    from enterprise_structured_trial import fingerprint

    check(Path(finder.__file__).resolve().parent == folder)
    stamp = fingerprint()
    responses = []
    for text, role in json.load(sys.stdin):
        try:
            result = finder.search({"_generation": 20}, text, role)
        except ValueError as exc:
            if str(exc) != "invalid_or_out_of_scope":
                raise
            # Preserve original punctuation and the full denominator.
            responses.append({"routes": [], "status": "rejected", "ask": False})
            continue
        responses.append(
            {
                "routes": sorted(result["routes"]),
                "status": result["comparison"]["status"],
                "ask": bool(result["guidance"]["question"]),
            }
        )
    check(stamp == fingerprint())
    return {"engine": stamp, "answers": responses}


def evaluate(folder, items):
    inputs = [(q, role) for _, q, role, _ in items]
    child = subprocess.run(
        [sys.executable, "-I", "-B", __file__, str(folder)],
        input=json.dumps(inputs),
        text=True,
        check=True,
        stdout=subprocess.PIPE,
    )
    report = json.loads(child.stdout)
    output = {}
    start = 0
    for name, size in SETS.items():
        end = start + 20 * size
        rows = []
        for (i, _, role, want), r in zip(
            items[start:end], report["answers"][start:end], strict=True
        ):
            if name == "contrast":
                ok = (
                    want == r["status"]
                    and (want == "equal") == ("stable" in r["routes"])
                    and (want == "ambiguous") == r["ask"]
                )
            else:
                ok = want == r["routes"] and r["status"] != "rejected"
            rows.append(dict(r, family=i, role=role, gold=want, ok=ok))
        stats = {
            "observations": len(rows),
            "rejected": sum(r["status"] == "rejected" for r in rows),
            "full_families": sum(
                all(r["ok"] for r in rows[j : j + size])
                for j in range(0, len(rows), size)
            ),
            "correct": sum(r["ok"] for r in rows),
            "by_position": [sum(r["ok"] for r in rows[j::size]) for j in range(size)],
            "wrong_clarification": sum(
                r["ask"] and r["gold"] != "ambiguous" for r in rows
            ),
        }
        if name == "contrast":
            stats["false_stable"] = sum(
                "stable" in r["routes"] and r["gold"] != "equal" for r in rows
            )
            stats["necessary_asked"] = sum(
                r["ask"] and r["gold"] == "ambiguous" for r in rows
            )
        output[name] = {"stats": stats, "rows": rows}
        start = end
    return {"engine": report["engine"], **output}


def run():
    from enterprise_quantity_trial import BASE_ENGINE, digest
    from enterprise_reliability_trial import data, old_sets
    from enterprise_structured_trial import fingerprint

    items = [item for group in SETS for item in questions(group)]
    prev = {
        q
        for path in [*old_sets(), *HERE.glob("enterprise_reliability_audit_*.json")]
        for q in data(path)
    }
    prev.update(
        q
        for path in (HERE / "structured_sets").glob("*/blind-*.json")
        for q in json.loads(path.read_text())
    )
    for pairs in json.loads((HERE / "enterprise_role_pairs.json").read_text()).values():
        for row in pairs:
            prev.add(row[0])
            if len(row) > 2:
                prev.add(row[0] + row[2])
    baseline = evaluate(Path(os.environ["AF_BASE_PYTHONPATH"]).resolve(), items)
    current = evaluate(HERE, items)
    check(
        digest(baseline["engine"]) == BASE_ENGINE and current["engine"] == fingerprint()
    )
    return {
        "sample": "post_freeze_diagnostic",
        "synthetic": True,
        "independent_families_per_group": 20,
        "inputs_sha256": digest(items),
        "repeated": len(items) - len({item[1] for item in items}),
        "already_seen": sum(item[1] in prev for item in items),
        "baseline": baseline,
        "candidate": current,
        "production_approved": False,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            worker(Path(sys.argv[1])) if len(sys.argv) > 1 else run(),
            ensure_ascii=False,
            indent=2,
        )
    )
