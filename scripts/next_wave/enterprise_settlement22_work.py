"""Work-order state accounting. Counts in different stages are never additive."""

import re
from collections import defaultdict
from dataclasses import replace

from enterprise_balance import _number
from enterprise_event_dimensions import NUMBER
from enterprise_settlement22_ledger import (
    NeedEvidence,
    Unsupported,
    read,
    require,
    select,
)

_GOAL = re.compile(
    "承诺|目标|答应|约定|原定|合同要求|应做|应完成|计划完成|要求.{0,8}(?:完成|办结|完工)|"
    "应享受|应享有|要做|要办结|按约要|必须|约好"
)
_DONE = re.compile(
    "完成|办结|完工|处理完|做完|修完|办完|装完|修好|已解决|成功|结案|已处理|执行完"
)
_OPEN = re.compile(
    r"待(?:派|办|料|处理|备件|配件|维修|安装)|(?:没|未)(?:结|修完|完|办|派|分派|取|处理|执行)|"
    r"(?:还在|仍在|正在)(?:修|维修|处理|等|排队|安装)|在修|处理中|排队中|等配件|在途"
)
_INTAKE = re.compile(
    "受理|接到|接了|接单|收到|已接|派出|派工|派了|派单|新派|分派|列了|列出|一共列|排班|安排|预约"
)
_CANCEL = re.compile("撤销|撤回|取消|作废")
_MOVED = re.compile("改约|改期|延期|延后|推迟|挪到")
_REST = re.compile(
    "(?:其余|余下|剩下|剩余|其他)(?:的|工单|任务|单子|工作|服务|均|都|全|部|已经|已|也){0,9}"
    "(?:做完|修完|完工|办完|办结|全部完成|完成|处理完|成功)"
)
_SUMMARY = re.compile("全天共|全日共|累计|总共|合计|共计|总计|一共|共完成")
_SITES = re.compile(rf"({NUMBER})(?:家|个)(店|门店|网点|分店|车间|站点|厂区)")
_WINDOW = re.compile(rf"({NUMBER})个?(?:月|季度|班次|周|天)(?:分别|依次)")
_LIST = re.compile(r"^(?:和|与|及)?#$")


_NO_PROOF = re.compile(
    "(?:没有|缺少|未见|没见到|没拿到|没提供|未提供|未附|缺)(?:实际|现场)?(?:执行|完工|完成|办结|履约|服务)(?:证明|记录|凭证|数据|回执)|"
    "(?:执行|办结|完工|完成|服务)(?:证明|记录|凭证|数据|回执).{0,4}(?:还没|缺失|未提供|找不到|不全)"
)
_TEAM_LIST = re.compile(
    rf"({NUMBER})个?(?:班组|小组|团队|组|班).{{0,4}}(?:各自|分别|依次)"
)
_ALL = re.compile("加起来|合起来|总单量|总次数|全部场次|合并|合计|总体|总共")
_BINDING = re.compile(
    "双方.{0,5}(?:同意|确认|签字)|批准|已生效|新协议|补充协议|合同变更"
)
_ADD = re.compile("再加|新增|加做|增补|调增")
_REDUCE = re.compile("取消|减免|调减|核减")


def check_basis(rows, clauses, question):
    """Do not compare observations with an unsupported subject or time horizon."""
    for clause in clauses:
        if _NO_PROOF.search(clause):
            raise NeedEvidence("actual")
        if re.search("计划|安排表|目标|指标|排班|承诺量", clause) and re.search(
            "没发|未发|没给|没收到|没寄|未提供|找不到|未下达|未收到|待定|缺失", clause
        ):
            raise NeedEvidence("target")
    goals = [row for row in rows if _GOAL.search(row.text)]
    if len(goals) != 1:
        return
    target = goals[0]
    if target.owner and target.owner in question:
        # A global total cannot stand in for the target branch unless an
        # explicit breakdown follows. select() checks that breakdown.
        combined = [
            r
            for r in rows
            if r is not target
            and re.search(
                r"全市|全省|全区|全国|多(?:区|店|组)|[二三四五六七八九十2-9](?:个)?(?:区|店|组|分部|分店).{0,4}(?:合计|合在一起|合并)",
                r.text,
            )
        ]
        if combined and not any(
            r.owner == target.owner and r is not target for r in rows
        ):
            raise NeedEvidence("allocation")
    # A quarter total only establishes a monthly goal with an explicit
    # allocation rule. Leave other cadence arithmetic to the specialist.
    if (
        re.search("整季|本季|季度|全年|年度", target.text)
        and re.search(
            "(?:本月|这个月|当月).{0,12}(?:计划|目标|约定|次数|完成)", question
        )
        and not re.search("每月|每个月|按月均分|等额|平均", target.text)
    ):
        raise NeedEvidence("target")


