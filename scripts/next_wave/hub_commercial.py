"""In-memory summaries for the local review desk. No external actions or approvals."""

from typing import Literal
from uuid import UUID

import commerce
import partner
import partner_example
import quotes
import retention
from forecast_io import ensure, instant
from pydantic import Field
from references import Record

QUOTE = {
    "schema": "格式",
    "currency": "币种",
    "rounding": "舍入方式",
    "inclusive_split": "含税拆分顺序",
    "declared_total": "填报含税总额",
    "rows": "报价明细",
    "id": "行号",
    "quantity": "数量",
    "unit_price": "单价",
    "subtotal": "小计",
    "tax_included": "已含税",
    "tax_rate_pct": "税率百分比",
    "tax_base": "计税基数",
    "declared_tax": "填报税额",
}
CONTRACT = {
    "contract": "合同代号",
    "currency": "币种",
    "before": "变更前",
    "after": "变更后",
    "active": "现行标准",
    "candidate": "拟议标准",
    "max_discount_bps": "折扣上限基点",
    "minimum_margin_bps": "毛利下限基点",
    "terms_days": "账期天数",
    "allowed": "标准服务",
    "service_reviewer": "服务复核岗",
    "lines": "明细",
    "sku": "品项",
    "quantity": "数量",
    "unit_minor": "成交单价分",
    "cost_minor": "单位成本分",
    "catalogue_minor": "目录单价分",
    "due": "交期",
    "promises": "承诺服务",
    "accepted_bps": "验收进度基点",
    "billed": "已开票分",
    "requested": "申请开票分",
}


def translate(obj, labels):
    if type(obj) is dict:
        return {labels[key]: translate(value, labels) for key, value in obj.items()}
    if type(obj) is list:
        return [translate(row, labels) for row in obj]
    return obj


def native(obj, labels):
    return translate(obj, {zh: en for en, zh in labels.items()})


ISSUES = {
    "currency_mismatch": "与清单币种不同",
    "unsupported_currency": "币种精度未知",
    "quantity": "核对数量",
    "unit_price": "核对单价",
    "subtotal_precision_or_missing": "补齐小计或调整精度",
    "rounding_required": "明确舍入方式",
    "subtotal_mismatch": "小计有差异",
    "tax_flag_required": "明确含税口径",
    "tax_base_required": "补齐计税基数",
    "tax_rate_required": "核对税率",
    "inclusive_split_required": "明确含税拆分顺序",
    "tax_precision": "核对税额精度",
    "tax_base_mismatch": "计税基数有差异",
    "tax_mismatch": "税额有差异",
}


def guarded(fn):
    def execute(raw):
        try:
            ensure(type(raw) is dict)
            return fn(raw)
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            ArithmeticError,
            RecursionError,
            AttributeError,
        ):
            # Validation errors may embed submitted contract text. Never forward them.
            raise ValueError("请对照示例检查字段、格式和条数。") from None

    return execute


@guarded
def check_quote(raw):
    raw = native(raw, QUOTE)
    ensure(type(raw.get("rows")) is list and 1 <= len(raw["rows"]) <= 2000)
    for row in raw["rows"]:
        ensure(type(row) is dict)
        for name, value in row.items():
            ensure(
                type(value) is bool
                if name == "tax_included"
                else type(value) is str and len(value) <= 64
            )
    ensure(
        all(
            type(value) is str and len(value) <= 64
            for name, value in raw.items()
            if name != "rows"
        )
    )
    report = quotes.check(raw)
    rows = []
    for line in report["rows"]:
        original = line["original"]
        rows.append(
            [
                line["id"],
                original.get("subtotal", "—"),
                line.get("expected_subtotal", "—"),
                line.get("tax", "—"),
                "、".join(ISSUES[issue] for issue in line["issues"]) or "一致",
            ]
        )
    notes = ["点击行号定位到报价明细。金额、数量与税率直接填写数字，无需引号。"]
    if report["status"] == "arithmetic_match":
        totals = report["totals"]
        headline = f"复算通过，含税合计 {totals['gross']} {report['currency']}"
        notes.append(f"未税合计 {totals['net']}，税额 {totals['tax']}。仅核对算术。")
    elif report.get("blocked_rows"):
        headline = f"{len(report['blocked_rows'])} 行需要复核，暂不汇总"
        notes.append("先修正差异行，再检查整单金额。")
    elif "total_mismatch" in report["issues"]:
        delta = int(report["total_delta_minor"])
        headline = "逐行一致，填报总额有差异"
        notes.append(
            f"填报总额比复算结果{'高' if delta > 0 else '低'} {abs(delta)} 个最小货币单位。"
        )
    else:
        headline = "请检查填报总额的小数位数"
    return {
        "headline": headline,
        "columns": ["行号", "填报小计", "复算小计", "复算税额", "需核对"],
        "rows": rows,
        "notes": notes,
    }


