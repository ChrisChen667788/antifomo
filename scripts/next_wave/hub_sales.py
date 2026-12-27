"""Chinese, synthetic-only inputs for four existing local sales review algorithms."""

from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from forecast_io import SHANGHAI, ensure
from forecast_review import report
from forecast_silence import silence
from handoff import demo
from handoff_audit import Contacts, Journal, Snapshot, replay, warnings
from pydantic import BaseModel, ConfigDict, Field

ROLES = {"销售": "sales", "售前": "sa", "交付": "delivery", "服务": "service"}
STAGES = {
    "线索": "lead",
    "需求澄清": "discovery",
    "资格确认": "qualified",
    "方案设计": "solution",
    "报价投标": "proposal",
    "已签约": "won",
    "已失单": "lost",
}
REASONS = {
    "价格": "price",
    "竞争": "competition",
    "预算": "budget",
    "时机": "timing",
    "适配": "fit",
    "采购取消": "procurement_cancelled",
    "其他": "other",
}
ACTIONS = {
    "接单": "accept",
    "退回": "return",
    "归还": "hand_back",
    "更新": "progress",
    "收回": "reclaim",
}
WHY = {
    "缺少证明": "missing_evidence",
    "范围不符": "scope_gap",
    "排期冲突": "schedule_conflict",
    "代岗结束": "coverage_ended",
    "交接完成": "handoff_complete",
    "指派错误": "wrong_assignment",
}
STATE = {
    "offered": "待接单",
    "accepted": "已接单",
    "returned": "已退回",
    "handed_back": "已归还",
    "reclaimed": "已收回",
}
MESSAGES = {
    "expired": "代岗到期",
    "not_started": "尚未开始",
    "offer_expired": "接单过期",
    "already_decided": "已处理",
    "stale_revision": "版本过期",
    "not_accepted": "尚未接单",
    "not_reclaimable": "尚不可收回",
    "reason_required": "需说明原因",
    "unexpected_reason": "无需原因",
    "not_original_owner": "仅原负责人可收回",
    "not_recipient": "仅代岗人可处理",
}
Time = Annotated[
    str, Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}$")
]
Code = Annotated[str, Field(pattern="^[A-Z][0-9]{2,3}$")]
Money = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,12})(\.[0-9]{1,2})?$")]
Role = Literal["销售", "售前", "交付", "服务"]


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def uid(n):
    return str(UUID(int=n))


def stamp(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=SHANGHAI)


def table(headline, columns, rows, *notes):
    return {
        "headline": headline,
        "columns": columns,
        "rows": rows,
        "notes": list(notes),
    }


class Event(Item):
    when: Time = Field(alias="时间")
    decision: Literal["接单", "退回", "归还", "更新", "收回"] = Field(alias="动作")
    reason: (
        Literal["缺少证明", "范围不符", "排期冲突", "代岗结束", "交接完成", "指派错误"]
        | None
    ) = Field(alias="原因", default=None)
    actor: Literal["原负责人", "代岗人"] = Field(alias="操作人")
    revision: int = Field(alias="依据版本", ge=1, le=100)


class Ticket(Item):
    code: Code = Field(alias="工单")
    events: list[Event] = Field(alias="处理记录", max_length=20)


class Handoff(Item):
    role: Role = Field(alias="岗位")
    start: Time = Field(alias="代岗开始")
    end: Time = Field(alias="代岗截止")
    now: Time = Field(alias="核对时刻")
    tickets: list[Ticket] = Field(alias="交接单", min_length=1, max_length=50)


