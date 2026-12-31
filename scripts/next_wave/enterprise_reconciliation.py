"""Deterministic comparison of business quantities. No action authority or persistence."""

import re
from dataclasses import dataclass, replace
from fractions import Fraction

from enterprise_business_events import LABEL, PREDICATE, project_events
from enterprise_fact_model import assist
from enterprise_fulfillment21 import resolve as fulfill
from enterprise_object_pair import META, bind
from enterprise_quantity import Unresolved
from enterprise_review24 import proof
from enterprise_scope_projection import derived, project
from enterprise_settlement22 import resolve as settle
from enterprise_workload import workload

PROMPTS = {
    "reversal": "请核实撤销、重开或退款实际生效的批次和数量，更新后再计算。",
    "shipped": "请补充已发出的数量，备货不代表发货。",
    "delivered": "请补充已送达的数量，发货记录不能证明送达。",
    "signed": "请核实签收凭证上的数量，送达不代表签收。",
    "accepted": "请确认通过验收的数量，签收记录不能替代验收。",
    "inventory": "请分别提供账面结存和同一时点的实盘数。",
    "pending": "还有未决条件。请确认变更是否生效、相关数量是否已核实。",
    "bank": "付款预约或回单不能证明已到账。请按银行流水补充确认入账的净额。",
    "allocation": "合并记录无法分到本次核对的对象。请补充分项目、地区或批次的明细。",
    "material": "两侧物料名称不同，请确认同一品类或指定折算关系。",
    "checkpoint": "本次按发货、送达、签收还是通过验收核对？请给出对应环节的数量。",
    "delivery": "出库与送达是两个环节，请确认实际送达或签收的数量。",
    "acceptance": "已运抵或开始检测还不能确认合格，请补充实际通过验收的数量。",
    "owner": "请指定同一个项目、仓位或订单，并确认各笔数量的归属。",
    "currency": "请先把两边按确认过的汇率换算成同一币种。",
    "range": "请提供确认后的单一数量或时间，暂不使用区间和估计数。",
    "scope": "请确认哪些明细属于本次核对，以及是否已包含在合计内。",
    "missing": "请补充尚未确认的数量、金额或扣减明细。",
    "unit": "请补充每份换算数量，并确认两侧单位一致。",
    "target": "请指定本次比较的目标量或账面数。",
    "actual": "请补充本次实际发生、已确认的数量或金额。",
    "time": "请核实开始和结束时刻，跨日时写明日期。",
}
MISSING = re.compile(
    "没告诉|没拍到|还在查|没登记|没有给出|没报数|未知数|说不清|尚不清|另有.{0,6}金额未|金额未定|模糊|看不见|尚未清点|未盘点|没有盘点|未列各|没注明|未注明|空着|还在核|还没拆|尚待|还要等|要等.{0,6}查|没数|没分开|没有分开|数不出|没清点|洇掉|还没清|没统计|没有记录|约[0-9]+到|[0-9]到[0-9].{0,6}之间|缺失|不确定|看不清|不详|被遮|待定|不明|不清楚|暂缺|未知|待[核补查定]|无法确认|没标|没有写|没写|没记|未记|只写|只记|只报|不知|未提供|不全|没提供|无记录|还没说|不清晰|没说|未填|没填|没留|未给|没给|漏了|没报|未统计|未同步|未核|未确认|未登记|还没[查拿登核统对汇出确同收报录]|没[查拿登核统对汇出确同]到?|没拿到|找不到|未回传|还在核|没法|没发来|丢了|待查|还不知道|是否计入|未披露|待确认|有一笔.{0,5}在途|尚未明确|数额不|金额不|数量不|只有.{0,6}时间"
)
SKIP = re.compile(
    "不计入|不算在|不算本|不纳入|不含在|另一个|无关|另一个项目|别的项目|其他项目|另一单|上月已|去年已|另单|上期已|不计本|不在本|不作数|不参与|不列入|不计$|仅作参考|预计|拟于|将于|下月再|计划明天|计划下|尚未到账|未到账|没到账|待到账"
)
MINUS = re.compile(
    "退[了货款回还费掉单]|退款|冲[减销正回抵]|拒收|破损|不合格|无效|作废|取消|撤单|剔除|扣除|重复|红票|红字|返还|报废|损耗|返库|调出|转出|出库|领走|领用|发走|售出|减去|扣回|结单|办结|结案|出仓|消耗|盘亏|丢失|损坏|领出|发往"
)
PLUS = re.compile(
    "入库|入仓|进货|退库|采购|转入|调入|归库|收货|补货|到货|退回仓|购入|新增|新进|退入|补入|退回.*入库|归还"
)
AMEND = re.compile(
    "补充协议.{0,5}[加减增]|追加单.{0,5}[加增]|另加|加签|折让|调高|调低|追加|增签|补签|增订|调增|调减|上调|下调|核减|取消|减免|减掉|追减|加订|增补|补订|追加订购|改为|调整为|变更为"
)
TOTAL = re.compile(
    "累计|总共|一共|净收|总计|合计|共计|共完成|总数|共收到|总实际|总量|共回款"
)
PART = re.compile("其中|内含|已含|已包[含括]|包含|包括")
EXTRA = re.compile(
    "另|另外|加上|再收|又|其余|后来|随后|再|还收|后续|第二|第三|追加|接着|补[收做付发交录入]|尾款"
)
BILL = re.compile("开票|已开|发票|票面|开具|税额|已付|发货金额|成本|报价单|保证金不")
MONEY = ("income", "invoice", "quote")


