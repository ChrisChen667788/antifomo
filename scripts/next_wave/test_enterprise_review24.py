"""Public acceptance contracts for review and local-only calculation."""

import json
import subprocess
from pathlib import Path

import pytest
from enterprise_finder import search
from enterprise_review24 import apply_purpose, handoff, proof, purpose
from enterprise_stage24 import MARGIN, STAGES, learn, mask, rank, split, summaries, tail


def guided(text, role="交付"):
    return search({"_generation": 20}, text, role)


def boundary(text, kind):
    result = guided(text)
    assert result["guidance"]["kind"] == kind
    assert not result["routes"] and result["comparison"]["status"] == "absent"
    assert (
        not result["operations"]
        and not result.get("handoff")
        and not result.get("proof")
    )


def test_2400_edit():
    """编辑与业务拆分｜编辑页修改记录不会启动项目交接"""
    boundary("工单的编辑页把来电渠道改成热线电话。", "field")


def test_2401_quoted():
    """引用保护｜字段名包含项目动作时，仍只识别表单操作"""
    boundary("把表单中“客户要求返工”的字段设为必填。", "field")


def test_2402_format():
    """展示配置｜冻结列和字段样式操作不触发锁单或履约"""
    boundary("冻结详情页的签收日期字段。", "field")


def test_2403_path():
    """入口定位｜询问菜单位置不给出项目处置建议"""
    boundary("从哪个菜单点开工单复验设置？", "field")


def test_2404_chart():
    """图表意图｜提取分布图和趋势报表请求，排除经营判断"""
    boundary("请导出返工率趋势图。", "report")


def test_2405_group():
    """分组汇总｜用户索取分组数量时保留报表意图"""
    boundary("上月的发货数量按区域分组。", "report")


def test_2406_contrast():
    """环节辨析｜识别对两个履约术语的比较解释"""
    boundary("送达和签收有何区别？", "definition")


def test_2407_glossary():
    """术语说明｜面向新人解释专业词语时不查询实际账款"""
    boundary("请用一句话解释回款。", "definition")


def test_2408_live():
    """混合提问保护｜界面线索和真实待办同时出现时保留项目任务"""
    assert purpose("表单怎么改成只读？另外请估算实施工时。") is None
    assert (
        "scope" in guided("报表在哪里看？另外客户要求合同外免费加一个接口。")["routes"]
    )


def test_2409_override():
    """否定与人工优先｜拒绝被否定的界面意图，避免覆盖人工分类"""
    assert purpose("不要把工单编辑页改成完成状态。") is None
    result = {"routes": {"reuse": "reviewed"}}
    assert apply_purpose("导出复用率明细", result) is result


def test_2410_proof_gate():
    """出库复核｜按实际发出环节提示核对运输交接凭证"""
    row = guided(
        "订单要求交付55台，仓库发货55台，物流送达54台。实际发货数量跟订单一致吗？"
    )
    assert row["proof"]["stage"] == "shipped" and "承运" in row["proof"]["check"]


def test_2411_pending_acceptance():
    """验收缺证｜不使用签收数量替代验收，提示复验凭证"""
    row = guided(
        "订单要求交付55台，库房发货55台，物流送达54台，客户签收51台。实际验收数量跟订单一致吗？"
    )
    assert row["proof"]["blocked"] and "验收" in row["proof"]["title"]
    assert "55" not in json.dumps(row["proof"], ensure_ascii=False)


def test_2412_declined():
    """拒签核查｜签收复核拆出拒签和部分签收"""
    assert "拒签" in proof("signed", "", "different")["check"]


def test_2413_bank():
    """待核流水｜入账待确认时阻止直接使用预约资料"""
    r = proof("receipt", "bank", "ambiguous")
    assert r["blocked"] and "银行" in r["check"] and "待确认" in r["check"]


def test_2414_count():
    """盘点时点｜分别说明账面和实盘的核对口径"""
    check = proof("stock", "", "equal")["check"]
    assert all(word in check for word in ("时点", "实盘", "账面"))