def _amendments(rows, goal, question, ledger):
    """Modify the obligation only on an agreed contractual change.

    A cancellation or reschedule inside an observed batch belongs to the
    work-order ledger unless the request explicitly uses the revised target.
    """
    revised = re.search(
        "调整后|变更后|新协议|修改后|新目标|新约定|新计划|改后", question
    )
    remaining = []
    for row in rows:
        if row is goal:
            continue
        text = row.text
        moved = _MOVED.search(text) and re.search("下[周月季]|下个[月季]|下期", text)
        reset = re.search(
            "(?:目标|承诺量|次数|单量).{0,3}(?:调为|调整为|改为|改成|变更为)#", text
        )
        if not (
            revised and (_ADD.search(text) or _REDUCE.search(text) or moved or reset)
        ):
            remaining.append(row)
            continue
        if re.search(
            "未批|未签|未生效|待批|提议|拟|没同意|不同意|拟议|待确认|建议|驳回", text
        ) or not _BINDING.search(text):
            raise NeedEvidence("pending")
        if _DONE.search(text) or row.part <= goal.part:
            raise Unsupported
        if re.search("预计|计划|商议|草案|待签|待审批|未获批|尚未|讨论中", text):
            raise NeedEvidence("pending")
        if _ADD.search(text) and (_REDUCE.search(text) or moved):
            raise NeedEvidence("scope")
        if moved and not re.search(
            "本[周月季期]|当[周月季期]|这[周月季期]", goal.text + question
        ):
            raise NeedEvidence("scope")
        ledger.write(
            row,
            "baseline",
            "set" if reset else "add" if _ADD.search(text) else "subtract",
        )
    return remaining


def _combined_targets(ledger, rows, body, question):
    """Roll up adjacent promised categories when the speaker asks for all work."""
    if not (_ALL.search(question) and _GOAL.search(rows[0].text) and len(rows) >= 3):
        return False
    # One obligation may enumerate categories without repeating its verb.
    # Require both named categories to recur in actuals, or a combined
    # branch quota explicitly described as shared by all branches.
    first, second, *evidence = rows
    combined = re.search("给.{1,8}(?:合办|合做|合计|共办)#$", second.text)
    if combined and (
        re.search("只看|只核|单看|仅看|仅算|只算", question)
        or _DONE.search(second.text)
    ):
        raise NeedEvidence("allocation")
    if not combined:
        if "、" not in body or not re.fullmatch("[一-龥]{2,8}#", second.text):
            return False
        first_name = re.search("(?:办结|完成|处理完|做完)([一-龥]{2,8})#$", first.text)
        if not first_name:
            return False
        names = (first_name[1], second.text[:-1])
        require(
            names[0] != names[1]
            and all(sum(label in r.text for r in evidence) == 1 for label in names),
            "allocation",
        )
        require(
            all(sum(label in r.text for label in names) == 1 for r in evidence),
            "allocation",
        )
    if any(
        row.phase
        or re.search("预计|拟|取消|其中|另单|每家|每个|退订|待定|预约|调整", row.text)
        for row in rows
    ):
        raise Unsupported
    if any(_classify(r) != "done" or _GOAL.search(r.text) for r in evidence):
        raise Unsupported
    require(len({r.text for r in evidence}) == len(evidence), "scope")
    ledger.write(first, "baseline")
    ledger.write(second, "baseline")
    for row in evidence:
        ledger.write(row)
    return True


