"""Private procurement reading queue. Rebuild from current authorizations on every read and write."""

import re
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as evidence
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r10_packages import (
    applies_to_all,
    key,
    lot_key,
    notice_stage,
    package_rows,
    project_identity,
)
from app.services.commercial_runtime import digest
from app.services.commercial_track_candidates import BEIJING, _moment
from app.services.commercial_track_screening import NEGATIVE, SOLUTION

KIND = "radar_followup"
CAP = 150
STAGE = {
    "intention": "意向",
    "invitation": "采购",
    "correction": "更正",
    "result": "结果",
    "termination": "终止",
}
REFERENCE = re.compile(
    r"(?:详见|参见|见|以).{0,6}(?:附件|附表|采购文件|招标文件|需求清单)"
)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str = Field(pattern="^[0-9a-f]{64}$")
    basis: str = Field(pattern="^[0-9a-f]{64}$")
    action: Literal["claim", "verify", "release"]
    hours: Literal[4, 24, 48] = 24
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=96)


def scope_warning(title, lines, terms=()):
    """Separate commodity-led packages for secondary review. A named deliverable vetoes diversion."""
    if terms or re.search(
        r"仿真系统|业务系统|软件|应用开发|智能体|知识库|数据治理|系统建设|系统开发|平台开发",
        title,
    ):
        return None
    if re.search(r"硬件(?:升级|采购|扩容)|存储设备|基础设施扩容|机房设备", title):
        message = "硬件为主，核对是否有独立的软件交付"
    elif re.search(
        r"能源托管|耗材(?:统一)?配送|药品配送|食材配送|物业管理服务|安保服务|餐饮服务",
        title,
    ):
        message = "配送或托管等服务为主，注册平台不等于采购内容"
    else:
        return None
    for text in lines:
        if NON_PURCHASE.search(text):
            continue
        if re.search(
            r"软件开发|定制软件|软件许可|平台软件|软件平台|应用软件|接口开发|应用开发|系统对接|软件实施|业务模块|平台开发|模型部署|数据治理",
            text,
        ):
            return None
    return message


NON_PURCHASE = re.compile(
    r"电子交易|投标客户端|注册账户|信用查询|资格审查|投标工具|文件下载"
)


def _submission(chain, label, due, now):
    """Independent of the reading assignment. Never revive a superseded deadline."""
    if label == "停办核对":
        return {"window": "stopped"}
    if label == "意向观察":
        return {"window": "watch"}
    if not due or due <= now:
        return {"window": "unknown"}

    notices = [
        entry for entry, _ in chain if entry["stage"] in {"invitation", "correction"}
    ]
    if not notices or notices[-1]["due"] != due:
        return {"window": "unknown"}
    latest = notices[-1]
    minutes_left = (due - now).total_seconds() / 60
    window = next(
        (f"h{hours}" for hours in (4, 24, 48) if minutes_left <= hours * 60),
        "later",
    )
    timing = {
        "window": window,
        "revision_id": latest["signal"]["revision_id"],
    }
    if latest["stage"] == "correction":
        previous = notices[-2]["due"] if len(notices) > 1 else None
        if previous:
            timing.update(
                previous=previous.isoformat(),
                shift_minutes=int((due - previous).total_seconds() / 60),
            )
        else:
            # A missing preceding time is not evidence of a postponement.
            timing["comparison_missing"] = True
    return timing


