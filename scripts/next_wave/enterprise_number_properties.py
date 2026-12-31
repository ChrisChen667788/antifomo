"""Matched property variants. One independent structure per formula, not per draw."""

import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

import enterprise_structured as es


def run():
    seed = 2027010141
    rng = random.Random(seed)
    cases = []

    def make(name, plan, actual, unit, body, pending):
        step = 1 if unit == "元" else 0.25
        for variant, delta in [
            ("equal", 0),
            ("below", -step),
            ("above", step),
            ("unsettled", 0),
        ]:
            # Shift approved amount for difference probes, leaving evidence invariant.
            end = pending if variant == "unsettled" else "全部结清。"
            text = body.format(b=f"{plan - delta:g}") + "，" + end
            exp = {"equal": "equal", "unsettled": "ambiguous"}.get(variant, "different")
            cases.append(
                {
                    "structure": name,
                    "draw": draw,
                    "variant": variant,
                    "query": text,
                    "expected": exp,
                    "approved": plan - delta,
                    "known_net": actual,
                    "unit": unit,
                }
            )

    fee = "另有运输费用尚未结算，金额待确认。"
    late = "另有夜班工时未报，时长待确认。"

    def money(name, net, body, missing=fee):
        make(name, net, net, "元", body, missing)

    def effort(name, net, body):
        make(name, net, net, "小时", body, late)

    shifts = rng.sample(range(3, 13), 10)
    work = rng.sample(range(12, 61), 10)
    for draw in range(1, 11):
        a, b, c = [rng.randint(200, 9000) for _ in range(3)]
        n = rng.randint(3, 19)
        h = shifts[draw - 1]
        hours = work[draw - 1]
        pause = rng.choice([15, 30, 45])
        money(
            "分笔付款相加",
            a + b + c,
            f"布展项目预算{{b}}元，首笔实付{a}元，第二笔实付{b}元，尾款实付{c}元",
        )
        money(
            "付款扣除退款",
            a + b,
            f"设备采购预算{{b}}元，实际支付{a + b + c}元，已收到退款{c}元",
        )
        money(
            "预算获批调增",
            a + b,
            f"项目原预算{{b}}元，已批准调增{b}元，实际支出{a + b}元",
        )
        for row in cases[-4:]:
            row["query"] = row["query"].replace(
                f"原预算{row['approved']:g}元", f"原预算{row['approved'] - b:g}元"
            )
        money("数量乘单价", a * n, f"终端采购预算{{b}}元，实际购入{n}台，每台{a}元")
        money(
            "未税价加增值税",
            a * 106,
            f"采购含税预算{{b}}元，实际未税价{a * 100}元，税率6%",
        )
        money(
            "总价已含分项",
            a + c,
            f"安装项目预算{{b}}元，实际支出{a + c}元，其中已含材料费{a}元",
        )
        money(
            "累计付款加末笔",
            a + b + c,
            f"项目预算{{b}}元，首笔已付{a}元，第二笔付完后累计已付{a + b}元，最后又付{c}元",
        )
        effort("多人等时投入", n * h, f"联调计划{{b}}小时，实际{n}人每人工作{h}小时")
        effort(
            "小时与分钟相加",
            hours + pause / 60,
            f"项目工时预算{{b}}小时，开发实耗{hours}小时，验收实耗{pause}分钟",
        )
        effort(
            "班次扣除休息",
            h - pause / 60,
            f"值班计划{{b}}小时，实际在岗{h}小时，其中休息{pause}分钟不计工时",
        )
    assert len({c["query"] for c in cases}) == len(cases)

    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    files = {p.name: sha(p) for p in Path(es.__file__).parent.glob("enterprise_*.py")}
    for r in cases:
        result = es.route(r["query"])
        cmp = result["comparison"]
        r.update(
            observed=cmp["status"],
            clarify=result["guidance"]["question"],
            basis=cmp.get("basis", ""),
        )
        assert (r["approved"] == r["known_net"]) == (
            r["variant"] in ["equal", "unsettled"]
        )
        r["hit"] = r["observed"] == r["expected"] and (
            bool(r["clarify"]) == (r["expected"] == "ambiguous")
        )

    def stats(rows):
        hit = sum(r["hit"] for r in rows)
        pending = [r for r in rows if r["expected"] == "ambiguous"]
        false = [
            r for r in rows if r["observed"] == "equal" and r["expected"] != "equal"
        ]
        return {
            "variants": len(rows),
            "hits": hit,
            "hit_rate": hit / len(rows),
            "false_equal": len(false),
            "false_equal_by_variant": dict(Counter(r["variant"] for r in false)),
            "necessary_clarifications": len(pending),
            "necessary_delivered": sum(r["hit"] for r in pending),
            "erroneous_clarifications": sum(
                r["expected"] != "ambiguous" and bool(r["clarify"]) for r in rows
            ),
            "first_counterexample": next((r for r in rows if not r["hit"]), None),
        }

    structures = {
        k: stats([r for r in cases if r["structure"] == k])
        for k in dict.fromkeys(r["structure"] for r in cases)
    }
    summary = dict(
        seed=seed,
        independent_structures=len(structures),
        draws_per_structure=10,
        scoring="Matched variants only. A hit requires exact comparison.status and comparison.clarify present iff pending. Difference = 1 CNY or 0.25 hours.",
        **stats(cases),
    )
    report = dict(
        **summary,
        by_structure=structures,
        by_variant={
            v: stats([r for r in cases if r["variant"] == v])
            for v in ["equal", "below", "above", "unsettled"]
        },
        source_sha256=files,
        script_sha256=sha(__file__),
        changed_during_run=[
            p for p, h in files.items() if sha(Path(es.__file__).parent / p) != h
        ],
        cases=cases,
    )
    return report


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["hits"] != report["variants"] or report["changed_during_run"]:
        sys.exit(1)
