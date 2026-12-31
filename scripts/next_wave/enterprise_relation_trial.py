"""Paired synthetic benchmark. No chosen labels, units or scenario IDs reach the worker."""

import itertools
import json
import os
import subprocess
import sys
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs/relation-wave"
SIZES = {"num": 72, "state": 72, "boundary": 100, "core": 100}
ROLES = ("销售", "交付", "服务", "售前")


def require(value):
    if not value:
        raise ValueError("invalid or changed benchmark data")


def cases(folder):
    sealed = {
        file: digest
        for digest, file in (
            line.split() for line in (DOCS / "seal.sha256").read_text().splitlines()
        )
    }
    seen = set()
    from enterprise_quantity_pairs import questions
    from enterprise_reliability_trial import data, old_sets

    old = {
        q
        for file in [*old_sets(), *HERE.glob("enterprise_reliability_audit_*.json")]
        for q in data(file)
    }
    old.update(
        q
        for path in (HERE / "structured_sets").glob("*/blind-*.json")
        for q in json.loads(path.read_text())
    )
    old.update(
        q for group in ("contrast", "handoff") for _, q, _, _ in questions(group)
    )
    for tag in ("action", "role"):
        for tasks in json.loads(
            (HERE / f"enterprise_{tag}_pairs.json").read_text()
        ).values():
            for row in tasks:
                old.add(row[0])
                if len(row) > 2:
                    old.add(row[0] + row[2])
    for name, size in SIZES.items():
        raw = (folder / f"{name}.json").read_bytes()
        require(sha256(raw).hexdigest() == sealed[name + ".json"])
        items = []
        for i, row in enumerate(json.loads(raw)):
            if name == "state":
                require(len(row["parts"]) == len(row["labels"]) == 3)
                for k, labels in enumerate(row["labels"]):
                    items.append(
                        {
                            "group": row["group"],
                            "kind": name,
                            "step": k + 1,
                            "text": "".join(row["parts"][: k + 1]),
                            "gold": sorted(labels),
                        }
                    )
            elif name == "num":
                items.append(
                    dict(
                        row,
                        kind=name,
                        gold="ambiguous"
                        if row["expected"] == "unknown"
                        else row["expected"],
                    )
                )
            elif name == "boundary":
                items.append(dict(row, kind=name, gold=row["kind"]))
            else:
                items.append(
                    dict(
                        row,
                        gold=sorted(row["gold"].split())
                        if row["kind"] == "multi"
                        else row["gold"],
                    )
                )
        require(len(items) == size)
        groups = sorted({x["group"] for x in items})
        if name in ("num", "state"):
            require(len(groups) == 24)
            if name == "num":
                for g in groups:
                    require(
                        {x["gold"] for x in items if x["group"] == g}
                        == {"equal", "different", "ambiguous"}
                    )
                    for x in items:
                        if x["gold"] != "ambiguous":
                            require(
                                (x["target"] == x["actual"]) == (x["gold"] == "equal")
                            )
        for x in items:
            q = x["text"]
            require(q not in seen and q not in old and 0 < len(q) <= 160)
            seen.add(q)
            yield dict(x, role=ROLES[groups.index(x["group"]) % len(ROLES)])


def worker(folder, disable=False):
    sys.path[:0] = [str(folder), str(HERE.parents[1] / "backend")]
    import enterprise_finder as f
    from enterprise_structured_trial import fingerprint

    require(Path(f.__file__).resolve().parent == folder)
    newer = (folder / "enterprise_reconciliation.py").is_file()
    if newer:
        import enterprise_reconciliation as calc

        if disable:
            calc.assist = lambda r: r
    stamp = fingerprint()
    answers = []
    for text, role in json.load(sys.stdin):
        try:
            result = f.search({"_generation": 20}, text, role)
        except ValueError as err:
            if str(err) != "invalid_or_out_of_scope":
                raise
            answers.append(
                {"routes": [], "status": "rejected", "ask": False, "kind": "rejected"}
            )
            continue
        guide = result["guidance"]
        item = {
            "routes": sorted(result["routes"]),
            "status": result["comparison"]["status"],
            "kind": guide["kind"],
            "ask": bool(guide["question"]),
        }
        if newer and guide["origin"] == "quantity":
            answer = calc.compare(text)
            require(answer.summary() == result["comparison"])
            item.update(
                scope=answer.domain,
                stage=getattr(answer, "stage", ""),
                unit=answer.unit,
                actual=str(answer.actual),
                target=str(answer.target),
                issue=answer.issue,
                assist=result.get("role_assisted", False),
            )
        answers.append(item)
    require(stamp == fingerprint())
    return {"stamp": stamp, "answers": answers}