def build(signals, attachments, now):
    entries = []
    for signal in signals:
        for entry in _entries(signal, attachments.get(signal["id"], {})):
            if len(entries) >= 400:
                raise HTTPException(
                    422, "标包超过 400，无法可靠核对，请返回原文逐条查看"
                )
            entries.append(entry)
    rows = []
    for a in entries:
        signal = a["signal"]
        related = [(b, match) for b in entries if (match := _relation(a, b))]
        if a["stage"] != "invitation" and any(
            b["stage"] == "invitation" and m in {"exact", "project"} for b, m in related
        ):
            continue
        chain = [(a, "current")] + [
            (b, m) for b, m in related if m in {"exact", "project"}
        ]
        chain.sort(
            key=lambda pair: (
                pair[0]["when"] or datetime.min.replace(tzinfo=BEIJING),
                pair[0]["signal"]["id"],
            )
        )
        timeline = [_event(e, match) for e, match in chain]
        candidates = [_event(b, m) for b, m in related if m in {"similar", "unscoped"}]
        label, step, due = _recommend(
            a,
            [e for e, _ in chain],
            any(c["match"] == "unscoped" for c in candidates),
            now,
        )
        gap = any(f["state"] != "可定位" for e in timeline for f in e["files"])
        terms = sorted(
            {f["term"] for e in timeline for f in e["files"] if f.get("term")}
        )
        warning = scope_warning(
            signal["title"], (s["text"] for s in signal["spans"]), terms
        )
        ref = digest([signal["id"], a["lot"]])
        if any(r["ref"] == ref for r in rows):
            continue
        rows.append(
            {
                "ref": ref,
                "basis": digest([timeline, candidates, label, gap, warning]),
                "scope_warning": warning,
                "title": signal["title"],
                "buyer": (signal.get("buyer") or {}).get("name"),
                "number": (signal.get("project") or {}).get("number"),
                "lot": a["lot"],
                "timeline": timeline,
                "suggestions": candidates,
                "queue": label,
                "next_step": step,
                "deadline": due.isoformat() if due else None,
                "submission": _submission(chain, label, due, now),
                "gap": gap,
                "terms": terms,
                "can_finish": not gap
                and label not in {"关联待核", "时点待核", "停办核对"}
                and (label != "变更待核" or bool(due and a["due"])),
            }
        )
    return rows


def _state(row, previous, actor, now):
    data = previous.get("data", {})
    mine = data.get("owner") == str(actor.user_id)
    stale = bool(data.get("owner") and data["basis"] != row["basis"])
    status = "stale" if stale else data.get("status", "open")
    due = data.get("due") if status == "claimed" else None
    overdue = bool(due and datetime.fromisoformat(due) <= now)
    row.update(
        revision=previous.get("revision", 0),
        status=status,
        due=due,
        ownership="mine" if mine else "other" if data.get("owner") else "none",
        overdue=overdue,
    )
    return row


def _shift(row, now, *, truncated):
    """One handoff bucket per authorised lot, based on submission, never reading due."""
    timing = row["submission"]
    if timing["window"] == "stopped":
        return "stopped"
    if truncated:
        return "recheck"
    if timing["window"] == "watch":
        return "later"
    if timing["window"] == "unknown" or not row["deadline"]:
        return "recheck"
    if (
        row["status"] == "stale"
        or timing.get("comparison_missing")
        or (
            row["status"] != "verified"
            and ("shift_minutes" in timing or row["queue"] == "变更待核")
        )
    ):
        return "recheck"
    submission = datetime.fromisoformat(row["deadline"]).astimezone(BEIJING)
    if submission <= now:
        return "recheck"
    if submission.date() != now.astimezone(BEIJING).date():
        return "later"
    if row["ownership"] != "none":
        return "follow"
    return "claim" if row["status"] == "open" else "recheck"


def review(db, actor, space_id):
    now = datetime.now(BEIJING)
    signals = intel.list_signals(
        db, actor, space_id, kind="procurement", limit=CAP + 1, group_duplicates=False
    )
    files = {
        s["id"]: evidence.list_attachments(db, actor, UUID(s["id"]))
        for s in signals[:CAP]
        if s.get("attachments")
    }
    prior = {r["data"]["ref"]: r for r in records.documents(db, actor, space_id, KIND)}
    rows = build(signals[:CAP], files, now)
    for row in rows:
        if len(signals) > CAP:
            row["can_finish"] = False
            row["basis"] = digest(["truncated", row["basis"]])
        _state(row, prior.get(row["ref"], {}), actor, now)
        row["shift"] = _shift(row, now, truncated=len(signals) > CAP)
    rows.sort(
        key=lambda r: (
            r["status"] == "verified",
            not r["overdue"],
            r["status"] != "stale",
            r["queue"] == "停办核对",
            r["deadline"] or "z",
            r["title"],
        )
    )
    return {
        "items": rows,
        "count": min(len(signals), CAP),
        "as_of": now.isoformat(),
        "truncated": len(signals) > CAP,
    }


