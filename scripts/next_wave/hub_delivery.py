"""In-memory adapters for the delivery, shift and allocation review desk."""

import re
from datetime import timedelta, timezone
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from capacity_schedule import Row, minute, support, unique
from capacity_schedule import roster as plan_resources
from forecast_io import ensure
from kickoff_network import schedule
from kickoff_plan import readiness
from pydantic import BeforeValidator, Field, StringConstraints
from service_review_core import roster, route

Alias = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    Field(pattern=r"^[a-zA-Z0-9_\u4e00-\u9fff][a-zA-Z0-9 ._\-\u4e00-\u9fff]{0,31}$"),
]


def _empty(value):
    return None if isinstance(value, str) and not value.strip() else value


def _stamp(value):
    # The browser accepts a space or T and optional seconds. Never infer a
    # missing offset using the local device time zone.
    if isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:.+", value):
            value = value.replace(" ", "T", 1)
        value = re.sub(
            r"^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2})(Z|[+-][0-9]{2}:[0-9]{2})$",
            r"\1:00\2",
            value,
        )
    return value


Stamp = Annotated[str, Field(min_length=16, max_length=35), BeforeValidator(_stamp)]
OptionalName = Annotated[Alias | None, BeforeValidator(_empty)]
OptionalTime = Annotated[Stamp | None, BeforeValidator(_empty)]
Share = Annotated[int, Field(ge=1, le=100)]
Duration = Annotated[int, Field(ge=1, le=43200)]


def short(raw):
    return (
        minute(raw).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    )


class Gate(Row):
    section: Alias = Field(alias="范围")
    by: OptionalName = Field(alias="复核人")
    status: Literal["已核实", "待核实", "已撤回"] = Field(alias="状态")

    @property
    def state(self):
        return {"已核实": "verified", "待核实": "pending", "已撤回": "revoked"}[
            self.status
        ]

    verified_at: OptionalTime = Field(alias="复核时间")
    proof: OptionalName = Field(alias="凭证编号")


class Item(Row):
    id: Alias = Field(alias="任务")
    section: Alias = Field(alias="范围")
    minutes: Duration = Field(alias="工时分钟")
    after: list[Alias] = Field(alias="前置任务", max_length=40)


class Kickoff(Row):
    delivery_owner_id: OptionalName = Field(alias="交付负责人")
    acceptor_id: OptionalName = Field(alias="验收人")
    captured_at: Stamp = Field(alias="检查时间")
    scope: list[Alias] = Field(alias="合同范围", min_length=1, max_length=40)
    prerequisites: list[Gate] = Field(alias="启动条件", max_length=80)
    start: Stamp = Field(alias="拟启动")
    deadline: Stamp = Field(alias="最晚完成")
    tasks: list[Item] = Field(alias="计划", min_length=1, max_length=80)

    @property
    def zone(self):
        return "Asia/Shanghai"