def check(value, reason):
    if not value:
        raise Unresolved(reason)


@dataclass(frozen=True)
class Balance:
    domain: str
    target: Fraction | None = None
    actual: Fraction | None = None
    unit: str = ""
    method: str = ""
    issue: str = ""
    stage: str = ""
    debits: tuple[int, ...] = ()

    @property
    def status(self):
        if self.issue:
            return "ambiguous"
        return "equal" if self.target == self.actual else "different"

    def summary(self):
        ask = PROMPTS.get(self.issue, PROMPTS["scope"] if self.issue else "")
        relation = (
            "未比较"
            if ask
            else (
                "实际高于基准"
                if self.actual > self.target
                else "实际低于基准"
                if self.actual < self.target
                else "两侧数量相等"
            )
        )
        if (
            self.domain == "stock"
            and not ask
            and self.method.startswith(("分别汇总实物", "按期初加"))
        ):
            relation = (
                "账面与实盘相等"
                if self.actual == self.target
                else ("账面多于实盘" if self.actual > self.target else "账面少于实盘")
            )
        return {
            "status": self.status,
            "scope": self.domain,
            "basis": (
                LABEL[self.stage] + "数量"
                if self.stage and self.domain == "goods"
                else META[self.domain]
            )
            + " · "
            + relation,
            "clarify": ask,
        }


def one(seq, err="scope"):
    check(len(seq) == 1, err)
    return seq[0]


def clock(body):
    times = []
    for m in re.finditer(
        r"(昨晚|次日|翌日|第二天|今天|次晨)?(凌晨|晚上|下午|上午|早上|晚)?(\d{1,2})(?:点(半|\d{1,2}分?)?|:(\d{2}))",
        body,
    ):
        day, period, h, raw, mm = m.groups()
        hour = int(h)
        minute = 30 if raw == "半" else int(mm or (raw or "0").rstrip("分"))
        check(hour < 24 and minute < 60, "time")
        if (period in ("下午", "晚上", "晚") or day == "昨晚") and hour < 12:
            hour += 12
        if day in ("次日", "翌日", "第二天", "次晨"):
            hour += 24
        if day == "昨晚":
            hour -= 24
        times.append(60 * hour + minute)
    check(len(times) in (2, 4), "time")
    lengths = [Fraction(b - a) for a, b in zip(times[::2], times[1::2])]
    check(min(lengths) >= 0, "time")
    return lengths


