"""Metamorphic development controls. Formula families, never independent users."""

import json
import random
from collections import Counter
from decimal import Decimal

from enterprise_finder import search
from enterprise_quantity_flow import resolve


def families():
    rng = random.Random(2027010120)
    costs = rng.sample(range(101, 499), 12)
    shifts = rng.sample(range(3, 57), 12)
    for draw in range(12):
        seats, cost, months, hours = (
            rng.randint(2, 9),
            costs[draw],
            rng.randint(2, 9),
            shifts[draw],
        )
        fee = seats * cost * months
        gross = fee * 106

        def amount(label, n, expression):
            return label, Decimal(n), "元", expression

        yield (
            draw,
            [
                amount(
                    "count_first",
                    fee,
                    f"实际开通{seats}个账号，每账号每月{cost}元，连续{months}个月",
                ),
                amount(
                    "rate_first",
                    fee,
                    f"实际按每月每席{cost}元结算，服务{months}个月，共{seats}席",
                ),
                amount(
                    "duration_first",
                    fee,
                    f"实际租用{months}个月，{seats}台，每台每月{cost}元",
                ),
                amount(
                    "quarter", fee, f"实际按{cost * 3}元/季租用{seats * months}个月"
                ),
                amount(
                    "mixed_rates",
                    fee + cost * hours,
                    f"实际{seats}台每台{months * cost}元，另有{hours}小时，每小时{cost}元",
                ),
                amount(
                    "per_group", fee, f"实际交付{seats * months * 10}台，每十台{cost}元"
                ),
                amount(
                    "explicit_vat",
                    gross,
                    f"实际未税支付{fee * 100}元，另付税款{fee * 6}元",
                ),
                amount(
                    "shared_fx",
                    (seats + cost) * Decimal("7.2"),
                    f"实际分笔支付{seats}和{cost}美元，统一按1美元折7.2元入账",
                ),
                amount(
                    "net",
                    fee,
                    f"实际第一笔{fee}元，第二笔付款{cost}元，另收到了退款{cost}元",
                ),
                amount(
                    "subtotal",
                    fee + cost,
                    f"首笔已付{cost}元，累计已付{fee}元，又付{cost}元",
                ),
                (
                    "labor",
                    Decimal(seats * hours * months),
                    "小时",
                    f"实际{seats}人各做{months}天，每人每天{hours}小时",
                ),
                (
                    "minute",
                    Decimal(hours) + Decimal("0.25"),
                    "小时",
                    f"实际登记{hours}小时，又补录15分钟",
                ),
            ],
        )


def run():
    rows = []
    for draw, items in families():
        for label, n, unit, expression in items:
            pending = "加班工时未入账" if unit == "小时" else "运输费用未结算"
            for variant, shift in [
                ("equal", 0),
                ("above", 1),
                ("below", -1),
                ("open", 0),
            ]:
                total = n + Decimal(shift) / 100
                question = (
                    f"项目预算{total}{unit}，{expression}，"
                    + (pending if variant == "open" else "全部结清")
                    + "。"
                )
                expected = {"equal": "equal", "open": "ambiguous"}.get(
                    variant, "different"
                )
                r = search({"_generation": 20}, question, "交付")
                observed = r["comparison"]["status"]
                stable = "stable" in r["routes"]
                proof = resolve(question)
                rows.append(
                    {
                        "family": label,
                        "draw": draw,
                        "variant": variant,
                        "expected": expected,
                        "observed": observed,
                        "stable": stable,
                        "direct": bool(proof and proof[0]["status"] == expected),
                        "query": question,
                        "correct": observed == expected
                        and stable == (expected == "equal")
                        and bool(r["guidance"]["question"])
                        == (expected == "ambiguous"),
                    }
                )
    assert len({row["query"] for row in rows}) == len(rows)
    return {
        "families": len({r["family"] for r in rows}),
        "variants": len(rows),
        "synthetic": True,
        "independent": False,
        "correct": sum(r["correct"] for r in rows),
        "direct": sum(r["direct"] for r in rows),
        "false_stable": sum(r["expected"] != "equal" and r["stable"] for r in rows),
        "failures": Counter(r["family"] for r in rows if not r["correct"]),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