def _visit_remainder(ledger, rows, body, question):
    """Convert visits into service units only with an explicit closed partition."""
    if not re.search("另算|不计入|另计|不算", body) or not re.search(
        "上门|出勤|到场", body
    ):
        return False
    separate = re.search(r"([一-龥]{2,6})(?:另算|另计|不计入|不算)", body)
    visits = [
        r
        for r in rows
        if re.search("上门|出勤|到场", r.text)
        and re.search("共|合计|一共|总计", r.text)
        and not _GOAL.search(r.text)
    ]
    excluded = [r for r in rows if re.search("只做|仅做|只处理|仅处理|专做", r.text)]
    if not (visits and excluded):
        return False
    require(
        len(visits) == len(excluded) == 1 and separate and ledger.unit == "次", "scope"
    )
    target = [r for r in rows if _GOAL.search(r.text)]
    require(
        len(target) == 1
        and not re.search(
            "计划|排了|预约|未|没|预计|拟|可能|待定|[?]其余",
            visits[0].text + excluded[0].text,
        ),
        "scope",
    )
    activity = re.split("只做|仅做|只处理|仅处理|专做", excluded[0].text)[-1].rstrip(
        "#"
    )
    require(
        activity
        and activity in separate[1]
        and activity not in target[0].text
        and "其中" in excluded[0].text,
        "allocation",
    )
    rates = [
        r
        for r in rows
        if re.search(
            "(?:其余|剩下|其他|余下).{0,4}每次(?:都|均|已|完成|做了)*#", r.text
        )
    ]
    require(
        len(rates) == 1
        and len(rows) == 4
        and not re.search("计划|将|未|预计|拟|可能|待|吗|能否", rates[0].text),
        "actual",
    )
    rate = rates[0]
    label = rate.text.split("#")[-1]
    require(
        label and label in target[0].text and label in question and rate.value > 0,
        "scope",
    )
    ledger.write(target[0], "baseline")
    ledger.write(visits[0].scaled(rate.value))
    ledger.write(excluded[0].scaled(rate.value), action="subtract")
    return True


def _completed_records(ledger, rows, body):
    """Count de-duplicated records only under a one-record-one-job mapping."""
    if ledger.unit != "单" or not re.search("条(?:已)?(?:完成|完工|办结)记录", body):
        return False
    if not re.search("重复|重传|去重", body):
        return False
    records, _ = read(body, "条")
    records = [r for r in records if not re.search("每#.{0,4}对应", r.text)]
    targets = [r for r in rows if _GOAL.search(r.text)]
    mappings = [
        r for r in rows if re.search("每一?条.{0,4}对应#(?:独立|已|完工|完成)", r.text)
    ]
    require(
        len(rows) == 2
        and len(targets) == len(mappings) == 1
        and mappings[0].value == 1,
        "unit",
    )
    require(
        len(records) == 2
        and "记录" in records[0].text
        and re.search("重复|重传", records[1].text)
        and not re.search(
            "预计|未|没|可能|不一定|疑似|没有|待查|各自|计划|其中只有", body
        ),
        "scope",
    )
    ledger.write(targets[0], "baseline")
    ledger.write(records[0])
    ledger.write(records[1], action="subtract")
    return True


def _channel_scope(rows, body, question):
    """A requested in-person count excludes remote interactions only on explicit scope."""
    onsite = "现场|到场|上门"
    if not (
        re.search(onsite, question)
        and re.search("线上|视频|远程", body)
        and re.search("(?:线上|视频|远程).{0,6}(?:不计入|另计|另算|不算)", body)
    ):
        return rows
    kept = []
    for row in rows:
        if re.search("线上|视频|远程", row.text):
            require(not re.search("现场|上门|合计|其中|包含", row.text), "allocation")
            continue
        if re.search(
            "(?:实际|实做|确认)(?:现场|上门|到场)", row.text
        ) and not _GOAL.search(row.text):
            row = replace(row, text=row.text + "完成")
        kept.append(row)
    require(kept, "actual")
    return kept