def test_2415_dispatch():
    """派工与办结｜提示排除未完成任务和重复单号"""
    check = proof("service", "", "different")["check"]
    assert "去重" in check and "取消" in check


def test_2416_missing_share():
    """分摊补证｜批次缺少拆分时优先索取分区明细"""
    check = proof("service", "allocation", "ambiguous")
    assert "分区" in check["check"] and check["blocked"]


def test_2417_no_basis():
    """多环节冲突｜缺少指定阶段时先索取口径，不猜凭证"""
    assert proof("", "checkpoint", "ambiguous")["stage"] == ""
    assert proof("", "unknown", "absent") is None


def test_2418_conversion():
    """物料换算｜物料不一致时禁止按同类物品直接相加"""
    assert "换算" in proof("delivered", "material", "ambiguous")["check"]


def test_2419_effective():
    """变更生效性｜先确认条款状态再核量"""
    row = proof("shipped", "pending", "ambiguous")
    assert "生效" in row["check"] and row["blocked"]


def tasks(*rows, role="销售", labels=("estimate",)):
    return handoff(dict.fromkeys(labels, "event"), rows, role)


def test_2420_priority():
    """交接顺序｜先解除缺项再评估新增范围和工时"""
    result = tasks(labels=["estimate", "scope", "dependency"])
    assert [r["cause"] for r in result] == ["dependency", "scope", "estimate"]


def test_2421_owner():
    """本岗核对｜把本岗位待处理工作与转交事项分开"""
    assert (
        tasks({"label": "estimate", "status": "active", "owner": "销售"})[0]["mode"]
        == "本岗"
    )


def test_2422_recipient():
    """转交接手方｜标出改派后的经办岗位和发生位置"""
    row = tasks(
        {
            "label": "estimate",
            "owner": "售前",
            "status": "transferred",
            "part": 4,
            "origin": 2,
        }
    )[0]
    assert (
        row["mode"] == "需协同"
        and row["moved"]
        and (row["part"], row["origin"]) == (4, 2)
    )


def test_2423_external():
    """外部跟进｜将外部提供的条件与本岗待办隔开"""
    row = tasks(
        {"label": "dependency", "owner": "外部", "status": "external"},
        labels=["dependency"],
    )[0]
    assert row["mode"] == "跟进外部"


def test_2424_condition():
    """条件类型｜按权限、材料、决策和数据给出不同补件建议"""
    results = [
        tasks(
            {"label": "dependency", "status": "waiting", "condition": k},
            labels=["dependency"],
        )[0]
        for k in ["access", "material", "decision", "data"]
    ]
    assert len({r["action"] for r in results}) == 4


def test_2425_parallel():
    """并行岗位｜同标签下独立负责的两个岗位都保留"""
    rows = [
        {"label": "estimate", "owner": o, "status": "active"} for o in ("交付", "售前")
    ]
    assert len(tasks(*rows)) == 2


def test_2426_closed():
    """已完成退出｜关闭的分支不重返待办清单"""
    state = [
        {"label": "estimate", "owner": "销售", "status": "closed"},
        {"label": "estimate", "owner": "服务", "status": "active"},
    ]
    assert [d["owner"] for d in tasks(*state)] == ["服务"]


def test_2427_unassigned():
    """缺失责任人｜责任归属未确定时标成待认领，避免擅自派发"""
    assert tasks(role="售前")[0]["mode"] == "待认领"
    assert not handoff({"reuse": "selected"}, [], "交付")


def test_2428_escape():
    """最小化输出｜阻止经办人姓名、备注、异常分句号进入响应"""
    fake = {
        "label": "estimate",
        "owner": "甲方某经理",
        "status": "active",
        "part": 999,
        "origin": -1,
        "note": "附件详情",
    }
    out = tasks(fake)
    assert out[0]["part"] == out[0]["origin"] == 0
    assert all(x not in str(out) for x in ["甲方某经理", "附件详情"])


