"""Apply the question's population and effective dates *before* posting quantities.

No numbers from the semantic classifier. All arithmetic refers to explicit
input facts, and competing populations require an explicit projection.
"""

import re
from dataclasses import replace
from fractions import Fraction

from enterprise_balance import _number
from enterprise_quantity import Unresolved

EXPLICIT = re.compile("目标|约定|至少|指标|承诺|要求|应收|应交|应到|应发|应完成|考核线")
NOT_FINAL = re.compile(
    "下周还|下周会|下周再|下月[再会才]|还会付|原本想|留作|备品|备件|备用机|单算|分开算|另收不计|另行结|单独结|备机|另留|备了|备好|计划外|不入账|另算|不纳入|不算在|另计|不计入|不计算|不予计|只作参考"
)
SHORTFALL = re.compile(
    "待检|待质检|不合格|扣掉|预留|锁定|已占用|冻结|不能出售|已占|库存损耗|损坏|失效"
)
N = r"[零一二三四五六七八九十百千万\d]+(?:\.\d+)?"


def require(x):
    if not x:
        raise Unresolved("scope")


def _time(f):
    hour = f.value
    minute = re.match(r"(半|[0-9]+分)", f.after)
    mins = 0 if not minute else 30 if minute[1] == "半" else int(minute[1][:-1])
    require(0 <= hour < 24 and 0 <= mins < 60)
    if re.search("下午|晚上|夜里", f.before) and hour < 12:
        hour += 12
    if hour == 12 and re.search("凌晨", f.before):
        hour = 0
    return hour * 60 + mins


def movements(r):
    """Normalize units and infer event roles from contiguous itemized lists only."""
    rows = list(r.facts)
    units = {x.unit for x in rows}
    if r.domain not in ("goods", "stock", "service", "income"):
        return r
    material = []
    for x in rows:
        for large, small in (("公里", "米"), ("吨", "公斤")):
            if x.unit == large and small in units:
                x = replace(x, value=x.value * 1000, unit=small)
        if (
            x.unit == "元"
            and r.domain == "income"
            and re.search("应收|实收|净回款|收齐", r.text)
        ):
            if (
                re.search(
                    "分别|分为|第一笔|第[二三四五]笔|打了|打入|付清|付款|转来|汇来|汇入|先付|原路退",
                    x.before + x.after,
                )
                and x.role == "other"
            ):
                x = replace(x, role="actual")
            if re.search("已退|退回|退还|冲销|退款|退给", x.before):
                x = replace(x, role="actual")
        if (
            r.domain == "income"
            and x.unit == "元"
            and re.search("都应|合并|一起|应收总额", r.text)
            and re.search("到期|欠款", x.before)
            and not re.search("到账|收到|已", x.before)
        ):
            x = replace(x, role="target")
        if (
            r.domain == "goods"
            and re.match("出库|发货", x.after)
            and re.search("其余.{0,6}送达|全部送达|均已签收|均送达", r.text)
        ):
            x = replace(x, role="actual")
        if material:
            prev = material[-1]
            if (
                prev.unit == x.unit
                and prev.role == "target"
                and x.part == prev.part
                and re.search("应收总额|承诺总量|合计目标", r.text)
                and re.match("和|与|及", x.before)
                and (x.role == "target" or "新增" in x.before)
            ):
                material[-1] = replace(prev, value=prev.value + x.value, after=x.after)
                continue
            # Expand a pack into the dimension actually being counted.
            if (
                x.unit != prev.unit
                and prev.unit in ("箱", "盒", "组", "栋", "包", "袋", "批")
                and (
                    "每" + prev.unit in x.before
                    or re.match("(?:楼|店|人)?各", x.before)
                )
                and prev.role in ("target", "opening", "actual")
                and r.domain != "income"
            ):
                material[-1] = replace(
                    prev, value=prev.value * x.value, unit=x.unit, after=x.after
                )
                continue
            if (
                x.role == "other"
                and x.unit == prev.unit
                and prev.role in ("actual", "target")
                and (
                    re.fullmatch("和|及|与|以及|加上|另加|", x.before)
                    or (
                        prev.role == "target"
                        and re.match("加上", x.before)
                        and re.search("合并|加起来|合计", r.text)
                    )
                    or re.search("课和|批和|场和|单和|台和", x.before)
                )
                and x.part - prev.part <= 1
            ):
                if (
                    prev.role == "target"
                    and re.search("合并|加起来|合计", r.text)
                    and not re.search("到账|实收|已交|实到", x.after)
                ):
                    material[-1] = replace(
                        prev, value=prev.value + x.value, after=x.after
                    )
                    continue
                if prev.role == "actual":
                    x = replace(x, role="actual")
        if (
            r.domain in ("goods", "service")
            and x.role == "other"
            and re.search(
                "分别|写着?|数量为|领到|跑了|开通|完成|开了|参加|巡了|接待|关了|完工|装完|装了|交接|记录|半月|上午|下午|全天|做完|上门|发了|办了|看了|加做|处理|受理|办理|发放|签收|登记|来访|接了",
                x.before,
            )
        ):
            x = replace(x, role="actual")
        if (
            r.domain == "stock"
            and re.search("还剩|剩下|点完|结余|数完|数到|清点", x.before)
            and x.role != "opening"
        ):
            x = replace(x, role="snapshot")
        material.append(x)
    return replace(r, facts=tuple(material))


