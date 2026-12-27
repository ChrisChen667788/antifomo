"""Editable synthetic CRM, payment and paired labour scenarios. No external operations."""

import json
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

import capacity_value
import commerce
import crm
from app.services import commercial_settlement_audit as settlement
from forecast_io import ensure
from hub_commercial import amount, guarded
from pydantic import Field
from references import Record

Money = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,8})(\.[0-9]{1,2})?$")]
Code = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9-]{0,15}$")]
Minutes = Annotated[int, Field(ge=0, le=10080)]
Stage = Literal[
    "线索", "需求澄清", "资格确认", "方案设计", "报价投标", "已签约", "已失单"
]


def minor(value):
    return int(Decimal(value) * 100)


class Point(Record):
    stage: Stage = Field(alias="阶段")
    currency: crm.Currency = Field(alias="币种")
    value: Money = Field(alias="预测额")


class Item(Record):
    code: Code = Field(alias="商机编号")
    previous: Point = Field(alias="上次一致")
    local: Point = Field(alias="工作台")
    remote: Point = Field(alias="CRM")
    present: bool = Field(alias="CRM仍有记录")


class Pipeline(Record):
    items: list[Item] = Field(alias="商机", min_length=1, max_length=100)


def pipeline_sample():
    def point(value, stage="方案设计"):
        return {"阶段": stage, "币种": "CNY", "预测额": value}

    return {
        "商机": [
            {
                "商机编号": "AI-01",
                "CRM仍有记录": True,
                "上次一致": point("200000"),
                "工作台": point("190000", "报价投标"),
                "CRM": point("180000"),
            },
            {
                "商机编号": "AI-02",
                "CRM仍有记录": True,
                "上次一致": point("50000"),
                "工作台": point("50000"),
                "CRM": point("60000"),
            },
        ]
    }


@guarded
def pipeline(raw):
    data = Pipeline.model_validate(raw)
    scope = crm.Scope(
        space_id=str(UUID(int=1)), system="training", environment="sandbox"
    )
    previous, local, remote = {}, {}, {}

    def deal(item, p):
        return crm.Deal(
            external_id=item.code,
            account_ref="sample",
            lot_id="A",
            stage=p.stage,
            amount=p.value,
            currency=p.currency,
        )

    for item in data.items:
        ensure(item.code not in local)
        previous[item.code] = deal(item, item.previous)
        local[item.code] = deal(item, item.local)
        if item.present:
            remote[item.code] = deal(item, item.remote)
    totals = crm.balance(
        crm.Pipeline(
            scope=scope, local=list(local.values()), remote=list(remote.values())
        )
    )
    rows = []
    conflicts = 0
    for code in totals["only_local"]:
        rows.append([code, "CRM缺项", "—", "先查撤回和重复记录，保留本地材料"])
    instructions = {
        "inbound": "核实后再更新工作台",
        "outbound": "由销售复核后再提报 CRM",
        "conflict": "双方都改过，先确认共同基线",
    }
    for mismatch in totals["mismatch"]:
        code = mismatch["external_id"]
        plan = crm.propose(
            crm.Proposal(
                scope=scope,
                baseline=previous[code],
                local=local[code],
                remote=remote[code],
                owners={"sample": crm.Pair(local="desk", remote="sales")},
                local_revision=1,
                external_revision=1,
            )
        )
        conflicts += int(plan["state"] == "resolve")
        for delta in plan["diffs"]:
            a, b = delta["local"], delta["remote"]
            if "stage" in a:
                label = f"{a['stage']} / {b['stage']}"
                diff = "阶段不同"
            elif a["currency"] != b["currency"]:
                label = f"{a['amount']} {a['currency']} / {b['amount']} {b['currency']}"
                diff = "币种不同"
            else:
                label = f"{a['amount']} / {b['amount']}"
                diff = (
                    f"{amount(minor(a['amount']) - minor(b['amount']))} {a['currency']}"
                )
            rows.append([code, label, diff, instructions[delta["direction"]]])
    for row in totals["stages"]:
        currency = row["currency"]
        rows.append(
            [
                f"{row['stage']} · {currency}",
                f"{row['local']['amount']} / {row['remote']['amount']}",
                f"{amount(minor(row['delta_local_minus_remote']))} {currency}",
                "阶段合计",
            ]
        )
    differing = len(totals["mismatch"]) + len(totals["only_local"])
    return {
        "headline": f"{len(local)} 笔商机中 {differing} 笔需核对，{conflicts} 笔存在双向冲突",
        "columns": ["商机或阶段", "工作台 / CRM", "本地差额", "下一步"],
        "rows": rows,
        "notes": [
            "本地差额按工作台减 CRM 计算。跨币种分组，阶段差不跨阶段抵消。",
            "只比较合成快照，不读取或写回 CRM。",
        ],
    }


