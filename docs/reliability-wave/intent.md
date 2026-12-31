# 先确认用户在问什么

“等待客户回复”可能是页面状态，也可能是部署受阻的原因。若用户要求改按钮文字，系统不据此查找项目经验。若同一句还提到现场验收没通过，保留验收这部分。报表本身也可能是交付物，估算迁移工时或处理报表算错仍可查找经验。

[任务对象识别](../../scripts/next_wave/enterprise_intent_context.py)先用原有校验检查完整提问，再按标点和转折分句，保留引号内的标点和数值分隔符。界面、查表填报、术语释义、同名词和明确排除的事项分别处理。把原合同已经包含某项工作和询问是否包含区分开，避免将前者当成新增请求。

调用 `interpret(raw)` 得到三个字段。仅 `kind` 和固定说明 `reason` 可展示。`focus` 可能含原始业务信息，仅在本次调用内用于处理，不应写入响应、日志或经验库。空字符串表示跳过检索。没有明确排除内容时，`uncertain` 保留原问题，供后续识别项目术语或澄清。混合提问中只保留识别出的业务分句。

## 单独验证这一步的作用

只用原有 14 份共 820 道合成开发题，固定旧版 `enterprise_reasoning.route`，不启用模型。基线直接输入原文，对照组先取 `focus`，为空则返回空标签集。每题预测标签集合须与目标集合完全相同。

| 观察项 | 原规则 | 前置任务对象识别 |
|---|---:|---:|
| 整题命中 | 751 / 820 | 766 / 820 |
| 业务题整题命中 | 540 / 592 | 540 / 592 |
| 无关题误引 | 17 / 228 | 2 / 228 |
| 业务题被提前拦截 | 0 / 592 | 0 / 592 |

原先命中的题没有回退。剩余两次误引分别涉及未计完的工时、计划和实际上线门店数。这里只检验任务对象识别的增量，未计入后续分类和金额比较的调整。开发题参与过规则修改，结果无法衡量陌生问题或真实团队上的准确率。缺少标点、跨句指代、只有项目内部称谓的混合提问仍可能遗漏或误保留分句。

## 首轮 180 道合成题转入开发集后的检查

首轮的 8 次误引涉及查询已有审批号、按台账筛选、下载预估报表、解释名词和明确否定。现在先判断任务是否仅为查看已有记录，再判断报表开发、缺陷修复或追加工作。混合提问中保留分次排期、登记实耗和核算范围，避免仅对剩下的一段数字做比较。

这一轮仅统计前置识别本身。在 120 道业务题中，97 道保留识别出的业务内容，23 道以待澄清状态保留原问题，没有业务题被整个拦截。60 道无关题有 36 道直接排除，另 24 道仍经过后续判断。该组参与规则修改，不能作为新的独立盲测。结算金额和人数是否符合计划由下游另行判断。

## 第二轮销售与服务对照

两份各 60 道题已转入开发集。每份的第 46 至 60 题依次检查字段、报表与术语。控件文字、历史聚合和术语释义优先按提问用途识别。跨分句仅在前后对象有关时合并，例如报表上的项目计数。实际返工、未结费用和原始金额仍可单独保留。

两份合计 10 道界面题、10 道报表题、10 道定义题均归入预期类别。其余 90 道业务题没有被整题排除。这里未检验后续原因分类是否全部正确。

## 复测

在仓库根目录运行[单元测试](../../scripts/next_wave/test_enterprise_intent_context.py)和下方开发集对照。脚本只打印汇总。

```sh
export WECHAT_AGENT_AUTO_START=false PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave:.
backend/.venv311/bin/python -m pytest -q scripts/next_wave/test_enterprise_intent_context.py
backend/.venv311/bin/python - <<'PY'
from pathlib import Path
from enterprise_intent_context import interpret
from enterprise_reasoning import route
from enterprise_semantic_trial import data

folder = Path("scripts/next_wave")
rows = []
for group in ("variance", "finder", "semantic", "unseen", "final"):
    for part in ("questions", "probe", "holdout", "sales", "service", "challenge"):
        path = folder / f"enterprise_{group}_{part}.json"
        if path.exists():
            rows.extend(data(path).items())
assert len(rows) == len(dict(rows)) == 820
for prepare in (lambda q: q, lambda q: interpret(q)["focus"]):
    exact = business = false_referrals = blocked = 0
    for question, labels in rows:
        expected = set(labels.split())
        text = prepare(question)
        actual = set(route(text)["routes"]) if text else set()
        exact += actual == expected
        business += bool(expected) and actual == expected
        false_referrals += not expected and bool(actual)
        blocked += bool(expected) and not text
    print(exact, business, false_referrals, blocked)

from collections import Counter
first = Counter()
for part in ("sales", "service", "challenge"):
    for question, labels in data(folder / f"enterprise_reliable_{part}.json").items():
        result = interpret(question)
        first[bool(labels), bool(result["focus"]), result["kind"]] += 1
print(first)
PY
```