def project(r):
    """Select observation stage. A cutoff or explicit package unit isn't a target."""
    t = r.text
    rows = []
    cutoff = None
    # Honor a stage-specific commitment without treating the aggregate
    # of multiple installments as a single stage.
    phase = None
    if not re.search(
        "合计|共计|分期|所有阶段|合同总|全部阶段|累计|两个阶段|二期加|一二期", t
    ):
        phases = {
            m[1]
            for x in r.facts
            if x.role == "target"
            and (m := re.search(r"第?([一二三四五六七八九0-9]+)期", x.before))
        }
        if len(phases) > 1:
            raise Unresolved("owner")
        phase = next(iter(phases), None)
    if (
        r.domain == "goods"
        and re.search("送达|签收", t)
        and re.search("出库|发货", t)
        and not any(
            x.role != "target" and re.search("送达|签收", x.before + x.after)
            for x in r.facts
        )
        and not re.search("全部送达|均已签收|均送达", t)
    ):
        raise Unresolved("delivery")
    # A receipt, delivery or the start of testing proves no acceptance.
    if (
        r.domain == "goods"
        and re.search("验收通过|通过验收|验收合格|合格数量", t)
        and (
            re.search("运抵|到货|签收|收到|送到|送达|检测|抵达", t)
            and not any(
                re.search(
                    "通过验收|已验收|验收通过|验收合格|合格数|合格量|验收了",
                    f.before + f.after,
                )
                and f.role != "target"
                for f in r.facts
            )
            and not re.search("全部(?:合格|通过|验收)|均已通过|全数通过|全都合格", t)
        )
    ):
        raise Unresolved("acceptance")
    if (
        r.domain == "goods"
        and re.search("未(通过|过)|验收中|验收失败|待质检|待验收|暂未验|尚未验", t)
        and re.search("交齐|验收|合格|达标", t)
    ):
        raise Unresolved("missing")
    late = False
    anchor_part = None
    for f in r.facts:
        left, right = f.before, f.after
        if (
            phase
            and (other := re.search(r"第?([一二三四五六七八九0-9]+)期", left))
            and phase != other[1]
        ):
            continue
        if r.domain == "income" and re.search(
            "银行.{0,6}处理中|还在处理|待银行确认|未入账|待清算|尚在审批|转账中|排队中|待入账|还没到账|划转中|还在路上|未到账",
            left + right,
        ):
            continue
        if (
            re.search("其中|内含|含有", left)
            and re.search("其他项目|其他客户|别的项目|其他订单", right)
            and rows
            and rows[-1].unit == f.unit
            and rows[-1].role == "actual"
        ):
            require(f.value <= rows[-1].value)
            rows[-1] = replace(rows[-1], value=rows[-1].value - f.value)
            continue
        if (
            re.search(
                "上[一1]单|上笔合同|另[一1]单|别的订单|上一订单|其他客户|其他项目",
                left + right,
            )
            and f.role != "target"
        ):
            continue
        if r.domain == "service" and re.search("只[看算]|仅[算看]|只统计", t):
            selected = re.findall(
                "(?:只[算看]|仅[算看]|只统计)(上门|远程|线上|线下|电话|回访|巡检|安装)",
                t,
            )
            if (
                len(selected) == 1
                and selected[0] not in left + right
                and re.search("上门|远程|线上|线下|电话|回访|巡检|安装", left + right)
            ):
                continue
        if f.unit == "点" and r.domain not in ("points", "time"):
            if re.search("截止|截至|为止|最迟", left) or right.startswith("前"):
                cutoff = _time(f)
            if EXPLICIT.search(left):
                anchor_part = f.part
            if cutoff is not None:
                late = _time(f) > cutoff
            continue
        if anchor_part == f.part:
            f = replace(f, role="target")
            anchor_part = None
        if late and not EXPLICIT.search(left) and f.role != "target":
            continue
        if NOT_FINAL.search(left + right) and f.role != "target":
            continue
        if (
            EXPLICIT.search(left)
            and re.search("目标|指标", left)
            and not re.search("超过|少于|相差", left)
        ):
            f = replace(f, role="target")
        if (
            re.search(
                "办结的|已结的|完成的|已关闭的|送验|转账|银行流水|送达|上交|回单|核验通过|办理完|交接完|已完结|凭证显示|到款",
                left,
            )
            and f.role == "other"
        ):
            f = replace(f, role="actual")
        if (
            f.unit == "元"
            and re.search(
                "银行|转账|入账|打款|收了|收到|进账|汇款|到账|收款", left + right
            )
            and f.role == "other"
        ):
            f = replace(f, role="actual")
        # A quoted subtotal from another workflow stage isn't another delivery.
        if (
            re.search("办结|解决量|关闭量|结案", t)
            and re.search("新受理|新进|刚接|接到|转入|待办理|受理量", left)
            and f.role != "target"
        ):
            continue
        if re.search("休息|中场|间歇|暂停", left) and re.search(
            "不计|不算|排除|净时长", t
        ):
            continue
        rows.append(f)
    require(rows)
    return movements(replace(r, facts=tuple(rows)))