def kickoff(raw):
    plan = Kickoff.model_validate(raw)
    unique(plan.tasks)
    ensure(len(set(plan.scope)) == len(plan.scope))
    ensure(minute(plan.captured_at) <= minute(plan.start))
    minute(plan.deadline)
    if (
        plan.acceptor_id
        and plan.delivery_owner_id
        and plan.acceptor_id.casefold() == plan.delivery_owner_id.casefold()
    ):
        plan = plan.model_copy(update={"acceptor_id": plan.delivery_owner_id})
    for gate in plan.prerequisites:
        if gate.verified_at:
            minute(gate.verified_at)
    terms = SimpleNamespace(scope=[SimpleNamespace(section=s) for s in plan.scope])
    check = readiness(plan, terms)
    graph = schedule(plan, terms)
    reasons = {
        "assign_delivery": "待指定交付负责人",
        "name_acceptor": "待指定验收人",
        "separate_acceptor": "验收人与交付负责人需分开",
        "prerequisites_incomplete": "有启动条件待核实",
    }
    rows = [
        [
            "人员",
            "交付负责人",
            plan.delivery_owner_id or "未指定",
            "已指定" if plan.delivery_owner_id else "待指定",
        ],
        [
            "人员",
            "验收人",
            plan.acceptor_id or "未指定",
            "待指定"
            if not plan.acceptor_id
            else "需另选"
            if plan.acceptor_id == plan.delivery_owner_id
            else "已指定",
        ],
    ]
    notes = [reasons[b] for b in check["blockers"]]
    for i, gate in enumerate(plan.prerequisites, 1):
        rows.append(
            [
                "启动条件",
                gate.section,
                gate.proof or "未提供凭证",
                "需复核" if i in check["unverified_rows"] else "已声明核实",
            ]
        )
        if i in check["unverified_rows"]:
            gaps = []
            if gate.state != "verified":
                gaps.append("状态为" + gate.status)
            if not gate.by:
                gaps.append("缺复核人")
            if not gate.proof:
                gaps.append("缺凭证编号")
            if not gate.verified_at:
                gaps.append("缺复核时间")
            elif minute(gate.verified_at) > minute(plan.captured_at):
                gaps.append("复核时间晚于检查时间")
            notes.append(
                f"启动条件第 {i} 条（{gate.section}）" + "、".join(gaps) + "。"
            )
    missing = [plan.scope[i - 1] for i in check["scope_without_verified_prerequisite"]]
    if missing:
        notes.append("缺少有效启动凭证的范围有" + "、".join(missing))
    if graph.get("reason") == "cycle":
        notes.append(
            "依赖成环，请调整以下顺序　"
            + " → ".join(plan.tasks[n - 1].id for n in graph["cycle_rows"])
        )
    elif graph.get("reason") == "scope_unscheduled":
        omitted = [s for s in plan.scope if not any(t.section == s for t in plan.tasks)]
        notes.append("尚未排期的范围有" + "、".join(omitted))
    else:
        for record in graph["tasks"]:
            task = plan.tasks[record["row"] - 1]
            slack = record["slack_minutes"]
            rows.append(
                [
                    "计划",
                    task.id,
                    short(record["earliest_start"]),
                    f"宽余 {slack} 分钟"
                    if slack > 0
                    else f"缺 {abs(slack)} 分钟"
                    if slack < 0
                    else "无余量",
                ]
            )
        notes.append(
            f"最早完成 {short(graph['earliest_finish'])}，历时 {graph['elapsed_minutes']} 分钟，累计工时 {graph['scheduled_effort_minutes']} 分钟。"
        )
    notes.append(
        "计划列显示北京时间的最早开工。按依赖连续排程，未扣除休息和人员冲突。只检查声明，不核验原件或代为接收。"
    )
    return {
        "headline": "启动前请补齐条件或调整排期"
        if graph["blocked"] or check["blockers"]
        else "启动条件已列齐，交负责人复核",
        "columns": ["类别", "核对项", "人员、凭证或开工时间", "结论"],
        "rows": rows,
        "notes": notes,
    }


class Shift(Row):
    start: Stamp = Field(alias="上班")
    end: Stamp = Field(alias="下班")
    online: bool = Field(alias="在线")


class Segment(Row):
    at: Stamp = Field(alias="开始")
    person: Alias = Field(alias="经办")
    state: Literal["处理", "等客户", "等内部", "复验"] = Field(alias="状态")


class Handoff(Row):
    at: Stamp = Field(alias="检查时间")
    mode: Literal["全天", "工作日"] = Field(alias="服务日历")
    budget: Duration = Field(alias="时限分钟")
    pause: bool = Field(alias="合同允许等客户暂停")
    complaint: bool = Field(alias="存在投诉")
    history: list[Segment] = Field(alias="处理记录", min_length=1, max_length=60)
    backup: Alias = Field(alias="备岗")
    lead: Alias = Field(alias="主管")
    roster: dict[Literal["主责", "备岗", "主管"], Shift] = Field(
        alias="当前排班", max_length=3
    )