def specialized(r):
    d, t, x = r.domain, r.text, r.facts

    def amounts(unit):
        return [a.value for a in x if a.unit == unit]

    if d == "income":
        cash = [a for a in x if a.unit == "元"]
        if (
            len(cash) == 3
            and re.search("尾款|余款", t)
            and re.search("抵货款|抵扣|抵价款", t)
        ):
            full, advance, rest = cash
            check(
                re.search("价款|总额|合同额|合同价", full.before)
                and re.search("预付|定金|订金", advance.before)
                and rest.role == "actual",
                "scope",
            )
            check(not re.search("退|折|未抵|未付", t), "scope")
            return (
                full.value - advance.value,
                rest.value,
                "元",
                "从总价扣抵约定的预付款，仅核对剩余应收。",
            )
    if d == "time" and "点" not in t and ":" not in t:
        mins = [
            a.value
            for a in sorted(x, key=lambda a: a.role != "target")
            if a.unit == "分钟"
        ]
        check(len(mins) == 2, "time")
        return mins[0], mins[1], "分钟", "按相同响应口径核对分钟数。"
    if d == "time":
        periods = clock(t)
        if len(periods) == 1:
            periods.insert(
                0, one(amounts("分钟") + [h * 60 for h in amounts("小时")], "time")
            )
        return (*periods, "分钟", "按日期计算时间跨度，与限定时长比较。")
    if d == "throughput":
        ordered = sorted(x, key=lambda a: "每秒" not in a.before)
        volume = [a.value for a in ordered if a.unit in ("笔", "条")]
        duration = one(amounts("秒") + [v * 60 for v in amounts("分钟")], "unit")
        check(duration and len(volume) == 2, "actual")
        return (
            volume[0],
            volume[1] / duration,
            "笔/秒" if amounts("笔") else "条/秒",
            "用成功处理量除以连续测试秒数。",
        )
    if d == "conversion":
        counts = [f.value for f in x if f.unit in ("个", "单", "家", "笔", "人", "户")]
        check(len(counts) == 2 and 0 <= counts[1] <= counts[0] and counts[0], "actual")
        return (
            one(amounts("%")),
            counts[1] * 100 / counts[0],
            "%",
            "按有效总体计算转化占比。",
        )
    if d == "points":
        quota = amounts("点")
        times = amounts("次")
        if times and len(quota) > 1 and "每次" in t:
            check(len(quota) == 1 + len(times), "unit")
            return (
                quota[0],
                sum(n * p for n, p in zip(times, quota[1:], strict=True)),
                "点",
                "逐项用服务次数乘每次扣点，再求和。",
            )
    if d == "effort" and "每人" in t:
        return (
            one(amounts("人时")),
            one(amounts("人")) * one(amounts("小时"), "actual"),
            "人时",
            "按人数和每人投入时长折算。",
        )
    if d == "coverage":
        counts = amounts("人")
        if "去重" in t or "重复" in t:
            check(len(counts) == 4 and counts[3] <= min(counts[1:3]), "scope")
            return (
                counts[0],
                counts[1] + counts[2] - counts[3],
                "人",
                "两批人数相加，再扣除重合人数。",
            )


def posted_stock(facts, text):
    """Split multi-bin counts at a physical census, retaining the book as the computed side."""
    if len(facts) < 3 or not re.search("实点|盘点|清点|实盘|实物|货架|实存", text):
        return None
    if not re.search("账存|结账|台账|账上|系统显示|期初|账面", facts[0].before):
        return None
    if re.search(
        "抽[查检]|上月盘点|其中|另算|包含|在途|重[复叠]|不含|不算|部分|尚未", text
    ):
        return None
    total = facts[0].value
    unit = facts[0].unit
    counted = None
    parts = re.split("[,。;!?、]", text)
    last = facts[0].part
    for f in facts[1:]:
        gap = "".join(parts[last : f.part - 1]) + f.before
        last = f.part
        if (
            re.search("实点|清点|实盘|盘点|一起数|货架|实存|实物", gap)
            and counted is None
        ):
            counted = Fraction()
        if f.unit != unit:
            if f.unit == "个" and re.match("库区|仓位|仓库", f.after):
                continue
            return None
        if counted is None:
            if re.search("归还|入库|调入|收货入账|退回仓", gap):
                total += f.value
            elif re.search("领用|领走|调出|发货|发出|出库", gap):
                total -= f.value
            elif re.search("品|型号|库区", gap) and re.search(
                "系统显示|台账", facts[0].before
            ):
                total += f.value
            else:
                return None
        elif re.search("出库|入库|调[入出]|发货|领用|借出|总计|合计|总数", f.before):
            return None
        else:
            counted += f.value
    if counted is not None:
        return counted, total, unit, "分别汇总实物清点和账簿收发，按同一时点比较账实。"


