"""Fixed synthetic corpus. Cannot load customer files or specify an inference URL."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import enterprise_order as ranker
import enterprise_recall as retrieval
from enterprise_quality import Circuit
from forecast_io import ensure
from guarded import digest

# Labels describe which rule applies, not how to phrase an answer.
SCENARIOS = {
    "销售": (
        (
            "预算",
            "采购预算由财务负责确认，报价前先核算年度资金。",
            "预算由谁负责确认",
            "采购资金要先问谁",
        ),
        (
            "采购",
            "采购代表负责公告更正，必须核实采购流程。",
            "更正采购公告",
            "采购流程变动找谁",
        ),
        (
            "付款",
            "付款前先核对采购合同中的到账条件。",
            "付款有哪些合同条件",
            "采购尾款何时到账",
        ),
    ),
    "售前": (
        (
            "授权",
            "投标授权缺失时须补件并核对原件日期。",
            "投标授权缺了怎么办",
            "标书许可需要补材料吗",
        ),
        (
            "报价",
            "报价清单里的单价变更后，原报价审批失效。",
            "单价改了原报价还算吗",
            "报价改动后谁审",
        ),
        (
            "截止",
            "截止时间变更以最新公告更正为准，核实延期依据。",
            "截止延期看什么",
            "如何核对截止时间",
        ),
    ),
    "交付": (
        (
            "范围",
            "交接时核对约定范围，范围变更需独立确认。",
            "交接范围变化",
            "交付范围谁确认",
        ),
        (
            "验收",
            "验收前先核对约定成果清单并保留签收依据。",
            "验收清单",
            "客户验货要留啥",
        ),
        (
            "退回",
            "交接材料缺失时退回原经办人并要求补件。",
            "交接时缺材料",
            "移交打回来再补什么",
        ),
    ),
    "服务": (
        (
            "首响",
            "工单首响须先确认影响范围和下次反馈时间。",
            "工单首响确认什么",
            "首响后约定反馈时间",
        ),
        (
            "复验",
            "工单修复后交由另一位同事复验。",
            "工单修复谁复验",
            "修完工单找谁复测",
        ),
        (
            "关单",
            "工单经客户确认后才允许关单。",
            "客户没点头可以关单吗",
            "关工单要甲方确认吗",
        ),
    ),
}

CONTRAST = {
    "预算": "报价前采购流程需要什么资金确认",
    "采购": "采购预算未定，采购公告更正是谁负责",
    "付款": "采购预算已定如何确认合同到账条件",
    "授权": "截止前投标授权缺原件如何补件",
    "报价": "投标授权已齐单价变更报价要重审吗",
    "截止": "报价提交前核对公告延期时间",
    "范围": "验收清单已定，交接范围变更找谁确认",
    "验收": "交接范围约好后验收清单如何签收",
    "退回": "交接范围没变，材料缺失如何补件",
    "首响": "修复前工单首响需要确认什么",
    "复验": "关单之前工单修复由谁检验",
    "关单": "复验以后工单未经客户确认可以关闭吗",
}


def questions():
    for role, rows in SCENARIOS.items():
        docs = []
        for title, text, *_ in rows:
            docs.append(
                {
                    "title": title,
                    "topic": title,
                    "quote": text,
                    "advice": "",
                    "key": title,
                    "stamp": digest(text),
                    "sector": "通用",
                    "stance": "提示",
                    "role": role,
                }
            )
        for title, _, q1, q2 in rows:
            for q in [q1, q2, CONTRAST[title]]:
                yield role, docs, q, title
        yield (
            role,
            docs,
            {
                "销售": "发票抬头怎么填写",
                "售前": "数据加密标准是什么",
                "交付": "周末能入园施工吗",
                "服务": "哪些城市提供驻场支持",
            }[role],
            None,
        )


def evaluate(probe=None, *, circuit=None):
    if circuit is None:
        circuit = Circuit(deadline=12, cooldown=0.000001)
    cases = []
    for role, docs, q, expected in questions():
        hits = retrieval.search(docs, q, role)
        pack = retrieval.evidence(hits, 4096, 512)
        keys = [x["key"] for x in pack["citations"]]
        ms = 0
        result = None
        reason = None
        if len(keys) > 1:
            evidence = ranker.selected(pack, q, keys, 4096, 512)
            start = time.monotonic()
            result = ranker.order(evidence, probe, circuit=circuit)
            ms = round(1000 * (time.monotonic() - start))
            reason = result.get("reason")
        base = keys[0] if keys else None
        top = result["items"][0]["key"] if result else base
        cases.append(
            {
                "role": role,
                "query": q,
                "expected": expected,
                "candidates": keys,
                "rules": base,
                "final": top,
                "latency_ms": ms,
                "route": result["route"] if result else "single" if keys else "empty",
                "fallback": reason,
            }
        )
    return assess(cases)


def assess(cases):
    gold = list(questions())
    ensure(len(gold) == len(cases))
    reasons = []
    for (r, docs, q, e), sample in zip(gold, cases, strict=True):
        ensure((r, q, e) == (sample["role"], sample["query"], sample["expected"]))
        hits = retrieval.search(docs, q, r)
        keys = [x["key"] for x in retrieval.evidence(hits, 4096, 512)["citations"]]
        ensure(
            sample["candidates"] == keys
            and sample["rules"] == (keys[0] if keys else None)
        )
        ensure(type(sample["latency_ms"]) is int and sample["latency_ms"] >= 0)
        if len(keys) > 1:
            ensure(sample["route"] in {"review", "rules"} and sample["final"] in keys)
            ensure((sample["route"] == "review") == (sample["fallback"] is None))
        else:
            ensure(
                sample["route"] == ("single" if keys else "empty")
                and sample["latency_ms"] == 0
            )
        if sample["route"] != "review":
            ensure(sample["final"] == sample["rules"])
    attempted = [c for c in cases if len(c["candidates"]) > 1]
    reviewed = [c for c in attempted if c["route"] == "review"]
    p95 = (
        sorted(c["latency_ms"] for c in attempted)[(95 * len(attempted) - 1) // 100]
        if attempted
        else None
    )

    def score(rows, k):
        return sum(c[k] == c["expected"] and c["expected"] is not None for c in rows)

    r = score(cases, "rules")
    f = score(cases, "final")
    false = sum(c["expected"] is None and c["final"] is not None for c in cases)
    losses = sum(
        c["rules"] == c["expected"] and c["final"] != c["expected"] for c in cases
    )
    if len(reviewed) < 8:
        reasons.append("有效重排不足八次")
    if len(reviewed) != len(attempted):
        reasons.append("存在回退")
    if f <= r or losses or false:
        reasons.append("无净增益或出现错用")
    if p95 is None or p95 > 2000:
        reasons.append("未满足两秒时延要求")
    return {
        "corpus": digest(gold),
        "fallbacks": dict(Counter(x["fallback"] for x in attempted if x["fallback"])),
        "no_candidates": sum(not x["candidates"] for x in cases),
        "synthetic": True,
        "cases": cases,
        "positive": sum(c["expected"] is not None for c in cases),
        "choices": len(attempted),
        "valid": len(reviewed),
        "rules": r,
        "final": f,
        "negative_false_use": false,
        "regressions": losses,
        "p95_ms": p95,
        "hold": reasons,
        "manual_retest": not reasons,
        "auto_enable": False,
    }


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument(
        "--interactive",
        action="store_true",
        help="Use the workbench 2s timeout and 30s cooldown",
    )
    a.add_argument("--digest")
    a.add_argument("--output", type=Path, required=True)
    args = a.parse_args()
    ensure(not args.output.exists() and not args.output.is_symlink())
    probe = ranker.engine(args.digest) if args.digest else None
    report = evaluate(probe, circuit=Circuit() if args.interactive else None)
    report["mode"] = "interactive" if args.interactive else "lab"
    with args.output.open("x") as out:
        json.dump(
            {**report, "model": ranker.NAME if probe else None, "pin": args.digest},
            out,
            ensure_ascii=False,
            indent=2,
        )
    print({k: v for k, v in report.items() if k != "cases"})


if __name__ == "__main__":
    main()
