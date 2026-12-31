"""Replay one frozen cohort with the same ordered inputs on two local V20 engines."""

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = ("first", "second", "third", "final", "holdout")
BASE = "889af2c80e09a391a9caf3dd4a0aad9fc8bfee29"
BASE_ENGINE = "441be3ca2cdec5884091c105fcb608c406514a375d30e4ae2853f4d05abaef64"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def historical_inputs():
    from enterprise_reliability_trial import HERE as root
    from enterprise_reliability_trial import data, old_sets

    rows = []
    seen = set()
    for source in [
        *old_sets(),
        *sorted(root.glob("enterprise_reliability_audit_*.json")),
    ]:
        for index, (text, target) in enumerate(data(source).items(), 1):
            require(text not in seen, "duplicate historical input")
            seen.add(text)
            rows.append([source.stem, index, text, sorted(target.split())])
    require(len(rows) == 1540, "historical cohort changed")
    return rows


def historical_row(source, index, text, gold):
    from enterprise_structured import route

    routes = sorted(route(text)["routes"])
    return {
        "source": source,
        "index": index,
        "gold": gold,
        "routes": routes,
        "correct": routes == gold,
    }


def evaluate(folder, mode, inputs):
    import enterprise_finder
    import enterprise_structured
    import enterprise_structured_trial as trial

    for module in (trial, enterprise_finder, enterprise_structured):
        require(Path(module.__file__).resolve().parent == folder, "wrong engine import")
    stamp = trial.fingerprint()
    if mode == "history":
        cases = historical_inputs()
        rows = [historical_row(*case) for case in cases]
        summary = {
            "exact": sum(r["correct"] for r in rows),
            "false_stable": sum(false_stable(r) for r in rows),
        }
        consent = None
    else:
        cases = inputs
        consent = trial.peers()
        rows = [trial.result(20, *case, None, consent) for case in cases]
        summary = trial.metrics(rows)
        summary["false_stable_by_gold"] = {
            kind: sum(
                r["group"] == "ledger" and false_stable(r) and r["gold"] == kind
                for r in rows
            )
            for kind in ("different", "ambiguous")
        }
        summary["false_stable_all_groups"] = sum(false_stable(r) for r in rows)
        summary["false_equal_status"] = sum(false_equal_status(r) for r in rows)
        summary["negative_kind_total"] = sum(summary["negative_kind"].values())
    require(stamp == trial.fingerprint(), "engine changed during evaluation")
    return {
        "engine": stamp,
        "engine_sha256": digest(stamp),
        "inputs_sha256": digest(cases),
        "peers_sha256": digest(consent),
        "summary": summary,
        "rows": rows,
    }


def false_stable(row):
    if "stable" not in row["routes"]:
        return False
    if row.get("group") == "ledger":
        return row["gold"] != "equal"
    if row.get("group") in ("negative", "transfer"):
        return row["gold"] != "stable"
    return "stable" not in row["gold"]


def false_equal_status(row):
    return (
        row.get("group") == "ledger"
        and row["gold"] != "equal"
        and row["status"] == "equal"
    )


def compare(before, after, history):
    for key in ("inputs_sha256", "peers_sha256"):
        require(before[key] == after[key], "different evaluation inputs")
    changes = {
        name: []
        for name in ("gains", "regressions", "new_false_stable", "removed_false_stable")
    }
    if not history:
        changes.update(new_false_equal_status=[], removed_false_equal_status=[])
    keys = (
        ("source", "index", "gold") if history else ("group", "index", "role", "gold")
    )
    for a, b in zip(before["rows"], after["rows"], strict=True):
        require(all(a[k] == b[k] for k in keys), "misaligned evaluation rows")
        record = {
            **{k: a[k] for k in keys},
            "baseline": a["routes"],
            "candidate": b["routes"],
        }
        if not history:
            record.update(baseline_status=a["status"], candidate_status=b["status"])
            if false_equal_status(a) != false_equal_status(b):
                changes[
                    "new_false_equal_status"
                    if false_equal_status(b)
                    else "removed_false_equal_status"
                ].append(record)
        if a["correct"] != b["correct"]:
            changes["gains" if b["correct"] else "regressions"].append(record)
        if false_stable(a) != false_stable(b):
            changes[
                "new_false_stable" if false_stable(b) else "removed_false_stable"
            ].append(record)
    changes["counts"] = {key: len(rows) for key, rows in changes.items()}
    changes["delta"] = {
        k: after["summary"][k] - v
        for k, v in before["summary"].items()
        if type(v) is int
    }
    if not history:
        changes["ledger_false_stable"] = {
            kind: {
                key: sum(
                    r["group"] == "ledger" and r["gold"] == kind for r in changes[key]
                )
                for key in (
                    "new_false_stable",
                    "removed_false_stable",
                    "new_false_equal_status",
                    "removed_false_equal_status",
                )
            }
            for kind in ("different", "ambiguous")
        }
    return changes