def handoff(data):
    form = Handoff.model_validate(data)
    a, b, at = map(stamp, (form.start, form.end, form.now))
    ensure(a < b and (b - a).total_seconds() <= 90 * 86400 and a <= at)
    ensure(len({t.code for t in form.tickets}) == len(form.tickets))
    demo_inputs = demo()
    snapshot, journal = demo_inputs["snapshot"], demo_inputs["journal"]
    job = ROLES[form.role]
    snapshot["users"][uid(3)]["persona"] = job
    snapshot["captured_at"] = a.isoformat()
    entry = snapshot["project"]["roles"][uid(4)]["service"]
    entry.update(start=a.isoformat(), end=b.isoformat())
    snapshot["project"]["roles"] = {uid(4): {job: entry}}
    snapshot["project"]["job_updates"] = {uid(4): {job: uid(7)}}
    template = snapshot["tickets"][0]
    snapshot["tickets"] = []
    events = []
    for i, t in enumerate(form.tickets):
        ticket = deepcopy(template)
        ticket.update(ticket=uid(100 + i), role=job, revision=1)
        ticket["offer"].update(due=b.isoformat(), revision=1)
        snapshot["tickets"].append(ticket)
        for event in t.events:
            events.append(
                {
                    "ticket": ticket["ticket"],
                    "actor_id": uid(3 if event.actor == "原负责人" else 4),
                    "expected_revision": event.revision,
                    "idempotency_key": uid(200 + len(events)),
                    "at": stamp(event.when).isoformat(),
                    "decision": ACTIONS[event.decision],
                    "reason": WHY.get(event.reason),
                }
            )
    journal["entries"] = sorted(events, key=lambda e: e["at"])
    result = replay(
        Snapshot.model_validate(snapshot),
        Journal.model_validate(journal),
        space=UUID(uid(1)),
        project=UUID(uid(2)),
        now=at,
    )
    rows = []
    errors = 0
    for t, r in zip(form.tickets, result["tickets"], strict=True):
        history = [e for e in result["entries"] if e["ticket_row"] == r["ticket_row"]]
        issues = [MESSAGES.get(e["error"], "请核对授权") for e in history if e["error"]]
        errors += len(issues)
        reasons = [
            k
            for e in history
            if not e["error"]
            for k, v in WHY.items()
            if v == e["reason"]
        ]
        if r["blocker"]:
            issues.append(MESSAGES.get(r["blocker"], "请核对授权"))
        if r["state"] == "accepted" and r["blocker"]:
            owner = "待原负责人收回"
        else:
            owner = "代岗人" if r["responsible"] == "recipient" else "原负责人"
        rows.append(
            [
                t.code,
                STATE[r["state"]],
                owner,
                r["revision"],
                "、".join(reasons) or "—",
                "、".join(issues)
                or ("提醒接单" if r["state"] == "offered" else "通过"),
            ]
        )
    review = sum(r[-1] != "通过" for r in rows)
    return table(
        f"{len(rows)} 张交接单，{review} 张需要复核",
        ["工单", "当前状态", "责任归属", "版本", "交接原因", "核对结果"],
        rows,
        f"未生效操作 {errors} 条。每张工单从版本 1 开始，操作生效后版本加一。时间均为北京时间。",
        "到期后代岗人不可继续处理，原负责人需逐单收回。此演练不改变岗位权限。",
    )


class Subject(Item):
    customer: Code = Field(alias="客户")
    topic: Literal["需求", "报价", "合同", "验收", "续约"] = Field(alias="主题")
    role: Role = Field(alias="岗位")


class Touch(Item):
    when: Time = Field(alias="时间")
    state: Literal["已核实", "待核实", "已撤回", "内部记录", "原文变化"] = Field(
        alias="状态"
    )


class Activity(Subject, Touch):
    pass


class ContactSet(Item):
    now: Time = Field(alias="核对时刻")
    hours: int = Field(alias="回看小时", ge=1, le=720)
    touches: list[Activity] = Field(alias="沟通记录", max_length=300)
    plans: list[Subject] = Field(alias="联系计划", min_length=1, max_length=100)


def evidence(subject, touch, at):
    time = stamp(touch.when)
    ensure(time <= at)
    return {
        **subject,
        "channel": "internal" if touch.state == "内部记录" else "meeting",
        "state": {"已撤回": "revoked", "待核实": "pending_verification"}.get(
            touch.state, "verified"
        ),
        "confirmed_at": time.isoformat(),
        "verified_at": time.isoformat(),
        "verified_by": uid(8),
        "submitted_by": uid(7),
        "item_revision": 1,
        "current_revision": 2 if touch.state == "原文变化" else 1,
        "sha256": sha256(str([subject, touch.when]).encode()).hexdigest(),
    }