def derived(r):
    """Constrained identities for totals, subsets, targets derived from baselines and net stock."""
    t = r.text
    if r.domain == "income":
        # A fee per unit and an observed count establish a receivable, never a payment.
        bills = [x for x in r.facts if x.unit == "元"]
        rates = [x for x in bills if re.search("每[场件次台套人项天]", x.before)]
        if (
            len(bills) == 2
            and len(rates) == 1
            and "应收" in t
            and not any(x.role == "target" for x in bills)
        ):
            price = rates[0]
            payment = next(x for x in bills if x != price)
            counts = [x.value for x in r.facts if "每" + x.unit in price.before]
            require(
                len(counts) == 1
                and payment.role == "actual"
                and not re.search("折扣|免单|折让|退回|退款", t)
            )
            return (
                price.value * counts[0],
                payment.value,
                "元",
                "按约定单价乘确认的数量，和实收款核对。",
            )
        # A named subset of targets can only be reconciled to a larger receipt
        # if the complementary amount is explicit and the groups don't overlap.
        if re.search("只合并|仅合并|只看其中|只算其中", t):
            money = [f for f in r.facts if f.unit == "元"]
            targets = [
                f
                for f in money
                if f.role == "target" or re.search("定的是|设定|定下", f.before)
            ]
            excluded = [f for f in money if re.search("其中第|其中另", f.before)]
            pool = [
                f
                for f in money
                if f not in targets + excluded and re.search("总计|合计|共", f.before)
            ]
            require(
                len(targets) >= 2
                and len(excluded) == len(pool) == 1
                and len(money) == len(targets) + 2
            )
            names = [re.search("给([一-鿿]{2,12}?)定", f.before) for f in targets]
            selection = re.split("只合并|仅合并|只看其中|只算其中", t)[-1]
            require(all(n and n[1][:2] in selection for n in names))
            return (
                sum(f.value for f in targets),
                pool[0].value - excluded[0].value,
                "元",
                "合并选定对象的目标，从总回款中扣除明确单列的其他对象。",
            )

        rate = re.search(
            rf"(?:应收|目标|计划收款)[^,。;]{{0,6}}(?:合同|总款|总价)[^,。;]{{0,5}}?({N})(成|%)",
            t,
        )
        if rate:
            money = [x for x in r.facts if x.unit == "元"]
            require(len(money) >= 2 and re.search("合同|签约|总价", money[0].before))
            require(not re.search("退|冲|累计|含税|待付|在途|应扣", t))
            target = (
                money[0].value * _number(rate[1]) / (10 if rate[2] == "成" else 100)
            )
            return (
                target,
                sum(f.value for f in money[1:]),
                "元",
                "按约定占比计算当期应收，再合并实收款。",
            )
    if r.domain == "stock":
        k = re.search(
            rf"(?:目标|基准|指标).{{0,18}}?(?:销量|用量|存量|产量|库存量|销售量)的?({N})倍",
            t,
        )
        if k:
            unit = r.facts[0].unit
            rows = [x for x in r.facts if x.unit == unit]
            require(
                len(rows) >= 2
                and re.search("上期|上周|上月|去年|此前|原来", rows[0].before)
            )
            categories = set(re.findall("[红蓝白黑黄紫绿]色", k[0]))
            vals = [
                f.value
                for f in rows[1:]
                if not (
                    categories
                    and set(re.findall("[红蓝白黑黄紫绿]色", f.before + f.after))
                    - categories
                )
            ]
            require(vals)
            return (
                rows[0].value * _number(k[1]),
                sum(vals),
                unit,
                "以历史基数乘明确倍数，只合并目标品类。",
            )
    targets = [
        x for x in r.facts if x.role == "target" and x.unit not in ("月", "天", "周")
    ]
    if len(targets) != 1:
        return None
    base = targets[0]
    unit = base.unit
    target = base.value
    rest = [a for a in r.facts if a != base and a.unit == unit]
    if r.domain == "stock":
        if re.search("实盘|现场清点|实地盘点|复盘后", t) and re.search(
            "账上|账面|系统", t
        ):
            observed = [
                f
                for f in rest
                if re.search(
                    "实盘|盘点单|现场清点|实地盘点|最终盘点|复核盘点", f.before
                )
            ]
            require(len(observed) == 1)
            return (
                target,
                observed[0].value,
                unit,
                "依据指定的实盘记录，与库存目标核对。",
            )
        if re.search("可售|可用库存|可发货", t):
            require(len(rest) >= 2 and not re.search("可能重叠|包含关系|部分重叠", t))
            require(all(SHORTFALL.search(x.before + x.after) for x in rest[1:]))
            return (
                target,
                rest[0].value - sum(a.value for a in rest[1:]),
                unit,
                "从总数中减去单列的预留和不可用数量。",
            )
        if re.search("每(?:个)?整?箱|一箱装", t):
            boxes = [
                a.value
                for a in r.facts
                if a.unit == "箱" or (a.unit == "个" and "箱" in a.after)
            ]
            per = [a for a in rest if re.search("每(?:个)?整?箱|一箱装", a.before)]
            require(
                len(per) == len(boxes) == 1
                and all("散" in a.before for a in rest if a != per[0])
            )
            return (
                target,
                boxes[0] * per[0].value + sum(a.value for a in rest if a != per[0]),
                unit,
                "将整箱按装箱数换算，再加散件。",
            )
        if re.search("合计库存|合并库存|总库存|库存合计", t) and re.search(
            "调拨|内调|调了|转到|转去|移库", t
        ):
            total = Fraction()
            for f in rest:
                if re.search("调拨|内调|调了|转到|转去|移库", f.before):
                    require("到" in f.after or "内调" in f.before or "内部" in f.before)
                elif re.search("发走|发出|出库|领用|损失|卖出", f.before):
                    total -= f.value
                elif re.search("分别|库存|入库|补货|原有|期初|数量|初有", f.before) or (
                    not f.before and total
                ):
                    total += f.value
                else:
                    raise Unresolved("scope")
            return target, total, unit, "汇总仓位，范围内调拨对总量的净影响为零。"
    if r.domain in ("goods", "service"):
        if (
            len(rest) == 3
            and re.search(
                "重复|共同|都去过|重合|两边都有|二边都有",
                rest[-1].before + rest[-1].after,
            )
            and re.search("去重|不同|实际覆盖|不重复", t)
        ):
            a, b, overlap = (f.value for f in rest)
            require(0 <= overlap <= min(a, b))
            return (
                target,
                a + b - overlap,
                unit,
                "合并两组实绩，只扣一次明确重叠的数量。",
            )
        if unit == "人次" and re.search("每.{0,8}记一人次|一人一次|按人次", t):
            people = [a for a in r.facts if a.unit == "人"]
            exclude = re.findall(r"([\u4e00-\u9fa5]{2})(?:乘车|出席|参加)?不计", t)
            require(people and exclude)
            return (
                target,
                sum(
                    (-1 if any(k in f.before + f.after for k in exclude) else 1)
                    * f.value
                    for f in people
                ),
                unit,
                "按每次到场或乘坐累计，剔除不计入的人群。",
            )
        if (
            re.search("当天|本期|当日|当月", t)
            and len(rest) == 2
            and re.search("昨日|昨天|上月|上期|前一天", rest[1].after + rest[1].before)
            and re.search("其中|里头|包含|内含", rest[1].before)
        ):
            return (
                target,
                rest[0].value - rest[1].value,
                unit,
                "扣除合计中不属于指定期间的数量。",
            )
        if (
            re.search("预约|原排|排了", t)
            and re.search("其余|其他|剩下", t)
            and re.search("完成|照常|履行|已做", t)
        ):
            total = Fraction()
            for f in rest:
                phr = f.before + f.after
                if re.search("取消|改到|改期|延期|撤销|推迟", phr):
                    total -= f.value
                elif re.search("预约|原排|排了", phr) or re.search(
                    "加做|补做|加开|另做|新增", f.before
                ):
                    total += f.value
                elif "每" in f.before:
                    rate = re.search(rf"({N})(周|天|月|场|站|店)每\2", f.before)
                    if rate:
                        total += f.value * _number(rate[1])
                    else:
                        n = r.facts.index(f)
                        require(n > 0 and "每" + r.facts[n - 1].unit in f.before)
                        total += f.value * r.facts[n - 1].value
                else:
                    raise Unresolved("scope")
            require(any(re.search("预约|原排|排了", a.before) for a in rest))
            return (
                target,
                total,
                unit,
                "按原排量扣除已取消和改期项目，仅统计确认完成的部分。",
            )
    return None
