"""Recompute the public procurement cost comparison without exposing records."""

from decimal import Decimal
from functools import lru_cache

from forecast_io import ensure
from radar_quality import STAGES, evaluate, notices

PERIOD = "观测日期"
SECONDS = "每条复核秒数"
RATE = "人力单价（元/小时）"
COST = "采集成本（分/条）"
ALL = "全部历史日期"


@lru_cache(maxsize=1)
def cohort():
    # Never accept locations, authorizations, or a URL from the browser.
    return tuple({k: row[k] for k in ("day", "verdict", *STAGES)} for row in notices())


def days():
    return [ALL, *sorted({r["day"] for r in cohort()})]


def run(inputs):
    ensure(type(inputs) is dict and set(inputs) == {PERIOD, SECONDS, RATE, COST})
    ensure(inputs[PERIOD] in days())
    for k, upper in ((SECONDS, 86400), (RATE, 100000), (COST, 1000000)):
        ensure(type(inputs[k]) is int and 0 <= inputs[k] <= upper)
    rows = [r for r in cohort() if inputs[PERIOD] == ALL or r["day"] == inputs[PERIOD]]
    scores = {
        stage: evaluate(rows, stage, inputs[SECONDS], inputs[RATE] * 100, inputs[COST])
        for stage in STAGES
    }
    before, after = scores["first"], scores["first_and_rescue"]
    diff = after["tp"] - before["tp"]
    extra = after["selected"] - before["selected"]
    extra_cost = Decimal(extra * inputs[SECONDS] * inputs[RATE]) / 3600
    extra_time = Decimal(extra * inputs[SECONDS]) / 60
    impact = (
        f"每新增一条有效线索约需 {extra_cost / diff:.2f} 元复核成本。"
        if diff > 0
        else "此样本补筛没有增加已确认线索。"
    )
    return {
        "headline": f"补筛多找到 {diff} 条有效线索，预计多用 {extra_time:.1f} 分钟",
        "columns": ["策略", "待看", "命中", "误报", "漏报", "估算成本（元）"],
        "rows": [
            [name, s["selected"], s["tp"], s["fp"], s["fn"], s["estimated_cny"]]
            for name, s in (
                ("首筛", before),
                ("含补筛", after),
                ("优先复核", scores["priority"]),
            )
        ],
        "notes": [
            f"历史公告 {len(rows)} 条，{before['excluded']} 条未进入有效性判定。待看量包含选中但未判定的公告。",
            f"补筛多看 {extra} 条。" + impact,
            "优先复核使用同批公告的历史二次判定，不能据此估算新样本准确率。",
            "工时与单价为假设，公告时效、签约和回款需另行核实。",
        ],
    }


def tasks():
    return {
        "historical": {
            "title": "历史商机成本对照",
            "summary": "用仓库内已脱敏的历史公告回执，对照首筛和补筛的漏报及人工代价。",
            "options": {PERIOD: days()},
            "sample": {PERIOD: ALL, SECONDS: 90, RATE: 120, COST: 20},
            "execute": run,
        }
    }