def contacts(data):
    form = ContactSet.model_validate(data)
    at = stamp(form.now)
    customers = sorted({p.customer for p in form.touches + form.plans})
    themes = sorted({p.topic for p in form.touches + form.plans})

    def subject(t):
        return {
            "opportunity_id": uid(2),
            "customer_id": uid(100 + customers.index(t.customer)),
            "topic_id": uid(1000 + themes.index(t.topic)),
            "role": ROLES[t.role],
            "audience": "customer",
        }

    source = Contacts.model_validate(
        {
            "space_id": uid(1),
            "plans": [subject(p) for p in form.plans],
            "rows": [evidence(subject(t), t, at) for t in form.touches],
        }
    )
    result = warnings(
        source, space=UUID(uid(1)), projects={UUID(uid(2))}, hours=form.hours, now=at
    )
    alerts = {
        a["plan_row"]: a
        for a in result["alerts"]
        if a["kind"] == "check_before_contact"
    }
    rows = []
    for i, p in enumerate(form.plans, 1):
        recent = [form.touches[j - 1] for j in alerts.get(i, {}).get("last_rows", [])]
        latest = max(recent, key=lambda e: e.when) if recent else None
        rows.append(
            [
                p.customer,
                p.topic,
                p.role,
                latest.role if latest else "—",
                latest.when if latest else "—",
                "先与同事对齐" if latest else "未见跨岗重复",
            ]
        )
    return table(
        f"{len(form.plans)} 个联系计划，{len(alerts)} 个建议先对齐",
        ["客户", "主题", "计划岗位", "最近沟通岗位", "沟通时间", "下一步"],
        rows,
        f"过去 {form.hours} 小时内有效记录 {result['valid_evidence']} 条，排除 {sum(result['skipped'].values())} 条。仅比较同客户、同主题的其他岗位。",
        "同客户、同主题、同岗位、同分钟视为一条证据。此处不会联系客户。",
    )


class Lead(Item):
    code: Code = Field(alias="商机")
    stage: Literal[
        "线索", "需求澄清", "资格确认", "方案设计", "报价投标", "已签约", "已失单"
    ] = Field(alias="阶段")
    events: list[Touch] = Field(alias="沟通记录", max_length=20)


class Followup(Item):
    now: Time = Field(alias="核对时刻")
    thresholds: dict[str, int] = Field(alias="提醒小时", max_length=5)
    leads: list[Lead] = Field(alias="商机列表", min_length=1, max_length=50)


def followup(data):
    f = Followup.model_validate(data)
    at = stamp(f.now)
    ensure(
        len({r.code for r in f.leads}) == len(f.leads)
        and set(f.thresholds) <= STAGES.keys()
    )
    items = []
    log = []
    for n, lead in enumerate(f.leads, 10):
        items.append({"opportunity_id": uid(n), "stage": STAGES[lead.stage]})
        subject = {
            "opportunity_id": uid(n),
            "role": "sales",
            "customer_id": uid(100 + n),
            "topic_id": uid(3),
            "audience": "customer",
        }
        log.extend(evidence(subject, t, at) for t in lead.events)
    result = silence(
        {"business_day": f.now[:10], "items": items},
        {"space_id": uid(1), "rows": log, "plans": []},
        space=uid(1),
        projects=[row["opportunity_id"] for row in items],
        captured_at=at.isoformat(),
        thresholds={STAGES[k]: v for k, v in f.thresholds.items()},
    )
    statuses = {
        "review_due": "安排回访",
        "no_verified_contact": "补核客户沟通",
        "within_window": "继续观察",
        "closed": "已结束",
    }
    rows = []
    for r in result["items"]:
        lead = f.leads[r["source_row"] - 1]
        elapsed = r["elapsed_seconds"]
        rows.append(
            [
                lead.code,
                lead.stage,
                "—"
                if elapsed is None
                else f"{elapsed // 3600} 小时 {elapsed % 3600 // 60} 分",
                r["threshold_hours"] or "—",
                r["review_at"][:16].replace("T", " ") if r["review_at"] else "—",
                statuses[r["status"]],
            ]
        )
    counts = result["counts"]
    return table(
        f"{counts.get('review_due', 0)} 个到期，{counts.get('no_verified_contact', 0)} 个缺少有效沟通",
        ["商机", "阶段", "距上次有效沟通", "提醒小时", "提醒时间", "建议"],
        rows,
        "按北京时间连续计时。内部编辑、待核记录、原文变化和撤回均不能重置回访时间。",
        "提醒阈值为演练假设，未自动发送通知。",
    )