def save(db, actor, space_id, command):
    require_role(db, space_id, actor, "reviewer")
    row = next(
        (r for r in review(db, actor, space_id)["items"] if r["ref"] == command.ref),
        None,
    )
    if not row:
        raise HTTPException(404, "公告不可用")
    if row["basis"] != command.basis:
        raise HTTPException(409, "公告、时点或附件已变化，请重新核对")

    def change(_record_id, old):
        now = datetime.now(BEIJING)
        owner = str(actor.user_id)
        if old.get("owner") and old["owner"] != owner:
            raise HTTPException(409, "已由其他成员认领")
        data = {"ref": row["ref"], "basis": row["basis"]}
        if command.action == "claim":
            if row["status"] not in {"open", "stale"} and not row["overdue"]:
                raise HTTPException(409, "请刷新核对状态")
            due = now + timedelta(hours=command.hours)
            if row["deadline"]:
                due = min(due, datetime.fromisoformat(row["deadline"]))
            if due <= now:
                raise HTTPException(409, "递交时点已过，请刷新核对")
            return {**data, "owner": owner, "due": due.isoformat(), "status": "claimed"}
        if old.get("owner") != owner:
            raise HTTPException(409, "请先认领")
        if command.action == "release":
            return {**data, "status": "open"}
        if (
            not row["can_finish"]
            or row["status"] != "claimed"
            or datetime.fromisoformat(old["due"]) <= now
        ):
            raise HTTPException(409, "请先核对材料、时点和认领状态")
        return {**data, "status": "verified", "owner": owner}

    result = records.write(
        db,
        actor,
        space_id=space_id,
        opportunity_id=None,
        kind=KIND,
        object_key=row["ref"],
        command=command,
        expected=command.expected_revision,
        create_data=change,
    )
    return {"revision": result["revision"], "status": result["data"]["status"]}


def _term(line):
    if re.search(
        r"投标工具|投标客户端|电子交易|报名平台|采购平台|获取招标文件|不含|不采购|不涉及|无需|不包括",
        line,
    ) or NEGATIVE.search(line):
        return None
    match = SOLUTION.search(line)
    if (
        match
        and re.search(
            r"采购标的|技术要求|采购内容|需求|服务范围|标的名称|项目名称|品目|采购范围",
            line,
        )
        and re.search(r"开发|升级|部署|实施|建设|改造|适配|交付|运维|定制", line)
    ):
        return match.group(0)
    return None


def attachment_findings(signal, lot, files):
    """Return locators and matched terms only, never private file URLs, content or reader lists."""
    links = {f["url"] for f in signal.get("attachments", [])}
    if not links:
        if any(REFERENCE.search(s["text"]) for s in signal["spans"]):
            return [{"state": "正文提及文件，缺少链接"}]
        return []
    if not files.get("attachments_authorized"):
        return [{"state": "请核对附件权限"}]
    current = {}
    for file in files["items"]:
        if file["url"] in links and file["version"] > current.get(file["url"], {}).get(
            "version", 0
        ):
            current[file["url"]] = file
    findings = []
    for url in sorted(links):
        f = current.get(url)
        if not f or f["revision_id"] != signal["revision_id"]:
            findings.append({"state": "未见可读的同版附件"})
            continue
        row = {"id": f["id"], "version": f["version"], "sha256": f["sha256"]}
        findings.append(row)
        if f["parse_status"] != "parsed" or f.get("review_reason"):
            row["state"] = "文件需人工核读"
            continue
        if f.get("table_rows"):
            matches = [r for r in f["table_rows"] if lot and lot_key(r["lot"]) == lot]
            if not matches:
                row["state"] = "表格缺少对应标包"
                continue
            for r in matches:
                if term := _term(r["quote"]):
                    row.update(term=term, locator=f"表 {r['table']} · 第 {r['row']} 行")
                    break
            else:
                row["locator"] = (
                    f"表 {matches[0]['table']} · 第 {matches[0]['row']} 行起"
                )
        elif lot:
            row["state"] = "文件未能定位到包"
            continue
        else:
            row["locator"] = f"第 {f['page_no']} 页" if f.get("page_no") else "文件正文"
            for i, line in enumerate(f.get("text", "").splitlines(), 1):
                if term := _term(line):
                    row.update(term=term, locator=f"{row['locator']} · 第 {i} 行")
                    break
        row["state"] = "可定位"
    return findings


def _stem(signal):
    name = key((signal.get("buyer") or {}).get("name"))
    text = re.sub(
        r"采购意向|公开招标公告|招标公告|采购公告|采购项目|项目|[\W_]",
        "",
        key(signal["title"]).replace(name, ""),
    )
    return {text[i : i + 2] for i in range(len(text) - 1)}