def _classify(row):
    t = row.text
    if re.search(
        "预计|计划|拟于|打算|将要|有望|预期|明天|下周|下月|待完成", t
    ) and not _MOVED.search(t):
        return "future"
    if re.search("(?:没|未|不)(?:重新|再次|重开|补做|取消|撤销|关闭)", t) and not (
        _CANCEL.search(t) and "没有补做" in t
    ):
        raise NeedEvidence("actual")
    if re.search("重新办结|再次办结|重新完成", t):
        return "reclosed"
    if "重开" in t or "重新打开" in t:
        return "reopened"
    if re.search("补做|补办完|补完成", t) and not _CANCEL.search(t):
        return "restored"
    if _CANCEL.search(t):
        return "cancelled"
    if _MOVED.search(t):
        return "moved"
    if _OPEN.search(t):
        return "open"
    if re.search("失败|未成功|无人接听|未接通|中途挂断|未接听|拒接", t):
        return "failed"
    if "关闭" in t:
        return "closed"
    if re.search("预约|排班|排期|待安排|排了|安排", t):
        return "scheduled"
    if re.search("将于|准备", t):
        return "future"
    if re.search("未|没|否认|不确定|是否|待核", t):
        raise NeedEvidence("actual")
    if _DONE.search(t) or ("其中" in t and _DONE.search(row.heading)):
        return (
            "total"
            if _SUMMARY.search(t)
            and not re.search("前.{1,4}月|上半|下半|前.{1,4}周", t)
            else "done"
        )
    if re.search("执行|尝试|拨出|拨打", t):
        return "attempted"
    if _INTAKE.search(t):
        return "intake"
    if re.search("完工清单|办结清单|完成记录", row.heading):
        return "done"
    if _SUMMARY.search(t):
        return "total"
    raise Unsupported


def _dimension(rows, body, question):
    """Expand one site's obligation, then apply the matching evidence dimension."""
    sites = {(int(_number(n)), site) for n, site in _SITES.findall(body)}
    if not sites:
        return rows, 0
    if len(sites) != 1:
        raise Unsupported
    count, site = sites.pop()
    if not count:
        raise NeedEvidence("target")
    scaled = []
    for row in rows:
        if re.search("各|每家|每个", row.text) and not re.search("各自", row.text):
            scaled.append(row.scaled(count))
        elif (
            re.search("另做|另有", row.text)
            and site in question
            and site not in row.text
            and re.search("办公楼|总部|分店|厂区", row.text)
        ):
            continue
        else:
            scaled.append(row)
    return scaled, count


def _evidence(rows, sites):
    values = defaultdict(list)
    consumed = 0
    for index, row in enumerate(rows):
        if index < consumed:
            continue
        kind = _classify(row)
        team = _TEAM_LIST.search(row.text)
        if kind in ("done", "total") and (team or re.search("分别|依次", row.text)):
            window = team or _WINDOW.search(row.text)
            n = int(_number(window[1])) if window else sites
            if not n:
                raise Unsupported
            details = rows[index : index + n]
            require(
                len(details) == n and all(_LIST.match(d.text) for d in details[1:]),
                "missing",
            )
            require(
                index + n >= len(rows) or not _LIST.match(rows[index + n].text), "scope"
            )
            values["done"].extend(details)
            consumed = index + n
        else:
            values[kind].append(row)
    return values


def _sum(records):
    return sum(r.value for r in records)


def _derive(ledger, groups):
    """Only a stated closed remainder permits subtraction from the actual population."""
    totals = groups["intake"] + groups["scheduled"] + groups["attempted"]
    require(totals, "missing")
    require(len(totals) == 1)
    if (
        groups["closed"]
        or groups["done"]
        or groups["total"]
        or groups["reopened"]
        or groups["reclosed"]
        or groups["future"]
    ):
        raise NeedEvidence("scope")
    ledger.write(totals[0])
    pending = groups["open"]
    if len(pending) > 1 and any("其中" in r.text for r in pending[1:]):
        require(
            re.search("未完成|未办结|待办", pending[0].text)
            and all("其中" in r.text for r in pending[1:])
            and _sum(pending[1:]) <= pending[0].value
        )
        pending = pending[:1]
    for row in pending + groups["cancelled"] + groups["failed"] + groups["moved"]:
        ledger.write(row, action="subtract")
    require(_sum(groups["restored"]) <= _sum(groups["cancelled"]))
    for row in groups["restored"]:
        ledger.write(row)