class Deal(Item):
    code: Code = Field(alias="商机")
    currency: Literal["CNY", "USD", "EUR"] = Field(alias="币种")
    expected: Money = Field(alias="预测额")
    confidence: Literal["看好", "不看好", "待定"] = Field(alias="判断")
    outcome: Literal["签约", "失单", "未决"] = Field(alias="结果")
    decided: Time | None = Field(alias="结果时间", default=None)
    signed: Money | None = Field(alias="签约额", default=None)
    reason: (
        Literal["价格", "竞争", "预算", "时机", "适配", "采购取消", "其他"] | None
    ) = Field(alias="失单原因", default=None)


class Comparison(Item):
    opening: Time = Field(alias="冻结时刻")
    closing: Time = Field(alias="复盘时刻")
    deals: list[Deal] = Field(alias="商机列表", min_length=1, max_length=100)


def forecast(data):
    f = Comparison.model_validate(data)
    start, end = stamp(f.opening), stamp(f.closing)
    ensure(start < end and len({d.code for d in f.deals}) == len(f.deals))

    def snapshot(n, when):
        return {
            "id": uid(n),
            "space_id": uid(1),
            "kind": "portfolio_checkpoint",
            "data": {"as_at": when.isoformat(), "states": {}},
        }

    before, after = snapshot(2, start), snapshot(3, end)
    labels = {"space_id": uid(1), "checkpoint": after["id"], "items": []}
    for n, d in enumerate(f.deals, 10):
        ensure((d.outcome == "签约") == (d.signed is not None))
        ensure(d.reason is None or (d.outcome == "失单" and d.reason in REASONS))
        ensure((d.outcome == "未决") == (d.decided is None))
        oid = uid(n)
        for phase, doc in enumerate((before, after)):
            state = {"opportunity_id": oid, "stage": "proposal", "facts": {}}
            doc["data"]["states"][oid] = state
            if phase and d.decided is None:
                continue
            when = stamp(d.decided) if phase else start
            ensure(not phase or start < when <= end)
            kind = (
                {"签约": "signed", "失单": "declined"}.get(d.outcome)
                if phase
                else "forecast"
            )
            revision = uid(1000 + phase * 200 + n)
            span = uid(2000 + phase * 200 + n)
            record = {
                "kind": kind,
                "opportunity_id": oid,
                "recorded_at": when.isoformat(),
                "as_of": when.date().isoformat(),
                "evidence": {
                    "revision_id": revision,
                    "span_id": span,
                    "signal_id": uid(3000 + n),
                },
            }
            if not phase:
                record.update(
                    confidence={
                        "看好": "likely",
                        "不看好": "unlikely",
                        "待定": "uncertain",
                    }[d.confidence]
                )
            if kind != "declined":
                record.update(
                    currency=d.currency, value=d.signed if phase else d.expected
                )
            if phase and d.reason and when.date() > start.date():
                labels["items"].append(
                    {
                        "opportunity_id": oid,
                        "reason": REASONS[d.reason],
                        "revision_id": revision,
                        "span_id": span,
                    }
                )
            state["facts"][kind] = record
    result = report(
        before,
        after,
        space=uid(1),
        baseline=before["id"],
        cutoff=start.isoformat(),
        reasons=labels,
    )
    names = {v: k for k, v in REASONS.items()} | {
        "won": "已签约",
        "unknown_reason": "失单原因待核",
        "total": "币种小计",
    }
    rows = [
        [
            a["currency"],
            names[a["group"]],
            a["count"],
            a["forecast"],
            a["signed"],
            a["forecast_minus_signed"],
            a["absolute_error"],
        ]
        for a in result["amounts"]
    ]
    ratio = result["hit_rate"]
    note = (
        "暂无可评分的方向预测"
        if ratio is None
        else f"预测方向命中率 {ratio:.1%}，分母为 {result['directional_cases']} 个有明确判断和结果的商机。"
    )
    coverage = result["coverage"]
    return table(
        f"{len(f.deals)} 个冻结商机，{coverage.get('resolved', 0)} 个可核算",
        [
            "币种",
            "结果或失单原因",
            "数量",
            "预测额",
            "签约额",
            "预测减签约",
            "绝对误差合计",
        ],
        rows,
        note,
        f"未决 {coverage.get('unresolved', 0)} 个，同日结果排除 {coverage.get('decision_not_provably_later', 0)} 个。币种独立汇总，小计不重复计入明细。",
        "金额为十进制字符串。签约金额不代表已到账。",
    )