def _relation(a, b):
    left, right = a["signal"], b["signal"]
    if left["id"] == right["id"]:
        return None
    buyer, other = left.get("buyer") or {}, right.get("buyer") or {}
    if not key(buyer.get("name")) or key(buyer.get("name")) != key(other.get("name")):
        return None
    if (
        buyer.get("identifier_value")
        and other.get("identifier_value")
        and buyer["identifier_value"] != other["identifier_value"]
    ):
        return None
    if a["lot"] != b["lot"] and not b["global"]:
        return (
            "unscoped"
            if not (a["lot"] and b["lot"])
            and a["identity"]
            and a["identity"] == b["identity"]
            else None
        )
    if a["identity"] and a["identity"] == b["identity"]:
        return "exact" if a["lot"] or b["global"] else "project"
    if {a["stage"], b["stage"]} == {"intention", "invitation"} and not (
        a["identity"] and b["identity"]
    ):
        common = a["stem"] & b["stem"]
        if len(common) >= 3 and len(common) / len(a["stem"] | b["stem"]) >= 0.6:
            return "similar"
    return None


def _entries(signal, files):
    packages = package_rows(signal) or [
        {"lot": None, "fields": [], "stage": notice_stage(signal)}
    ]
    global_scope = applies_to_all(signal)
    for p in packages:
        lot = lot_key(p["lot"])
        if not lot and len(packages) > 1 and not global_scope:
            continue
        times = [
            (f, _moment(f["value"])) for f in p["fields"] if f["field"] == "deadline"
        ]
        unique = {t[0] for _, t in times if t and t[1]}
        due = (
            next(iter(unique))
            if len(unique) == 1 and all(t and t[1] for _, t in times)
            else None
        )
        published = _moment(signal.get("published_at"))
        publication = signal.get("facts", {}).get("published_date", {})
        if not published and publication.get("status") == "supported":
            published = _moment(publication.get("value"))
        when = published or _moment(signal.get("fetched_at"))
        yield dict(
            signal=signal,
            identity=project_identity(signal),
            lot=lot,
            stage=p["stage"],
            stem=_stem(signal),
            due=due,
            published=bool(published),
            when=when[0] if when else None,
            precise=bool(when and when[1]),
            span=times[0][0].get("span_id") if due else None,
            files=attachment_findings(signal, lot, files),
            **{"global": global_scope},
        )


def _event(entry, match):
    signal = entry["signal"]
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "title": signal["title"],
        "stage": STAGE.get(entry["stage"], "待判"),
        "match": match,
        "published": entry["published"],
        "when": (
            entry["when"].isoformat()
            if entry["precise"]
            else entry["when"].date().isoformat()
        )
        if entry["when"]
        else None,
        "deadline": entry["due"].isoformat() if entry["due"] else None,
        "span_id": entry["span"],
        "files": entry["files"],
    }


def _recommend(anchor, timeline, pending, now):
    stages = {e["stage"] for e in timeline}
    active = [e for e in timeline if e["stage"] in {"correction", "invitation"}]
    latest = active[-1] if active else None
    uncertain_order = len(active) > 1 and (
        not all(e["published"] for e in active)
        or len({e["when"] for e in active}) != len(active)
        or (
            not all(e["precise"] for e in active)
            and len({e["when"].date() for e in active}) != len(active)
        )
    )
    due = latest["due"] if latest and not uncertain_order else None
    if stages & {"result", "termination"}:
        return "停办核对", "销售核对结果或终止范围，暂停本轮递交", None
    if (
        pending
        or uncertain_order
        or (
            len(timeline) > 1
            and any(not e["lot"] and not e["global"] for e in timeline)
        )
        or sum(e["stage"] == "invitation" for e in active) > 1
        or ("correction" in stages and latest and latest["stage"] == "invitation")
    ):
        return "关联待核", "售前回查原文的标包范围和发布时间，勿沿用旧截止", None
    if anchor["stage"] not in {"invitation", "intention"}:
        return "关联待核", "销售补找采购原公告及对应包号", None
    if due and now >= due:
        return "停办核对", "销售回查延期或重招，当前时点已过", None
    if any(f["state"] != "可定位" for e in timeline for f in e["files"]):
        return "附件待补", "售前补齐本版文件，按包核对交付范围", due
    if "correction" in stages and (not due or not anchor["due"]):
        return "变更待核", "售前对读变更条款，时点不明时不可排期", due
    if "correction" in stages:
        return "变更待核", "售前核对新旧时点后通知销售调整排期", due
    if anchor["stage"] == "intention":
        return "意向观察", "销售核对预计采购月份，持续查找正式公告", None
    if not due:
        return "时点待核", "售前补核精确递交时点，日期不可代替时刻", None
    if due <= now + timedelta(hours=48):
        return "两日内截止", "售前先核报名状态和递交材料，销售确认资源", due
    return "待核读", "销售确认跟进意愿，售前复核范围与资质", due
