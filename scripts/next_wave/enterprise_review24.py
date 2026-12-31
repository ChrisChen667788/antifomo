"""Read-only verification for the finder. Never include source text or amounts."""

import re
import unicodedata

from enterprise_intent_context import _REASONS

# Named UI actions and requested outputs take precedence over incidental terms.
# Keep the body of a quoted field out of predicate matching.
_QUOTED = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"|《[^》]*》')
_REQUEST = re.compile(
    r"漏[掉项列算]|乱码|错[了误位漏]|算重|不对|缺失|少算|算多|返修|重验|重新(?:出|核|导出|生成)|"
    r"(?:清单|报价|合同|约定).{0,5}(?:没有|没在|从没|以外|之外|不含)|免费多做|"
    r"同时还|另外(?:请|还|需要)|顺便|另问|还需|没给|还没|卡住|返工了|打回|"
    r"客户(?:现在|又|还)?(?:提出|要求)|无法|要我|还要|需不需要|要多少人|多[少久]人天|"
    r"已(?:被|经)?退回|怎么(?:推进|解决|处理)|请(?:核对|估算|修复)|合同外.{0,5}免费"
)
_MUTATION = re.compile(
    r"改成|改为|改到|设为|设成|加一栏|添加字段|新增一列|调整为|更新为|更新成|换成|清空|勾选|取消勾选|录成|补录|标为|改回"
)
_VISUAL = re.compile(
    r"拖到|拖动|固定在|冻结|置顶|隐藏|显示顺序|列宽|换行|对齐方式|条件格式|字体|排序方式"
)
_FIELD = re.compile(
    r"卡片上|详情卡|登记页|录入页|编辑页|详情页|表单|管理页|界面|字段|[这个那一]栏|下拉[菜单框]|单元格|标签页|表头|选项卡"
)
_REPORT = re.compile(
    r"想看|拉出|导出|统计|汇总|生成|拉一[份张下]|列出|看一下|分组|排序|查出"
)
_ARTIFACT = re.compile(
    r"[排做]个表|平均.{1,10}(?:时长|次数|用时|数量)|报表|明细|分布|排行榜|占比|清单|趋势图|折线|柱状图|饼图|透视表|排名|总表|前\d+名"
)
_LIVE = re.compile(r"(?<!第)\d+(?:\.\d+)?\s*(?:万?元|[台件单次套]|人天)")
_CATEGORY = re.compile(
    r"验收|签收|复验|回款|实收|工单|入库|派单|复用|交付|返工|账面|发货|送达|备货|收款|结算|周转率"
)
_NEGATE = re.compile(r"别|不要|不用|不是|无需|不必|并非|并不|没让|不想")


def purpose(raw):
    """Return a specific non-action request when the entire speech act is clear."""
    body = unicodedata.normalize("NFKC", raw)
    text = _QUOTED.sub("栏目", re.sub(r"\s+", "", body)).strip("。.!?")
    if _REQUEST.search(text) or _NEGATE.search(text):
        return None
    if _FIELD.search(text) and _MUTATION.search(text):
        return "field"
    if _LIVE.search(text):
        return None
    # Retrospective deduplication asks for a count, even when the filter
    # describes an active verb such as re-opening or withdrawing an order.
    if (
        re.search(
            r"多少(?:个|张|笔|条|份)?(?:工单|订单|项目|合同|申请|商机)|(?:工单|订单|项目|合同|商机).{0,12}多少(?:张|个|份|笔)",
            text,
        )
        and re.search(
            r"去重|不重复|不重算|只(?:计|算)一[次个份张笔]|每[笔张个份]计一", text
        )
        and not re.search("谁来|怎么修|怎么改|重做|帮我解决|如何处理|怎么办|还需", text)
    ):
        return "report"
    if _FIELD.search(text) and _VISUAL.search(text):
        return "field"
    if re.search(
        "在哪里|从哪|入口在哪|在哪.{0,4}入口|哪个页面|哪个菜单", text
    ) and re.search("点开|填写|录入|按钮|配置|切换|设置", text):
        return "field"
    if (
        _REPORT.search(text)
        and _ARTIFACT.search(text)
        and not re.search("对得上|一致|相等|相同|达标|够不够|差多少", text)
    ):
        return "report"
    if re.search(r"按.{1,6}(?:分组|分列|统计|合并展示)", text) and re.search(
        "多少|数量|金额|单量|条数|合计|各有|总数", text
    ):
        return "report"
    if (len(set(_CATEGORY.findall(text))) > 1 or text.count("栏目") >= 2) and re.search(
        "怎么区分|有啥区别|有何区别|差在哪|区别在哪|区别是什么|一样的意思|一个概念|如何区分",
        text,
    ):
        return "definition"
    if re.search("名词解释|通俗解释|术语表|一句话解释|口径说明|通俗地说", text) and (
        _CATEGORY.search(text) or "栏目" in text
    ):
        return "definition"
    return None


def apply_purpose(raw, result):
    if set(result["routes"].values()) & {"project", "reviewed", "selected"}:
        return result
    kind = purpose(raw)
    if not kind:
        return result
    events = [dict(e, causes=[]) for e in result["events"]]
    if events:
        events[-1]["kind"] = kind
    return dict(
        result,
        routes={},
        events=events,
        operations=[],
        transitions=[],
        excluded=[],
        fallback_blocked=True,
        role_assisted=False,
        segments=[dict(s, accepted=[], excluded=[]) for s in result["segments"]],
        comparison={"basis": "", "scope": "unknown", "clarify": "", "status": "absent"},
        guidance={
            "kind": kind,
            "reason": _REASONS[kind],
            "options": [],
            "question": "",
            "origin": "",
        },
    )


