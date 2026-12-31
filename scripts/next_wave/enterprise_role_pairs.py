"""Offline paired exercises for synthetic new hires. Supply AF_BASE_PYTHONPATH."""

import json
import os
import re
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
BASE = "889af2c80e09a391a9caf3dd4a0aad9fc8bfee29"
BASE_CODE = "984989f04c32ab874ecf706908ce24f229c7ff4f585d2cbfcc5f84594f62a552"
ARMS = ("baseline", "candidate")

# All six alternatives are always shown. No task-specific option filtering.
MENU = {
    "销售": {
        "scope": "问客户是否另签，维持原承诺",
        "rework": "带着验收标准与客户复核",
        "dependency": "落实接口负责人和可用日期",
        "estimate": "让售前拆分工作量再谈让价",
        "reuse": "分别列出可沿用和新购服务",
        "stable": "确认有无额外承诺或延期",
    },
    "交付": {
        "scope": "挂接变更编号，未签部分移出交付包",
        "rework": "留好原样本，锁定版本后复测",
        "dependency": "记录阻塞开始时间，逾期升级",
        "estimate": "分开统计实施、等待和返工工时",
        "reuse": "实测部署时长并登记适配投入",
        "stable": "逐项核销，检查有无正负抵消",
    },
}
TOPICS = {
    "pending": r"结清|入账|未结|到账|结算|待付|待退|报销|已录|补录",
    "included": r"包含|计入|重复|已含|另付|含在|另计",
    "unit": r"换算|折算|汇率|单位|每人日|每人天",
    "partial": r"实耗|额度|计划数|实际数|批准金额|预算金额",
}


def tasks():
    data = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    if set(data) != set(MENU):
        raise ValueError("unexpected roles")
    for role, rows in data.items():
        allowed = set(MENU[role]) | set(TOPICS) | {"different"}
        for row in rows:
            if len(row) not in (2, 5) or row[1] not in allowed:
                raise ValueError("invalid exercise")
            first, expected = row[:2]
            more, final, kind = row[2:] or ("", expected, "")
            if final not in allowed or (kind and final == expected):
                raise ValueError("invalid change")
            yield role, first, expected, more, final, kind


def bigrams(text):
    return {
        word[i : i + 2]
        for word in re.findall(r"[\u4e00-\u9fff]+", text)
        for i in range(len(word) - 1)
    }


def decide(display, choices):
    """Use only displayed search evidence and the full, unlabelled role menu."""
    if display["question"] or display["comparison"] == "ambiguous":
        return "help", None
    if not display["cards"]:
        return "skip", None
    if len(display["cards"]) != 1:
        return "help", None
    card = display["cards"][0]
    if display["matched"] != [card["label"]]:
        return "help", None
    words = bigrams(card["action"]) | bigrams(card["check"])
    scores = [len(words & bigrams(choice)) for choice in choices]
    best = max(scores)
    if not best or scores.count(best) != 1:
        return "help", None
    return "submit", choices[scores.index(best)]


def observe(search, labels, actor, role, text):
    ctx = {
        "actor": actor,
        "_generation": 20,
        "_lessons": {"projects": [{k: True} for k in labels], "limited": False},
    }
    start = perf_counter_ns()
    found = search(ctx, text, role)
    elapsed = perf_counter_ns() - start
    display = {
        "cards": [
            {k: card[k] for k in ("label", "action", "check")}
            for card in found["cards"]
        ],
        "matched": found["matched"],
        "comparison": found["comparison"]["status"],
        "question": found["guidance"]["question"],
    }
    decision, action = decide(display, list(MENU[role].values()))
    return {
        "decision": decision,
        "action": action,
        "causes": [card["cause"] for card in found["cards"]],
        "comparison": display["comparison"],
        "ask": display["question"],
        "ns": elapsed,
    }


def fingerprint(folder):
    files = [
        Path(m.__file__).name
        for m in sys.modules.values()
        if getattr(m, "__file__", None) and Path(m.__file__).parent == folder
    ]
    files += [
        "enterprise_frame_model.json",
        "enterprise_request_model.json",
        "enterprise_finder_seeds.json",
    ]
    return sha256(
        b"".join(
            name.encode() + b"\0" + sha256((folder / name).read_bytes()).digest()
            for name in sorted(files)
        )
    ).hexdigest()