def inventory(r):
    x = [
        a
        for a in r.facts
        if not SKIP.search(a.before + a.after)
        and a.unit not in ("天", "月", "元", "人", "站点", "批", "次")
    ]
    check(len(x) >= 2, "actual")
    batches = posted_stock(x, r.text)
    if batches:
        return batches
    u = one(list({f.unit for f in x}), "unit")
    snapshots = [
        a
        for a in x
        if a.role == "snapshot"
        or re.search(
            "期末|月底|账上|盘得|盘后|结余|库存应|库存目标|目标|账实|账存|系统里|系统剩|记录为|现有|应剩|盘出|账记|账簿|实数|实有|点数|实数|报表|盘出来",
            a.before,
        )
    ]
    opening = [a for a in x if a.role == "opening"]
    if len(x) == 2 and snapshots:
        target = next(
            (a for a in x if re.search("账|应有|系统|目标", a.before)), snapshots[0]
        )
        return (
            target.value,
            next(a.value for a in x if a is not target),
            u,
            "按同一单位核对账面与实存。",
        )
    start = one(opening, "target") if opening else x[0]
    snaps = [a for a in snapshots if a != start]
    target = one(snaps, "target")
    actual = start.value
    for a in x:
        if a in (start, target):
            continue
        phrase = a.before + a.after
        if (
            PLUS.search(a.before)
            or re.search("收回|补了|还回|新到|退回来", a.before)
            or re.search("入库|退回仓|回库|退回来", a.after)
        ):
            actual += a.value
        elif MINUS.search(phrase) or re.search(
            "发出|发货|发了|留下|借出|调走|用掉|拆出|出货|销售|销掉|耗用|修复|关闭|卖出|出货|领料",
            phrase,
        ):
            actual -= a.value
        else:
            raise Unresolved("scope")
    return target.value, actual, u, "按期初加流入、减流出，还原结存并与记录核对。"


def rates(facts, idx):
    x = facts[idx]
    if (
        idx
        and re.match("各", x.before)
        and facts[idx - 1].unit
        in ("家", "车", "箱", "人", "个", "次", "站点", "场", "组")
    ):
        return x.value * facts[idx - 1].value
    if not re.search("每|单价", x.before):
        return x.value
    per = re.search(
        r"每(?:个)?(人|箱|月|台|次|套|站点|站|天|批|场|件|户|家|季度|包|小时|组|门店|周|车|趟)",
        x.before,
    )
    if not per:
        raise Unresolved("unit")
    matches = [
        f
        for f in facts[:idx]
        if f.unit == per[1]
        or (per[1] == "站点" and f.unit == "个" and f.after.startswith("站点"))
    ]
    check(matches, "unit")
    item = matches[-1]
    if per[1] == "车" and any(
        "最后" in a.before and a.unit == "车" for a in facts[idx + 1 :]
    ):
        counts = [a for a in facts if a.unit == "车"]
        if len(counts) >= 3:
            check(counts[0].value == sum(a.value for a in counts[1:]), "scope")
    return item.value * x.value


