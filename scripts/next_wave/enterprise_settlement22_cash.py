"""Separate effective charges from receipts, reversals and unposted instructions."""

import re
from fractions import Fraction

from enterprise_balance import _number
from enterprise_event_dimensions import INSTRUCTION, NUMBER, unresolved_scope
from enterprise_settlement22_ledger import NeedEvidence, Unsupported, require, select

_DUE = re.compile(
    r"应收|该收|约定收|原价|原定收|合同总价|约好收|应付|要(?:向.{1,8})?收|"
    r"谈妥的|(?:货款|年度.{1,8}费)(?:共计|一共|总共|合计)|回款目标"
)
_POSTED = re.compile(
    r"到账|入账|实收|进账|已收|收到|净收|收讫|付清|(?:汇|付)到(?:公司|我们|我司)(?:账户|账上)|"
    r"已回款|又收|补收|收了|实际回款|(?:客户|对方|主办方)实付"
)
_FUTURE = re.compile(
    r"待清算|处理中|在途|(?:尚?未|没|待)(?:到|入|付|收|退|汇)|"
    r"明天|明日|次日|下周|下个月|下月|预计|计划|将于|将到|将会|打算|拟退|承诺|预期|预定|拟于|有望|保证会|约好.{0,5}再付"
)
_DEBIT = re.compile(r"退款|原路退|退回|退了|退给|退还|冲正|冲回|退汇|冲销")
_RELIEF = re.compile(r"下调|调低|减免|减收|少收|优惠|折让|调减|核减")
_EXTRA = re.compile(r"另应加收|应另付|另计|加收|调高|调增|上调")
_REPLACE = re.compile(r"改为|调整为|变更为|修正为|更正为|降至|调至")
_APPROVED = re.compile(
    r"双方|合同写明|按(?:已签|已生效的?)?补充协议|已批准|确认生效|已生效|签字|签署|核准|同意|已获批|已通过|正式"
)
_PROPOSED = re.compile(r"申请|提议|要求|希望|拟|审批|待批|尚未批准|还没同意|协商中")
_REJECTED = re.compile(r"驳回|否决|拒绝|撤回|维持原")
_COUNT = re.compile(rf"(?<!第)({NUMBER})(?:笔|次(?=到[账款]|入账|进账))")
_PART = re.compile(r"^(?:一笔|第.{1,3}笔|另(?:外)?一笔|分别(?:是|为)?|和|与|、|及)?#")
_SAID = re.compile(r"(?:客户|对方|买方).{0,4}(?:说|称|表示|自述|声称)|据说|口头")
_SKIP = re.compile(
    r"另单|单付|别单|不计入|单算|别的项目|其他项目|上一单|上期已|发票|开票"
)


def check_charges(clauses):
    """A pending additive line invalidates even a fully settled base charge."""
    for i, part in enumerate(clauses):
        if (
            "元" in part
            or not _EXTRA.search(part)
            or re.search("不再|无需|免收|取消|不计入|另单|其他项目", part)
        ):
            continue
        context = "".join(clauses[i : i + 2])
        if re.search(
            "待定|另行核算|还要核|未定|待.{0,4}确认|等.{0,6}(?:核定|确认|报价)|金额不详|尚未定价|暂未定价|待报价",
            context,
        ) or (
            re.search("加收|另计|另付", part)
            and re.search("费(?:用)?$|款$", part)
            and "元" not in context
        ):
            raise NeedEvidence("target")


def _itemized(rows, question):
    """Several explicitly billed lines can be added only for a total query."""
    count = re.search(rf"({NUMBER})项(?:费|款|应收|收费)", rows[0].heading)
    if not count or not re.search("总额|总计|合计|合起来|加起来|合并", question):
        return False
    due = [r for r in rows if _DUE.search(r.text)]
    require(len(due) == _number(count[1]), "target")
    labels = [r.text.split("应收")[0] for r in due]
    require(
        all(labels)
        and len(set(labels)) == len(labels)
        and all("应收" in r.text for r in due),
        "scope",
    )
    require(
        not any(
            r.phase
            or r.owner
            or re.search("合计|总计|小计|其中|含|另单|原价|拟|预计", r.text)
            for r in due
        ),
        "scope",
    )
    return True