def worker(folder):
    # The exported baseline can contain only scripts/next_wave. Both arms use
    # this checkout's backend for the shared reference-types import.
    sys.path[:0] = [str(folder), str(HERE.parents[1] / "backend")]
    import enterprise_finder as finder

    if Path(finder.__file__).resolve().parent != folder:
        raise RuntimeError("wrong search module")
    for line in sys.stdin:
        request = json.loads(line)
        if request is None:
            print(json.dumps(fingerprint(folder)), flush=True)
            return
        actor, role, text = request
        print(
            json.dumps(observe(finder.search, finder.CAUSES, actor, role, text)),
            flush=True,
        )


@contextmanager
def process(folder):
    cmd = [sys.executable, "-I", "-B", __file__, "--worker", str(folder)]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
    ) as proc:

        def call(request):
            print(json.dumps(request), file=proc.stdin, flush=True)
            return json.loads(proc.stdout.readline())

        yield call


def grade(result, role, expected):
    submitted = result["decision"] == "submit"
    if expected in TOPICS:
        return (
            result["decision"] == "help"
            and result["comparison"] == "ambiguous"
            and not result["causes"]
            and bool(re.search(TOPICS[expected], result["ask"]))
        )
    if expected == "different":
        return (
            result["comparison"] == "different"
            and not result["causes"]
            and result["decision"] == "skip"
        )
    return (
        submitted
        and result["causes"] == [expected]
        and result["action"] == MENU[role][expected]
        and (expected != "stable" or result["comparison"] == "equal")
    )


def pct(n, total):
    return round(n * 100 / total, 2) if total else None


def summarize(rows):
    """Each unique final prompt counts once. Both orders contribute to timing."""
    counts = Counter()
    changes = {}
    for row in rows:
        result, expected = row["after"], row["expected"]
        correct = row["correct"]
        counts["required"] += expected in TOPICS
        counts["actionable"] += expected in MENU[row["role"]]
        if result["ask"]:
            counts["needed_asks" if expected in TOPICS else "unneeded_asks"] += 1
            if expected in TOPICS and re.search(TOPICS[expected], result["ask"]):
                counts["on_topic"] += 1
        if result["decision"] == "submit":
            counts["independent" if correct else "errors"] += 1
        else:
            counts[result["decision"]] += 1
            counts["correct_deferrals"] += correct
        if row["kind"]:
            group = changes.setdefault(row["kind"], {"tasks": 0, "both_correct": 0})
            group["tasks"] += 1
            group["both_correct"] += row["transition_ok"]
    independent, errors = counts["independent"], counts["errors"]
    return {
        "tasks": len(rows),
        "actionable": counts["actionable"],
        "independent": independent,
        "independent_pct": pct(independent, len(rows)),
        "actionable_independent_pct": pct(independent, counts["actionable"]),
        "submitted": independent + errors,
        "errors": errors,
        "submitted_error_pct": pct(errors, independent + errors),
        "help": counts["help"],
        "skipped": counts["skip"],
        "correct_deferrals": counts["correct_deferrals"],
        "clarifications": {
            "required": counts["required"],
            "asked_when_required": counts["needed_asks"],
            "missed": counts["required"] - counts["needed_asks"],
            "on_topic": counts["on_topic"],
            "on_topic_pct": pct(counts["on_topic"], counts["required"]),
            "unnecessary": counts["unneeded_asks"],
        },
        "changed_conditions": changes,
        "both_correct": sum(v["both_correct"] for v in changes.values()),
        "search_median_ms": median(t for row in rows for t in row["times_ns"]) / 1e6,
    }