def aggregate(r):
    d, t, facts = r.domain, r.text, r.facts
    rows = [
        (i, a)
        for i, a in enumerate(facts)
        if not SKIP.search(a.before + a.after)
        and (d not in MONEY or a.unit in ("元", "%"))
        and not (
            d == "income"
            and BILL.search(a.before)
            and not re.search("实收|到账|回款", a.before)
        )
    ]
    targets = [
        (i, a)
        for i, a in rows
        if a.role == "target" and a.unit != "%" and not AMEND.search(a.before)
    ]
    if not targets:
        targets = [
            (i, a)
            for i, a in rows
            if re.search(
                "应|需|基准|配给|签订|定了|一共要|总量|总价|定金|合同|额度|计划|原来|签下|包了",
                a.before,
            )
            and a.unit != "%"
        ]
    check(targets, "target")
    j, base = targets[0]
    unit = base.unit
    if (
        j + 1 < len(facts)
        and "每" + unit in facts[j + 1].before
        and facts[j + 1].unit != unit
    ):
        unit = facts[j + 1].unit
        j += 1
    target = rates(facts, j)
    raw_total = None
    actual = None
    detail = Fraction()
    enumerating = net = False
    for i, a in rows:
        if i == j:
            continue
        phrase = a.before + a.after
        if a.unit == unit and re.search(
            "(?:改到|移至|移到|顺延至|延期到|延至|推迟到|调到)(?:下|次)|延期", a.after
        ):
            check(
                re.search("同意|确认|批准|协商|改签|经商定", phrase)
                and re.search("当天|本[周月季]|调整后|新计划|当[月周日]", t),
                "scope",
            )
            target -= a.value
            continue
        # A balance, a projection and a progress ratio describe the ledger.
        # None is another receipt. Apply even to lexically positive verbs.
        if re.search(
            "未交|还没交|安排在下|未发|未回|待付|待收|待交|还未|未做|未执行|未履|尚欠|还欠|剩余|还剩|余额|还差|缺口|待发|待完成|未做|仍欠|在途|未签收|未到账|未结算|未兑现|尚缺|还缺|未处理|缺少|未到|还要交|未收|待做|未完成|未付|未入账|未交付|尚未|未缴|未验|未送|未履行|还要补|待回款|预计|有望|下周将",
            phrase,
        ):
            continue
        if re.search(
            "如果|计划将|一旦|假设|若是|假如|可能|待确定|也许|预计将|暂估|打算|明天|下周|尚未|事后会|准备|计划到|计划送|预计|将于|拟于|有望|打算",
            a.before,
        ):
            raise Unresolved("scope")
        if a.unit == "%" and re.search(
            "回款率|进度|达成率|完成率|占比|相当于|占到|约占|也就是|也即|即为|已达",
            a.before,
        ):
            check(actual is None or actual == target * a.value / 100, "scope")
            actual = target * a.value / 100
            continue
        if a.unit == unit:
            value = rates(facts, i)
        elif (
            a.unit == "%"
            and d in MONEY
            and re.search("收|到|到账|入账|首款|尾款|回款|入帐|进账", phrase)
        ):
            value = target * a.value / 100
        elif a.unit == "分钟" and unit == "小时":
            value = a.value / 60
        elif a.unit == "小时" and unit == "分钟":
            value = a.value * 60
        else:
            if (
                a.role == "actual"
                and not any(
                    ("每" + a.unit in b.before or "每个" + a.unit in b.before)
                    for b in facts[i + 1 :]
                )
                and a.unit
                not in ("元", "月", "天", "批", "场", "人", "站点", "周", "车", "趟")
            ):
                raise Unresolved("unit")
            continue
        if (
            re.search(
                "改为|更正为|更正成|改成|调整为|重报为|纠正为|变更为|实为", a.before
            )
            and a.role == "actual"
        ):
            check(actual is not None, "scope")
            actual = value
            detail = Fraction()
            enumerating = net = False
            continue
        if (
            d in ("goods", "service", "income", "quote")
            and AMEND.search(a.before)
            and not re.search("到账|实收|实到|实际|退回|退款|回款|交付了", a.before)
        ):
            if re.search("改为|调整为|变更为", a.before):
                target = value
            elif re.search(
                "调减|下调|调低|折让|核减|取消|减免|减掉|追减|协议.*减", a.before
            ):
                target -= value
            else:
                target += value
            continue
        if a.role == "target" and a.unit != "%":
            if re.search("已|到账|收|回款|实付", a.after):
                pass
            elif a.value == target and not EXTRA.search(a.before):
                continue
            else:
                raise Unresolved("target")
        if re.search("目录价|原价|标价", phrase):
            rate = re.search(r"打([零一二三四五六七八九\d.]+)折", t)
            check(rate, "unit")
            digits = rate[1].translate(
                str.maketrans("零一二三四五六七八九", "0123456789")
            )
            value *= Fraction(digits) / (
                10 if "." in digits or len(digits) == 1 else 100
            )
        if re.search(
            "待收|在途|待签收|尚未签收|未交付|未完成|尚未回款|未收|未入账|待交付|尚未入账",
            phrase,
        ):
            continue
        if net and re.search("已扣|已减|扣除后|已冲|含退款|已去掉", phrase):
            continue
        if (
            (
                MINUS.search(a.before)
                or (
                    re.search("内部测试|测试用|内部演练", a.after)
                    and re.search("剔除|扣除|不计", t)
                )
            )
            and not (d == "service" and re.search("完成|办结|处理|结案", a.before))
        ) or re.match(
            "(?:元)?(?:原路|随后|已|被|是|最终)?(?:无人接听|未接通|验收未过|次日才送达|到次日才|拒收|破损|不合格|无效|作废|红票|红字|退款|退回|重复|被拒收|两场|二场|退货)",
            a.after,
        ):
            check(actual is not None, "actual")
            actual -= value
        elif (
            (
                PART.search(a.before)
                or (
                    enumerating
                    and re.search(
                        "首款|尾款|一期|二期|三期|首笔|第二笔|第三笔|首付|首期|次期|余款|第.批|线上|线下|上门|远程|现场|电话|自助|普通|紧急|本地|异地",
                        a.before,
                    )
                )
            )
            and actual is not None
            and not re.search("另|随后|又|补收|此外", a.before)
        ):
            enumerating = True
            detail += value
            check(detail <= (raw_total if raw_total is not None else actual), "scope")
        elif TOTAL.search(a.before) and not (
            i
            and re.search("前|后|首|另|第", facts[i - 1].before)
            and facts[i - 1].unit in ("周", "批", "天", "月")
            and "累计" not in a.before
        ):
            check(actual is None or actual <= value, "scope")
            net = bool(re.search("净[收额]|净到|净入|已扣", phrase))
            enumerating = False
            actual = raw_total = value
            detail = Fraction()
        else:
            if (
                a.role == "other"
                and "每" not in a.before
                and not (
                    d == "service"
                    and unit == "单"
                    and "工单" in a.before
                    and re.search("办结|完成|已结", t)
                )
                and not re.search(
                    "装好|办结|签收|发出|答疑|履行|退回|发车|送验|实收|已交|实际|预约|培训|签到|刷卡|到款",
                    phrase,
                )
                and not (
                    not a.before
                    and i > 0
                    and facts[i - 1].unit == "小时"
                    and unit == "分钟"
                )
                and not (
                    actual is not None
                    and a.before
                    in ("和", "及", "与", "以及", "加上", "另", "再", "还有")
                )
                and not re.search(
                    "实|收到|回收|签|交|付款|到货|退|到账|付|汇|收|回款|补|入库|提供|货|运|首笔|二期|末期|进账|笔|已开|开出|完成|结清|供|目录价|第一|剩余|发|巡|做|次|上门|用|到账|处理|支持|消耗|结算|交付|开了|扣|耗|收妥|合格|第|首期|抵|款|还|返|刚好|履约|核销|派|结|解决|实到|打来|支付|确认|缴|验|冲|第二|补发|张|服务|维修|划来|打款|汇入|场|上周|本周|昨|前天|今天|本月|月初|月底|下午|上午|早班|晚班|[0-9一二三四五六七八九十]月",
                    phrase,
                )
            ):
                raise Unresolved("scope")
            enumerating = False
            actual = (actual or Fraction()) + value
    check(actual is not None, "actual")
    return target, actual, unit, "把生效的目标与实际分开，按单位汇总并扣除冲减。"


