"""A small, inspectable regression set for the local change-review vocabulary."""

import json
from collections import Counter
from pathlib import Path

from enterprise_variance import CAUSES, intent

CASES = {
    "范围蔓延": "scope",
    "重复返工": "rework",
    "估算偏差": "estimate",
    "资产复用": "reuse",
    "外部依赖": "dependency",
    "符合预算": "stable",
    "客户又说要免费多做一家店": "scope",
    "谁漏算了启动工时": "estimate",
    "接口联调为什么总等客户": "dependency",
    "脚本省工能否复用": "reuse",
    "改了又改还能验吗": "rework",
    "这个月和上次持平": "stable",
    "scope creep AND rework": "scope rework",
    "No rework, only extra work": "scope",
    "不是第三方而是少算工时": "estimate",
    "不看工时，只看上游和缺陷": "dependency rework",
    "exclude free work; vendor blocked": "dependency",
    "saved time by automation": "reuse",
    "why are we on budget": "stable",
    "Out-of-scope 的 automation": "scope reuse",
    "underestimated? vendor?": "estimate dependency",
    "vendor rework 和模板": "dependency rework reuse",
    "unblocked": "",
    "hoursly": "",
    "不要追加": "",
    "与返工无关": "",
    "not on budget": "",
    "发票是否开好": "",
    "查联系人电话": "",
    "reusable assets": "",
    "未达预期，谁来处理": "",
    "什么时候能回款": "",
    # Known vocabulary gaps. Keep them visible when tuning aliases.
    "how much labor was missed": "estimate",
    "赠菜单的改造谁买单": "scope",
    "整改返修费用": "rework",
    "waiting on the client": "dependency",
}


def score(search, cases):
    counts = Counter()
    missed = []
    for q, answer in cases.items():
        correct = set(answer.split())
        actual = search(q)
        counts.update(
            exact=int(correct == actual),
            wrong_labels=len(actual - correct),
            missed_labels=len(correct - actual),
            abstained=int(not actual),
            correct_abstain=int(not actual and not correct),
        )
        if correct != actual:
            missed.append(
                {"q": q, "expected": sorted(correct), "observed": sorted(actual)}
            )
    return {**counts, "errors": missed}


def compare(cases):
    return {
        "n": len(cases),
        "synthetic": True,
        "literal": score(lambda q: {k for k, v in CAUSES.items() if v[0] in q}, cases),
        "local": score(intent, cases),
    }


def trial():
    independent = json.loads(
        Path(__file__).with_name("enterprise_variance_questions.json").read_text()
    )
    assert not set(CASES).intersection(independent)
    holdout = json.loads(
        Path(__file__).with_name("enterprise_variance_holdout.json").read_text()
    )
    assert not (CASES.keys() | independent.keys()).intersection(holdout)
    probe = json.loads(
        Path(__file__).with_name("enterprise_variance_probe.json").read_text()
    )
    assert not (CASES.keys() | independent.keys() | holdout.keys()).intersection(probe)
    return {
        "probe": compare(probe),
        **compare(CASES),
        "challenge": compare(independent),
        "holdout": compare(holdout),
    }


if __name__ == "__main__":
    print(json.dumps(trial(), ensure_ascii=False, indent=2))
