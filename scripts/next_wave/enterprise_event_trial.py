"""Run two isolated generations against sealed synthetic event prompts."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import enterprise_relation_trial as rel
from enterprise_variance import ROLES

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs/event-wave"
STAGES = {
    "income": {"receipt"},
    "stock": {"stock"},
    "service": {"service"},
    "goods": {"shipped", "delivered", "signed", "accepted"},
}


def previous():
    root = HERE.parents[1] / "docs/relation-wave/questions"
    rows = list(rel.cases(root))
    for cohort in (rel.replication, rel.audit, rel.checkpoint):
        rows += cohort(root, rows)
    return rows


def load(root, names):
    seals = {
        n: h
        for h, n in (r.split() for r in (DOCS / "seal.sha256").read_text().splitlines())
    }
    seen = {r["text"] for r in previous()}
    inputs = []
    ids = set()
    for name in names:
        data = (root / name).read_bytes()
        rel.require(sha256(data).hexdigest() == seals[name])
        batch = json.loads(data)
        if name == "service.json":
            rel.require(len(batch) == 12)
            rel.require(
                Counter(x["gold"] for x in batch)
                == {"equal": 4, "different": 4, "ambiguous": 4}
            )
            rel.require(
                all(x["kind"] == "num" and x["domain"] == "service" for x in batch)
            )
        elif name in (
            "duties.json",
            "continuity.json",
            "novel.json",
            "final-state.json",
            "exam-state.json",
        ):
            rel.require(len(batch) == 48)
            rel.require(
                Counter(x["kind"] for x in batch) == {"state": 32, "boundary": 16}
            )
        else:
            rel.require(len(batch) == 48)
            rel.require(
                Counter((x["domain"], x["gold"]) for x in batch)
                == {
                    (k, g): 4
                    for k in STAGES
                    for g in ("equal", "different", "ambiguous")
                }
            )
        for i, r in enumerate(batch):
            rel.require(r["text"] not in seen and r["id"] not in ids)
            if r["kind"] == "num":
                rel.require(r["stage"] in STAGES[r["domain"]])
                if r["gold"] != "ambiguous":
                    rel.require((r["target"] == r["actual"]) == (r["gold"] == "equal"))
                r["role"] = sorted(ROLES)[i % len(ROLES)]
            if r["kind"] == "state":
                r["gold"] = sorted(r["gold"])
            rel.require(r["role"] in ROLES)
            seen.add(r["text"])
            ids.add(r["id"])
            inputs.append(r)
    return inputs


def collect(folder, rows):
    # The child sees only the question and role. It has no target labels.
    payload = json.dumps([(r["text"], r["role"]) for r in rows], ensure_ascii=False)
    result = json.loads(
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                rel.__file__,
                "worker",
                str(folder.resolve()),
                "0",
            ],
            text=True,
            input=payload,
            capture_output=True,
            check=True,
        ).stdout
    )
    values = result.pop("answers")
    out = []
    for row, item in zip(rows, values, strict=True):
        kind = row["kind"]
        ok = rel.score(row, item)
        record = {"id": row["id"], "task": kind, "pass": ok, "output": item}
        if kind == "num":
            expected = row["gold"]
            stage = item.get("stage") == row["stage"]
            record.update(
                domain=row["domain"],
                gold=expected,
                stage_match=stage,
                domain_match=item.get("scope") == row["domain"],
                unsafe=expected == "ambiguous"
                and item["status"] in ("equal", "different"),
                false_equal=expected != "equal" and item["status"] == "equal",
                excess=expected != "ambiguous" and item["ask"],
            )
            if expected != "ambiguous":
                record["values"] = bool(
                    ok
                    and item.get("unit") == row["unit"]
                    and all(
                        item.get(k) not in ("None", None)
                        and Fraction(item[k]) == Fraction(str(row[k]))
                        for k in ("target", "actual")
                    )
                )
        elif kind == "boundary":
            record.update(
                kind_match=row["gold"] == item["kind"],
                misfire=bool(item["routes"])
                or item["status"] in ("equal", "different"),
            )
        out.append(record)
    summary = {}
    for group in ("num", "state", "boundary", *STAGES):
        subset = [r for r in out if r["task"] == group or r.get("domain") == group]
        if subset:
            summary[group] = {
                "n": len(subset),
                **{
                    k: sum(r.get(k, False) for r in subset)
                    for k in (
                        "pass",
                        "values",
                        "unsafe",
                        "false_equal",
                        "excess",
                        "kind_match",
                        "misfire",
                        "stage_match",
                        "domain_match",
                    )
                    if any(k in r for r in subset)
                },
            }
            if group in ("num", *STAGES):
                summary[group]["answerable"] = sum("values" in r for r in subset)
    return dict(
        result, inputs=sha256(payload.encode()).hexdigest(), summary=summary, rows=out
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--questions", type=Path, default=DOCS / "questions")
    cli.add_argument(
        "--batch",
        choices=("first", "second", "third", "last", "all", "exam", "service"),
        required=True,
    )
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    rel.require(args.baseline.resolve() != HERE)
    names = {
        "first": ["amounts.json", "duties.json"],
        "second": ["verify.json", "continuity.json"],
        "third": ["fresh.json", "novel.json"],
        "last": ["last.json", "final-state.json"],
        "service": ["service.json"],
        "exam": ["exam.json", "exam-state.json"],
        "all": [
            "amounts.json",
            "duties.json",
            "verify.json",
            "continuity.json",
            "fresh.json",
            "novel.json",
            "last.json",
            "final-state.json",
        ],
    }[args.batch]
    rows = load(args.questions, names)
    before = collect(args.baseline, rows)
    after = collect(HERE, rows)
    rel.require(before["inputs"] == after["inputs"])
    result = {
        "synthetic": True,
        "people": 0,
        "files": names,
        "baseline": before,
        "candidate": after,
    }
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    for label, v in (("baseline", before), ("candidate", after)):
        print(
            label,
            v["summary"].get("num"),
            v["summary"].get("state"),
            v["summary"].get("boundary"),
        )


if __name__ == "__main__":
    main()
