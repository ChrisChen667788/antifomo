"""Narrow settlement projection. All proof and identifiers stay request-local."""

import re

import enterprise_settlement22_cash as cash
import enterprise_settlement22_work as work
from enterprise_business_events import ASK_MORE, PARTS, TASK, Projection
from enterprise_event_dimensions import SPLIT_UNCLEAR, unknown_evidence
from enterprise_frames import _OFF
from enterprise_object_pair import ASK, BLOCK, norm
from enterprise_settlement22_ledger import Ledger, NeedEvidence, Unsupported, read

_EXCLUDE = re.compile(
    r"预算|支出|成本|开销|经费|报销|利润|投入|库存|账存|积压|期初|扣点|次卡|服务包|"
    r"美元|港元|欧元|日元|外币|美金|汇率|日币|港币|外汇|英镑|欧币|美分|[%$€]|人天|人时|小时|分钟|"
    r"词条|举例|例子|示例|例题|模拟题|怎么写|界面|文案|查询|导出|画图|"
    r"报表模板|明细表|列出所有|请列出|查一下|假如|假设|如果|可能会|能不能做|估算|"
    r"(?:截止|截至).{0,6}\d+点|[0-9]月|[0-9]点|\d+(?:[~到至-])\d+|[+-]\d"
)
_MIXED = re.compile(
    "(?:没(?:有)?|未|无|缺)(?:分区|各区|各组|分组|各店|分店|分项|分项目)(?:小计|明细|数量|单量|数据)|没标各|没写各有|没附拆分|没写各付|没拆开|没法拆|未拆|没有拆分|未分摊|未单列|分摊还没|没说各|没按.{0,8}拆"
)
_UNCERTAIN = re.compile(
    "可能|不确定|大概|大约|约为|估计|暂估|大致|左右|接近|差不多|尚不明确|待查|待核|未核实|还没核实|(?<![预约])约(?=\\d)"
)


def _domain(body):
    if "元" in body:
        if re.search(
            "应收|实收|收齐|收足|收款|入账|到账|进账|回款|净收|收讫|汇到|付到|要收",
            body,
        ):
            return "元"
    elif TASK.search(body) or re.search(
        "做完|修完|备份|取件|投诉|校准|完成.{0,5}单", body
    ):
        return (
            "单"
            if re.search("[零一二三四五六七八九十百千万0-9]个?(?:工)?单", body)
            else "次"
        )
    return ""


def resolve(raw: str) -> Projection | None:
    if not isinstance(raw, str) or len(raw) > 2000:
        return None
    body = norm(raw).replace("帐", "账")
    if not (
        ASK.search(body)
        or ASK_MORE.search(body)
        or re.search("达到约定|核下完成|够了吗|齐吗|能核实|对得上|收的数", body)
    ):
        return None
    # An obsolete estimate is only context when the question explicitly
    # compares a later, jointly confirmed price against actual receipts.
    if (
        "预算" in body
        and re.search("实收|实到|到账", body)
        and re.search(
            "双方.{0,8}(?:应付总价|结算价|应收金额).{0,4}(?:确认|确定|核定)", body
        )
        and re.search("实收.{0,7}(?:确认|最终|最后|结算)", body)
        and not re.search("未|没|待|预计|可能|计划|拟|申请|说|称|追加|调整预算", body)
    ):
        body = re.sub(
            r"(^|[,。;])(?:最初|原先|起初|原始|先前)预算(?:是|为)?[一二三四五六七八九十百千万零.0-9]+元(?=[,。;])",
            r"\1",
            body,
        )
    # "推迟到" describes a change of date, not an employee being late.
    # An unpriced charge on the client bill still prevents reconciliation
    # when its label is also used in payroll.
    off_context = (
        body.replace("推迟到", "推迟至").replace("车间", "").replace("翻译服务", "")
    )
    # A translation *team* can be processing orders. Keep standalone
    # translation prompts outside the transaction parser.
    if "单" in body and "完成" in body:
        off_context = re.sub(r"翻译(?=组|团队|部门|小组)", "语言", off_context)
    if re.search("应收|实收", body) and re.search("加收|另计|应另付", body):
        off_context = off_context.replace("加班费", "附加费")
    if (
        _EXCLUDE.search(body)
        or BLOCK.search(re.sub(r"完工字段(?=.{0,4}(?:没|未)同步)", "完工数据", body))
        or _OFF.search(off_context)
    ):
        return None
    unit = _domain(body)
    if not unit:
        return None
    ledger = Ledger(unit)
    try:
        rows, question = read(body, unit)
        clauses = PARTS.split(body)
        if unit == "元":
            cash.check_charges(clauses)
            if cash.certified_zero(ledger, rows, clauses, body):
                return ledger.result()
        else:
            work.check_basis(rows, clauses, question)
        if unit != "元" and re.search(
            r"(?:去重人数|覆盖人数|多少人|去重后.{0,8}人数)", body
        ):
            raise Unsupported
        if unit == "单" and re.search(r"[零二三四五六七八九十百千万0-9]次", body):
            raise NeedEvidence("unit")
        # A non-numeric negative statement can invalidate an apparently
        # complete set of positive amounts.
        if unit == "元" and any(
            "元" not in c
            and re.search("银行|财务|收款方|流水", c)
            and re.search(
                "未(?:见|查到|收|到账|入账)|没(?:有)?(?:收|查到|到账|入账)|无法确认|仍在核",
                c,
            )
            for c in clauses
        ):
            raise NeedEvidence("bank")
        if any(_MIXED.search(c) or SPLIT_UNCLEAR.search(c) for c in clauses):
            raise NeedEvidence("allocation")
        if unit == "元" and re.search("银行还在查|还没核实|未核实|未确认到账", body):
            # A later confirmed amount may resolve a pending transfer.
            if not re.search(
                "(?:还在查|没核实|未核实|未确认到账).{0,12}(?:确认到账|确认入账)", body
            ):
                raise NeedEvidence("bank")
            raise Unsupported
        if unknown_evidence(clauses) or re.search(
            "没拿到.{0,6}(?:数量|单量|汇总)|没(?:有)?确认|没(?:有)?核定|还在查(?:账|证)|尚未统计|未给|没给|没写|不清楚|找不到|未核|没核|未确认|不详|未知|没查到|没收到|未收到|没报|没传|模糊|拍漏|没登记|没告诉|没有记录|没记|未填|没填|未提供|没提供|还在核|还没回来",
            body,
        ):
            raise NeedEvidence("missing")
        if _UNCERTAIN.search(body):
            raise NeedEvidence("pending")
        if unit == "元":
            cash.settle(ledger, rows, clauses, body, question)
        else:
            work.settle(ledger, rows, body, question)
        return ledger.result()
    except Unsupported:
        if unit == "元" and cash._REVERSE.search(body):
            return ledger.result("bank")
        return None
    except NeedEvidence as exc:
        return ledger.result(exc.args[0])
