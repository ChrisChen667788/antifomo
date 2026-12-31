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
    "订单|合同|基准|考核|要交|要[验发送签]|下单|合约|标准"
)
_ADJUST = re.compile("调减|调增|核减|追加|加订|减订|增订|下调|上调")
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
_PREPARE = re.compile(
    "发货单|发运单|运单|面单|签收单|验收单|出库单|到货通知|发货通知|备货|打包|装箱|已装车|"
    "准备发|准备送|待发|待运|待签|待验|仅开单|待收货"
)
_NEGATED = re.compile(
    "(?:还没|尚未|并未|未|没|没有|不曾|未曾)(?:能|正式|实际)?(?:发|签|送|到|验|通过|入库|出库|收|调拨)"
)
_ADVANCED = re.compile(
    "复核|初验|复验|初检|复检|首验|首检|复测|重验|终验|撤销验收|附条件|发货单|验收单|"
    "到货通知|发货通知|发运单|待发|备货|未发货|未签收|签收记录|发货记录|送达记录|验收记录|"
    "首批|尾批|第.{1,3}批|重新上报|再次上报|原始签收|净签收|换货|退货|各应|全体|"
    "签收目标|发货目标|验收目标|送达目标|调减|调增|更正|改报|出库单|面单"
)
_STOCK_ADVANCED = re.compile(
    "调拨|初盘|复盘|复点|重盘|重数|复核|退货|退还供应商|核销|更正|修正|改报|未入库|未出库"
)
_BOOK = re.compile(
    "期初|期末|账存|账面|账载|账上|库存|台账|总账|结存|结账|系统显示|开仓|开账"
)
_COUNT = re.compile("初盘|实盘|清点|实物|盘点|实点|实存|实有|点数|现场数")
_RECOUNT = re.compile("复盘|复点|重盘|重新清点|重新盘点|重数")
_TRANSFER = re.compile("调拨|转移至|调往|转往")
_IN = re.compile("入库|入仓|收回|调入|转入|归还|归库|退库|进货")
_OUT = re.compile(
    "退(?:给|还|回)(?:供|原厂)|退货给|出库|出仓|发走|发出|领用|领走|调出|转出|报废|核销|外借|借出"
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
    "分之|半数|一半|每[批箱个车人套组天周月]|折算|换算|分别签|库区分别|分别有|[元吨%]|小时|分钟|人天|人日|单价|预算|"
    "截至|截止|时限|上周|下周|上月|下月|可售|预留|目标库存|库存目标|样机|按期|按时|"
    "什么意思|教学|报表|示例|举例|模拟|怎么写|手册|文案|定义|演示|检索|查找|记录查询"
)


def _require(condition, reason="scope"):
    if not condition:
        raise Unresolved(reason)


def _stages(text):
    return {m.lastgroup for m in PREDICATE.finditer(text)} | (
        {"accepted"} if _ROUND.search(text) else set()
    )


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
            action = "subtract" if re.search("调减|核减|下调|减订", row.text) else "add"
            e = replace(row.event("baseline", action), subject=name)
            if _CORRECT.search(row.text):
                _correct(events, row, e)
            else:
                if not _ADJUST.search(row.text):
                    _require(not any(x.subject == name for x in events), "target")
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
                "其余(?:均|都|全部|全都)(?:已)?(?:合格|通过)",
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
        if row.stage and row.stage != stage:
            _require(row.stage != "multiple", "checkpoint")
            continue
        if row.goal or _ADJUST.search(row.text):
            goals.append(replace(row, stage=stage))
            continue
        if not row.stage:
            if (
                _PREPARE.search(row.text)
                or _TRANSIT.search(row.text)
                or "拒收" in row.text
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
    _require(evidence, stage)
    owners = {e.subject for e in baseline if e.subject}
    if len(owners) > 1:
        _require(owners == {e.subject for e in evidence}, "allocation")
    return baseline + evidence, _total(baseline), _total(evidence)


def _inventory(rows, question, clauses):
    """Book and physical balances are independent. Transfers have two
    postings so projection to either warehouse and consolidation agree."""
    focus = _focus(question, rows)
    _scope(clauses, rows, focus, "stock")
    book, moves, physical = [], [], {}
    control = None
    dates = set()
    for r in rows:
        text = r.text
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
                _require(
                    r.owner not in physical
                    or _RECOUNT.search(text)
                    or _CORRECT.search(text),
                    "inventory",
                )
                physical[r.owner] = r.event("count", "set")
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
    return book + moves + counts, _total(counts), _total(book + moves)


def resolve(raw):
    """Return a projection only for an advanced, explicit comparison.
    Ordinary and conversion questions retain their original solver."""
    body = norm(raw).replace("帐", "账")
    if (
        BLOCK.search(body)
        or _DEFER.search(body)
        or not (ASK.search(body) or ASK_MORE.search(body))
    ):
        return None
    stock = bool(
        _BOOK.search(body)
        and (_COUNT.search(body) or _RECOUNT.search(body))
        and _STOCK_ADVANCED.search(body)
    )
    if not stock and not (
        _GOAL.search(body) and (_ADVANCED.search(body) or len(_GOAL.findall(body)) > 1)
    ):
        return None
    atoms = [
        r
        for r in facts(body)
        if not metadata(r) and not (r.unit in {"组", "批"} and _ALL.match(r.after))
    ]
    if not atoms or any(a.unit not in _UNITS for a in atoms):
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