def _direct(ledger, groups, body):
    done = groups["done"]
    totals = groups["total"]
    require(len(totals) <= 1)
    if totals:
        if done:
            require(_sum(done) == totals[0].value)
        else:
            require(_DONE.search(totals[0].text), "actual")
            done = totals
    require(done, "actual")
    if len(done) > 1 and any("其中" in r.text for r in done[1:]):
        raise NeedEvidence("scope")
    if groups["restored"]:
        raise Unsupported
    if groups["closed"]:
        require(
            len(groups["closed"]) == 1
            and _sum(groups["closed"]) == _sum(done) + _sum(groups["cancelled"])
        )
    if groups["attempted"]:
        require(
            len(groups["attempted"]) == 1
            and _sum(groups["attempted"]) >= _sum(done) + _sum(groups["failed"])
        )
        if re.search("只算成功|仅算成功", body):
            require(all("成功" in row.text for row in done), "actual")
    if len(groups["intake"]) == 1 and any("其中" in r.text for r in done):
        require(_sum(done) + _sum(groups["open"]) <= groups["intake"][0].value)
    if not groups["closed"] and any("其中" in r.text for r in groups["cancelled"]):
        # A cancellation inside the completed set is not a separate backlog.
        raise Unsupported
    for row in done:
        ledger.write(row)
    require(_sum(groups["reclosed"]) <= _sum(groups["reopened"]))
    for row in groups["reopened"]:
        ledger.write(row, action="subtract")
    for row in groups["reclosed"]:
        ledger.write(row)


def settle(ledger, rows, body, question):
    if (
        not _GOAL.search(rows[0].text)
        and _GOAL.search(rows[0].heading)
        and _DONE.search(rows[0].text)
        and not re.search("实际|已|记录|清单", rows[0].text)
    ):
        rows[0] = replace(rows[0], text=rows[0].heading + rows[0].text)
    if _completed_records(ledger, rows, body):
        return
    if ledger.unit == "次" and re.search("拨打|拨出", body):
        rows = [
            r
            for r in rows
            if not (r.value == 1 and re.search("才算#|才计入#|算作#", r.text))
        ]
    if not any(_GOAL.search(r.text) for r in rows):
        raise Unsupported
    if re.search(
        "重复|重合|重叠|交叉|共同处理|去重|只看周末|只算周末|每周|每天|连续|工作日|上周|上月|调低|追加|移到|移出|改到|顺延|调高|累计完成率",
        re.sub("没有重复|互不重复|不重复", "", body),
    ):
        raise Unsupported
    if re.search(
        "未列|未报|未统计|未同步|没同步|没上传|没提交|没有收到|没发回来|未确认|没说|不详|缺失|实绩未知",
        body,
    ):
        raise NeedEvidence("actual")
    rows = select(rows, question, _GOAL)
    if any(row.value.denominator != 1 for row in rows):
        raise NeedEvidence("unit")
    if _visit_remainder(ledger, rows, body, question):
        return
    rows = _channel_scope(rows, body, question)
    rows, sites = _dimension(rows, body, question)
    if _combined_targets(ledger, rows, body, question):
        return
    if not sites and any(re.search("每家|每个|各(?!自)", row.text) for row in rows):
        raise Unsupported
    goals = [r for r in rows if _GOAL.search(r.text)]
    if (
        len(goals) == 2
        and re.search("(?:调为|调整为|改为|改成|变更为)#", goals[1].text)
        and re.search("调整后|变更后|新约定|新目标", question)
    ):
        goals = goals[:1]
    if len(goals) != 1:
        raise Unsupported
    goal = goals[0]
    if re.search("应付|应收|上限|下限|每(?:周|季度|天)", goal.text):
        raise Unsupported
    if (
        len(rows) > 1
        and goal is rows[0]
        and goal.part == rows[1].part
        and "中的" in rows[1].text
    ):
        # In "承诺完成这批 N 单中的 M 单", N is a population, M is a target.
        population = goal
        goal = rows[1]
        ledger.write(goal, "baseline")
        groups = _evidence(rows[2:], sites)
        groups["intake"].append(population)
    else:
        ledger.write(goal, "baseline")
        groups = _evidence(_amendments(rows, goal, question, ledger), sites)
    remainder = _REST.search(body)
    if remainder and re.match(
        "了?(?:吗|么|没有|没[?。]|情况|与否|是否|了吗)", body[remainder.end() :]
    ):
        raise NeedEvidence("actual")
    if remainder:
        _derive(ledger, groups)
    elif (
        groups["open"]
        and any("其余" in r.text for r in groups["open"])
        and not groups["done"]
    ):
        raise NeedEvidence("actual")
    else:
        _direct(ledger, groups, body)