class Payment(Record):
    start: Money = Field(alias="期初应收美元")
    credit: Money = Field(alias="计划收款美元")
    reverse: Money = Field(alias="计划冲正美元")
    rate: str = Field(alias="折算汇率", pattern=r"^(0|[1-9][0-9]?)(\.[0-9]{1,6})?$")
    fee: Money = Field(alias="每笔手续费元")
    net: Money = Field(alias="银行到账元")
    debit: Money = Field(alias="银行扣款元")
    status: Literal["正常", "重复流水号", "缺少冲正", "冲正引用不符", "原件变化"] = (
        Field(alias="流水情况")
    )


def encoded(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def cash_input(trial):
    # Build fresh synthetic source documents and a manifest tied to their bytes.
    # Identities, proof digests, confirmation flags and paths cannot be supplied.
    data = commerce.sample()
    data["confirmed_lines"] = []
    data["balances"][0]["outstanding"] = minor(trial.start)
    raw = commerce.example()
    plan, statement, fx = [json.loads(raw[key]) for key in ("plan", "statement", "fx")]
    plan["rows"][0]["amount"] = minor(trial.credit)
    plan["rows"][1]["amount"] = minor(trial.reverse)
    statement["rows"][0]["amount"] = minor(trial.net)
    statement["rows"][1]["amount"] = minor(trial.debit)
    ensure(
        min(minor(v) for v in (trial.credit, trial.reverse, trial.net, trial.debit)) > 0
    )
    rate = int(Decimal(trial.rate) * 1000000)
    ensure(rate > 0)
    expected = []
    for i, row in enumerate(fx["rows"]):
        row.update(numerator=rate, denominator=1000000, fee_minor=minor(trial.fee))
        ratio = settlement.Quote.model_validate(row)
        converted = settlement._round_ratio(plan["rows"][i]["amount"], ratio)
        expected.append(converted + (minor(trial.fee) if i else -minor(trial.fee)))
    if trial.status == "重复流水号":
        statement["rows"][1]["bank_reference"] = statement["rows"][0]["bank_reference"]
    elif trial.status == "缺少冲正":
        statement["rows"].pop()
    elif trial.status == "冲正引用不符":
        statement["rows"][1]["reverse_reference"] = "unknown"
    bank_origin = encoded(statement["rows"])
    fx_origin = encoded(
        [{k: v for k, v in row.items() if k != "evidence"} for row in fx["rows"]]
    )
    statement["original_sha256"] = sha256(bank_origin).hexdigest()
    for line, rate_row in zip(plan["rows"], fx["rows"], strict=True):
        line["evidence"] = statement["original_sha256"]
        line["fx_evidence"] = rate_row["evidence"] = sha256(fx_origin).hexdigest()
    files = {
        "statement": encoded(statement),
        "fx": encoded(fx),
        "bank-original": bank_origin,
        "fx-original": fx_origin,
    }
    if trial.status == "原件变化":
        files["bank-original"] += b"changed"
    plan["statement_sha256"] = sha256(files["statement"]).hexdigest()
    plan["fx_sha256"] = sha256(files["fx"]).hexdigest()
    files["plan"] = encoded(plan)
    return data, files, expected


@guarded
def reconcile(raw):
    trial = Payment.model_validate(raw)
    data, files, expected = cash_input(trial)
    report = commerce.cash(data, files)
    ensure(not report["posted"] and not report["close_allowed"])
    columns = ["流水", "折算后应记元", "银行记录元", "差额元", "复核动作"]
    notes = [
        "合成美元合同按人民币收付。收款扣除手续费，冲正加上手续费。",
        "差额按银行记录减应记金额。仅供双人复核，不核销、过账或关账。",
    ]
    if report["status"] == "rejected":
        reason = (
            "重复流水号，先排重"
            if report["duplicate_statement_lines"]
            else "核对原件与本次导出是否一致"
        )
        return {
            "headline": "凭证无法通过核验，暂停计算余额",
            "columns": columns,
            "rows": [["两笔", "—", "—", "—", reason]],
            "notes": notes,
        }
    native = report["native"]
    reasons = {
        "converted_amount": "核对汇率与手续费",
        "reversal_total": "冲正超出原收款",
        "missing_statement": "补齐银行冲正流水",
        "original_bank_reference": "回查原收款流水号",
        "original_unresolved": "先处理原收款差异",
        "invalid_net": "核对净收款是否为正",
    }
    issues = {row["row"]: row["fields"] for row in native["issues"]}
    rows = []
    for i, booked in enumerate([minor(trial.net), minor(trial.debit)]):
        fields = issues.get(i + 1, [])
        missing = "missing_statement" in fields
        action = (
            "、".join(reasons.get(f, "回查凭证") for f in fields) or "金额一致，待复核"
        )
        rows.append(
            [
                "冲正" if i else "收款",
                amount(expected[i]),
                "—" if missing else amount(booked),
                "—" if missing else amount(booked - expected[i]),
                action,
            ]
        )
    if report["status"] == "review_only":
        balance = report["balances"][0]
        remain = balance["projected_minor"]
        headline = (
            f"模拟余额 {amount(remain)} USD，待人工复核"
            if not balance["overpaid"]
            else f"可能多收 {amount(-remain)} USD，需复核"
        )
        notes.insert(
            0,
            f"期初应收 {trial.start} USD，银行净流入 {amount(native['statement_totals'][0]['net_minor'])} CNY。",
        )
    else:
        headline = "收款或冲正有差异，暂不推算余额"
    return {"headline": headline, "columns": columns, "rows": rows, "notes": notes}


class Pair(Record):
    role: Literal["销售", "售前", "交付", "服务"] = Field(alias="岗位")
    scope: Literal["同类任务", "项目规模不同", "资历不同", "任务不同"] = Field(
        alias="对照范围"
    )
    coverage: Literal["完整", "原流程缺测", "新流程缺测", "双方缺测"] = Field(
        alias="计时状态"
    )
    before: Minutes = Field(alias="原流程分钟")
    after: Minutes = Field(alias="新流程分钟")
    baseline: Money = Field(alias="原工具成本元")
    alternative: Money = Field(alias="新工具成本元")


class Study(Record):
    low: Money = Field(alias="时薪下限元")
    high: Money = Field(alias="时薪上限元")
    cap: Minutes = Field(alias="缺测上限分钟")
    pairs: list[Pair] = Field(alias="同题记录", min_length=1, max_length=200)


def study_sample():
    rows = []
    for role, original, new, missing in [
        ("销售", 45, 25, "完整"),
        ("售前", 90, 45, "完整"),
        ("交付", 45, 40, "完整"),
        ("服务", 20, 15, "新流程缺测"),
    ]:
        rows.append(
            {
                "岗位": role,
                "对照范围": "同类任务",
                "计时状态": missing,
                "原流程分钟": original,
                "新流程分钟": new,
                "原工具成本元": "2.00",
                "新工具成本元": "22.00",
            }
        )
    return {
        "时薪下限元": "80.00",
        "时薪上限元": "160.00",
        "缺测上限分钟": 60,
        "同题记录": rows,
    }


@guarded
def benefit(raw):
    trial = Study.model_validate(raw)
    jobs = {"销售": "sales", "售前": "presales", "交付": "delivery", "服务": "service"}
    rows = []
    for n, item in enumerate(trial.pairs):
        for arm in ("native", "local"):
            base = arm == "native"
            missing = item.coverage in (
                "双方缺测",
                "原流程缺测" if base else "新流程缺测",
            )
            rows.append(
                capacity_value.StudyRow(
                    id=f"row-{n}-{arm}",
                    pair=f"pair-{n}",
                    arm=arm,
                    scale="large"
                    if not base and item.scope == "项目规模不同"
                    else "small",
                    seniority="experienced"
                    if not base and item.scope == "资历不同"
                    else "new",
                    job=jobs[item.role],
                    work="changed" if not base and item.scope == "任务不同" else "same",
                    seconds=None
                    if missing
                    else 60 * (item.before if base else item.after),
                    tooling_minor=minor(item.baseline if base else item.alternative),
                )
            )
    result = capacity_value.matched(
        capacity_value.Study(
            hourly_low_minor=minor(trial.low),
            hourly_high_minor=minor(trial.high),
            missing_upper_seconds=trial.cap * 60,
            rows=rows,
        )
    )
    ensure(result["cash_return_verified"] is False)
    pairs = {p["pair"]: p for p in result["pairs"]}
    table = []
    for i, item in enumerate(trial.pairs):
        pair = pairs.get(f"pair-{i}")
        if not pair:
            table.append([item.role, "—", "—", f"{item.scope}，剔除后重配"])
            continue
        saved = pair["seconds_saved"]
        table.append(
            [
                item.role,
                "待补测" if saved is None else str(saved // 60),
                amount(pair["incremental_minor"]),
                "补录同题计时"
                if saved is None
                else "复查新增步骤"
                if saved < 0
                else "核对交付质量",
            ]
        )
    headline = "没有同口径记录，无法试算"
    notes = []
    for key, title in (
        ("complete_only", "完整计时"),
        ("including_missing", "含缺测假设"),
    ):
        block = result[key]
        if block:
            low, high = block["net_bounds_minor"]
            text = f"{amount(low)} 至 {amount(high)} 元"
            notes.append(
                f"{title}共 {block['matched']} 组，净时间价值 {text}，已扣除工具增量成本 {amount(block['incremental_minor'])} 元。"
            )
            if key == "including_missing":
                headline = "模拟净时间价值 " + text
                if low < 0 < high:
                    notes.append("区间跨过零，建议先补齐计时并核对成本。")
    notes.append(
        "同题合成试算。缺测时长取零至输入上限，负节省表示耗时增加。未核实现金收益或组织投资回报。"
    )
    return {
        "headline": headline,
        "columns": ["岗位", "节省分钟", "增量成本元", "下一步"],
        "rows": table,
        "notes": notes,
    }


def tasks():
    return {
        "pipeline": {
            "title": "CRM 商机差异",
            "summary": "比对上次一致快照、工作台和 CRM，区分单边更新与双方冲突。",
            "sample": pipeline_sample(),
            "execute": pipeline,
        },
        "settlement": {
            "title": "到账与冲正核对",
            "summary": "对照原币、汇率和银行流水，定位差额与冲正引用。",
            "sample": {
                "流水情况": "正常",
                "期初应收美元": "10000.00",
                "计划收款美元": "8000.00",
                "计划冲正美元": "500.00",
                "折算汇率": "7.2000",
                "每笔手续费元": "5.00",
                "银行到账元": "57595.00",
                "银行扣款元": "3606.00",
            },
            "execute": reconcile,
        },
        "benefit": {
            "title": "团队投入产出试算",
            "summary": "对照同题用时、人工成本和工具成本，检查缺测会不会改变结论。",
            "sample": study_sample(),
            "execute": benefit,
        },
    }
