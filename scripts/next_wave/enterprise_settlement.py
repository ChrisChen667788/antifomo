"""A match of two numerals is not a settlement. Guard the complete request."""

import re
from unicodedata import normalize

from enterprise_billing_math import reconcile
from enterprise_budget_review import review

_PENDING = re.compile(
    r"(?:预付款?|预支|借款|备用金|押金|保证金|订金|定金|充值|预拨|预存|暂借|占款|预授权|预留款|垫付|挂账|发票金额|票面金额|合同价|意向价|订单金额|暂估价|报销申请|请款单|费用申请|申请单)"
)
_COMPLETE = re.compile(
    r"最终(?:结算|成本|支出|实耗)|实际(?:结算|花费|支出|耗用|消耗|成本)|结清|结算完|全额冲销|已冲抵|退清|完成核销|全部入账"
)
_UNVERIFIED = re.compile(
    r"是否重复|可能重复|疑似重复|有无重复|重复(?:报销|计入|入账)待|"
    r"(?:还在|仍在|正在|尚待|需要|尚需|仍需|待)(?:内部|财务|重新|逐笔)?(?:核账|对账|核重|查重|去重|查账|排重|核验账款)"
)
_UNALLOCATED = re.compile(
    r"(?:共用|共享|合用|合并).{0,9}(?:账号|账户|账单|额度|合同|开票).{0,28}(?:无法区分|看不出|分不清|未分摊|无法拆|没分摊|未拆|未分配|尚未分|怎么分摊)"
)
_OPEN = re.compile(
    r"(?:未|没|没有|还没|尚待|尚未|还未|尚需|还要|仍待|仍需|待)(?:全部|最终|完成|正式|办理|办|完全|核实)?"
    r"(?:核对|盘清|核清|对完|查清|核完|核过|核准|理清|计入|算入|整理|报齐|入账|退押|冲抵|确定金额|核销|结清|结算|结款|计(?:[。，；,;？！?!]|$))|"
    r"(?:尚欠|还欠|另欠|尾款待|待冲减|待报销|待支付|待付|尚有应付|待确认金额|还差.{0,8}没付)|"
    r"(?:费用|结算|支出|报销|实耗|工时|实际|账单|退款|发票|优惠|折让|款项).{0,8}(?:初稿|初版|没报|没结|没确认|没对|没核|待确认|还没算|未确定|未最终)|"
    r"(?:明细|清单|账单|小时|人日|工时|款项|费用|发票|支出|报销|金额|尾款).{0,5}(?:审批中|没算进|未计|尚未扣|没纳入|没有计|漏记|未报)|"
    r"(?:incomplete|outstanding invoice|unsettled|not yet paid|pending (?:invoice|refund|payment))"
)
_PARTIAL = re.compile(
    r"(?:只(?:给|写|算|有|列|含|记|拿到|报|计|看|覆盖)|仅(?:有|包含|写|列|给|统计|结算|覆盖)|单是|缺少|没给|不含).{0,15}(?:实际|支出|投入|工时|人天|花销|人工|人日|季度|月份|部分|费用|总额)|"
    r"(?:没(?:有)?|尚缺|缺|未)(?:附|给|列|拆|分|补|包含|提供|覆盖|算|计).{0,8}(?:投入|分项|明细|子项|月份|工时|费用|剩余|其它|其他|支出)|"
    r"(?:金额|时间|计费|计量)?单位.{0,6}(?:缺|没|未|不明|看不|不详|截掉)|"
    r"(?:不完整|没附|没拆|没注明|没标|口径不同|未拆分|口径不一|口径不明|没分开|未分开|只算了部分|只结了部分|还没拆|没写单位|部分月份|少了一期|缺了一个月|没列明细)"
)
_PRICE = re.compile(r"含税|价税合计|税后")
_NET = re.compile(r"未税|不含税|税前|净价|税外")
_TAXES = re.compile(r"(?:另付|加上|再加|补交|另交).{0,4}(?:税费|税款|增值税)|另付税款")
_BASIS = re.compile(
    r"预算|结算|额度|总盘子|批复|核算|账单|花完|支出|实际|成本|计划|实付|工时|差额|持平|开销|budget|spend|expense"
)
_PERIOD = re.compile(
    r"(?:总额|全年|一整年|全项目|整个项目|两期|所有阶段|全部阶段|全周期|全套|合计|全程)"
)
_SUBSET = re.compile(
    r"只(?:含|算|计|列|看|写|有|记录)|缺了|仅(?:列|有|含|统计|覆盖)|单(?:列|独|看)"
)