def amount(number):
    whole, part = divmod(abs(number), 100)
    return ("−" if number < 0 else "") + f"{whole:,}.{part:02d}"


def contract_sample():
    data = commerce.quote_example()
    for name in ("before", "after"):
        order = data[name]
        order["lines"][0].update(
            sku="AI-01",
            unit_minor=8000000,
            cost_minor=7000000,
            catalogue_minor=10000000,
        )
        order.update(billed=4000000, requested=4100000)
    return data


@guarded
def check_commerce(raw):
    raw = native(raw, CONTRACT)
    for name in ("before", "after"):
        ensure(len(raw[name]["lines"]) <= 200 and len(raw[name]["promises"]) <= 100)
    for name in ("active", "candidate"):
        ensure(len(raw[name]["allowed"]) <= 100)
    result = commerce.quote(raw)
    snapshot = result["milestone"]
    rows = []
    for row in result["changes"]:
        item = row["after"]
        old = row["before"]
        rows.append(
            [
                "变更",
                row["sku"],
                amount(row["difference"]),
                item["due"] if item else "取消",
            ]
        )
        if old and item and old["due"] != item["due"]:
            rows.append(["交期", row["sku"], old["due"], item["due"]])
    labels = {
        "discount": "折扣",
        "margin": "毛利",
        "payment_window": "账期",
        "nonstandard_service": "非标服务",
    }
    roles = {
        "sales_lead": "销售负责人",
        "finance": "财务",
        "service_lead": "服务负责人",
    }
    simulation = result["simulation"]
    for state, entries in [
        ("现行复核", result["active_review"]),
        ("模拟增加", simulation["added"]),
        ("模拟移除", simulation["removed"]),
    ]:
        for key, issue, owner in entries:
            scope = (
                "夜间服务"
                if issue == "nonstandard_service" and key == "night"
                else key or "整单"
            )
            rows.append([state, scope, labels[issue], roles.get(owner, owner)])
    if not rows:
        rows.append(["核对", "整单", "无触发项", "保留人工复核"])
    outstanding = snapshot["remaining_minor"]
    requested = raw["after"]["requested"]
    over = raw["after"]["billed"] + requested - snapshot["ceiling_minor"]
    headline = (
        f"本次申请后超出阶段上限 {amount(over)} {result['currency']}，先暂停"
        if snapshot["hold"]
        else "本次申请在阶段额度内，待人工复核"
    )
    ensure(len(rows) <= 2000)
    return {
        "headline": headline,
        "columns": ["类别", "范围", "变化或原因", "责任方或新交期"],
        "rows": rows,
        "notes": [
            f"{result['currency']} 阶段上限 {amount(snapshot['ceiling_minor'])}，扣除已开票后余 {amount(outstanding)}，本次申请 {amount(requested)}。",
            "输入金额为最小货币单位，输出按原币显示。模拟规则仅用于对比，未改动合同或发起审批。",
        ],
    }


class PartnerTrial(Record):
    membership: Literal["在职", "离职", "撤回邀请", "邀请过期", "撤回原件"] = Field(
        alias="合作状态"
    )
    attachment: Literal["已交付", "已签收", "已换版", "有争议", "已解决", "已收回"] = (
        Field(alias="附件状态")
    )
    reviews: int = Field(alias="临时报价复核人数", ge=0, le=2)


@guarded
def check_partner(raw):
    trial = PartnerTrial.model_validate(raw)
    # The browser cannot choose an authority, an identity, an approval binding,
    # a document, or the host audit audience. Only change a synthetic drill.
    data = partner_example.example()
    if trial.membership == "离职":
        data["view"]["members"][data["recipient"]]["active"] = False
    if trial.membership == "撤回邀请":
        data["view"]["invitations"][data["invite"]]["revoked"] = data["as_of"]
    if trial.membership == "邀请过期":
        data["as_of"] = data["view"]["invitations"][data["invite"]]["until"]
    if trial.membership == "撤回原件":
        data["current_sources"][0]["ledger"]["entries"][0]["event"] = {
            "action": "withdraw"
        }
    lengths = {
        "已交付": 1,
        "已签收": 2,
        "已换版": 3,
        "有争议": 4,
        "已解决": 6,
        "已收回": 6,
    }
    data["events"] = data["events"][: lengths[trial.attachment]]
    if trial.attachment == "已收回":
        data["events"][-1]["outcome"] = "withdraw"
    data["extension"]["reviews"] = data["extension"]["reviews"][: trial.reviews]
    result = partner.audit(data, "partner")
    columns = ["检查项", "演练状态", "下一步"]
    if result["decision"] == "unavailable":
        headline = "原分享已不可用"
        rows = [["合作范围", "停止复用", "重新核验企业、项目与授权"]]
    else:
        temporary = result["temporary"] == "reviewed"
        rows = [
            [
                "临时报价复核",
                "两人核对" if temporary else "缺少复核",
                "原服务再次鉴权" if temporary else "暂不列入候选",
            ]
        ]
        if not result["files"]:
            headline = "附件已收回"
            rows.append(["附件", "已撤回", "不再复用历史链接"])
        else:
            file = result["files"][0]
            version = file["version"]
            if file["frozen"]:
                headline = "争议版本已冻结"
                next_step = "保留原版，转独立复核"
            elif file["acknowledged"]:
                headline = "对方已确认当前版本"
                next_step = "核对交付范围"
            else:
                headline = "换版后需重新签收" if version > 1 else "等待对方签收"
                next_step = "仅核对当前版本"
            rows.append(["共享附件", f"第 {version} 版", next_step])
    return {
        "headline": headline,
        "columns": columns,
        "rows": rows,
        "notes": [
            "可将附件状态改为“已签收”或“有争议”，也可把合作状态改为“离职”再核对。",
            "仅演练虚构的联合投标情境。不会授予权限、发送材料或写入签收记录。",
        ],
    }