def test_2429_duplicate():
    """重复事项合并｜相同来源与责任的待办只呈现一次"""
    row = {"label": "estimate", "owner": "交付", "status": "active", "part": 4}
    assert len(tasks(row, row)) == 1


_SCRIPT = """
import {readFileSync} from 'node:fs'
const mod=await import('data:text/javascript;base64,'+readFileSync(process.argv[1]).toString('base64'))
console.log(JSON.stringify(mod.verifyEntries(...JSON.parse(process.argv[2]))))
"""


def calculate(goal, *rows, step="signed", checked=True):
    input_rows = [
        {"ref": ref, "kind": kind, "amount": n, "stage": stage[0] if stage else step}
        for ref, kind, n, *stage in rows
    ]
    args = json.dumps([step, goal, input_rows, checked])
    return json.loads(
        subprocess.check_output(
            [
                "node",
                "--input-type=module",
                "-e",
                _SCRIPT,
                str(Path(__file__).with_name("enterprise_finder.js")),
                args,
            ],
            text=True,
        )
    )


def test_2430_precision():
    """本地分币复算｜避免小数相加产生虚假尾差"""
    row = calculate(
        "0.30", ("A", "credit", "0.10"), ("B", "credit", "0.20"), step="receipt"
    )
    assert row["direction"] == "一致" and row["delta"] == "0"


def test_2431_stock():
    """多库合并复算｜支持大于浮点安全整数的实盘差额"""
    result = calculate(
        "9007199254740993",
        ("A", "credit", "9007199254740992"),
        ("B", "credit", "5"),
        step="stock",
    )
    assert result["direction"] == "多" and result["delta"] == "4"


def test_2432_duplicates():
    """凭证去重｜全角、大小写和空格变化不能绕过同号检测"""
    assert (
        "重复"
        in calculate("4", (" ａ１", "credit", "2"), ("A1", "credit", "2"))["error"]
    )


def test_2433_double():
    """撤销扣减｜已确认服务扣除重复计入的处理量"""
    data = calculate("7", ("X", "credit", "8"), ("Z", "debit", "2"), step="service")
    assert data["removed"] == "2" and data["direction"] == "少" and data["net"] == "6"


def test_2434_overshoot():
    """冲正下限｜不把负净额解释成新增欠付"""
    assert "扣减" in calculate("1", ("A", "credit", "1"), ("B", "debit", "3"))["error"]


def test_2435_pending():
    """待核凭证｜一行不明确即中止整组复算"""
    assert (
        "未核实" in calculate("5", ("A", "credit", "5"), ("B", "pending", ""))["error"]
    )


def test_2436_empty():
    """零值辨析｜空白实际值不能推断为明确的零"""
    assert "error" in calculate("0", ("Z", "credit", ""))
    assert calculate("0", ("Z", "credit", "0"))["net"] == "0"


def test_2437_bin():
    """跨环节阻断｜发货行不能并入签收复算"""
    assert "环节" in calculate("9", ("A", "credit", "9", "shipped"))["error"]


def test_2438_scope():
    """人工确认范围｜只有确认相同对象、时段且明细完整才能复算"""
    assert "核对范围" in calculate("8", ("A", "credit", "8"), checked=False)["error"]


def test_2439_unit():
    """输入精度约束｜拒绝分数工单与三位小数金额"""
    assert "error" in calculate("1.5", ("A", "credit", "1.5"), step="service")
    assert "error" in calculate("2", ("A", "credit", "1.234"), step="receipt")


def test_2440_mask():
    """业务数字脱敏｜模型特征不把项目编号与金额大小当作分类依据"""
    assert mask("AC-188收到９０.５０元") == mask("AB-777收到100元")


def test_2441_focus():
    """提问焦点｜定位多阶段描述末尾明确指定的核对目标"""
    assert tail("签收了六十台。只核对验收，是否符合约定？").startswith("验收")


