"""Stage-bound reconciliation for physical goods and warehouse counts.

First bind quantities to the local owner, checkpoint and lot. Corrections
address those keys, never the most recent number in an unrelated ledger.
Only resolved, relevant observations are projected. No text is persisted.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction

from enterprise_balance import _number
from enterprise_business_events import (
    ASK_MORE,
    MISSING,
    OWNER,
    PARTS,
    PREDICATE,
    UNCERTAIN,
    Observation,
    Projection,
)
from enterprise_event_dimensions import SPLIT_UNCLEAR, metadata
from enterprise_object_pair import ASK, BLOCK, Fact, facts, norm
from enterprise_quantity import Unresolved

_UNITS = {"台", "件", "只", "套", "个", "箱", "辆", "份", "张", "块件"}
_GOAL = re.compile(
    "应[交验发送签有到收]|要求|目标|须[交验发送签]|约定|承诺|需[交验发送签]|订购|订了|原定|"
    "原计划|订单|合同|基准|考核|要交|要[验发送签]|下单|合约|标准"
)
_SHIFT = r"(?:改|挪|推迟|顺延|调整|移)(?:到|至)了?下(?:一)?(?:批|期)"
_REDUCTION = re.compile(
    rf"调减|核减|减订|下调|少发|少交|少送|{_SHIFT}|(?:已签署?|签署?|生效的?)补充协议.{{0,5}}取消"
)
_ADJUST = re.compile(rf"调增|追加|加订|增订|上调|{_REDUCTION.pattern}")
_CORRECT = re.compile("更正|纠正|修正|改报|改为|改成|调整为|变更为|勘误")
_APPROVED = re.compile("已批准|已同意|已授权|已生效|已获批|正式通过|已签署")
_REJECTED = re.compile("已否决|已驳回|申请撤回|申请已撤回|不予批准|仍按原")
_UNSETTLED = re.compile(
    "待定|待核|待查|待审批|待批|待授权|待确认|审批中|在审批|在协商|未决|未定|不确定|未明确|"
    "[没未](?:有)?(?:批|同意|确认|核实|生效|授权)|附条件|有条件通过|仍需整改|是否退|待生效"
)
_PROPOSAL = re.compile("提议|申请|拟|建议|请求|希望")
_ROUND = re.compile(
    "初验|初检|首验|首检|复验|复检|复测|重验|终验|附条件通过|有条件通过"
)
_RETEST = re.compile("复验|复检|复测|重验")
_FAIL = re.compile("不合格|[没未](?:有)?(?:过|通过|达标)|失败|未过验收")
_SUCCESS = re.compile("合格|通过|达标|验收完毕|验收完成|验讫|验过")
# Prepared stock is not a dispatch until custody actually changes.
_WAITING_DOCK = (
    r"打(?:好|完|好[了的]|完[了的])包|(?:还|仍|尚)在(?:库里|仓库|库房|装车区|待发区)|"
    r"等(?:待)?(?:提货|揽收|取货|装车)|尚未交运|未交承运"
)
_PREPARE = re.compile(
    _WAITING_DOCK
    + "|"
    + "发货单|发运单|运单|面单|签收单|验收单|出库单|到货通知|发货通知|备货|打包|装箱|已装车|"
    "准备发|准备送|待发|待运|待签|待验|仅开单|待收货"
)
_NEGATED = re.compile(
    "(?:还没|尚未|并未|未|没|没有|不曾|未曾)(?:能|正式|实际)?(?:发|签|送|到|验|通过|入库|出库|收|调拨)"
)
_ADVANCED = re.compile(
    _WAITING_DOCK
    + "|"
    + "质检|车分别|批分别|趟分别|回单.{0,5}分别签|(?:批|车|趟),?各|已驶离|合计应收到|其余已(?:送|放|到|运)|"
    "复核|初验|复验|初检|复检|首验|首检|复测|重验|终验|撤销验收|附条件|发货单|验收单|"
    "到货通知|发货通知|发运单|待发|备货|未发货|未签收|签收记录|发货记录|送达记录|验收记录|"
    "首批|尾批|第.{1,3}批|重新上报|再次上报|原始签收|净签收|换货|退货|各应|全体|"
    "签收目标|发货目标|验收目标|送达目标|调减|调增|更正|改报|出库单|面单|少发|少交|少送|"
    rf"{_SHIFT}|回单.{{0,6}}签收|分期验收|期独立验收|期合计通过|(?:追加|变更|调整|增订)前|(?:每期|各期|分期).{{0,10}}(?:附件|附表|明细|清单)"
)
_STOCK_ADVANCED = re.compile(
    "销账|卖出|售出(?!库)|寄存|代管|预留|拒收|全仓数|楼点|层点|"
    "调拨|初盘|复盘|复点|重盘|重数|复核|退货|退还供应商|核销|更正|修正|改报|未入库|未出库|"
    "盘点表|盘点单|出库单|入库单|调拨单|(?:货柜|货架|柜子|库位|仓位|柜|架)分别|个区.{0,6}(?:全部|所有)|个数相|盘出来|零件[仓库]"
)
_BOOK = re.compile(
    "期初|期末|账存|账面|账载|账上|库存|台账|总账|结存|结账|系统显示|开仓|开账"
)
_COUNT = re.compile(
    "初盘|实盘|清点|实物|盘点|盘出|数出|数到|数了|点到|实点|实存|实有|点数|现场数"
)
_RECOUNT = re.compile("复盘|复点|重盘|重新清点|重新盘点|重数")
_TRANSFER = re.compile("调拨|转移至|调往|转往")
_IN = re.compile("入库|入仓|收回|调入|转入|归还|归库|退库|进货|补进|补入")
_OUT = re.compile(
    "退(?:给|还|回)(?:供|原厂)|退货给|出库|出仓|发走|发出|领用|领走|调出|转出|报废|核销|外借|借出|销账|卖出|售出"
)
_ALL = re.compile(
    "合计|全库|所有仓|全体|全仓|汇总|合并|总计|一起算|一共|加起来|两组|二组"
)
_TOTAL = re.compile("累计|合计|总计|总数|总量|共计|总共|一共")
_PART = re.compile("其中|包括|已含|内含|包含|已计入|已算入")
_LOT = re.compile(r"(?:第([零一二三四五六七八九十百0-9]+)|([首尾末]))批")
_HEADER = re.compile("记录|情况|数据|清单|明细|结果|数量|凭证|总数|如下|分别")
_OTHER_ORDER = re.compile(
    "另一单|另单|别单|其他订单|另一订单|另一份订单|其他项目|另一项目|不计本|仅作参考"
)
_INCLUSION = re.compile("已计入|已算入|未计入|未算入|不计入|未包含|不包含")
_RETURN = re.compile("退货|退回|退掉|退还|退了|被退|退运")
_TRANSIT = re.compile("途中|在途|在路上|运输中")
_SUPPLEMENT = re.compile("补发|补寄|补送|换货|返修|整改|返工|修复|重做|重发")
_DEFER = re.compile(
    "分之|半数|一半|每[批箱个车人套组天周月]|折算|换算|库区分别|分别有|[元吨%]|小时|分钟|人天|人日|单价|预算|"
    "截至|截止(?!时)|时限|上周|下周|上月|下月|可售|目标库存|库存目标|样机|按期|按时|"
    "什么意思|教学|报表|示例|举例|模拟|怎么写|手册|文案|定义|演示|检索|查找|记录查询"
)


def _require(condition, reason="scope"):
    if not condition:
        raise Unresolved(reason)


def _stages(text):
    # Keep the verb intact; consuming just 签 after 回单 leaves a spurious
    # second predicate 收了 (delivery).
    text = re.sub("回单(?=.{0,6}签收)", "", text)
    text = re.sub("收货员|送货员|发货员|验收员", "", text)
    stages = {m.lastgroup for m in PREDICATE.finditer(text)}
    if _ROUND.search(text) or re.search("质检.{0,5}(通过|合格)", text):
        stages.add("accepted")
    if re.search("送来|已到.{1,6}(?:仓|库|店)|放进.{1,6}(?:仓|库|店)", text):
        stages.add("delivered")
    if re.search("签了(?!约)|签收", text):
        stages.add("signed")
    return stages


def _stage(text):
    found = _stages(text)
    if len(found) == 1:
        return next(iter(found))
    if len(found) > 1:
        if "补发" in text and "signed" in found:
            return "signed" if not _NEGATED.search(text) else "shipped"
        if "签收验收单" in text:
            return "signed"
        return "multiple"
    return ""


def _lot(text):
    match = _LOT.search(text)
    if not match:
        return ""
    if match[1]:
        return str(_number(match[1]))
    return "1" if match[2] == "首" else "last"


@dataclass(frozen=True)
class _Row:
    fact: Fact
    text: str
    owner: str
    stage: str
    lot: str
    goal: bool
    status: str

    def event(self, side, action="add", amount=None):
        return Observation(
            self.fact.part,
            self.owner,
            side,
            self.stage,
            self.fact.unit,
            self.fact.value if amount is None else amount,
            action,
            installment=self.lot,
        )


def _rows(clauses, atoms, stock):
    """Carry only explicit headings across punctuation. Never borrow a
    suffix from the next quantity in the same clause."""
    owner = header = ""
    prior = 0
    for i, fact in enumerate(atoms):
        for part in clauses[prior : fact.part - 1]:
            if names := OWNER.findall(part):
                if owner != names[-1]:
                    header = ""
                owner = names[-1]
            if _HEADER.search(part) and _stage(part):
                header = _stage(part)
        prior = fact.part
        end = i + 1 == len(atoms) or atoms[i + 1].part != fact.part
        local = fact.before + (fact.after if end else "")
        if _OTHER_ORDER.search(local):
            continue
        if names := OWNER.findall(local):
            if owner != names[-1]:
                header = ""
            owner = names[-1]
        if re.search("全体|总账|全库|全仓", local):
            owner = ""
        explicit = _stage(local)
        if (
            end
            and fact.part < len(clauses)
            and _INCLUSION.match(clauses[fact.part])
            and not re.search(r"[0-9零一二三四五六七八九十]", clauses[fact.part])
        ):
            local += clauses[fact.part]
        goal = bool(_GOAL.search(fact.before)) and not re.search(
            "实际|已发|已签收|已送达|已通过|已验收", fact.before
        )
        if explicit and not goal:
            header = ""
        following = []
        if end:
            for part in clauses[fact.part :]:
                if not part or _GOAL.search(part) or _stage(part) or OWNER.search(part):
                    break
                if (
                    _UNSETTLED.search(part)
                    or _APPROVED.search(part)
                    or _REJECTED.search(part)
                ):
                    following.append(part)
                    break
                if not re.search("变更|申请|审批|核实|主管|领导|结果|正在|仍在", part):
                    break
        yield _Row(
            fact,
            local,
            owner,
            "stock" if stock else explicit or ("" if goal else header),
            _lot(local),
            goal,
            "".join(following),
        )


def _confirmed(row):
    """A change or return request needs a disposition in its own scope."""
    text = row.text + row.status
    if _REJECTED.search(text):
        return False
    if _UNSETTLED.search(text) or (
        _PROPOSAL.search(text) and not _APPROVED.search(text)
    ):
        raise Unresolved("pending")
    if MISSING.search(text):
        raise Unresolved("missing")
    if UNCERTAIN.search(row.text):
        raise Unresolved("range")
    return True


def _focus(question, rows):
    asked = set(OWNER.findall(question))
    subjects = {r.owner for r in rows if r.owner}
    if len(asked) == 1:
        _require(any(asked.intersection(OWNER.findall(r.text)) for r in rows), "owner")
        return next(iter(asked))
    if len(asked) > 1 or len(subjects) > 1:
        _require(_ALL.search(question), "owner")
    return ""


def _scope(clauses, rows, focus, stage):
    """Unknown unnumbered evidence can block only its corresponding
    checkpoint and owner. The numeric rows check their own conditions."""
    owner = heading = ""
    parts = {r.fact.part for r in rows}
    for i, part in enumerate(clauses, 1):
        if names := OWNER.findall(part):
            if owner != names[-1]:
                heading = ""
            owner = names[-1]
        if actual := _stage(part):
            heading = actual if _HEADER.search(part) else ""
        if (
            i in parts
            or (focus and owner and owner != focus)
            or _OTHER_ORDER.search(part)
        ):
            continue
        if (
            stage != "stock"
            and (actual or heading) not in ("", stage)
            and not _ADJUST.search(part)
        ):
            continue
        if SPLIT_UNCLEAR.search(part):
            raise Unresolved("allocation")
        if _UNSETTLED.search(part) or _PROPOSAL.search(part):
            raise Unresolved("pending")
        if MISSING.search(part) or re.search(
            "没清点|没有清点|尚未盘|未清点|没反馈", part
        ):
            raise Unresolved("missing")


def _correct(events, row, event):
    """A replacement needs one earlier record with the same identity."""
    keys = [
        i
        for i, e in enumerate(events)
        if (e.subject, e.stage, e.side, e.action)
        == (event.subject, event.stage, event.side, event.action)
        and (not row.lot or e.installment == row.lot)
    ]
    _require(len(keys) == 1, "allocation")
    i = keys[0]
    events[i] = replace(event, installment=events[i].installment)


def _total(events):
    return sum(
        ((-e.amount if e.action == "subtract" else e.amount) for e in events),
        Fraction(),
    )


def _baseline(rows, focus):
    events = []
    for row in rows:
        if not _confirmed(row):
            continue
        names = tuple(dict.fromkeys(OWNER.findall(row.text)))
        if len(names) > 1:
            _require(
                "各" in row.text and len({s[-1] for s in names}) == 1, "allocation"
            )
        elif not names:
            names = (row.owner,)
        for name in names:
            if focus and name and name != focus:
                continue
            action = "subtract" if _REDUCTION.search(row.text) else "add"
            e = replace(row.event("baseline", action), subject=name)
            if _CORRECT.search(row.text):
                _correct(events, row, e)
            else:
                if not _ADJUST.search(row.text):
                    _require(
                        not any(
                            x.subject == name
                            and (
                                not row.lot.startswith("期") or x.installment == row.lot
                            )
                            for x in events
                        ),
                        "target",
                    )
                else:
                    _require(any(x.subject == name for x in events), "target")
                events.append(e)
    _require(events, "target")
    return events


def _inspection(rows, question, clauses):
    """A retest may be an audit sample, a recovered failure, or an
    observation of unknown overlap. Never sum these indiscriminately."""
    initial_only = bool(re.search("初验|初检|首验|首检", question))
    retest_only = bool(_RETEST.search(question))
    _require(not (initial_only and retest_only), "checkpoint")
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.owner, row.lot].append(row)
    events = []
    for group in grouped.values():
        initial, recovered, failures, inspected, revoked, audit = [], [], [], [], [], []
        final = control = None
        for r in group:
            text = r.text
            retest = bool(_RETEST.search(text))
            if (initial_only and (retest or "终验" in text)) or (
                retest_only and not retest
            ):
                continue
            if not _confirmed(r):
                continue
            if re.search("撤销|取消|作废|撤回|吊销", text):
                revoked.append(r.event("evidence", "subtract"))
            elif _FAIL.search(text):
                if not retest:
                    failures.append(r.event("evidence", "subtract"))
                elif _PART.search(text) and not failures:
                    # An adverse retest on a previously passed sample needs
                    # an explicit release decision.
                    raise Unresolved("pending")
            elif _NEGATED.search(text) or (
                _PREPARE.search(text)
                and not re.search(
                    "明确合格|明确通过|确认通过|确认合格|验收单上.{0,5}(?:合格|通过)",
                    text,
                )
            ):
                continue
            elif not _SUCCESS.search(text):
                if not retest and re.search("初验|送检|初检|送验", text):
                    inspected.append(r.event("evidence"))
            elif "终验" in text or _CORRECT.search(text) and _TOTAL.search(text):
                _require(final is None)
                final = r.event("evidence", "set")
            elif _TOTAL.search(text) and not retest:
                _require(control is None)
                control = r.event("evidence", "set")
            elif retest:
                included = re.search("已计入|已算入|已含|抽检|抽查", text)
                separate = _SUPPLEMENT.search(text) or re.search(
                    "另|未过项|不合格品|剩余|未计入|未算入|未包含|不包含", text
                )
                if retest_only:
                    recovered.append(r.event("evidence"))
                elif included or (_PART.search(text) and not separate and not failures):
                    audit.append(r.event("evidence"))
                else:
                    if not separate and not failures:
                        _require(
                            not any(
                                not _RETEST.search(x.text) and _SUCCESS.search(x.text)
                                for x in group
                            )
                        )
                    recovered.append(r.event("evidence"))
            else:
                if _PART.search(text) and initial:
                    _require(r.fact.value <= _total(initial))
                elif _CORRECT.search(text):
                    _correct(initial, r, r.event("evidence"))
                else:
                    initial.append(r.event("evidence"))
        if (
            inspected
            and not initial
            and re.search(
                "其余(?:均|都|全部|全都)?(?:已)?(?:合格|通过)",
                "".join(
                    clauses[
                        max(r.fact.part for r in group) - 1 : max(
                            r.fact.part for r in group
                        )
                        + 1
                    ]
                ),
            )
        ):
            _require(len(inspected) == 1 and failures)
            initial = inspected + failures
        if failures:
            _require(_total(recovered) <= -_total(failures))
        if inspected and initial:
            _require(0 <= _total(initial) <= _total(inspected))
        if audit:
            _require(initial and _total(audit) <= _total(initial))
        passed = [final] if final else initial + recovered
        if control:
            _require(not passed or _total(passed) == control.amount)
            passed = [control]
        _require(not revoked or (passed and _total(passed + revoked) >= 0))
        events.extend(passed + revoked)
    return events


def _partition(rows, focus):
    """A global count and a complete set of local shares are one fact."""
    _require(focus and len(rows) > 1, "allocation")
    top, *parts = rows
    _require(
        not top.owner and _TOTAL.search(top.text) and _PART.search(parts[0].text),
        "allocation",
    )
    owners = {p.owner for p in parts}
    _require(
        focus in owners
        and "" not in owners
        and len(owners) == len(parts)
        and all(s[-1] == focus[-1] for s in owners)
        and all(
            _confirmed(p)
            and p.stage in ("", top.stage)
            and not _NEGATED.search(p.text)
            and not _RETURN.search(p.text)
            for p in rows
        )
        and sum(p.fact.value for p in parts) == top.fact.value,
        "allocation",
    )
    return [replace(p, stage=top.stage) for p in parts if p.owner == focus]


def _shipments(rows, stage, question):
    events = []
    gross = re.search("原始|当时|最初|退货前|毛签收", question)
    net = re.search("净签收|退货后|扣除退|扣退|净收", question)
    for r in rows:
        text = r.text
        if _RETURN.search(text):
            if stage == "shipped" or gross or _TRANSIT.search(text):
                continue
            _require(stage == "signed" and net)
            if _confirmed(r):
                _require(_total(events) >= r.fact.value)
                events.append(r.event("evidence", "subtract"))
            continue
        if _PREPARE.search(text) and not re.search(
            "已发出|实际发出|已发货(?!单)|已送达|已签收(?!验收单|单)", text
        ):
            continue
        if _NEGATED.search(text) and not (
            stage == "shipped" and "补发" in text and "未签收" in text
        ):
            continue
        if re.search("计划|明天|后天|将于|打算|预计|尚待|尚在|待发|拟发|拟送", text):
            continue
        if _TRANSIT.search(text) and stage != "shipped":
            continue
        if "拒收" in text:
            _require(not _PART.search(text))
            continue
        if not _confirmed(r):
            continue
        e = r.event("evidence")
        if _CORRECT.search(text):
            _correct(events, r, e)
            continue
        if _TOTAL.search(text) and events:
            _require(_total(events) == e.amount)
            continue
        if _PART.search(text) and events:
            _require(e.amount <= _total(events))
            continue
        if r.lot:
            same = [x for x in events if (x.subject, x.installment) == (r.owner, r.lot)]
            if same and not _SUPPLEMENT.search(text):
                _require(len(same) == 1 and same[0].amount == e.amount)
                continue
        events.append(e)
    return events


def _material(row):
    # A literal noun following a quantity is useful for disallowing a
    # comparison. Do not derive a product from a verb or an event qualifier.
    tail = row.fact.after
    if re.fullmatch(r"[一-龥A-Za-z]{2,10}", tail) and not re.search(
        "未|无|另|剩|已|不|其|余|退|发|签|送|到|收|验|检|合格|通过|其中|计划|只有|复核|后|更正|台账|扣|和|或|加|分别|在|待|整改|取消|上报|尚|返|明确|确认|拒|撤|装|实|约|预|各|是否",
        tail,
    ):
        return tail
    return ""


def _arrival_difference(rows, clauses):
    """Only a closed, explicitly delivered remainder can be inferred.
    The absence of a receipt alone is never evidence of delivery."""
    sources = [r for r in rows if not r.goal and r.stage == "shipped"]
    pending = [r for r in rows if not r.goal and _TRANSIT.search(r.text)]
    if len(sources) != 1 or len(pending) != 1:
        return []
    source, rest = sources[0], pending[0]
    if rest.fact.part >= len(clauses):
        return []
    release = clauses[rest.fact.part]
    if not re.match(
        "其余(?:均|都|全部)?已(?:经)?(?:送到|送达|运到|放进|入库|到货|抵达)", release
    ):
        return []
    _require(
        source.owner == rest.owner
        and source.fact.part <= rest.fact.part <= source.fact.part + 1
        and (_PART.search(rest.text) or re.search("里还|中还", rest.text))
        and _confirmed(source)
        and _confirmed(rest)
        and not _NEGATED.search(source.text)
        and not _PREPARE.search(source.text)
        and not _UNSETTLED.search(release)
        and not re.search("计划|准备|预计|未确认|假如|可能|疑似", source.text + release)
        and not re.search("退回|退货|退运|损坏|丢失", "".join(clauses))
        and rest.fact.value <= source.fact.value,
        "delivery",
    )
    _require(
        len({d for c in clauses for d in re.findall("周[一二三四五六日天]", c)}) <= 1,
        "time",
    )
    return [
        replace(source, stage="delivered").event("evidence"),
        replace(rest, stage="delivered").event("evidence", "subtract"),
    ]


def _goods(rows, stage, question, clauses):
    focus = _focus(question, rows)
    _scope(clauses, rows, focus, stage)
    if focus and any("全体" in r.text for r in rows):
        rows = [r for r in rows if r.goal] + _partition(
            [r for r in rows if not r.goal], focus
        )
    requested_lot = _lot(question)
    goals, actual = [], []
    for i, row in enumerate(rows):
        if requested_lot and row.lot and row.lot != requested_lot:
            continue
        if not row.stage and _CORRECT.search(row.text) and i:
            prev = rows[i - 1]
            if prev.owner == row.owner and not prev.goal:
                row = replace(row, stage=prev.stage, lot=row.lot or prev.lot)
        if (
            focus
            and row.owner
            and row.owner != focus
            and focus not in OWNER.findall(row.text)
        ):
            continue
        if stage == "accepted" and not row.goal and re.search("送检|送验", row.text):
            _require(
                not re.search(
                    "未送|没送|待送|拟送|准备送|计划|明天|尚未|申请|预计", row.text
                ),
                "pending",
            )
            row = replace(row, stage="accepted")
        if row.stage and row.stage != stage:
            _require(
                row.stage != "multiple" or stage not in _stages(row.text), "checkpoint"
            )
            continue
        if row.goal or _ADJUST.search(row.text):
            if re.search(rf"少发|少交|少送|{_SHIFT}", row.text):
                # An observed shortfall is not a change to the obligation.
                _require(
                    not re.search("下批|下期|跨期|全部批次", question), "allocation"
                )
                approved = re.search(
                    "同意|批准|核准|确认|生效|已签", row.text + row.status
                )
                executed = (
                    re.search(_SHIFT, row.text)
                    and "了" in row.text
                    and re.search("客户|买方|甲方|双方", row.text)
                )
                _require(
                    (approved or executed)
                    and not re.search(
                        "不同意|未同意|未批准|打算|想要|如果|可能|未改|没有改", row.text
                    ),
                    "pending",
                )
            if "取消" in row.text:
                _require(
                    not re.search(
                        "未签|没签|拟签|未生效|打算|考虑|可能|暂不|不取消", row.text
                    ),
                    "pending",
                )
            goals.append(replace(row, stage=stage))
            continue
        if not row.stage:
            if (
                _PREPARE.search(row.text)
                or _TRANSIT.search(row.text)
                or "拒收" in row.text
            ):
                continue
            if stage != "accepted" and re.search(
                "通过.{0,6}(?:测试|检测|检查)", row.text
            ):
                continue
            if stage == "accepted" and re.search("返修|整改|待检", row.text):
                continue
            if (
                (
                    _RETURN.search(row.text)
                    or stage == "accepted"
                    and _FAIL.search(row.text)
                )
                or row.lot
                and actual
                and actual[-1].lot
            ):
                row = replace(row, stage=stage)
            else:
                raise Unresolved("scope")
        actual.append(row)
    if requested_lot:
        _require(
            all(g.lot == requested_lot for g in goals)
            and all(r.lot == requested_lot for r in actual),
            "allocation",
        )
    baseline = _baseline(goals, focus)
    items = {_material(r) for r in goals + actual} - {""}
    _require(len(items) <= 1, "material")
    if stage == "accepted":
        evidence = _inspection(actual, question, clauses)
    else:
        evidence = _shipments(actual, stage, question)
    if stage == "delivered" and not evidence:
        relevant = [
            r
            for r in rows
            if (not focus or r.owner == focus)
            and (not requested_lot or r.lot == requested_lot)
        ]
        evidence = _arrival_difference(relevant, clauses)
    _require(evidence, stage)
    if stage == "delivered" and (
        sites := re.search(rf"({_NUMBER})家(?:分店|门店).{{0,6}}合计", "".join(clauses))
    ):
        _require(
            len({e.subject for e in evidence if e.subject and e.subject != "分店"})
            == _number(sites[1]),
            "allocation",
        )
    owners = {e.subject for e in baseline if e.subject}
    if len(owners) > 1:
        _require(owners == {e.subject for e in evidence}, "allocation")
    return baseline + evidence, _total(baseline), _total(evidence)


_NUMBER = r"[零一二三四五六七八九十百0-9]+"
_PHASE = re.compile(rf"第?({_NUMBER})期")
_SPLIT = re.compile(rf"(?:分(?:成)?)?({_NUMBER})(车|批|趟|张回单|份回单)")
_BIN_LIST = re.compile(rf"({_NUMBER})个(货柜|货架|柜子|库位|仓位|柜|架)分别")
_CLOSED_ZONES = re.compile(rf"({_NUMBER})个区.{{0,6}}(?:全部|所有)")
_ONLY_ZONES = re.compile(rf"(?:只|就|仅)(?:有|这|有这)?({_NUMBER})个区")
_ONLY_FLOORS = re.compile(rf"(?:所有|全部|全仓).{{0,10}}(?:这|共)({_NUMBER})层")
_PACKS = re.compile("整箱|整件箱|封箱")
_RESERVE = re.compile("仍在库|还在库|未出库|未扣账|没扣|未扣减")
_DAMAGED = re.compile(
    "糊了|模糊|洇了|泡坏|损毁|损坏|撕掉|缺页|缺失|找不到|[没未]找到|遗失|看不清|辨认不出|[未没]交|没报|未报|还没到|不详|未知"
)


def _structural(fact):
    # A bin count, number of dispatches or the two sides of a question
    # describes the shape of the evidence, not the quantity of goods.
    return (
        fact.unit == "家"
        and re.match("(?:分店|门店).{0,6}合计", fact.after)
        or fact.unit == "轮"
        and fact.before.endswith(("下", "这", "上", "本"))
        or fact.unit == "个"
        and fact.after.startswith("区")
        and re.search("只|仅|就", fact.before)
        or fact.unit == "车"
        and re.search("驶离|离仓|已发车", fact.after)
        or fact.unit == "个"
        and re.match(
            "数(?:量)?(?:相|对|一|吻合|是否|能)|区.{0,6}(?:全部|所有)|(?:货柜|货架|柜子|库位|仓位|柜|架)分别",
            fact.after,
        )
        or fact.unit in {"车", "趟", "批"}
        and (fact.before.endswith(("分", "分成")) or fact.after.startswith("分别"))
    )


def _scaled_items(rows, clauses, stock, packed):
    """Reduce an explicit multiplicity to a single base-unit quantity.
    Counted cartons require separate loose-piece evidence, never a rate
    attached to a shipment, a target, or a movement in book stock."""
    result = []
    for i, row in enumerate(rows):
        if packed and row.fact.unit == "箱":
            _require(
                _PACKS.search(row.text)
                and _confirmed(row)
                and i + 1 < len(rows)
                and not _BOOK.search(row.text)
                and not _IN.search(row.text)
                and not _OUT.search(row.text),
                "unit",
            )
            continue
        if packed and "每箱" in row.text:
            _require(
                i > 0
                and rows[i - 1].fact.unit == "箱"
                and row.fact.unit != "箱"
                and _confirmed(row)
                and row.fact.part - rows[i - 1].fact.part <= 1
                and not re.search(
                    "预计|约|待|最多|至少|上限|容量|规格|计划|理论|可装|拟装", row.text
                ),
                "unit",
            )
            cartons = rows[i - 1]
            _require(
                cartons.fact.value > 0
                and cartons.fact.value % 1 == 0
                and row.fact.value > 0,
                "unit",
            )
            row = replace(
                row,
                text="实盘" + row.text,
                lot="整箱",
                fact=replace(row.fact, value=cartons.fact.value * row.fact.value),
            )
        if not stock and row.fact.unit in {"车", "批", "趟"}:
            _require(
                i + 1 < len(rows)
                and rows[i + 1].fact.before.startswith("各")
                and row.stage in {"shipped", "signed", "delivered"}
                and not row.goal
                and _confirmed(row)
                and not _NEGATED.search(row.text)
                and not re.search("计划|约|准备|打算|预计", row.text)
                and row.fact.value > 0
                and row.fact.value % 1 == 0,
                "pending",
            )
            continue
        if not stock and i > 0 and rows[i - 1].fact.unit in {"车", "批", "趟"}:
            count = rows[i - 1]
            _require(
                row.fact.part - count.fact.part <= 1
                and row.owner == count.owner
                and row.stage in ("", count.stage),
                "allocation",
            )
            row = replace(
                row,
                stage=count.stage,
                fact=replace(row.fact, value=count.fact.value * row.fact.value),
            )
        result.append(row)
    if packed:
        _require(
            sum(r.fact.unit == "箱" for r in rows) == 1
            and sum("每箱" in r.text for r in rows) == 1
            and any("散" in r.text and _COUNT.search(r.text) for r in rows)
            and not re.search(
                "不含|不计|未计|已含|没拆|抽检|抽样|未拆|不算|另算", "".join(clauses)
            ),
            "scope",
        )
    return result


def _expand_lists(rows, clauses, stock):
    """Bind an explicit list to its declared cardinality and heading.
    A naked conjunction may continue that list only within the same part."""
    result = list(rows)
    for i, clause in enumerate(clauses, 1):
        match = _BIN_LIST.search(clause) if stock else _SPLIT.search(clause)
        if not match:
            continue
        part = i
        if not stock and "分别" not in clause:
            if i >= len(clauses) or not clauses[i].startswith("分别"):
                continue
            part = i + 1
        members = [j for j, r in enumerate(rows) if r.fact.part == part]
        _require(len(members) == _number(match[1]), "allocation")
        kind = "stock" if stock else _stage(clause)
        _require(
            kind
            and kind != "multiple"
            and not _NEGATED.search(clause)
            and not _UNSETTLED.search(clause)
            and not re.search("预计|计划|暂估|打算", clause),
            "pending",
        )
        if stock:
            _require(_COUNT.search(clause) or _RECOUNT.search(clause), "inventory")
        for pos, j in enumerate(members, 1):
            row = rows[j]
            _require(not row.goal and row.stage in ("", kind), "allocation")
            if stock:
                _require(
                    not _IN.search(row.text) and not _OUT.search(row.text), "inventory"
                )
                result[j] = replace(row, text="实盘" + row.text, lot=f"{match[2]}{pos}")
            else:
                if kind == "accepted" and pos > 1 and not row.stage:
                    heading = rows[members[0]].text
                    _require(
                        _SUCCESS.search(heading)
                        and not _FAIL.search(heading)
                        and not _NEGATED.search(heading)
                        and not _PREPARE.search(heading)
                        and re.fullmatch("和|及|与|以及", row.text),
                        "accepted",
                    )
                    row = replace(row, text="验收通过" + row.text)
                result[j] = replace(row, stage=kind)
    return result


def _phase_records(rows, stage, question, body):
    if stage != "accepted" or not re.search("期独立验收|期合计通过|分期验收", body):
        return rows
    _require(_ALL.search(question), "allocation")
    tagged = []
    for row in rows:
        phase = _PHASE.search(row.text)
        _require(phase and not row.lot and row.stage in ("", "accepted"), "allocation")
        _require(row.stage or _SUCCESS.search(row.text), "checkpoint")
        tagged.append(replace(row, lot="期" + str(_number(phase[1])), stage=stage))
    goals = [r.lot for r in tagged if r.goal]
    actual = [r.lot for r in tagged if not r.goal]
    _require(
        len(set(goals)) == len(goals) and sorted(goals) == sorted(actual), "allocation"
    )
    return tagged


def _incomplete(body, stock, question):
    """An old order, a missing allocation schedule or an illegible
    movement slip cannot serve as evidence for a complete comparison."""
    if (
        not stock
        and re.search(rf"{_NUMBER}车(?:已|已经)?(?:驶离|离仓|发车)", body)
        and not re.search(r"每车|分别|车.{0,8}[0-9]+(?:件|台|套)", body)
    ):
        raise Unresolved("missing")
    if stock:
        if re.search(
            "盘点表|盘点单|清单|出库单|入库单|调拨单|实盘数", body
        ) and _DAMAGED.search(body):
            raise Unresolved("missing")
        return
    if (
        re.search("(?:追加|变更|调整|增订)前", body)
        and re.search("只(?:有|找|看|查|剩)|仅有|仅能|仅剩|只拿到", body)
        and re.search("最新|调整后|变更后|追加后|增订后", body)
    ):
        raise Unresolved("target")
    if (
        re.search("本期|这期|当期|第.+期", question)
        and re.search("每期|各期|分期", body)
        and re.search("附件|附表|明细|清单", body)
        and _DAMAGED.search(body)
    ):
        raise Unresolved("allocation")


def _inventory(rows, question, clauses):
    """Book and physical balances are independent. Transfers have two
    postings so projection to either warehouse and consolidation agree."""
    focus = _focus(question, rows)
    _scope(clauses, rows, focus, "stock")
    book, moves, physical = [], [], {}
    control = None
    dates = set()
    report = ",".join(clauses)
    zones = _CLOSED_ZONES.search(report) or _ONLY_ZONES.search(report)
    floors = _ONLY_FLOORS.search(report)
    named = set()
    excluded = []
    for r in rows:
        text = r.text
        next_clause = clauses[r.fact.part] if r.fact.part < len(clauses) else ""
        if "预留" in text and _RESERVE.search(text + next_clause):
            _require(
                _confirmed(r)
                and not _BOOK.search(text)
                and not _COUNT.search(text)
                and (not _OUT.search(text) or "未出库" in text),
                "inventory",
            )
            continue
        if re.search("拒收|拒签", text) and re.search(
            "未入库|没有入库|没入库", text + next_clause
        ):
            continue
        if re.search("寄存|代管", text):
            _require(
                _PART.search(text)
                and "自有" in question
                and re.search("他人|别家|代管|外单位|客户|他家", text)
                and _confirmed(r),
                "inventory",
            )
            excluded.append(r.event("count", "subtract"))
            continue
        if floors and re.search("搬到|移到|转到", text):
            _require(
                _ALL.search(question)
                and re.search("没发生出入库|无出入库|未出库|库内|不影响库存", report),
                "inventory",
            )
            continue
        if floors and (
            floor := re.search(rf"({_NUMBER})(?:楼|层)(?:点到|清点|数到|实盘|有)", text)
        ):
            _require(
                not re.search("预计|暂估|大约|待核|不确定|未清点|没清点", text),
                "inventory",
            )
            label = "楼" + str(_number(floor[1]))
            _require(label not in named, "inventory")
            named.add(label)
            r = replace(r, lot=label)
            text = "实盘" + text
        if "销账" in text:
            _require(
                not re.search("尚未|没有|未销|待销|准备|计划|拟|没销", text), "pending"
            )
        if zones and (
            zone := re.fullmatch(
                r"([一-龥A-Z]{1,8}区)(?:有|存|放|共|为|实盘|数出)",
                re.sub(r"^.*(?:盘点表|盘点|实盘)(?:上|记载|写明)?", "", text),
            )
        ):
            _require(
                any(_COUNT.search(c) for c in clauses[: r.fact.part])
                and zone[1] not in named,
                "inventory",
            )
            named.add(zone[1])
            r = replace(r, lot=zone[1])
            text = "实盘" + text
        if _TRANSFER.search(text):
            names = OWNER.findall(text)
            _require(
                len(names) == 2
                and len(set(names)) == 2
                and re.search("到|至|往|给", text),
                "owner",
            )
            if _NEGATED.search(text) or not _confirmed(r):
                continue
            for owner, action in zip(names, ("subtract", "add"), strict=True):
                if not focus or owner == focus:
                    moves.append(replace(r.event("movement", action), subject=owner))
            continue
        if focus and r.owner and r.owner != focus:
            continue
        if (
            re.search("今天|今日", question)
            and re.search("昨天|昨日", text)
            and (_COUNT.search(text) or _RECOUNT.search(text))
        ):
            continue
        if (
            _NEGATED.search(text)
            or _TRANSIT.search(text)
            or re.search("计划|待入库|待出库", text)
        ):
            continue
        if not _confirmed(r):
            continue
        if _COUNT.search(text) or _RECOUNT.search(text):
            dates.update(
                "today" if day.startswith("今") else "prior"
                for day in re.findall("今天|今日|昨天|昨日", text)
            )
            _require(len(dates) <= 1, "inventory")
            if _TOTAL.search(text):
                _require(control is None, "inventory")
                control = r.event("count", "set")
            else:
                key = (r.owner, r.lot) if r.lot else r.owner
                _require(
                    key not in physical
                    or _RECOUNT.search(text)
                    or _CORRECT.search(text),
                    "inventory",
                )
                physical[key] = r.event("count", "set")
        elif _IN.search(text) or _OUT.search(text):
            _require(not (_IN.search(text) and _OUT.search(text)), "inventory")
            event = r.event("movement", "subtract" if _OUT.search(text) else "add")
            if _CORRECT.search(text):
                _correct(moves, r, event)
            else:
                moves.append(event)
        elif _BOOK.search(text):
            event = r.event("baseline", "set")
            if _CORRECT.search(text):
                _correct(book, r, event)
            else:
                _require(not any(x.subject == r.owner for x in book), "inventory")
                book.append(event)
        else:
            raise Unresolved("inventory")
    if zones or floors:
        _require(
            len(named) == len(physical) == _number((zones or floors)[1]), "inventory"
        )
    _require(book and (physical or control), "inventory")
    counts = list(physical.values()) or [control]
    if physical and control:
        _require(_total(counts) == control.amount, "inventory")
    stores = {e.subject for e in book}
    if stores != {""}:
        _require("" not in stores and stores == set(physical), "inventory")
        _require(all(m.subject in stores for m in moves), "owner")
        for b in book:
            _require(
                b.amount + _total([m for m in moves if m.subject == b.subject]) >= 0,
                "inventory",
            )
    else:
        _require(not focus, "owner")
    if excluded:
        _require(
            len(counts) == len(excluded) == 1
            and counts[0].part < excluded[0].part
            and counts[0].amount >= excluded[0].amount,
            "inventory",
        )
        counts += excluded
    return book + moves + counts, _total(counts), _total(book + moves)


def resolve(raw):
    """Return a projection only for an advanced, explicit comparison.
    Ordinary and conversion questions retain their original solver."""
    body = norm(raw).replace("帐", "账")
    body = re.sub("下一(?=批|期)", "下", body)
    packed = (
        "每箱" in body
        and _PACKS.search(body)
        and "散" in body
        and _BOOK.search(body)
        and _COUNT.search(body)
    )
    if (
        BLOCK.search(body)
        or _DEFER.search(body.replace("每箱", "") if packed else body)
        # Existing stock projection handles loose inventory without a
        # per-carton rate. A named carton area is not a count of cartons.
        or not packed
        and "零散货物" in body
        or "分别签" in body
        and not re.search("回单.{0,5}分别签", body)
        or "预留" in body
        and not _RESERVE.search(body)
        or not (ASK.search(body) or ASK_MORE.search(body))
    ):
        return None
    stock = bool(
        _BOOK.search(body)
        and (_COUNT.search(body) or _RECOUNT.search(body))
        and (_STOCK_ADVANCED.search(body) or packed or _ONLY_FLOORS.search(body))
    )
    if not stock and not (
        _GOAL.search(body) and (_ADVANCED.search(body) or len(_GOAL.findall(body)) > 1)
    ):
        return None
    # Avoid reading the noun “零件库” as a zero-size transaction.
    parsed = re.sub(r"零件(?=仓|库|区|柜|架)", "部件", body)
    atoms = [
        r
        for r in facts(parsed)
        if not _structural(r)
        and not metadata(r)
        and not (r.unit in {"组", "批"} and _ALL.match(r.after))
    ]
    repeat = bool(not stock and re.search("(?:批|车|趟),?各", body))
    if not atoms or any(
        a.unit not in _UNITS and not (repeat and a.unit in {"批", "车", "趟"})
        for a in atoms
    ):
        return None
    parts = PARTS.split(body)
    last = atoms[-1].part
    clauses = parts[:last]
    tail = [p for p in parts[last:] if p]
    if not tail:
        return None
    q = tail.pop()
    if not (
        ASK.search(q) or ASK_MORE.search(q) or re.search("够|达标|足够|对上|齐了", q)
    ):
        return None
    while tail and re.search("仅看|只算|按|仅按|只看|以.+为准", tail[-1]):
        q = tail.pop() + q
    clauses.extend(tail)
    rows = list(_rows(clauses, atoms, stock))
    domain, stage = ("stock", "stock") if stock else ("goods", _stage(q))
    if not stock:
        if not stage:
            targets = {r.stage for r in rows if r.goal and r.stage}
            if len(targets) != 1:
                return None
            stage = next(iter(targets))
        if stage == "multiple":
            return Projection(domain, "", (), issue="checkpoint")
        if (
            not _ADVANCED.search(body)
            and len({r.stage for r in rows if r.goal and r.stage}) < 2
        ):
            return None
    try:
        _incomplete(body, stock, q)
        if packed or repeat:
            rows = _scaled_items(rows, clauses, stock, packed)
            atoms = [r.fact for r in rows]
        rows = _expand_lists(rows, clauses, stock)
        rows = _phase_records(rows, stage, q, body)
        _require(len({a.unit for a in atoms}) == 1, "unit")
        _require(all(a.value % 1 == 0 for a in atoms), "unit")
        _require(
            not any(
                re.search(
                    r"[-−负～~]$|(?<!合)(?<!按)约$|[0-9一二三四五六七八九十百]+[到至]$",
                    a.before,
                )
                for a in atoms
            ),
            "range",
        )
        if stock:
            events, target, actual = _inventory(rows, q, clauses)
        else:
            events, target, actual = _goods(rows, stage, q, clauses)
        _require(min(target, actual) >= 0)
        return Projection(domain, stage, tuple(events), target, actual)
    except Unresolved as exc:
        return Projection(domain, stage, (), issue=str(exc))