def service(raw):
    # service_review_core registers the application import root. Its minute
    # helper has no database or live worker dependencies.
    from app.services.commercial_service_clocks import minutes

    data = Handoff.model_validate(raw)
    for shift in data.roster.values():
        ensure(minute(shift.start) < minute(shift.end))
    at = minute(data.at)
    events = data.history
    stamps = [minute(e.at) for e in events] + [at]
    ensure(timedelta(0) <= at - stamps[0] <= timedelta(days=365))
    owners = [events[-1].person, data.backup, data.lead]
    ensure(len({name.casefold() for name in owners}) == 3)
    roles_to_names = dict(zip(("主责", "备岗", "主管"), owners, strict=True))
    ids = {name: str(UUID(int=i)) for i, name in enumerate(owners, 1)}
    slots = [
        {
            "user_id": ids[roles_to_names[k]],
            "start": v.start,
            "end": v.end,
            "online": v.online,
        }
        for k, v in data.roster.items()
    ]
    available = roster(slots, at)
    decision = route(
        {"owner_id": ids[owners[0]], "state": "open"},
        {
            "backup_id": ids[data.backup],
            "lead_id": ids[data.lead],
            "complaint": data.complaint,
        },
        available,
    )
    rows = []
    spending = paused = internal = off = 0
    for step, start, end in zip(events, stamps[:-1], stamps[1:], strict=True):
        ensure(start < end)
        working = int(
            minutes(start, end, "24x7" if data.mode == "全天" else "weekday_9_18")
        )
        rest = int((end - start).total_seconds() / 60) - working
        stop = working if step.state == "等客户" and data.pause else 0
        charged = working - stop
        off += rest
        spending += charged
        paused += stop
        internal += working if step.state == "等内部" else 0
        rows.append(
            [step.person, short(start.isoformat()), step.state, charged, stop, rest]
        )
    remaining = data.budget - spending
    notes = [
        f"当前主责 {owners[0]}。等内部 {internal} 分钟计入时限，合同暂停 {paused} 分钟，班外 {off} 分钟。"
    ]
    if decision:
        roles = {
            "primary": "主责",
            "backup": "备岗",
            "lead": "主管",
            "manual": "人工值班台",
        }
        role = decision["suggested_role"]
        who = next((k for k, v in ids.items() if v == decision["suggested_owner"]), "")
        target = f"{roles[role]} {who}".strip()
        notes.append(f"投诉建议交给{target}。尚未派单。")
    else:
        notes.append("本次未标记投诉，不建议升级。")
    status = []
    for key, agent in roles_to_names.items():
        if key not in data.roster:
            reason = "未提供班次"
        elif ids[agent] not in available:
            reason = "班外"
        else:
            reason = "在线" if available[ids[agent]] else "离线"
        status.append(f"{key} {agent} {reason}")
    notes.append("，".join(status) + "。")
    notes.append(
        "开始时间统一换算为北京时间。工作日按北京时间周一至周五 09:00–18:00，未计特殊假日。仅适用未关闭工单与固定条款。"
    )
    label = (
        f"剩余 {remaining} 分钟"
        if remaining > 0
        else f"超时 {-remaining} 分钟"
        if remaining < 0
        else "已到时限"
    )
    return {
        "headline": f"已计时 {spending} 分钟，{label}",
        "columns": ["经办", "开始北京时间", "状态", "计时分钟", "暂停分钟", "班外分钟"],
        "rows": rows,
        "notes": notes,
    }


class Person(Row):
    id: Alias = Field(alias="成员")
    skills: list[Alias] = Field(alias="技能", min_length=1, max_length=20)
    limit: Share = Field(alias="可用百分比")
    start: Stamp = Field(alias="上班")
    end: Stamp = Field(alias="下班")

    @property
    def shifts(self):
        return [self]


class Reservation(Row):
    id: Alias = Field(alias="编号")
    person: Alias = Field(alias="成员")
    project: Alias = Field(alias="项目")
    share: Share = Field(alias="占用百分比")
    start: Stamp = Field(alias="开始")
    end: Stamp = Field(alias="结束")


class Support(Row):
    id: Alias = Field(alias="编号")
    project: Alias = Field(alias="项目")
    skill: Alias = Field(alias="技能")
    share: Share = Field(alias="占用百分比")
    minutes: Duration = Field(alias="分钟")
    earliest: Stamp = Field(alias="最早开始")
    due: Stamp = Field(alias="最晚结束")
    respond_by: Stamp = Field(alias="回复截止")
    escalation_owner: Alias = Field(alias="升级给")