def _amend(row, clauses, ledger):
    """Attach a following approval to this request only, stopping at the next amount."""
    local = row.text
    following = clauses[row.part] if row.part < len(clauses) else ""
    if re.search("元|另|其他", following):
        following = ""
    decision = local + following
    if _REJECTED.search(decision):
        return
    if re.search(
        "待批|未批|未获批|未生效|没同意|仍在审批|草案|待签|未签|商议|预计|拟定|审批中|待确认|未确认",
        decision,
    ):
        raise NeedEvidence("pending")
    if _PROPOSED.search(local) and not _APPROVED.search(decision):
        raise NeedEvidence("pending")
    if _REPLACE.search(local):
        side = (
            "evidence"
            if re.search("实收|已收|到账|回款", local) and not _DUE.search(local)
            else "baseline"
        )
        ledger.write(row, side, "set")
    elif _RELIEF.search(local):
        if not _APPROVED.search(decision):
            raise Unsupported
        ledger.write(row, "baseline", "subtract")
    elif _EXTRA.search(local):
        ledger.write(row, "baseline")
    else:
        raise Unsupported


def _basis(row, body, question):
    """Convert a quoted rate only when the corresponding count is stated."""
    if "每人" in row.text:
        counts = re.findall(rf"(?:实际|确认|最终)计费({NUMBER})人", body)
        require(len(counts) == 1, "target")
        return row.scaled(_number(counts[0]))
    if "年度" in row.text and re.search("每季度等额|按季等额", body):
        if not re.search(r"[一二三四1-4本当]季度", question):
            raise Unsupported
        return row.scaled(Fraction(1, 4))
    if re.search("每|各|一半|分之|成[款价]", row.text):
        raise Unsupported
    return row


def _group(rows, index):
    """Resolve a count heading + list, an explicitly equal split, or a shared predicate."""
    row = rows[index]
    text = row.heading + row.text
    counts = [int(_number(m[1])) for m in _COUNT.finditer(text) if _number(m[1]) > 1]
    if counts and _POSTED.search(text):
        if (
            _FUTURE.search(text)
            or _SAID.search(text)
            or re.search("未|没|否认|是否|待核|暂不", text)
        ):
            raise NeedEvidence("bank")
        require(len(counts) == 1)
        n = counts[0]
        if re.search("各|每笔|都是|均为", row.text):
            return [row.scaled(n)], 1
        if "合计" in row.text and not _PART.match(row.text):
            raise Unsupported
        members = rows[index : index + n]
        require(len(members) == n, "missing")
        for part in members[1:]:
            require(
                _PART.match(part.text)
                and not re.search("预计|待|未|退|拟|在途", part.text),
                "missing",
            )
        return members, n
    if re.search("定金|订金|首款|首付", row.text) and index + 1 < len(rows):
        second = rows[index + 1]
        if re.search("尾款|余款", second.text) and re.search(
            "(?:均|都|全部)(?:已经|已)?(?:入账|到账)", second.text
        ):
            if re.search("计划|待|没|尚未|预计|明天|约好|未", text + second.text):
                raise NeedEvidence("bank")
            return [row, second], 2
    return [], 0


