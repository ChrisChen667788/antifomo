"""Evidence-backed changes and advisory schedules. No CRM or notification side effects."""

from __future__ import annotations

import re
from calendar import monthrange
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.commercial_intelligence import FIELDS
from app.services.commercial_r10_packages import (
    LOT,
    applies_to_all,
    lot_key,
    notice_stage,
)
from app.services.commercial_track_candidates import _moment

LABELS = {
    "eligibility": "资格",
    "budget": "预算",
    "registration_deadline": "报名",
    "clarification_deadline": "答疑",
    "deadline": "递交",
}
NAMES = {name: k for k in LABELS for name in FIELDS[k]}
NAMES.update(
    {
        "报名开始时间": "register_open",
        "答疑开始时间": "questions_open",
        "投标开始时间": "submit_open",
        "递交截止时间": "deadline",
    }
)
OPEN = {
    "registration_deadline": "register_open",
    "clarification_deadline": "questions_open",
    "deadline": "submit_open",
}
PRESERVE = {"不变", "同原公告", "保持不变", "维持原定", "未变"}
PARTIES = {
    "中标供应商": "正式授标",
    "成交供应商": "正式授标",
    "中标人": "正式授标",
    "联合体成员": "联合体成员",
    "中标候选人": "候选人",
    "推荐品牌": "正文提及",
    "品牌": "正文提及",
}
LINE = re.compile(r"^([^：:]{1,40})[：:]\s*(.+)$")


def local_clock(raw, source="Asia/Shanghai", team="Asia/Shanghai"):
    result = {
        "raw": raw,
        "source": source,
        "team": team,
        "candidates": [],
        "state": "时刻待核",
        "instant": None,
    }
    try:
        zone = ZoneInfo(source)
        target = ZoneInfo(team)
        clean = raw.strip()
        match = re.fullmatch(r"(.+?)\s*\[([A-Za-z_]+/[A-Za-z_/+-]+)\]", clean)
        if match:
            clean, result["source"] = match.groups()
            zone = ZoneInfo(result["source"])
        if not re.fullmatch(
            r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:?\d\d)?", clean
        ):
            return result
        when = datetime.fromisoformat(clean.replace("Z", "+00:00"))
        if when.tzinfo:
            if match and when.astimezone(zone).replace(tzinfo=None) != when.replace(
                tzinfo=None
            ):
                return result
            choices = [when]
            if not match:
                result["source"] = str(when.tzinfo)
        else:
            choices = []
            for fold in (0, 1):
                at = when.replace(tzinfo=zone, fold=fold)
                if at.astimezone(UTC).astimezone(zone).replace(
                    tzinfo=None
                ) == when and not any(
                    previous.utcoffset() == at.utcoffset() for previous in choices
                ):
                    choices.append(at)
        result["candidates"] = [
            {"local": c.isoformat(), "team": c.astimezone(target).isoformat()}
            for c in choices
        ]
        if len(choices) == 1:
            result.update(state="已换算", instant=result["candidates"][0]["team"])
        elif choices:
            result["state"] = "重复时刻，须确认偏移"
        else:
            result["state"] = "不存在的当地时刻"
    except (ValueError, ZoneInfoNotFoundError, OverflowError):
        pass
    return result


def _add_months(day, months):
    if months > 1200:
        raise ValueError("Check contract duration")
    years, m = divmod(day.month - 1 + months, 12)
    return date(
        day.year + years, m + 1, min(day.day, monthrange(day.year + years, m + 1)[1])
    )


def _period(raw):
    duration = re.fullmatch(
        r"(?:可选续期|可续签|可续期)?\s*([1-9]\d{0,2}|[一二三四五六七八九十])\s*(年|个月|月)",
        raw,
    )
    if not duration:
        raise ValueError("Check contract duration")
    return int(lot_key(duration[1])) * (12 if duration[2] == "年" else 1)


def expiration(rows):
    """Show anniversary boundaries, never invent an inclusive last day or an opportunity."""
    fields = defaultdict(list)
    for row in rows:
        if row["name"] in {
            "合同起始日期",
            "合同开始日期",
            "合同结束日期",
            "合同终止日期",
            "合同截止日期",
            "合同期限",
            "续签条款",
            "续期条款",
            "合同负责人",
        }:
            fields[row["name"]].append(row["value"])
    if not fields:
        return None

    def only(*names):
        unique = {raw for k in names for raw in fields.get(k, [])}
        return next(iter(unique)) if len(unique) == 1 else None

    option = only("续签条款", "续期条款")
    end_labels = ("合同结束日期", "合同终止日期", "合同截止日期")
    declared_end = only(*end_labels)
    result = {
        "earliest": None,
        "latest": None,
        "option": option,
        "owner": only("合同负责人"),
        "declared_end": declared_end,
        "evidence": [r for r in rows if r["name"] in fields],
        "pending": "核对起算日与合同期限",
    }
    try:
        start = date.fromisoformat(only("合同起始日期", "合同开始日期") or "")
        term = _period(only("合同期限") or "")
        anniversary = _add_months(start, term)
        if any(k in fields for k in end_labels):
            # Some contracts end on the anniversary, others include the
            # preceding calendar day. Never silently prefer a conflicting term.
            result["pending"] = "明示结束日期与期限不一致或无法核实"
            end = date.fromisoformat(declared_end or "")
            if end not in (anniversary, anniversary - timedelta(days=1)):
                return result
        result.update(earliest=anniversary.isoformat(), pending="核对续期条款")
        if option:
            extension = 0 if option in {"不得续签", "不续期", "无"} else _period(option)
            result.update(
                latest=_add_months(start, term + extension).isoformat(),
                pending="核实是否已行使续期权" if extension else None,
            )
    except ValueError:
        pass
    return result


