"""Replay the sealed synthetic questions with two separate worker imports."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import enterprise_event_trial as event
from enterprise_relation_trial import require
from enterprise_stage24 import reference, split
from enterprise_variance import ROLES

ROOT = Path(__file__).resolve().parents[2] / "docs/logic-wave"
UNITS = {"income": {"元"}, "stock": {"件"}, "goods": {"台"}, "service": {"次", "单"}}


def questions(confirm=False, *, audit=False):
    require(not (confirm and audit))
    lock = "confirm.sha256" if confirm else "seal.sha256"
    prefix = "final" if confirm else "new"
    if audit:
        lock, prefix = "audit.sha256", "audit"
    size = 4 if confirm or audit else 6
    seals = {
        f: h for h, f in [row.split() for row in (ROOT / lock).read_text().splitlines()]
    }
    require(set(seals) == {f"{prefix}-num.json", f"{prefix}-state.json"})
    previous = event.load(
        event.DOCS / "questions",
        sorted(f.name for f in (event.DOCS / "questions").glob("*.json")),
    )
    initial = questions() if confirm or audit else []
    if audit:
        initial.extend(questions(True))
    previous.extend(initial)
    seen = {q["text"] for q in previous + list(event.previous())}
    rows = []
    ids = {q["id"] for q in initial}
    for name, key in sorted(seals.items()):
        raw = (ROOT / "questions" / name).read_bytes()
        require(sha256(raw).hexdigest() == key)
        group = json.loads(raw)
        require(len(group) == size * 12)
        for i, r in enumerate(group):
            require(
                r["text"] not in seen
                and r["id"] not in ids
                and 0 < len(r["text"]) <= 160
            )
            ids.add(r["id"])
            seen.add(r["text"])
            if r["kind"] == "num":
                require(
                    r["unit"] in UNITS[r["domain"]]
                    and r["stage"] in event.STAGES[r["domain"]]
                )
                vals = r["target"], r["actual"]
                require(all(v is None or type(v) is int and v >= 0 for v in vals))
                require(
                    r["gold"]
                    == (
                        "ambiguous"
                        if None in vals
                        else "equal"
                        if vals[0] == vals[1]
                        else "different"
                    )
                )
                r["role"] = sorted(ROLES)[i % len(ROLES)]
            elif r["kind"] == "state":
                require(
                    len(set(r["gold"])) == len(r["gold"])
                    and set(r["gold"])
                    <= {"estimate", "rework", "dependency", "scope", "reuse"}
                )
                r["gold"] = sorted(r["gold"])
            else:
                require(r["kind"] == "boundary")
            require(r["role"] in ROLES)
            rows.append(r)
    require(
        Counter((r["domain"], r["gold"]) for r in rows if r["kind"] == "num")
        == {(k, g): size for k in UNITS for g in ("equal", "different", "ambiguous")}
    )
    require(
        Counter(r["gold"] for r in rows if r["kind"] == "boundary")
        == {k: size for k in ("field", "report", "definition", "unrelated")}
    )
    require(
        Counter(min(2, len(r["gold"])) for r in rows if r["kind"] == "state")
        == ({0: 4, 1: 12, 2: 16} if confirm or audit else {0: 8, 1: 20, 2: 20})
    )
    split(
        [r for data in reference().values() for r in data],
        [r for r in initial + rows if r["kind"] == "num"],
    )
    return rows


def strict(row):
    return row["pass"] and row.get("values", True) and row.get("kind_match", True)


def run(baseline, candidate, confirm=False, *, audit=False):
    require(baseline.resolve() != candidate.resolve())
    rows = questions(confirm, audit=audit)
    arms = {}
    for name, folder in [("baseline", baseline), ("candidate", candidate)]:
        a = event.collect(folder, rows)
        multi = [
            r["pass"]
            for q, r in zip(rows, a["rows"], strict=True)
            if q["kind"] == "state" and len(q["gold"]) > 1
        ]
        a["multi"] = [sum(multi), len(multi)]
        a["strict"] = sum(map(strict, a["rows"]))
        a["complete_stage"] = sum(
            strict(r) and r["stage_match"]
            for r in a["rows"]
            if r["task"] == "num" and "values" in r
        )
        arms[name] = a
    left, right = arms.values()
    require(left["inputs"] == right["inputs"])
    changed = {k: [] for k in ("gains", "regressions", "missed")}
    for x, y in zip(left["rows"], right["rows"], strict=True):
        require(x["id"] == y["id"])
        if strict(x) != strict(y):
            changed["regressions" if strict(x) else "gains"].append(x["id"])
        if not strict(y):
            changed["missed"].append(x["id"])
    return {
        "synthetic": True,
        "human_participants": 0,
        "production_approved": False,
        **arms,
        **changed,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=event.HERE)
    parser.add_argument(
        "--confirm", action="store_true", help="Use second sealed cohort"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--audit", action="store_true", help="Use the last independent cohort"
    )
    args = parser.parse_args()
    result = run(args.baseline, args.candidate, args.confirm, audit=args.audit)
    with args.out.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    for name in ("baseline", "candidate"):
        a = result[name]
        print(
            name,
            a["strict"],
            a["multi"],
            {k: a["summary"][k] for k in ("num", "state", "boundary")},
        )
