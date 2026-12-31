"""Fixed counterbalanced risk prompts for the optional loopback model, never customer data."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import monotonic

import enterprise_order as order
import enterprise_signals as signals
from enterprise_quality import Circuit, review_output
from forecast_io import ensure
from guarded import digest

QUESTIONS = (
    ("timing", "还能赶得上这季吗"),
    ("timing", "Did the close date slip?"),
    ("proof", "依据还在有效期吗"),
    ("proof", "Is the evidence still valid?"),
    ("pilot", "售前应该补什么"),
    ("pilot", "Did technical validation pass?"),
    ("buyer", "这笔业务谁拍板"),
    ("buyer", "Who is the buyer?"),
    ("variance", "为什么高估了"),
    ("variance", "What caused the variance?"),
    ("confidence", "八成把握靠谱吗"),
    ("confidence", "What justifies this probability?"),
    (None, "未确认的利润是多少"),
    (None, "What is our margin?"),
)


def trial(probe=None, *, seconds=2):
    circuit = Circuit(deadline=seconds)
    names = list(signals.TOPICS)
    results = []
    for i, (key, question) in enumerate(QUESTIONS):
        target = key or names[0]
        others = [x for x in names if x != target]
        offset = (i * 2) % len(others)
        sample = (others + others)[offset : offset + 3]
        sample.insert((i // 2 + i) % 4, target)
        cards = {
            "stamp": digest(sample),
            "items": [{"key": x, "quote": signals.TOPICS[x][2]} for x in sample],
        }
        cmd = {"action": "question", "stamp": cards["stamp"], "question": question}
        result = signals.query(cards, cmd)
        row = {
            "question": question,
            "expected": key,
            "rule": next((x["key"] for x in result["items"]), None),
        }
        if key is not None:
            ensure(row["rule"] in sample)
            pair = signals.pack_pair(cards, sample, row["rule"], 3000)
            choices = []

            def observe(pack, result_list=choices):
                resp = probe(pack)
                ranking = review_output(resp, pack)
                ensure(len(ranking) == len(pack["citations"]))
                result_list.append(ranking[0]["key"])
                return resp

            started = monotonic()
            answer = signals.compare(pair, observe if probe else None, circuit)
            row.update(
                ms=round((monotonic() - started) * 1000),
                route=answer["route"],
                reason=answer.get("reason"),
                choices=choices.copy(),
                order=sample,
            )
        results.append(row)
    attempted = [r for r in results if r["expected"]]
    valid = [
        r for r in attempted if len(r["choices"]) == 2 and r["reason"] != "timeout"
    ]
    stable = [
        r
        for r in valid
        if r["choices"][0] == r["choices"][1] and r["route"] == "review"
    ]
    correct = sum(r["choices"][0] == r["expected"] for r in stable)
    return {
        "fixture": digest(QUESTIONS),
        "synthetic": True,
        "rule_hits": sum(r["expected"] == r["rule"] for r in attempted),
        "abstained": sum(not r["rule"] for r in results if r["expected"] is None),
        "eligible": len(attempted),
        "valid_pairs": len(valid),
        "inconsistent": sum(r["choices"][0] != r["choices"][1] for r in valid),
        "matched": correct,
        "consistent_wrong": len(stable) - correct,
        "fallback": dict(Counter(r["reason"] for r in attempted if r["reason"])),
        "max_wait_ms": max(r["ms"] for r in attempted),
        "deadline_seconds": seconds,
        "auto_enabled": False,
        "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=2)
    args = parser.parse_args()
    model = order.configured() if args.local else None
    ensure(not args.local or model)
    data = trial(model, seconds=args.seconds)
    data["engine"] = order.NAME if model else "rules"
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(
        json.dumps({k: v for k, v in data.items() if k != "cases"}, ensure_ascii=False)
    )
