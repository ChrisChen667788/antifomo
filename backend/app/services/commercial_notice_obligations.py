"""Read-only change index. Only compare two timestamps explicitly paired in one cited span."""

import re
from app.services.commercial_notice_fields import NOTICE_STAMP

_TRANSITION = re.compile(r"更正为|变更为|调整为|修改为|改为|更改为|推迟至|延期至")
_LOT = re.compile(r"第\s*([0-9０-９]+)\s*包")
_ALL_LOTS = re.compile(r"(?:适用于|涉及|覆盖)(?:本项目)?(?:所有|全部)(?:标包|包件|采购包)")
_EXAMPLE = re.compile(r"示例|假设|例如|举例|拟调整|拟更正")
_CATEGORIES = (
    ("technical", re.compile(r"技术要求|技术参数|须包含|实施人员[：:]|会议系统集成服务方案")),
    ("format", re.compile(r"投标文件格式|投标文件编排|响应文件格式")),
    ("qualification", re.compile(r"资格要求|资格条件")),
)
_TERMS = (
    ("bond", re.compile(r"纸质保函")),
    ("deposit", re.compile(r"保证金(?:缴纳|缴交|交纳|到账|递交)截止")),
    ("submission", re.compile(r"(?:提交投标文件|投标|响应)截止(?:时间)?")),
    ("opening", re.compile(r"开标时间")),
    ("question", re.compile(r"(?:澄清|提问)截止")),
    ("registration", re.compile(r"报名截止")),
)


def _clock_kinds(text):
    # "投标截止时间当天" in a delivery instruction qualifies the bond, not a second obligation.
    context = text.replace("投标截止时间当天", "").replace("投标截止当天", "")
    return [kind for kind, term in _TERMS if term.search(context)]


def obligations(signal):
    if signal["notice_kind"] != "correction" or signal["kind"] != "procurement":
        return []
    rows = []
    declared = (signal.get("project") or {}).get("package_number")
    for index, span in enumerate(signal.get("spans", []), start=1):
        text = span["text"]
        lots = set(_LOT.findall(text))
        lot = next(iter(lots)) if len(lots) == 1 else (declared if not lots else None)
        if declared and lots and str(declared).lstrip("0") != (str(lot or "").lstrip("0")):
            lot = None
        all_lots = not lots and not declared and _ALL_LOTS.search(text)
        scope = "全项目所有标包" if all_lots else (f"{lot} 包" if lot else "适用范围待核")
        kinds = _clock_kinds(text)
        times = list(NOTICE_STAMP.finditer(text))
        old = new = None
        same_fields = len(kinds) == 1
        if set(kinds) == {"submission", "opening"} and times:
            # Both duties must precede the pair ("截止、开标时间由…更正为…").
            same_fields = set(_clock_kinds(text[:times[0].start()])) == set(kinds) and not _clock_kinds(text[times[0].end():])
        if same_fields and (lot or all_lots) and len(times) == 2 and not _EXAMPLE.search(text):
            if _TRANSITION.search(text, times[0].end(), times[1].start()):
                old, new = (stamp.group(0).strip().rstrip("。.") for stamp in times)
        if not kinds:
            # Headings and body lines can refer to more than one section. Never infer a prior technical value.
            kinds = [k for k, pattern in _CATEGORIES if pattern.search(text)]
        for kind in kinds:
            rows.append({"kind": kind, "package": lot, "scope": scope, "span_id": span["id"], "paragraph": index,
                         "old": old, "new": new, "excerpt": text[:280]})
    return rows