def _ask(basis, question):
    return {
        "status": "ambiguous",
        "scope": "budget",
        "basis": basis,
        "clarify": question,
    }


def settlement(raw, focus, prior, full):
    balance = review(focus, prior)
    body = normalize("NFKC", raw).lower().strip()
    if balance["scope"] != "budget" and not _BASIS.search(body):
        return balance
    if balance["scope"] == "outside" and not re.search(
        r"预算|结算|费用|工时|人天|实付|[0-9]元", body
    ):
        return balance
    if re.search(
        r"(?:另收|另付|还需支付|另外收取)(?:服务费|手续费|费用|税费|运费|差旅费)(?![为共计是约]?\d)(?:[。，,、;；!?？！]|$)",
        body,
    ):
        return _ask("还有未列明的费用", "请补充另收的金额，确认是否已计入最终支出。")
    if re.search(
        r"(?:实记|实报|登记|记了)\d+(?:\.\d+)?(?:工时|小时|人日|人天).{0,14}(?:合计|总计)(?:实记|实报|登记|记了)",
        body,
    ):
        return _ask("明细和累计值可能重叠", "请分别确认分项和不重复的最终合计。")
    if re.search(
        r"(?:尾款|余款|运费|单价|费用|报价|金额|实际工时|开票额|实付额).{0,10}(?:还在等|待报价|还不知|没定|没有定|没出|没下来|没确认|仍在核实|未明确|待定|没谈妥|没确定|待核实)",
        body,
    ):
        return _ask(
            "有分项尚未确定", "请补充未定项目的金额或最终用时，再核对整体差额。"
        )
    if _UNVERIFIED.search(body):
        return _ask("明细仍待核账或去重", "请核实重复项，去重后的最终支出是多少？")
    if _UNALLOCATED.search(body):
        return _ask("多个项目合并计费", "请先确认本项目分摊的金额和计费期间。")
    if _OPEN.search(body) or (_PENDING.search(body) and not _COMPLETE.search(body)):
        return _ask(
            "存在暂付款或尚未核清的分项",
            "最终结算了多少？请先核对费用、退款和未报工时。",
        )
    coverage = re.sub(r"只给(?=排了?\d+(?:个)?小时)", "", body)
    if _PARTIAL.search(coverage) or (
        _PERIOD.search(body)
        and _SUBSET.search(body)
        and re.search(
            r"(?:部分|季度|明细|阶段|月份|月度|费用|支出|单项|工时|人日)", body
        )
    ):
        return _ask(
            "实耗与计划的覆盖范围尚未对齐",
            "计划和实际是否包含相同项目、阶段与时间范围？请补齐缺失的分项。",
        )
    arithmetic = reconcile(focus)
    # A final accounting fact may be in a clause mentioning a timesheet. Only
    # let a complete explicit computation through, never a removed UI label.
    if (
        not arithmetic
        and raw != focus
        and re.search(r"已去重|最终批复|已入账|全部结算|结清", body)
        and not re.search("字段|按钮|不要|排除|忽略|不查|不看", body)
    ):
        arithmetic = reconcile(raw)
    if (
        _PRICE.search(body.replace("不含税", ""))
        and _NET.search(body)
        and not _TAXES.search(body)
        and not arithmetic
    ):
        return _ask(
            "含税与未税金额不能直接比较", "请补充适用税率或税额，以及统一口径后的金额。"
        )
    if raw != focus and not arithmetic:
        unfiltered = review(raw, full)
        if unfiltered["status"] == "ambiguous":
            return unfiltered
        if balance["status"] == "equal" and (
            unfiltered["status"] == "different"
            or re.search("暂时?不(?:用)?(?:计|算|考虑)|先不(?:算|计入)|尚未计入", raw)
        ):
            return _ask("存在未纳入的项目", "本次要核对哪些范围，是否已全部结算？")
    return arithmetic or balance