def solve(r):
    if r is None:
        return None
    try:
        if r.issue:
            raise Unresolved(r.issue)
        if MISSING.search(r.text):
            raise Unresolved("missing")
        if r.domain not in ("time", "points", "conversion", "throughput", "effort"):
            r = project(r)
        answer = derived(r) or specialized(r)
        if not answer:
            answer = inventory(r) if r.domain == "stock" else aggregate(r)
        target, actual, unit, method = answer
        check(min(target, actual) >= 0, "scope")
        return Balance(r.domain, target, actual, unit, method)
    except Unresolved as exc:
        return Balance(r.domain, issue=str(exc))


def _calculate(raw):
    effort = workload(raw)
    if effort is not None:
        target, actual, method, issue = effort
        return Balance("effort", target, actual, "人时", method, issue), False
    event = fulfill(raw) or settle(raw) or project_events(raw)
    if event is not None:
        method = {
            "goods": f"仅按{LABEL.get(event.stage, '指定环节')}凭证核对，同一批的其他环节不累加。",
            "service": "按生效的任务量核对实际完成数，扣除已标明的重复或撤销记录。",
            "stock": "按期初加调入、减调出，与实际盘点独立核对。",
            "income": "将应收变更和实际进账分开，按同一对象核对净收款。",
        }[event.domain]
        return Balance(
            event.domain,
            event.target,
            event.actual,
            event.events[0].unit if not event.issue else "",
            method,
            event.issue,
            event.stage,
            tuple(
                e.part
                for e in event.events
                if e.side == "evidence" and e.action == "subtract"
            ),
        ), any(e.assisted for e in event.events)
    parsed = bind(raw)
    inferred = assist(parsed)
    result = solve(inferred)
    # A successful scalar comparison must not lose the requested checkpoint.
    # Enrich the fallback only when the entire request has a single basis.
    if result and not result.stage:
        if result.domain in {"stock", "service", "income"}:
            result = replace(
                result,
                stage={"stock": "stock", "service": "service", "income": "receipt"}[
                    result.domain
                ],
            )
        elif result.domain == "goods":
            stages = {m.lastgroup for m in PREDICATE.finditer(raw)}
            if result.unit == "单" and re.search("完成|办结|完工", raw) and not stages:
                result = replace(result, domain="service", stage="service")
            elif len(stages) == 1 and result.unit in {"台", "套", "件", "箱", "辆"}:
                result = replace(result, stage=next(iter(stages)))
    return result, parsed != inferred