class Plan(Row):
    as_of: Stamp = Field(alias="检查时间")
    people: list[Person] = Field(alias="资源", min_length=1, max_length=24)
    bookings: list[Reservation] = Field(alias="已排", max_length=80)
    requests: list[Support] = Field(alias="待接单", max_length=40)


def _why_unfilled(request, people, now):
    qualified = [p for p in people if request.skill in p.skills]
    capable = [p for p in qualified if p.limit >= request.share]
    earliest = max(now, minute(request.earliest))
    need = timedelta(minutes=request.minutes)
    due = minute(request.due)
    if due <= now:
        return "已过最晚结束时间，请重新约定服务窗口"
    if earliest + need > due:
        return "任务时长超过剩余窗口，请延后最晚结束时间"
    if not qualified:
        return "缺少" + request.skill + "技能，请补充合适人员"
    if not capable:
        return "所需占比超过合适人员的可用上限，请协调投入比例"
    if not any(
        max(minute(p.start), earliest) + need <= min(minute(p.end), due)
        for p in capable
    ):
        return "工作窗口与班次重合时间不足，请调整班次或窗口"
    return "已有安排或本轮暂留占用连续空档，请协调顺序"


def capacity(raw):
    plan = Plan.model_validate(raw)
    ensure(plan.bookings or plan.requests)
    unique(plan.bookings + plan.requests)
    unique(plan.people)
    ensure(len({p.id.casefold() for p in plan.people}) == len(plan.people))
    # Native scheduling uses ASCII keys. Preserve caller-facing names only at the boundary.
    staff = {
        name: f"m{i:03d}" for i, name in enumerate(sorted(p.id for p in plan.people))
    }
    projects = {
        name: f"p{i:03d}"
        for i, name in enumerate(
            sorted({b.project for b in plan.bookings + plan.requests})
        )
    }
    jobs = {
        name: f"j{i:03d}"
        for i, name in enumerate(sorted(b.id for b in plan.bookings + plan.requests))
    }
    ensure(all(b.person in staff for b in plan.bookings))
    reverse = {}
    for table in (staff, projects, jobs):
        reverse.update({v: k for k, v in table.items()})
    mapped = SimpleNamespace(
        as_of=plan.as_of,
        people=[p.model_copy(update={"id": staff[p.id]}) for p in plan.people],
        bookings=[
            b.model_copy(
                update={
                    "id": jobs[b.id],
                    "project": projects[b.project],
                    "person": staff[b.person],
                }
            )
            for b in plan.bookings
        ],
        requests=[
            r.model_copy(update={"id": jobs[r.id], "project": projects[r.project]})
            for r in plan.requests
        ],
        stages=[],
        projects=[SimpleNamespace(id=v) for v in projects.values()],
    )
    workers, assigned, conflicts = plan_resources(mapped)
    suggestions = support(mapped, workers, assigned)
    rows = []
    for c in conflicts:
        rows.append(
            [
                "超配",
                "、".join(reverse[p] for p in c["projects"]),
                reverse[c["person"]],
                short(c["start"]),
                short(c["end"]),
                f"超出 {c['over_pct']} 个百分点",
            ]
        )
    unfilled = 0
    by_id = {jobs[q.id]: q for q in plan.requests}
    notes = []
    for r in suggestions:
        pick = r["proposal"]
        unfilled += pick is None
        request = by_id[r["request"]]
        if not pick:
            info = _why_unfilled(request, plan.people, minute(plan.as_of))
            notes.append(f"{request.id}（{request.project}）{info}。")
        rows.append(
            [
                "待接单",
                reverse[r["request"]],
                reverse[pick["person"]] if pick else "无合适人选",
                short(pick["start"]) if pick else "—",
                short(pick["end"]) if pick else "—",
                "升级给" + r["escalate_to"]
                if r["escalate_to"]
                else "等待确认"
                if pick
                else "协调资源",
            ]
        )
    if not rows:
        rows.append(["排班", "已排项目", "—", "—", "—", "未发现冲突"])
    return {
        "headline": f"{len(conflicts)} 段超配，{len(suggestions) - unfilled} 项可安排，{unfilled} 项缺人",
        "columns": [
            "类别",
            "项目或工单",
            "成员",
            "开始北京时间",
            "结束北京时间",
            "处理建议",
        ],
        "rows": rows,
        "notes": [
            *notes,
            "按最晚完成时间优先匹配技能和连续空档。每个成员仅有一个班次，时间均换算为北京时间。",
            "候选时间会在本次推演中暂留。到达回复截止时，即使有人可接也会建议升级。未修改排班或发送通知。",
        ],
    }


