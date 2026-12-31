"""Work-order state accounting. Counts in different stages are never additive."""

import re
from collections import defaultdict
from dataclasses import replace

from enterprise_balance import _number
from enterprise_event_dimensions import NUMBER
from enterprise_settlement22_ledger import NeedEvidence, Unsupported, require, select

_GOAL = re.compile(
    "承诺|目标|答应|约定|原定|合同要求|应做|应完成|计划完成|要求.{0,8}(?:完成|办结|完工)|"
    "要做|要办结|按约要|必须|约好"
)
_DONE = re.compile(
    "完成|办结|完工|处理完|做完|修完|办完|装完|已解决|成功|结案|已处理|执行完"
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
    if re.search("失败|未成功", t):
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
    if re.search("执行|尝试", t):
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
        if kind in ("done", "total") and re.search("分别|依次", row.text):
            window = _WINDOW.search(row.text)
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
    if not any(_GOAL.search(r.text) for r in rows):
        raise Unsupported
    if re.search(
        "重复|重合|重叠|交叉|共同处理|去重|只看周末|只算周末|每周|每天|连续|工作日|上周|上月|调低|追加|移到|移出|改到|顺延|调高|累计完成率",
        body,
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
    rows, sites = _dimension(rows, body, question)
    if not sites and any(re.search("每家|每个|各", row.text) for row in rows):
        raise Unsupported
    goals = [r for r in rows if _GOAL.search(r.text)]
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
        groups = _evidence(rows[2:], sites)
        groups["intake"].append(population)
    else:
        groups = _evidence([r for r in rows if r is not goal], sites)
    ledger.write(goal, "baseline")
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