def prior_regressions(before, after):
    source = HERE.parents[1] / "docs/structured-wave/evaluation.json"
    history = json.loads(source.read_text(encoding="utf-8"))["historical_queries"]
    pairs = {
        (a["source"], a["index"]): (a, b)
        for a, b in zip(before["rows"], after["rows"], strict=True)
    }
    original = history["regressions"]
    require(len(original) == 19 and len(pairs) == 1540, "historical count mismatch")
    require(
        before["summary"]["exact"] == history["counts"]["candidate_exact"],
        "historical baseline changed",
    )
    seen = set()
    rows = []
    for old in original:
        key = Path(old["source"]).stem, old["index"]
        require(
            key in pairs and key not in seen,
            "missing or duplicate historical regression",
        )
        seen.add(key)
        a, b = pairs[key]
        require(
            a["gold"] == old["expected"]
            and a["routes"] == old["actual"]
            and not a["correct"],
            "historical label or prediction changed",
        )
        rows.append(
            {
                "source": key[0],
                "index": key[1],
                "expected": a["gold"],
                "baseline": a["routes"],
                "candidate": b["routes"],
                "fixed": b["correct"],
            }
        )
    fixed = sum(r["fixed"] for r in rows)
    return {
        "n": len(rows),
        "fixed": fixed,
        "remaining": len(rows) - fixed,
        "rows": rows,
    }


def child(folder, action, cases=None):
    command = [sys.executable, "-I", "-B", __file__, "--engine", str(folder), action]
    process = subprocess.run(
        command, input=json.dumps(cases), text=True, stdout=subprocess.PIPE, check=True
    )
    return json.loads(process.stdout)


def run(mode):
    base = Path(os.environ["AF_BASE_PYTHONPATH"]).resolve()
    require(
        base != HERE and (base / "enterprise_structured_trial.py").is_file(),
        "export 889af2c scripts/next_wave",
    )
    require(mode in (*OLD, "history", "quantity"), "unknown cohort")
    cases = None
    if mode in OLD:
        # load() checks *all* siblings for duplicates. Read legacy cohorts only
        # inside the old export, so a rehearsal cannot open later blind data.
        for filename in [
            "sources.json",
            *[f"blind-{k}.json" for k in ("ledger", "multi", "negative", "transfer")],
        ]:
            relative = Path("structured_sets") / mode / filename
            require(
                (base / relative).read_bytes() == (HERE / relative).read_bytes(),
                "legacy exercise changed",
            )
        cases = child(base, "load-" + mode)
    elif mode == "quantity":
        from enterprise_structured_trial import load

        cases = list(load(mode))
    before = child(base, mode, cases)
    require(before["engine_sha256"] == BASE_ENGINE, "baseline engine mismatch")
    after = child(HERE, mode, cases)
    if cases is not None:
        require(before["inputs_sha256"] == digest(cases), "cohort digest mismatch")
    changes = compare(before, after, mode == "history")
    report = {
        "schema": "af.quantity.trial.1",
        "set": mode,
        "mode": "local",
        "generation": 20,
        "synthetic": True,
        "people": 0,
        "production_approved": False,
        "baseline_commit": BASE,
        "baseline": before,
        "candidate": after,
        "changes": changes,
    }
    if mode == "history":
        report.update(sample="in_sample", original_19=prior_regressions(before, after))
        report["counts"] = {
            "n": len(before["rows"]),
            "baseline_exact": before["summary"]["exact"],
            "candidate_exact": after["summary"]["exact"],
            "gained": len(changes["gains"]),
            "regressed": len(changes["regressions"]),
            "false_stable": after["summary"]["false_stable"],
            "new_false_stable": len(changes["new_false_stable"]),
        }
    return report


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--engine":
        folder = Path(sys.argv[2]).resolve()
        sys.path[:0] = [str(folder), str(HERE.parents[1] / "backend")]
        action = sys.argv[3]
        if action.startswith("load-"):
            from enterprise_structured_trial import load

            cohort = action.removeprefix("load-")
            require(cohort in OLD and folder != HERE, "legacy export only")
            payload = list(load(cohort))
        else:
            payload = evaluate(folder, action, json.load(sys.stdin))
        print(json.dumps(payload))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("batch", choices=(*OLD, "quantity", "history"))
        print(json.dumps(run(parser.parse_args().batch), ensure_ascii=False, indent=2))