# A later cancellation may contain no numeral. It can reverse the result even
# though a numeric parser has no new row to fold. Only infer zero when the
# entire confirmed amount, at the chosen stage, was explicitly reversed.
_REVERSE = {
    "income": r"退款|退清|退还|退回款项|原路退回|冲正|冲回|冲销|退汇|整笔退回|全额退回",
    "accepted": r"撤销验收|取消验收|撤回验收|验收(?:结论)?(?:被)?(?:撤销|撤回|作废)",
    "signed": r"撤销签收|签收(?:单)?(?:被)?作废",
    "service": r"重开|重新打开|撤销结单|撤销办结|撤销完工",
}


def _resolve(raw):
    value, assisted = _calculate(raw)
    if value is None or value.issue:
        return value, assisted
    key = value.stage if value.domain == "goods" else value.domain
    pattern = _REVERSE.get(key)
    if not pattern or not re.search(pattern, raw):
        return value, assisted
    parts = re.split(r"[，,。；;？！!?]", raw)
    for pos, clause in enumerate(parts):
        if not re.search(pattern, clause):
            continue
        # Reversing one identified credit must not reset the entire balance.
        # Require a matching debit event, even for the scalar fallback path.
        if (
            key == "income"
            and re.search(r"第[一二三四五六七八九十百0-9]+笔|首笔|最后一笔", clause)
            and re.search("冲正|冲回|冲销|退汇|整笔退回|全额退回", clause)
            and "元" not in clause
        ):
            if pos + 1 in value.debits:
                continue
            return replace(
                value, target=None, actual=None, method="", issue="reversal"
            ), False
        if not pos or re.search(
            r"(?:并未|未曾|没有|未发生|未实际|未办理|尚未|不含|之前|之前已扣除)", clause
        ):
            continue
        # A short receipt confirmation can refer to the amount in the
        # preceding clause. It is not a second, unquantified reversal.
        if (
            key == "income"
            and re.fullmatch(
                r"(?:现已|已经|已)(?:原路退回|退还|退款|冲正)(?:成功|完成)?",
                clause.strip(),
            )
            and re.search(
                r"(?:退款|退还|冲正).{0,6}[零一二三四五六七八九十百千万亿两\d]+元",
                parts[pos - 1],
            )
        ):
            continue
        fail = replace(value, target=None, actual=None, method="", issue="reversal")
        if re.search("驳回|拒绝|已撤销|已取消|未通过|待审批|申请中", clause):
            return fail, False
        if re.search(
            r"[零一二三四五六七八九十百千万亿两\d]+(?:件|台|套|元|次|单|个|箱|份)",
            clause,
        ):
            continue
        if not re.search(
            "后来|又|被|已|后续|全[部额]|全数|均|都|部分|有些|撤销|作废|重开|了", clause
        ):
            continue
        if re.search("是否|吗|如何|排除|怎么|有没有|扣除后|扣完|净额|扣除的", clause):
            continue
        full = re.search("全[部额]|全数|均已|都已", clause)
        if (
            not full
            or re.search(
                "要|待|计划|同意|批准|应该|可能|拟|准备|还没|申请|如果|要求|提出|预计|希望|某|那笔|这笔|一笔|部分|批次|其中|原本|条件|[0-9]",
                clause,
            )
            or re.search(
                "未核实|待核|未确认|不清楚|各自|其中|另外|一笔|分批|第一|第二|[甲乙丙]方|[东西南北]区|之前",
                raw,
            )
            or any(
                re.search(
                    r"[零一二三四五六七八九十百千万亿两\d]+(?:元|件|台|套|单|次)|到账|恢复|补发|复验|通过|撤回|作废|取消|重新",
                    p,
                )
                for p in parts[pos + 1 :]
            )
        ):
            return fail, False
        return replace(
            value,
            actual=Fraction(),
            method="依据整笔冲销或整批撤回记录，原实绩不再计入。",
        ), False
    return value, assisted