def tasks():
    clock = "2027-01-11T"

    def t(h):
        return clock + h + ":00+08:00"

    def job(name, mins, after):
        return {"任务": name, "范围": "部署", "工时分钟": mins, "前置任务": after}

    def step(when, who, state):
        return {"开始": t(when), "经办": who, "状态": state}

    def shift(online):
        return {"上班": t("09:00"), "下班": t("18:00"), "在线": online}

    def person(name, skill):
        return {
            "成员": name,
            "技能": skill,
            "可用百分比": 100,
            "上班": t("09:00"),
            "下班": t("18:00"),
        }

    return {
        "kickoff": {
            "title": "交付启动检查",
            "summary": "确认验收人和前置凭证，找出会拖延启动的任务。",
            "sample": {
                "交付负责人": "交付甲",
                "验收人": None,
                "检查时间": t("09:00"),
                "合同范围": ["部署"],
                "启动条件": [
                    {
                        "范围": "部署",
                        "复核人": "工程乙",
                        "状态": "已核实",
                        "复核时间": t("08:30"),
                        "凭证编号": "环境-01",
                    }
                ],
                "拟启动": t("10:00"),
                "最晚完成": t("12:00"),
                "计划": [
                    job("部署", 60, []),
                    job("网络", 45, []),
                    job("联调", 75, ["部署", "网络"]),
                ],
            },
            "execute": kickoff,
        },
        "service": {
            "title": "服务跨班交接",
            "summary": "分清客户等待和内部处理时间，为仍未关闭的投诉找下一位接手人。",
            "sample": {
                "检查时间": t("12:00"),
                "服务日历": "工作日",
                "时限分钟": 120,
                "合同允许等客户暂停": True,
                "存在投诉": True,
                "处理记录": [
                    step("08:30", "甲", "处理"),
                    step("09:30", "甲", "等客户"),
                    step("10:30", "乙", "等内部"),
                    step("11:00", "乙", "复验"),
                ],
                "备岗": "丙",
                "主管": "丁",
                "当前排班": {
                    "主责": shift(False),
                    "备岗": shift(False),
                    "主管": shift(True),
                },
            },
            "execute": service,
        },
        "capacity": {
            "title": "售前资源排班",
            "summary": "找出同一人员被重复占用的时段，为待接单任务匹配合适的空档。",
            "sample": {
                "检查时间": t("09:00"),
                "资源": [person("甲", ["部署"]), person("乙", ["部署", "演示"])],
                "已排": [
                    {
                        "编号": "工作一",
                        "成员": "甲",
                        "项目": "试点一",
                        "占用百分比": 70,
                        "开始": t("09:00"),
                        "结束": t("11:00"),
                    },
                    {
                        "编号": "工作二",
                        "成员": "甲",
                        "项目": "试点二",
                        "占用百分比": 50,
                        "开始": t("10:00"),
                        "结束": t("12:00"),
                    },
                ],
                "待接单": [
                    {
                        "编号": "工作三",
                        "项目": "试点三",
                        "技能": "演示",
                        "占用百分比": 100,
                        "分钟": 60,
                        "最早开始": t("09:00"),
                        "最晚结束": t("11:00"),
                        "回复截止": t("09:00"),
                        "升级给": "主管",
                    }
                ],
            },
            "execute": capacity,
        },
    }