def _scopes(signal):
    heading = {
        lot_key(m[1] or m[2])
        for s in signal["spans"]
        if (m := LOT.match(s["text"].strip()))
    }
    named = lot_key((signal.get("project") or {}).get("package_number"))
    current = named if not heading else ""
    groups = defaultdict(list)
    for span in signal["spans"]:
        line = span["text"].strip()
        if m := LOT.match(line):
            current = lot_key(m[1] or m[2])
            groups[current]
            line = line[m.end() :].strip(" ：:")
        if item := LINE.fullmatch(line):
            name = item[1].strip()
            if (
                name in NAMES
                or name in PARTIES
                or name
                in {
                    "合同起始日期",
                    "合同开始日期",
                    "合同结束日期",
                    "合同终止日期",
                    "合同截止日期",
                    "合同期限",
                    "续签条款",
                    "续期条款",
                    "合同负责人",
                    "中标金额",
                    "成交金额",
                    "币种",
                    "报名回执编号",
                    "原项目编号",
                    "原采购编号",
                    "原公告的采购项目编号",
                    "来源时区",
                }
            ):
                groups[current].append(
                    {
                        "name": name,
                        "value": item[2].strip(),
                        "quote": span["text"],
                        "span_id": span["id"],
                        "revision_id": signal["revision_id"],
                    }
                )
    # Header metadata is not a lot. A shared time zone applies to every lot,
    # while the old notice number is used once for the process-level link.
    if heading and "" in groups:
        header = groups[""]
        zones = [r for r in header if r["name"] == "来源时区"]
        metadata = [
            r
            for r in header
            if r["name"] in {"原项目编号", "原采购编号", "原公告的采购项目编号"}
        ]
        for lot in heading:
            groups[lot].extend(zones)
        groups[min(heading)].extend(metadata)
        groups[""] = [r for r in header if r not in metadata and r not in zones]
        if not groups[""]:
            del groups[""]
    if not groups:
        groups[current]
    return groups


def event(signal):
    published = (signal.get("facts") or {}).get("published_date") or {}
    raw = signal.get("published_at") or (
        published.get("value") if published.get("status") == "supported" else None
    )
    at = _moment(raw)
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "title": signal["title"],
        "stage": notice_stage(signal),
        "published": raw,
        "discovered": signal["discovered"],
        "observed": signal["observed"],
        "at": at[0] if at else None,
        "precise": bool(at and at[1]),
        "zones": _scopes(signal),
        "global_scope": applies_to_all(signal),
    }


def _parties(rows, stage):
    candidates = [r for r in rows if r["name"] in PARTIES]
    formal = sum(PARTIES[r["name"]] == "正式授标" for r in candidates)
    amounts = [r for r in rows if r["name"] in {"中标金额", "成交金额"}]
    currencies = {r["value"] for r in rows if r["name"] == "币种"}
    for row in candidates:
        role = PARTIES[row["name"]]
        if stage != "result" and role != "候选人":
            role = "正文提及"
        confirmed = role == "正式授标" and formal == 1
        yield dict(
            **row,
            role=role,
            amount=amounts[0] if confirmed and len(amounts) == 1 else None,
            currency=next(iter(currencies))
            if confirmed and len(currencies) == 1
            else None,
        )


def _uncertain(events):
    if any(not e["at"] for e in events):
        return True
    for i, a in enumerate(events):
        for b in events[:i]:
            if a["at"] == b["at"] or (
                a["at"].date() == b["at"].date() and not (a["precise"] and b["precise"])
            ):
                return True
    return False


def applicable(events, lot):
    return [
        e
        for e in events
        if lot in e["zones"]
        or e["global_scope"]
        or "" in e["zones"]
        or e["stage"] == "unknown"
    ]


def current_proofs(events, lot):
    """A superseded or withdrawn proof cannot be re-confirmed from an older round."""
    mentions = [
        [r for r in e["zones"].get(lot, []) if r["name"] == "报名回执编号"]
        for e in events
        if e["stage"] in ("invitation", "correction")
    ]
    latest = next((items for items in reversed(mentions) if items), [])
    if len({p["value"] for p in latest}) != 1:
        return []
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,99}", latest[0]["value"]):
        return []
    return latest


