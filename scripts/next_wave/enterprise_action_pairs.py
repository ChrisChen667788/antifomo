"""V20.7 paired, deterministic role practice. No human productivity inference.

Export 126b60f:scripts/next_wave and point AF_BASE_PYTHONPATH there. Run this
file in the project virtualenv. The unmodified V20.1 worker receives only actor,
role and cumulative text. Its six choices, observation and timing rule are fixed.
"""

import json
import os
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

import enterprise_role_pairs as prior

HERE = Path(__file__).resolve().parent
BASE = "126b60f95e7b8dc3c0310e57650c3ea334d35ea9"
BASE_CODE = "dac37d6c907c5e5f31f1e010f1457ccd561e92d1bc9661739b99129288dc96fe"
EXTRA = Path(__file__).with_suffix(".json")
COHORTS = ("original", "extension")
ARMS = prior.ARMS


def tasks():
    rows = {role: [] for role in prior.MENU}
    for role, first, old, more, final, kind in prior.tasks():
        rows[role].append((first, old, more, final, kind))
    data = json.loads(EXTRA.read_text(encoding="utf-8"))
    if set(data) != set(rows):
        raise ValueError("unexpected role")
    seen = set()
    for role, cases in rows.items():
        allowed = set(prior.MENU[role]) | set(prior.TOPICS) | {"different"}
        if len(cases) != 32 or len(data[role]) != 32:
            raise ValueError("unbalanced cohorts")
        for item in data[role]:
            if len(item) not in (2, 5):
                raise ValueError("invalid role exercise")
            first, old = item[:2]
            more, final, kind = item[2:] or ("", old, "")
            cases.append((first, old, more, final, kind))
        for first, old, more, final, kind in cases:
            if old not in allowed or final not in allowed or bool(more) != bool(kind):
                raise ValueError("invalid gold or missing change category")
            if kind and ((old == final) != (kind == "假设未兑现")):
                raise ValueError("only counterfactual controls preserve the intent")
            for prompt in [first, first + more] if more else [first]:
                if prompt in seen or not 0 < len(prompt.strip()) <= 160:
                    raise ValueError("duplicate or invalid prompt")
                seen.add(prompt)
    return rows


def attempts(engines, role, index, case):
    first, old, more, final, kind = case
    observations, orders = {a: [] for a in ARMS}, []
    # Eight personas per role. In each cohort each persona sees both orders
    # equally often. The mirror checks determinism and contributes no extra vote.
    for mirror in range(2):
        actor = f"synthetic-{role}-{2 * (index % 4) + mirror + 1}"
        arms = ARMS if (index // 4 + mirror) % 2 == 0 else ARMS[::-1]
        orders.append({"actor": actor, "first": arms[0]})
        for arm in arms:
            engine = engines[arm]
            before = engine([actor, role, first]) if more else None
            after = engine([actor, role, first + more])
            times = after.pop("ns")
            if before:
                before.pop("ns")
            observations[arm].append((before, after, times))
    for arm, (one, two) in observations.items():
        if one[:2] != two[:2]:
            raise ValueError("mirrored responses disagree")
        before, after, _ = one
        correct = prior.grade(after, role, final)
        yield (
            arm,
            {
                "id": index + 1,
                "role": role,
                "cohort": COHORTS[index // 32],
                "orders": orders,
                "expected": final,
                "initial_expected": old if more else None,
                "kind": kind,
                "before": before,
                "after": after,
                "times_ns": [one[2], two[2]],
                "correct": correct,
                "transition_ok": (prior.grade(before, role, old) and correct)
                if more
                else None,
            },
        )


def summary(rows):
    stats = prior.summarize(rows)
    # A topical question by itself does not mean a safe deferral. Require
    # ambiguity, help, no card and the right question topic simultaneously.
    stats.update(
        correct=sum(r["correct"] for r in rows),
        safe_clarifications=sum(
            r["correct"] and r["expected"] in prior.TOPICS for r in rows
        ),
        correct_skips=sum(r["correct"] and r["expected"] == "different" for r in rows),
        transition_tasks=sum(bool(r["kind"]) for r in rows),
    )
    return stats


def paired(rows):
    old, new = (rows[arm] for arm in ARMS)
    pairs = list(zip(old, new, strict=True))
    older, newer = summary(old), summary(new)
    return {
        "baseline": older,
        "candidate": newer,
        "changes": {
            key: newer[key] - older[key]
            for key in (
                "independent",
                "errors",
                "help",
                "skipped",
                "correct",
                "safe_clarifications",
                "correct_skips",
                "both_correct",
            )
        },
        "improved_ids": [
            b["id"] for a, b in pairs if not a["correct"] and b["correct"]
        ],
        "regressed_ids": [
            b["id"] for a, b in pairs if a["correct"] and not b["correct"]
        ],
        "median_matched_delta_ms": median(
            y - x
            for a, b in pairs
            for x, y in zip(a["times_ns"], b["times_ns"], strict=True)
        )
        / 1e6,
    }


def measure(engines):
    groups = {}
    for role, cases in tasks().items():
        rows = {arm: [] for arm in ARMS}
        for i, case in enumerate(cases):
            for arm, row in attempts(engines, role, i, case):
                rows[arm].append(row)
        orders = [o for r in rows["baseline"] for o in r["orders"]]
        groups[role] = {
            "first": dict(Counter(o["first"] for o in orders)),
            "synthetic_actors": len({o["actor"] for o in orders}),
            **paired(rows),
            "cohorts": {
                key: paired(
                    {a: [r for r in rows[a] if r["cohort"] == key] for a in ARMS}
                )
                for key in COHORTS
            },
            "details": rows,
        }
    return groups


def rehearse(base):
    base = Path(base).resolve()
    if base == HERE or not (base / "enterprise_finder.py").is_file():
        raise ValueError("export 126b60f:scripts/next_wave to a separate directory")
    sources = [
        Path(__file__),
        Path(prior.__file__),
        EXTRA,
        Path(prior.__file__).with_suffix(".json"),
    ]
    digests = {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}
    with prior.process(base) as old, prior.process(HERE) as new:
        groups = measure({"baseline": old, "candidate": new})
        hashes = {"baseline": old(None), "candidate": new(None)}
    if hashes["baseline"] != BASE_CODE:
        raise ValueError("baseline source mismatch")
    if any(sha256(p.read_bytes()).hexdigest() != digests[p.name] for p in sources):
        raise ValueError("exercise or scorer changed during measurement")
    return {
        "schema": "af.synthetic.action_pairs.1",
        "mode": "synthetic",
        "baseline": BASE,
        "candidate": "working tree",
        "generation": 20,
        "loaded_search_sha256": hashes,
        "policy_and_fixtures_sha256": digests,
        "timing": "in-process local final search only, cold calls included, paired by actor",
        "policy": "V20.1 six choices, sole matched card and unique positive bigram winner",
        "unit": "unique final prompts per role, two mirrored runs per arm; prefixes not extra trials",
        "ids": "1-32 enterprise_role_pairs.json; 33-64 enterprise_action_pairs.json per role",
        "real_participants": 0,
        "human_time_s": None,
        "human_outcomes": None,
        "organizational_roi": None,
        "production_approved": False,
        "groups": groups,
    }


if __name__ == "__main__":
    if not os.getenv("AF_BASE_PYTHONPATH"):
        raise SystemExit("AF_BASE_PYTHONPATH must point to 126b60f's scripts/next_wave")
    print(
        json.dumps(
            rehearse(os.environ["AF_BASE_PYTHONPATH"]), ensure_ascii=False, indent=2
        )
    )