def score(x, r):
    kind, gold = x["kind"], x["gold"]
    status = r["status"]
    if status == "rejected":
        return False
    if kind == "num":
        return (
            status == gold
            and (gold == "ambiguous") == r["ask"]
            and "stable" not in r["routes"]
        )
    if kind == "ledger":
        return status == gold and (gold == "equal") == ("stable" in r["routes"])
    if kind == "boundary":
        return not r["routes"] and status == "absent"
    return r["routes"] == gold


def summarize(rows):
    counts = {}
    for kind in ("num", "state", "boundary", "ledger", "multi"):
        group = [r for r in rows if r["kind"] == kind]
        counts[kind] = {"total": len(group), "correct": sum(r["ok"] for r in group)}
        if kind in ("num", "ledger"):
            counts[kind].update(
                false_equal=sum(
                    r["status"] == "equal" and r["gold"] != "equal" for r in group
                ),
                absent=sum(r["status"] == "absent" for r in group),
                needed=sum(r["ask"] and r["gold"] == "ambiguous" for r in group),
                unnecessary=sum(r["ask"] and r["gold"] != "ambiguous" for r in group),
                by_gold={
                    g: sum(r["ok"] for r in group if r["gold"] == g)
                    for g in ("equal", "different", "ambiguous")
                },
            )
        if kind in ("num", "state"):
            counts[kind]["complete"] = sum(
                all(r["ok"] for r in group if r["group"] == k)
                for k in {r["group"] for r in group}
            )
        if kind == "num":
            counts[kind].update(
                values_units=sum(r.get("numbers_ok", False) for r in group)
                if any("actual" in r for r in group)
                else None,
                domains=dict(Counter(r["domain"] for r in group if r["ok"])),
                assisted=sum(r.get("assist", False) for r in group),
            )
        if kind == "state":
            counts[kind].update(
                per_step=[
                    sum(r["ok"] for r in group if r["step"] == j) for j in (1, 2, 3)
                ],
                obsolete=sum(
                    bool((set(a["gold"]) - set(b["gold"])) & set(b["routes"]))
                    for a, b in itertools.pairwise(group)
                    if a["group"] == b["group"]
                ),
            )
        if kind == "boundary":
            counts[kind].update(
                specific=sum(r["predicted_kind"] == r["gold"] for r in group),
                false_positive=sum(
                    bool(r["routes"]) or r["status"] not in ("absent", "rejected")
                    for r in group
                ),
            )
    counts["overclarify"] = sum(
        r["ask"] and r["kind"] in ("ledger", "multi") and r["gold"] != "ambiguous"
        for r in rows
    )
    counts["rejected"] = sum(r["status"] == "rejected" for r in rows)
    return counts


def run(folder, items, disable=False):
    command = [
        sys.executable,
        "-I",
        "-B",
        __file__,
        "worker",
        str(folder.resolve()),
        str(int(disable)),
    ]
    inputs = json.dumps([(x["text"], x["role"]) for x in items])
    proc = subprocess.run(
        command, text=True, input=inputs, stdout=subprocess.PIPE, check=True
    )
    arm = json.loads(proc.stdout)
    rows = []
    for x, r in zip(items, arm.pop("answers"), strict=True):
        row = dict(
            r,
            kind=x["kind"],
            predicted_kind=r["kind"],
            group=x["group"],
            gold=x["gold"],
            role=x["role"],
            ok=score(x, r),
        )
        if x["kind"] == "num":
            row["domain"] = x["domain"]
            if x["gold"] != "ambiguous":
                row["numbers_ok"] = bool(
                    row["ok"]
                    and r.get("unit") == x["unit"]
                    and all(
                        Fraction(r[k]) == Fraction(str(x[k]))
                        for k in ("target", "actual")
                    )
                )
        if x["kind"] == "state":
            row["step"] = x["step"]
        rows.append(row)
    return dict(
        arm,
        summary=summarize(rows),
        rows=rows,
        inputs=sha256(inputs.encode()).hexdigest(),
    )