class HoldTrial(Record):
    source: Literal["可核验", "已撤回"] = Field(alias="原件状态")
    dependencies: list[Literal["签发", "合同", "知识库"]] = Field(
        alias="仍有引用", max_length=3
    )
    keep_until: str = Field(alias="最短保留期限", max_length=40)
    erase_by: str = Field(alias="销毁最晚期限", max_length=40)
    hold: bool = Field(alias="长期冻结")


@guarded
def check_retention(raw):
    trial = HoldTrial.model_validate(raw)
    ensure(len(trial.dependencies) == len(set(trial.dependencies)))
    instant(trial.keep_until)
    instant(trial.erase_by)
    data = retention.example()
    data["links"] = [
        {
            "address": data["address"],
            "kind": {"签发": "issue", "合同": "contract", "知识库": "knowledge"}[kind],
            "item_id": str(UUID(int=i + 21)),
        }
        for i, kind in enumerate(trial.dependencies)
    ]
    data["rules"][0]["at"] = trial.keep_until
    data["rules"][1]["at"] = trial.erase_by
    if trial.hold:
        data["rules"].append(
            {"address": data["address"], "kind": "hold", "rule_id": str(UUID(int=45))}
        )
    if trial.source == "已撤回":
        data["grant"] = None
    result = retention.review(data)
    labels = {"issue": "签发", "contract": "合同", "knowledge": "知识库"}
    reasons = {
        "minimum_retention": "未到最短保留期",
        "policy_conflict": "保留条件存在冲突",
        "deadline_reached": "已到销毁期限",
        "hold": "长期冻结",
    }
    columns = ["检查项", "状态"]
    if result["decision"] == "unavailable":
        headline = "原件不可用"
        rows = [["全部派生预览", "停止复用"]]
    else:
        rows = [[labels[x["kind"]], "仍有引用"] for x in result["dependencies"]]
        rows += [
            ["保留规则", reasons[x]]
            for x in result["reasons"]
            if x != "dependent_records"
        ]
        rows.append(
            [
                "派生预览",
                "应作废"
                if result["copies"][0]["action"] == "invalidate"
                else "重新确认权限",
            ]
        )
        headline = (
            "暂停销毁，交空间负责人复核"
            if result["decision"] == "freeze"
            else "待人工确认，未执行销毁"
        )
    return {
        "headline": headline,
        "columns": columns,
        "rows": rows,
        "notes": [
            "合成观察时点为 2027 年 1 月 2 日 00:00 UTC。所有规则由演练输入提供，未发送通知或删除材料。"
        ],
    }


def tasks():
    return {
        "quote": {
            "title": "报价逐行核对",
            "summary": "对照单价、数量和计税基数，找出被总价掩盖的几分钱差异。",
            "sample": translate(quotes.example("difference"), QUOTE),
            "execute": check_quote,
        },
        "commerce": {
            "title": "合同变更复核",
            "summary": "核对报价、交期、服务承诺和开票上限，区分现行与拟议规则。",
            "sample": translate(contract_sample(), CONTRACT),
            "execute": check_commerce,
        },
        "partner": {
            "title": "伙伴签收演练",
            "summary": "查看换版、争议或离职如何影响旧签收与临时授权。",
            "sample": {"合作状态": "在职", "附件状态": "已换版", "临时报价复核人数": 1},
            "execute": check_partner,
        },
        "retention": {
            "title": "原件保留演练",
            "summary": "移除资料前定位签发、合同和知识库依赖，检查保留期限冲突。",
            "sample": {
                "原件状态": "可核验",
                "仍有引用": ["合同", "知识库"],
                "最短保留期限": "2027-01-05T00:00:00Z",
                "销毁最晚期限": "2027-01-04T00:00:00Z",
                "长期冻结": False,
            },
            "execute": check_retention,
        },
    }
