"""Keep explicit lookup and non-work questions out of the event and amount ledgers."""

import re
from unicodedata import normalize

from enterprise_intent_context import _REASONS

# Match the object being requested, not an incidental mention of a column.
_FIELD = re.compile(
    r"(?:哪一?(?:个|项)?字段(?:名|名称)?|哪一?(?:列|栏))(?:里|中|下|上)?(?:查到|找到|查看|读取)?$|"
    r"(?:字段|列|栏)的?(?:名|名称|标题)?(?:(?:是|叫)(?:什么|啥)|怎么写|如何命名)$"
)
# The requested output distinguishes one stored value from a grouped report.
# These weaker clues only refine a result without a task or a ledger comparison.
_STORED_VALUE = re.compile(
    r"(?:只|仅)(?:需|要|查|看|返回|读取|显示|提供)[^,;。!?]{0,10}(?:原值|原始值|字段值?)$|"
    r"(?:查|读取|查看)[^,;。!?]{0,8}(?:台账|系统|档案|登记表|明细表)(?:里|中|上)?的?"
    r"(?:日期|时间|编号|状态|金额|姓名|负责人)$"
)
_REPORT = re.compile(
    r"(?:汇总|整理|编写|生成|制作|输出)(?:成|为)?(?:一[份张])?(?:统计|项目|进度|业务)?"
    r"(?:汇报|报表|报告|统计表)$|"
    r"(?:出|做|制作|生成|提供|编写)(?:一[份张])?[^,;。!?]{0,12}(?:日报|周报|月报|季报|年报|报表)"
    r"[,;].{0,18}(?:统计|汇总|列出|分组)"
)
_NONWORK = (
    (
        r"小说|文学创作|写作练习|剧本|虚构故事",
        r"倒叙|插叙|叙事|伏笔|情节|文笔|主角|人物塑造|写法",
    ),
    (r"桌游|掷骰|骰子|扑克牌|打牌", r"概率|几率|点数|胜率|玩法"),
    (r"普通话|朗读|发音练习|语文课", r"读音|读第?几声|怎么读|声调|变调|拼音"),
    (r"练字|硬笔|毛笔|书法|楷书|行书", r"笔顺|笔画|起笔|收笔|顺序写|先写|怎么写"),
)
# A second task or a live comparison should remain available to the usual router.
_MIXED = re.compile(
    r"还(?:得|需要|要我|要我们)|另(?:请|问|外还)|同时(?:请|要|还)|顺便|"
    r"请(?:帮忙|帮我)?(?:估|修|改|重做|核对|算)|(?:客户|甲方)(?:现在|又|还)?(?:要求|要我)|"
    r"必须|卡住|无法继续|还没给|在等|怎么处理|差多少|是否持平|需几人|要多少人|"
    r"要(?:改正|修复|返工|重做|估算)|怎么估|几个人天|多久做完"
)
_HUMAN = {"project", "reviewed", "selected", "manual"}


def _kind(raw, result):
    text = re.sub(r"\s+", "", normalize("NFKC", raw)).rstrip("。!?.呢吗呀啊")
    if _MIXED.search(text):
        return None
    tail = re.split(r"[。;!?]", text)[-1]
    if _FIELD.search(tail) and not re.search(r"不(?:是问|查|看|问)|别问|不用管", tail):
        return "field"
    if (
        not result["routes"]
        and result["comparison"]["status"] == "absent"
        and result["guidance"]["kind"] in {"unrelated", "business", "uncertain"}
        and not re.search(r"不(?:要|用|必|需|想|是|查|看)|无需|别再", tail)
    ):
        if re.search("口径|以什么为准|是从.+还是从", text) and re.search(
            "弄明白|以什么为准|怎么算|还是从", text
        ):
            return "definition"
        if re.search(
            "系统里那个值|当前处理人|哪一栏|挂在谁名下|登记的.{1,8}叫什么|申请单上.+选的是",
            tail,
        ):
            return "field"
        if _STORED_VALUE.search(tail):
            return "field"
        if _REPORT.search(tail):
            return "report"
    if re.search(r"怎么|如何|几|多少|什么|哪|为啥|为何|请教", tail) and any(
        re.search(topic, text) and re.search(ask, tail) for topic, ask in _NONWORK
    ):
        return "unrelated"
    return None


def protect_boundary(raw, result):
    """Apply a final purpose guard after integration, preserving explicit overrides."""
    if _HUMAN.intersection(result["routes"].values()):
        return result
    kind = _kind(raw, result)
    if not kind:
        return result

    # Clear dependent evidence as well as routes. Never expose the matched text.
    events = [{**event, "causes": []} for event in result["events"]]
    if events:
        events[-1]["kind"] = kind
    return {
        **result,
        "routes": {},
        "events": events,
        "segments": [{**row, "accepted": []} for row in result["segments"]],
        "operations": [],
        "comparison": {
            "basis": "",
            "scope": "unknown",
            "clarify": "",
            "status": "absent",
        },
        "fallback_blocked": True,
        "guidance": {
            "kind": kind,
            "reason": _REASONS[kind],
            "options": [],
            "question": "",
            "origin": "",
        },
    }
