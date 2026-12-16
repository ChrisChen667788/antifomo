"""Summarize the repeated measurements without counting repeated cases as new users."""

import argparse
import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def ranked(row, mode):
    if mode == "plugin":
        return row["assisted"]["ranked"]
    if mode == "agreement":
        top = row["local"]["ids"][:1]
        return top if top == row["assisted"]["ranked"][:1] else []
    return row[mode]["ids"]


def count(rows, mode):
    positive = [r for r in rows if r["expected"] != "-"]
    negative = [r for r in rows if r["expected"] == "-"]
    return {
        "n": len(positive),
        "no_match_expected": len(negative),
        "first": sum(r["expected"] in ranked(r, mode)[:1] for r in positive),
        "first3": sum(r["expected"] in ranked(r, mode)[:3] for r in positive),
        "incorrect_first": sum(
            bool(ranked(r, mode)) and ranked(r, mode)[0] != r["expected"]
            for r in positive
        ),
        "empty_positive": sum(not ranked(r, mode) for r in positive),
        "irrelevant_suggestions": sum(bool(ranked(r, mode)) for r in negative),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    raw = json.loads((folder / "paired.json").read_text())
    question_file = ROOT / "docs/r14/questions.json"
    assert raw["book_sha256"] == sha256(question_file.read_bytes()).hexdigest()
    book = json.loads(question_file.read_text())
    groups = {
        "全部": lambda row: True,
        "新人问法含跨岗": lambda row: row["kind"] in ("口语", "跨岗"),
    }
    for field, keys in [
        ("role", book["questions"]),
        ("kind", ["原词", "口语", "跨岗", "无对应"]),
    ]:
        for key in keys:
            groups[key] = lambda row, f=field, k=key: row[f] == k
    modes = ["none", "local", "plugin", "assisted", "agreement"]
    rounds = raw["rounds"]
    all_rows = [r for run in rounds for r in run["results"]]
    input_rows = [
        (role, *question)
        for role, questions in book["questions"].items()
        for question in questions
    ]
    for run in rounds:
        assert sorted(input_rows) == sorted(
            (r["role"], r["kind"], r["expected"], r["query"]) for r in run["results"]
        )
        assert run["rules_identical"] == len(input_rows)
        assert run["shared_without_card_body"] == 3 * len(input_rows)
        assert run["stale_projection_removed_locally"]
        assert not any(r["none"]["ids"] for r in run["results"])
    report = {
        "rounds": len(rounds),
        "distinct_questions": len(input_rows),
        "assessments": 3 * len(all_rows),
        "same_rules_by_question": sum(r["rules_identical"] for r in rounds),
        "retry_with_private_context": sum(
            r.get("private_on_retry", False) for r in all_rows
        ),
        "retry_total": sum("private_on_retry" in r for r in all_rows),
        "plugin_response_with_candidates": sum(
            bool(r["assisted"]["ranked"]) for r in all_rows
        ),
        "diagnosis_ms_median": {
            m: round(median(r[m]["ms"] for r in all_rows), 2)
            for m in modes
            if m in all_rows[0]
        },
        "scores_by_group": {},
        "checks": [],
    }
    for key, keep in groups.items():
        report["scores_by_group"][key] = {
            m: [count([r for r in run["results"] if keep(r)], m) for run in rounds]
            for m in modes
        }
    with (folder / "by-question.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "提问岗",
                "题型",
                "问题",
                "预期",
                "本地首位正确轮数",
                "辅助首位正确轮数",
                "本地逐轮首位",
                "插件逐轮首位",
                "辅助逐轮首位",
                "辅助逐轮前三",
            ]
        )
        for role, kind, expected, query in input_rows:
            rows = [r for r in all_rows if r["query"] == query]
            assert len(rows) == len(rounds)
            firsts = {
                mode: [next(iter(ranked(r, mode)), "空") for r in rows]
                for mode in ["local", "plugin", "assisted"]
            }
            correct = [
                firsts[m].count(expected) if expected != "-" else ""
                for m in ("local", "assisted")
            ]
            writer.writerow(
                [
                    role,
                    kind,
                    query,
                    expected,
                    *correct,
                    *[" / ".join(values) for values in firsts.values()],
                    " / ".join(
                        " ".join(ranked(r, "assisted")[:3]) or "空" for r in rows
                    ),
                ]
            )
    for run in rounds:
        changes = Counter()
        for row in run["results"]:
            if row["expected"] == "-":
                continue
            before, after = (
                row["expected"] in ranked(row, m)[:1] for m in ["local", "assisted"]
            )
            changes[
                {
                    (True, True): "both",
                    (True, False): "lost",
                    (False, True): "gained",
                    (False, False): "neither",
                }[before, after]
            ] += 1
        report["checks"].append(dict(changes))
    (folder / "score.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(report["checks"])
    for group, results in report["scores_by_group"].items():
        print(
            group,
            {
                m: [s["first"] for s in values]
                for m, values in results.items()
                if m != "none"
            },
        )


if __name__ == "__main__":
    main()