def adjudicate(events, lot, now, receipt=False, team="Asia/Shanghai", preparation=None):
    matched = [e for e in events if lot in e["zones"] or e["global_scope"]]
    changes = [e for e in matched if e["stage"] in ("invitation", "correction")]
    reasons = []
    if sum(e["stage"] == "invitation" for e in changes) != 1:
        reasons.append("原采购公告缺失或不唯一")
    if changes and changes[0]["stage"] != "invitation":
        reasons.append("更正先于原公告")
    if any(e["stage"] in {"result", "termination"} for e in matched):
        reasons.append("已有结果或终止公告")
    if not lot or any(
        "" in e["zones"] and not e["global_scope"] and e["stage"] != "intention"
        for e in events
    ):
        reasons.append("包范围待核")
    if any(e["stage"] == "unknown" for e in events):
        reasons.append("公告类别待核")
    uncertain = _uncertain(changes)
    if uncertain:
        reasons.append("发布顺序待核")
    current = {}
    timeline = []
    for e in matched:
        rows = e["zones"].get(lot, [])
        if e["global_scope"] and lot:
            rows = rows + e["zones"].get("", [])
        mentions = defaultdict(list)
        zones = {r["value"] for r in rows if r["name"] == "来源时区"}
        zone = (
            next(iter(zones))
            if len(zones) == 1
            else "Asia/Shanghai"
            if not zones
            else ""
        )
        for row in rows:
            if row["name"] in NAMES:
                mentions[NAMES[row["name"]]].append(row)
        fields = {}
        if e["stage"] in {"invitation", "correction"}:
            for k in dict.fromkeys(NAMES.values()):
                values = mentions[k]
                distinct = {r["value"].strip("。") for r in values}
                prior = current.get(k) if not uncertain else None
                mode = "未提及"
                if values:
                    if len(distinct) != 1:
                        mode = "冲突"
                        current[k] = None
                    elif distinct <= PRESERVE:
                        mode = "明确保留"
                    else:
                        mode = "明确修改" if e["stage"] == "correction" else "原文"
                        current[k] = dict(
                            **values[0],
                            clock=local_clock(values[0]["value"], zone, team)
                            if k in OPEN or k in OPEN.values()
                            else None,
                        )
                elif (
                    e["stage"] == "correction"
                    and k in current
                    and (k in OPEN or k in OPEN.values())
                ):
                    current[k] = None
                if k in LABELS or values:
                    fields[k] = {
                        "mode": mode,
                        "evidence": values,
                        "replaced": prior["value"]
                        if prior
                        and (current.get(k) or {}).get("value") != prior["value"]
                        else None,
                    }
        timeline.append(
            {
                "signal_id": e["signal_id"],
                "fields": fields,
                "suppliers": list(_parties(rows, e["stage"])),
                "contract": expiration(rows) if e["stage"] == "result" else None,
            }
        )
    if uncertain:
        current = {k: None for k in current}
    windows = []
    for k, opening in OPEN.items():

        def point(name):
            clock = (current.get(name) or {}).get("clock") or {}
            return (
                datetime.fromisoformat(clock["instant"])
                if clock.get("instant")
                else None
            )

        due = point(k)
        start = point(opening)
        status = "待核"
        inverted = due is not None and start is not None and start >= due
        if reasons:
            status = "暂停核查"
        elif inverted:
            status = "开放与截止冲突"
        elif k == "registration_deadline" and receipt:
            status = "已核报名凭据"
        elif due and now >= due:
            status = "已关闭"
        elif k != "registration_deadline" and not receipt:
            status = "缺报名凭据"
        elif due and start and start <= now < due:
            status = "窗口内"
        elif due and start and now < start < due:
            status = "尚未开放"
        elif due and not start:
            status = "缺开放时点"
        hours = (preparation or {}).get(k, 24)
        prepare = None
        if (
            due
            and not reasons
            and not inverted
            and now < due
            and not (k == "registration_deadline" and receipt)
        ):
            # Work backwards in elapsed hours, then convert to the correct
            # local offset at the preparation instant, including DST changes.
            prepare = (due.astimezone(UTC) - timedelta(hours=hours)).astimezone(
                ZoneInfo(team)
            )
        windows.append(
            {
                "field": k,
                "status": status,
                "opens": (current.get(opening) or {}).get("clock"),
                "closes": (current.get(k) or {}).get("clock"),
                "prepare": prepare.isoformat() if prepare else None,
                "hours": hours,
                "tight": bool(prepare and now >= prepare),
            }
        )
    return {
        "lot": lot,
        "reasons": reasons,
        "timeline": timeline,
        "current": current,
        "windows": windows,
    }