def trainset():
    return [{"id": k, "text": "业务" + k, "stage": k} for k in STAGES]


def test_2442_leak():
    """评测隔离｜替换数字、空格或标点的同题不能跨训练和测试集"""
    rows = trainset()
    rows[0]["text"] = "订单要求8台，已发货"
    with pytest.raises(ValueError, match="duplicate"):
        split(rows, [{"id": "out", "text": "订单要求 98 台。已发货"}])


def test_2443_missing():
    """类别完整性｜缺任一阶段的训练集不得用于七类排名"""
    with pytest.raises(ValueError, match="missing"):
        split(trainset()[1:], [{"id": "X", "text": "完全新问题"}])


def test_2444_learn():
    """少样本均衡｜利用类别加权从向量学习业务阶段"""
    x = [[float(i == j) for j in range(7)] for i in range(7)]
    scores = learn(x + [x[0]] * 6, [*STAGES] + [STAGES[0]] * 6, [x[-1]])
    assert rank(scores[0])["top"] == STAGES[-1]


def test_2445_alt():
    """辅助备选｜给出最可能环节与不同的次选环节"""
    scores = rank([0.1, 0.2, 0.7, 0.5, 0, 0, 0])
    assert (scores["top"], scores["alternative"]) == ("shipped", "delivered")


def test_2446_tie():
    """低置信度退出｜相近候选不自动启用，完全同分不作推测"""
    assert not rank([0, 0, 0, 0, 0.5, 0.5 - MARGIN / 2, 0])["admit"]
    assert rank([0] * 7)["top"] is None


def test_2447_invalid():
    """异常向量防护｜非有限数值和模型输出维度异常禁止查看排名"""
    for values in [[1] * 6, [float("nan")] + [0] * 6]:
        with pytest.raises(ValueError):
            rank(values)


def test_2448_coverage():
    """选择性回答指标｜同时展示准入覆盖量与漏答量"""
    rows = [
        {
            "id": i,
            "stage": "service",
            "char": "stock",
            "bge": "stock",
            "joint": "service",
            "admit": bool(i),
        }
        for i in [0, 1]
    ]
    assert summaries(rows)["selective"] == {
        "answered": 1,
        "hits": 1,
        "abstained": 1,
        "threshold": MARGIN,
    }


def test_2449_counter():
    """替换风险复盘｜按题追踪模型新增命中与替换造成的损失"""
    rows = [
        {
            "id": "gain",
            "stage": "service",
            "char": "stock",
            "bge": "stock",
            "joint": "service",
            "admit": True,
        },
        {
            "id": "loss",
            "stage": "stock",
            "char": "stock",
            "bge": "stock",
            "joint": "service",
            "admit": True,
        },
    ]
    assert summaries(rows)["gains"] == ["gain"]
    assert summaries(rows)["regressions"] == ["loss"]


@pytest.mark.parametrize(
    "question",
    [
        "本周应收600元，银行到账600元，后来全额退款了，当前净收与应收一致吗？",
        "合同要求验收10台，初验10台通过，后来全部撤销验收，现在验收达标了吗？",
        "本周工单目标10单，已完成10单，后来全部重开了，达标了吗？",
    ],
)
def test_whole_reversals(question):
    from enterprise_reconciliation import compare

    assert compare(question).actual == 0
    assert guided(question)["comparison"]["status"] == "different"


@pytest.mark.parametrize("change", ["退款200元已撤销", "部分退款了", "申请全额退款了"])
def test_partial_or_unconfirmed_reversal(change):
    result = guided(
        "本周应收600元，银行到账600元，" + change + "，当前净收与应收一致吗？"
    )
    assert result["comparison"]["status"] == "ambiguous"
    assert result["proof"]["blocked"]