def settle(ledger, rows, clauses, body, question):
    # An itemized bill may place the payer after all the lines.
    payer = re.search("^(?:均|都)由(.{1,8}?)(?:支付|付|承担)$", rows[-1].heading)
    if (
        payer
        and len(rows) >= 3
        and payer[1] in rows[-1].text
        and _POSTED.search(rows[-1].text)
        and all(
            re.fullmatch("[一-龥]{1,6}#", r.text)
            and not _POSTED.search(r.text)
            and not _DEBIT.search(r.text)
            and not _FUTURE.search(r.text)
            for r in rows[:-1]
        )
        and not re.search(
            "预[计估]|拟|待|另算|每|各|未|应付|部分|不含|取消|计划|尚未|约好", body
        )
        and not any(r.owner or r.phase for r in rows)
    ):
        for r in rows[:-1]:
            ledger.write(r, "baseline")
        ledger.write(rows[-1])
        return
    if not any(_DUE.search(r.text) or "每人" in r.text for r in rows):
        raise Unsupported
    if unresolved_scope("income", clauses):
        raise NeedEvidence("bank")
    if re.search(
        "回笼|尾款按|按比例|分之|一半|[一二三四五六七八九十]成|每(?:天|趟|小时|件|台|吨)|合同额|含税|上月|抵货款",
        body,
    ):
        raise Unsupported
    if re.search("押金|保证金", body):
        raise Unsupported
    rows = select(rows, question, _DUE)
    itemized = _itemized(rows, question)
    targets = 0
    net = False
    i = 0
    while i < len(rows):
        row = rows[i]
        local = row.text
        i += 1
        if _SKIP.search(local):
            if re.search("其中|内含|包含|里面|之中", local):
                if re.search(
                    "其他项目|别的项目|别单|上期|上一单", local
                ) and not _POSTED.search(local):
                    ledger.write(row, action="subtract")
                    continue
                raise Unsupported
            if _POSTED.search(local) and re.search("发票|开票", local):
                raise Unsupported
            continue
        if INSTRUCTION.search(local):
            continue
        if _SAID.search(local) or (
            _SAID.search(row.heading) and not re.search("银行|出纳|财务|流水", local)
        ):
            raise NeedEvidence("bank")
        if re.search("抵扣|抵价款", local):
            if not (
                re.search("预付|订金|定金", local)
                and re.search("已抵扣|确认抵扣", local)
                and re.search("尾款|余款", question)
            ):
                raise Unsupported
            ledger.write(row, "baseline", "subtract")
            continue
        if _DEBIT.search(local):
            if not net and "已扣除" in local:
                raise Unsupported
            if net and "已扣除" in local:
                continue
            if _FUTURE.search(local):
                continue
            if re.search(
                "申请|待批|可能|审核|不确定|拟议|待核|待退|同意退款|批准退款|要求|需退|应退|未执行|未实际|没退|还没|并未|未冲正",
                local,
            ):
                raise NeedEvidence("bank")
            ledger.write(row, "evidence", "subtract")
            continue
        if _RELIEF.search(local) or _EXTRA.search(local) or _REPLACE.search(local):
            _amend(row, clauses, ledger)
            continue
        if (
            _DUE.search(local)
            or "每人" in local
            or (
                not re.search(
                    "回款|余款|尾款|订金|定金|首款|已付|已收|到账|收款", local
                )
                and targets
                and "evidence" not in ledger.balances
                and re.match("(?:和|与|另)?[^#]{1,6}(?:费|款)#$", local)
            )
        ):
            if targets and _DUE.search(local) and not itemized:
                raise Unsupported
            targets += 1
            ledger.write(_basis(row, body, question), "baseline")
            continue
        if _FUTURE.search(local):
            continue
        if re.search(
            "未实际|仅拟|拟到账|有待|尚待|预计|暂未|还没|未能|还要|还需|要到账|称已|没有|口头|不算|未见",
            local,
        ):
            raise NeedEvidence("bank")
        group, size = _group(rows, i - 1)
        if group:
            for item in group:
                ledger.write(item)
            i += size - 1
            continue
        if _POSTED.search(local) or ("其中" in local and _POSTED.search(row.heading)):
            if re.search(
                "是否|没核实|待核|未核实|没查到|还在查|并非|未确认|没确认|尚未|没有",
                local,
            ):
                raise NeedEvidence("bank")
            if (
                re.search("合计|总共|累计|一共|共计|净收", local)
                and "evidence" in ledger.balances
            ):
                raise Unsupported
            if re.search("各|每笔|其中|重复|未拆|同一笔|同笔|这笔又", local):
                raise Unsupported
            if "evidence" in ledger.balances and re.search(
                "这笔|该笔|上述|同一|对应的这|再次确认|复核|复查", local
            ):
                # Rechecking the same transfer does not create a second credit.
                credits = [e for e in ledger.events if e.side == "evidence"]
                require(len(credits) == 1 and credits[0].amount == row.value, "bank")
                continue
            net = "净收" in local
            ledger.write(row)
            continue
        raise Unsupported