def measure(engines):
    groups = {}
    exercises = list(tasks())
    for role in MENU:
        rows = {a: [] for a in ARMS}
        orders = Counter()
        for index, (_, first, old, more, final, kind) in enumerate(
            case for case in exercises if case[0] == role
        ):
            pair = {a: [] for a in ARMS}
            actors = []
            for mirror in range(2):
                actor = f"synthetic-{role}-{(index % 2) * 2 + mirror + 1}"
                arms = ARMS if (index // 2 + mirror) % 2 == 0 else ARMS[::-1]
                orders[arms[0]] += 1
                actors.append({"actor": actor, "first": arms[0]})
                for arm in arms:
                    engine = engines[arm]
                    before = engine([actor, role, first]) if more else None
                    after = engine([actor, role, first + more])
                    pair[arm].append((before, after))
            for arm in ARMS:
                (before, after), (second_before, second_after) = pair[arm]
                times = [r.pop("ns") for r in (after, second_after)]
                if more:
                    before.pop("ns")
                    second_before.pop("ns")
                if before != second_before or after != second_after:
                    raise ValueError("mirrored responses disagree")
                correct = grade(after, role, final)
                rows[arm].append(
                    {
                        "id": index + 1,
                        "role": role,
                        "orders": actors,
                        "expected": final,
                        "kind": kind,
                        "initial_expected": old if more else None,
                        "before": before,
                        "after": after,
                        "times_ns": times,
                        "correct": correct,
                        "transition_ok": correct and grade(before, role, old)
                        if more
                        else None,
                    }
                )
        baseline, candidate = (rows[a] for a in ARMS)
        paired = list(zip(baseline, candidate, strict=True))
        summaries = {a: summarize(rows[a]) for a in ARMS}
        older, newer = (summaries[a] for a in ARMS)
        groups[role] = {
            "first": dict(orders),
            "synthetic_actors": len(
                {x["actor"] for r in baseline for x in r["orders"]}
            ),
            **summaries,
            "changes": {
                "independent": newer["independent"] - older["independent"],
                "independent_pp": pct(
                    newer["independent"] - older["independent"], len(paired)
                ),
                "errors": newer["errors"] - older["errors"],
                "help": newer["help"] - older["help"],
                "skipped": newer["skipped"] - older["skipped"],
                "on_topic": newer["clarifications"]["on_topic"]
                - older["clarifications"]["on_topic"],
                "both_correct": newer["both_correct"] - older["both_correct"],
            },
            "improved_ids": [
                b["id"] for a, b in paired if not a["correct"] and b["correct"]
            ],
            "regressed_ids": [
                b["id"] for a, b in paired if a["correct"] and not b["correct"]
            ],
            "median_matched_delta_ms": median(
                y - x
                for a, b in paired
                for x, y in zip(a["times_ns"], b["times_ns"], strict=True)
            )
            / 1e6,
            "details": rows,
        }
    return groups


def rehearse(base):
    base = Path(base).resolve()
    if base == HERE or not (base / "enterprise_finder.py").is_file():
        raise ValueError("AF_BASE_PYTHONPATH must point to the exported baseline")
    with process(base) as old, process(HERE) as new:
        groups = measure({"baseline": old, "candidate": new})
        hashes = {"baseline": old(None), "candidate": new(None)}
    if hashes["baseline"] != BASE_CODE:
        raise ValueError("baseline source mismatch")
    return {
        "schema": "af.synthetic.role_pairs.1",
        "mode": "synthetic",
        "baseline": BASE,
        "candidate": "working tree",
        "generation": 20,
        "loaded_search_sha256": hashes,
        "policy_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "exercises_sha256": sha256(
            Path(__file__).with_suffix(".json").read_bytes()
        ).hexdigest(),
        "timing": "local search only, cold calls included, paired by actor and final prompt",
        "policy": "one matched card, no ambiguity or open question, unique positive role-menu bigram winner",
        "unit": "unique final prompts per role, 2 mirrored runs per arm, prefix probes excluded",
        "external_model": False,
        "real_participants": 0,
        "human_time_s": None,
        "human_outcomes": None,
        "organizational_roi": None,
        "production_approved": False,
        "groups": groups,
    }


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]).resolve())
    elif len(sys.argv) == 1 and os.environ.get("AF_BASE_PYTHONPATH"):
        print(
            json.dumps(
                rehearse(os.environ["AF_BASE_PYTHONPATH"]), ensure_ascii=False, indent=2
            )
        )
    else:
        raise SystemExit(
            "Set AF_BASE_PYTHONPATH to 889af2c's scripts/next_wave directory"
        )
