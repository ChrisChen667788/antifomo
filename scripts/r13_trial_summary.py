"""Pair actual task outcomes and separately price the two avoidable manual operations as scenarios."""

import csv
from pathlib import Path
import json

OUT = Path(__file__).resolve().parents[1] / "docs/r13"


def run():
    before, after = (
        json.loads((OUT / (mode + ".json")).read_text())
        for mode in ("baseline", "candidate")
    )

    def index(records):
        return {(t["day"], t["actor"], t["case"], t["task"]): t for t in records}

    old, new = index(before["tasks"]), index(after["tasks"])
    assert old.keys() == new.keys() and len(old) == len(before["tasks"]) == len(
        after["tasks"]
    )
    with (OUT / "paired-tasks.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "模拟日期",
                "身份",
                "项目序号",
                "任务",
                "2.126达成",
                "候选版达成",
                "2.126返回候选行",
                "新版返回候选行",
                "2.126手抄签发稿",
                "新版手抄签发稿",
            ]
        )
        for key, t in new.items():
            b = old[key]
            writer.writerow(
                [
                    *key,
                    int(b["success"]),
                    int(t["success"]),
                    b.get("returned", ""),
                    t.get("returned", ""),
                    b.get("manual_copy", ""),
                    t.get("manual_copy", ""),
                ]
            )
    found = sum(
        1
        for k, t in new.items()
        if "旧答复" in k[3] and t["success"] and not old[k]["success"]
    )
    avoided = sum(
        1
        for k, t in new.items()
        if old[k].get("manual_copy") and t.get("manual_copy") == False
    )
    scenarios = []
    # Minutes are assumptions, not inferred from machine execution time.
    for label, lookup, copy, review in [
        ("保守", 2, 1, 3),
        ("中位情景", 6, 4, 2),
        ("高摩擦旧流程", 12, 6, 2),
    ]:
        net = found * lookup + avoided * copy - len(after["cases"]) * review
        monthly_value = (
            net / len(after["cases"]) * 60 / 60 * 180
        )  # 80 eligible at 75% use, RMB 180 per hour
        scenarios.append(
            {
                "scenario": label,
                "assumed_minutes_per_recovered_lookup": lookup,
                "assumed_minutes_per_copy": copy,
                "incremental_review_minutes_per_used_deal": review,
                "pilot_net_minutes": net,
                "net_minutes_per_used_deal": net / len(after["cases"]),
                "monthly_capacity_value_rmb": monthly_value,
                "monthly_net_capacity_rmb": monthly_value - 1800,
                "net_capacity_roi": (monthly_value - 1800) / 1800,
            }
        )
    report = {
        "observations": {
            "paired_tasks": len(new),
            "cases": len(after["cases"]),
            "baseline_success": sum(x["success"] for x in old.values()),
            "candidate_success": sum(x["success"] for x in new.values()),
            "recovered_lookups": found,
            "avoided_manual_copies": avoided,
        },
        "assumptions": {
            "eligible_deals_per_month": 80,
            "fraction_used": 0.75,
            "loaded_hourly_rate_rmb": 180,
            "incremental_monthly_cost_rmb": 1800,
            "break_even_minutes_per_used_deal": 10,
        },
        "scenarios": scenarios,
        "actual_labour_cost": None,
        "actual_cash_roi": None,
    }
    (OUT / "scenario-economics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    run()