def replication(folder, existing):
    raw = (folder / "holdout.json").read_bytes()
    require(
        sha256(raw).hexdigest() == (DOCS / "replication.sha256").read_text().split()[0]
    )
    items = json.loads(raw)
    require(Counter(x["kind"] for x in items) == {"state": 16, "ledger": 16, "num": 32})
    return validate(items, existing)


def audit(folder, existing):
    items = []
    for row in (DOCS / "audit.sha256").read_text().splitlines():
        digest, name = row.split()
        require(name in ("audit.json", "handover.json"))
        raw = (folder / name).read_bytes()
        require(sha256(raw).hexdigest() == digest)
        items.extend(json.loads(raw))
    require(Counter(x["kind"] for x in items) == {"state": 24, "ledger": 16, "num": 32})
    return validate(items, existing)


def checkpoint(folder, existing):
    raw = (folder / "checkpoint.json").read_bytes()
    require(
        sha256(raw).hexdigest() == (DOCS / "checkpoint.sha256").read_text().split()[0]
    )
    items = json.loads(raw)
    require(Counter(x["kind"] for x in items) == {"state": 16, "ledger": 16, "num": 32})
    return validate(items, existing)


def validate(items, existing):
    seen = {i["text"] for i in existing}
    for tag in ("action", "role"):
        for tasks in json.loads(
            (HERE / f"enterprise_{tag}_pairs.json").read_text()
        ).values():
            for row in tasks:
                seen.add(row[0])
                if len(row) > 2:
                    seen.add(row[0] + row[2])
    from enterprise_quantity_pairs import questions
    from enterprise_reliability_trial import data, old_sets

    seen.update(
        q
        for file in [*old_sets(), *HERE.glob("enterprise_reliability_audit_*.json")]
        for q in data(file)
    )
    seen.update(
        q
        for path in (HERE / "structured_sets").glob("*/blind-*.json")
        for q in json.loads(path.read_text())
    )
    seen.update(q for tag in ("handoff", "contrast") for _, q, _, _ in questions(tag))
    for i, x in enumerate(items):
        require(x["text"] not in seen and 0 < len(x["text"]) <= 160)
        seen.add(x["text"])
        if x["kind"] == "state":
            x["gold"] = sorted(x["gold"])
            x["step"] = 1
        else:
            require(x["gold"] in ("equal", "different", "ambiguous"))
            if x["kind"] == "num" and x["gold"] != "ambiguous":
                require((x["gold"] == "equal") == (x["target"] == x["actual"]))
        x["role"] = ROLES[i % 4]
    require(len({x["group"] for x in items}) == len(items))
    return items


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        return worker(Path(sys.argv[2]), bool(int(sys.argv[3])))
    folder = Path(sys.argv[1])
    items = list(cases(folder))
    if "--checkpoint" in sys.argv:
        require("--holdout" not in sys.argv and "--audit" not in sys.argv)
        items += replication(folder, items)
        items += audit(folder, items)
        items = checkpoint(folder, items)
    elif "--audit" in sys.argv:
        require("--holdout" not in sys.argv)
        items = audit(folder, items + replication(folder, items))
    elif "--holdout" in sys.argv:
        items = replication(folder, items)
    baseline = Path(os.environ["AF_BASE_PYTHONPATH"])
    expected = json.loads((DOCS / "baseline.json").read_text())
    require(
        all(
            sha256((baseline / name).read_bytes()).hexdigest() == key
            for name, key in expected.items()
        )
    )
    before = run(baseline, items)
    current = run(HERE, items)
    off = run(HERE, items, True)
    require(
        before["stamp"] == expected
        and current["stamp"]
        == off["stamp"]
        == json.loads((DOCS / "candidate.json").read_text())
    )
    require(current["inputs"] == before["inputs"] == off["inputs"])
    if set(sys.argv) & {"--holdout", "--audit", "--checkpoint"}:
        for arm in (before, current, off):
            for name in ("per_step", "obsolete", "complete"):
                arm["summary"]["state"].pop(name, None)
            arm["summary"]["num"].pop("complete", None)
    return {
        "synthetic": True,
        "people": 0,
        "production": False,
        "baseline": before,
        "candidate": current,
        "without_assist": off,
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