def compare(raw):
    return _resolve(raw)[0]


def integrate(raw, result, protect):
    """Only publish direction and proof kind. A matching count isn't cost parity."""
    if "stable" in protect:
        return result
    solved, assisted = _resolve(raw)
    if solved is None:
        return result
    routes = result["routes"]
    comparison = solved.summary()
    routes.pop("stable", None)
    if solved.domain == "effort" and solved.status == "equal":
        routes["stable"] = "balance"
    # Never treat changes to ordered quantities as an unpaid change request.
    if not re.search(
        "复盘|经验|人力|人手|返工|返修|免费|合同外|交接|催|卡住|估算|复用|重做|延期|等待|还没给|没给|怎么[谈办做]|另问",
        raw,
    ):
        for key in set(routes) - set(protect) - {"stable"}:
            routes.pop(key)
    result["excluded"] = [k for k in result["excluded"] if k not in routes]
    result["comparison"] = comparison
    record = proof(solved.stage, solved.issue, solved.status)
    if record is not None:
        if solved.unit in {
            "元",
            "件",
            "台",
            "单",
            "次",
            "套",
            "只",
            "箱",
            "辆",
            "份",
            "张",
            "个",
        }:
            record["unit"] = solved.unit
        result["proof"] = record
    result["role_assisted"] = assisted
    result["operations"] = [solved.method] if solved.method else []
    if assisted:
        result["operations"].insert(
            0, "本地模型辅助识别数量角色。请核实目标与实绩是否对应。"
        )
    result["guidance"].update(
        kind="business",
        reason="按本次陈述核对，结果不代表审批、财务或验收确认。",
        question=comparison["clarify"],
        origin="quantity",
        options=[],
    )
    result["fallback_blocked"] = True
    for event in result["events"]:
        event["causes"] = [k for k in event["causes"] if k in routes]
    for seg in result["segments"]:
        seg["accepted"] = [k for k in seg["accepted"] if k in routes]
    return result