@pytest.mark.parametrize(
    "change",
    [
        "能不能转给服务组？",
        "转给服务组的申请被驳回了，现在谁负责？",
        "转给服务组还在审批中，现在谁负责？",
    ],
)
def test_transfer_is_not_approved(change):
    entry = guided("交付负责修复登录故障，" + change)["handoff"][0]
    assert entry["owner"] == "交付" and not entry["moved"]


def test_report_and_record_edit_speech():
    boundary("商机详情卡上的日期需要从周一改到周四。", "field")
    boundary("请拉出三组上月平均接单用时。", "report")
    for q in (
        "导出的报表有乱码，要重做。",
        "金额错位了，得重新生成明细。",
        "清单里没有语音录入入口，客户希望加上。",
    ):
        assert purpose(q) is None


def test_previous_refund_with_receipt():
    r = guided(
        "净回款目标为4800元，实际到账5000元，另外退款200元，已原路退回。净回款与目标对得上吗？"
    )
    assert r["comparison"]["status"] == "equal"


def test_conditions_that_are_background_only():
    for text in (
        "预算已敲定，主管把演示交给我了，能否直接沿用以前的演示稿？",
        "原定拍摄因客户未批准进厂无法进行，客户还要求免费做合同外的宣传片，怎么推进？",
    ):
        result = guided(text)
        assert result["routes"] and result["comparison"]["status"] == "absent"
        assert not result["guidance"]["question"]
    assert (
        guided("预算已敲定，额度三万，实际支出三万元，能否算持平？")["comparison"][
            "status"
        ]
        != "absent"
    )


@pytest.mark.parametrize(
    ("text", "stage", "status"),
    [
        ("上月承诺完成30单审核，实际完成32单。对得上吗？", "service", "different"),
        (
            "翻译组承诺完成100单校对，已完成80单，又做了一批但没拿到最终单量。总完成量对得上吗？",
            "service",
            "ambiguous",
        ),
        ("要求周三前发出20台仪表，实际已发货20台。发货量一致吗？", "shipped", "equal"),
        (
            "实盘有33件。期初账面34件，后来报废出库了一批，没写件数。账实相等吗？",
            "stock",
            "ambiguous",
        ),
    ],
)
def test_legacy_arithmetic_keeps_domain_proof(text, stage, status):
    result = guided(text)
    assert result["comparison"]["status"] == status
    assert result["proof"]["stage"] == stage


def test_required_future_repair_does_not_close_task():
    r = guided(
        "客户新增了合同之外的报名页面，沿用去年的模板还省了两天，结果入口配错了，刚发的页面都得撤下来改好再发。"
    )
    assert "rework" in r["routes"]


def test_required_input_and_quoted_concepts():
    boundary("如何把服务登记页的电话框设成必填？", "field")
    boundary("能在录入页加一栏“临时责任人”吗？", "field")
    boundary("新人想知道“经销”和“直销”有何区别？", "definition")
    assert purpose("客户要求给下拉框加一栏，怎么估算人天？") is None


@pytest.mark.parametrize(
    "text,status",
    [
        (
            "订单要求发货40台，实际已发走33台，还有7台打完包等提货。发货数和要求一致吗？",
            "different",
        ),
        ("本周应发40台，33台已发，另有7台打包后已发出。发货量一致吗？", "equal"),
        (
            "订单要求发货40台，实际已发走33台，7台仍在库房。发货数和要求一致吗？",
            "different",
        ),
        ("订单要求发出40台，40台都打好了包还在仓库。发货量达标吗？", "ambiguous"),
    ],
)
def test_dispatch_requires_transfer(text, status):
    from enterprise_reconciliation import compare

    answer = compare(text)
    assert answer.status == status
    assert answer.stage == "shipped"
    if status == "different":
        assert answer.actual == 33 and answer.target == 40
    assert guided(text)["comparison"]["status"] == status


def test_counting_reopened_orders_and_active_repair():
    boundary("这个月有多少张工单关闭后重新开了？同一张只计一次。", "report")
    assert purpose("有多少工单要重新开？去重之后谁来修复？") is None