def tasks():
    now = "2026-05-12 14:00"

    def job(title, summary, sample, execute):
        return {
            "title": title,
            "summary": summary,
            "sample": sample,
            "execute": execute,
        }

    return {
        "handoff": job(
            "代岗交接核对",
            "逐单核实谁已经归还、谁需要补证，以及到期后应由谁接手。",
            {
                "岗位": "售前",
                "代岗开始": "2026-05-12 09:00",
                "代岗截止": "2026-05-12 12:00",
                "核对时刻": now,
                "交接单": [
                    {
                        "工单": "A01",
                        "处理记录": [
                            {
                                "时间": "2026-05-12 09:10",
                                "操作人": "代岗人",
                                "动作": "接单",
                                "依据版本": 1,
                            },
                            {
                                "时间": "2026-05-12 11:45",
                                "操作人": "代岗人",
                                "动作": "归还",
                                "依据版本": 2,
                                "原因": "交接完成",
                            },
                        ],
                    },
                    {
                        "工单": "A02",
                        "处理记录": [
                            {
                                "时间": "2026-05-12 09:20",
                                "操作人": "代岗人",
                                "动作": "退回",
                                "依据版本": 1,
                                "原因": "缺少证明",
                            }
                        ],
                    },
                    {
                        "工单": "A03",
                        "处理记录": [
                            {
                                "时间": "2026-05-12 10:00",
                                "操作人": "代岗人",
                                "动作": "接单",
                                "依据版本": 1,
                            }
                        ],
                    },
                ],
            },
            handoff,
        ),
        "contacts": job(
            "联系前查重",
            "安排回访前，检查同事近期是否已就同一主题联系过客户。",
            {
                "核对时刻": now,
                "回看小时": 48,
                "沟通记录": [
                    {
                        "客户": "A01",
                        "主题": "报价",
                        "岗位": "销售",
                        "时间": "2026-05-11 09:00",
                        "状态": "已核实",
                    },
                    {
                        "客户": "A01",
                        "主题": "报价",
                        "岗位": "售前",
                        "时间": "2026-05-12 10:30",
                        "状态": "已核实",
                    },
                    {
                        "客户": "B02",
                        "主题": "验收",
                        "岗位": "交付",
                        "时间": "2026-05-12 11:30",
                        "状态": "内部记录",
                    },
                ],
                "联系计划": [
                    {"客户": "A01", "主题": "报价", "岗位": "交付"},
                    {"客户": "B02", "主题": "验收", "岗位": "服务"},
                ],
            },
            contacts,
        ),
        "silence": job(
            "沉默商机回访",
            "按商机阶段筛出到期回访和需要补核客户沟通的项目。",
            {
                "核对时刻": now,
                "提醒小时": {"线索": 48, "报价投标": 24, "方案设计": 120},
                "商机列表": [
                    {
                        "商机": "A01",
                        "阶段": "报价投标",
                        "沟通记录": [
                            {"时间": "2026-05-10 09:00", "状态": "已核实"},
                            {"时间": "2026-05-12 11:50", "状态": "内部记录"},
                        ],
                    },
                    {
                        "商机": "A02",
                        "阶段": "线索",
                        "沟通记录": [{"时间": "2026-05-12 10:00", "状态": "待核实"}],
                    },
                    {
                        "商机": "A03",
                        "阶段": "方案设计",
                        "沟通记录": [{"时间": "2026-05-11 14:00", "状态": "已核实"}],
                    },
                ],
            },
            followup,
        ),
        "forecast": job(
            "销售预测复盘",
            "按失单原因和币种对照期初预测与期末签约，找出高估或低估的部分。",
            {
                "冻结时刻": "2026-05-01 17:00",
                "复盘时刻": now,
                "商机列表": [
                    {
                        "商机": "A01",
                        "币种": "CNY",
                        "预测额": "150000",
                        "判断": "看好",
                        "结果": "签约",
                        "结果时间": "2026-05-08 09:00",
                        "签约额": "135000",
                    },
                    {
                        "商机": "A02",
                        "币种": "CNY",
                        "预测额": "48000",
                        "判断": "看好",
                        "结果": "失单",
                        "结果时间": "2026-05-09 11:00",
                        "失单原因": "价格",
                    },
                    {
                        "商机": "A03",
                        "币种": "CNY",
                        "预测额": "200000",
                        "判断": "待定",
                        "结果": "未决",
                    },
                ],
            },
            forecast,
        ),
    }