PROOFS = {
    "shipped": ("出库交运", "核对出库单与承运交接单，剔除仅备货和撤销的批次。"),
    "delivered": ("到场记录", "按收货地点逐批查到场记录，剔除在途数量。"),
    "signed": ("签收回单", "按收货人签字回单核量，单列拒签与部分签收。"),
    "accepted": ("验收结论", "核对验收报告和复验通过记录，返修中的设备另列。"),
    "receipt": ("银行流水", "按同一应收项核对实际入账，排除付款计划，扣除已退款项。"),
    "stock": ("盘点清单", "核对库位、品类和盘点时点，账面余额与实盘分别记录。"),
    "service": ("完成记录", "按工单号去重，排除仅派发、取消和未完成的任务。"),
}
FIX = {
    "allocation": "请先拿到目标客户或分区的小计，再与总表交叉核对。",
    "owner": "只选一个项目或批次，确认目标与实绩归属相同。",
    "pending": "先查变更是否已生效，未决变更另列。",
    "time": "统一起止日期，不要把窗口外的记录并入本期。",
    "bank": "先确认银行入账，未核实的流水保留为待确认。",
    "material": "核实品类与换算关系，不能把不同物料相加。",
    "checkpoint": "先指定本次要核对的履约环节。",
    "currency": "统一币种与汇率日期后重算。",
    "target": "补充本期生效的目标，排除已撤回的调整。",
}
TEAMS = {"销售", "售前", "交付", "服务", "外部", "未指定"}
CONDITIONS = {
    "access": "开通权限",
    "material": "补齐资料",
    "decision": "确认决定",
    "data": "核实数据",
    "": "核实前置条件",
}
ACTIONS = {
    "dependency": "确认缺项、提供方和解除时间",
    "scope": "对照合同，单列新增要求与审批人",
    "rework": "复现问题，约定复验证据和通过条件",
    "estimate": "确认范围后估算人天与费用",
    "reuse": "核实旧材料的授权范围和适用版本",
}


def proof(stage, issue, status):
    if status == "absent":
        return None
    if stage not in PROOFS:
        if issue not in FIX:
            return None
        return {
            "stage": "",
            "title": "先确认核对范围",
            "check": FIX[issue],
            "blocked": True,
        }
    title, check = PROOFS[stage]
    return {
        "stage": stage,
        "title": title,
        "check": FIX.get(issue, check),
        "blocked": bool(issue) or status == "ambiguous",
    }


def handoff(routes, state, role):
    """Keep live tasks distinct and never treat a department suggestion as assignment."""
    items = []
    for label, action in ACTIONS.items():
        if label not in routes or routes[label] in {"project", "reviewed", "selected"}:
            continue
        rows = [
            s
            for s in state
            if s.get("label") == label
            and s.get("status") in {"active", "waiting", "external", "transferred"}
        ]
        for row in rows or [{}]:
            owner = row.get("owner")
            if owner not in TEAMS:
                owner = "未指定"
            part = row.get("part", 0)
            origin = row.get("origin", 0)
            if type(part) is not int or not 1 <= part <= 160:
                part = 0
            if type(origin) is not int or not 1 <= origin <= part:
                origin = 0
            step = action
            if label == "dependency" and row.get("condition") in CONDITIONS:
                step = CONDITIONS[row["condition"]] + "，确认提供方与期限"
            if owner == "外部":
                mode = "跟进外部"
            elif owner == "未指定":
                mode = "待认领"
            elif owner == role:
                mode = "本岗"
            else:
                mode = "需协同"
            item = {
                "cause": label,
                "owner": owner,
                "mode": mode,
                "action": step,
                "part": part,
                "origin": origin,
                "moved": row.get("status") == "transferred",
            }
            if item not in items:
                items.append(item)
    return items


def review(raw, result, role):
    if result["guidance"]["kind"] not in ("business", "uncertain") or (
        {"project", "reviewed", "selected"} & set(result["routes"].values())
    ):
        return result
    if not result["routes"] and not result.get("proof"):
        return result
    # An approved budget can be background to a handoff. Similarly, a
    # customer declining site access does not invalidate an approved budget.
    balance = result["comparison"]
    context = re.sub(
        r"预算(?:已|已经)?(?:定了|敲定|批了|获批|确定|定下来了|批复了)",
        "",
        raw,
    )
    if (
        result["routes"]
        and balance["status"] == "ambiguous"
        and balance["scope"] == "budget"
        and not result.get("operations")
        and (
            context != raw
            or re.search(r"(?:未|没有|不)批准(?:进|入|拍摄|开通|访问|施工)", raw)
        )
        and not re.search(
            r"额度|款|预算|金额|支出|费用|实耗|花费|结算|付费|开销|报销|持平|元|\d万|超支|超了|还差|剩多少|[对核]账",
            context,
        )
    ):
        result["comparison"] = {
            "basis": "",
            "scope": "unknown",
            "clarify": "",
            "status": "absent",
        }
        if result["guidance"]["origin"] == "ledger":
            result["guidance"].update(question="", origin="")
    from enterprise_obligations23 import trace

    tasks = handoff(
        result["routes"], trace(raw, role) if result["routes"] else [], role
    )
    if tasks:
        result["handoff"] = tasks[:12]
        result["more_tasks"] = len(tasks) > 12
    return result
