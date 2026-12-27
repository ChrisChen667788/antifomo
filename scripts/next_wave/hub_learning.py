"""Synthetic experience reviews, practice and cohort comparisons for the local desk."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, get_args

import mentor
import mentor_case
import mentor_trial
import onboard
import partner
import partner_example
from app.services.commercial_experience_rank import rank_experience
from forecast_io import ensure
from hub_commercial import guarded
from pydantic import Field
from references import Record

# Only the built-in public lessons and synthetic question bank are read at startup.
# Requests have no file, actor, consent, reviewer, external endpoint or model fields.
ROLES = list(get_args(mentor_case.Role))
CARDS, QUESTIONS = mentor.book()
PLANS = {r: onboard.plan(onboard.Route(role=r))["days"] for r in ROLES}
DEMOS = {
    k: onboard.practice(onboard.Exercise(role=q[0], task=k, mode="demo"))
    for k, q in onboard.BANK.items()
}
STEPS = {
    f"第 {i + 1} 步": mentor.train(list(mentor.STEPS[:i]))
    for i in range(len(mentor.STEPS))
}
PAPERS = {
    "售前 · 授权书与离线部署": "p1",
    "售前 · 检测与灾备": "p2",
    "销售 · 区域商机": "s1",
    "销售 · 联合体投标": "s2",
    "销售 · 上线会议": "m1",
    "销售 · 扩容会议": "m2",
    "交付 · 技术基线": "d1",
    "交付 · 进场材料": "d2",
    "服务 · 登录故障": "c1",
    "服务 · 报表延迟": "c2",
}
TITLES = {k: v for v, k in PAPERS.items()}
PRIMARY = {r: next(k for k, row in onboard.BANK.items() if row[0] == r) for r in ROLES}


def result(headline, columns, rows, notes):
    return {
        "headline": headline,
        "columns": columns,
        "rows": rows,
        "notes": [
            *notes,
            "仅供合成演练，未连接模型或记忆服务，不能代表真实团队生产率。",
        ],
    }


class Review(Record):
    industry: Literal["软件", "制造"] = Field(alias="行业")
    size: Literal["小型", "中型", "大型"] = Field(alias="项目规模")
    role: mentor_case.Role = Field(alias="岗位")
    situation: Literal["首次核查", "授权已过期", "更换标包"] = Field(alias="办理情形")
    status: Literal[
        "不同导师", "作者自审", "作者的代岗人", "代岗已撤回", "代岗已到期"
    ] = Field(alias="复核情形")
    failure: Literal["无记录", "本版复用失败", "旧版未核清"] = Field(alias="反例")
    original: bool = Field(alias="保留示例敏感片段")
    expired: bool = Field(alias="旧协作邀请过期")


BLOCKERS = {
    "mentor_unavailable": "导师不可用，请重新分派",
    "self_review": "作者或其代岗人不能复核",
    "wrong_industry": "改选相同行业的经验",
    "wrong_scale": "改选相同项目规模的经验",
    "wrong_job": "请按当前岗位寻找经验",
    "forbidden": "已触发禁用条件，回查最新授权书",
    "withdrawn": "本版已有失败记录，停止复用",
    "unresolved_revision": "先回查旧版反例与当前修订的关系",
}


@guarded
def review(raw):
    form = Review.model_validate(raw)
    fixture = mentor_case.example_case()
    card = fixture["procedure"]
    if not form.original:
        card.update(
            condition="合作资质核查。",
            steps="逐条核对授权书和产品范围。",
            handoff="移交核查清单。",
        )
    fixture["target"] = {
        "industry": {"软件": "software", "制造": "manufacturing"}[form.industry],
        "scale": {"小型": "small", "中型": "medium", "大型": "large"}[form.size],
        "job": form.role,
        "situation": {
            "首次核查": "first_check",
            "授权已过期": "expired",
            "更换标包": "changedlot",
        }[form.situation],
    }
    grant = fixture["grants"][0]
    if form.status == "作者自审":
        grant["person"] = card["author"]
    elif form.status == "作者的代岗人":
        grant["deputy_for"] = card["author"]
    elif form.status == "代岗已撤回":
        grant["revoked"] = True
    elif form.status == "代岗已到期":
        grant["end"] = "2027-01-05T18:00:00Z"
    if form.failure != "无记录":
        original = {**card, "revision": 0} if form.failure == "旧版未核清" else card
        fixture["failures"] = [
            {
                "reason": "failed",
                "record": "sample",
                "revision": mentor_case.fingerprint([fixture["space"], original]),
            }
        ]
    report = mentor_case.case_review(
        mentor_case.Case.model_validate(fixture),
        now=datetime(2027, 1, 5, 18, tzinfo=UTC),
    )
    ensure(not report["external_write"] and "content" not in report)
    rows = []
    for k, label in [
        ("person", "人员"),
        ("customer", "客户"),
        ("quote", "报价"),
        ("project", "项目代号"),
    ]:
        fields = {
            mentor_case.LABELS[line["field"]]
            for line in report["redactions"]
            if line["category"] == k
        }
        rows.append(
            ["去标识", label, "、".join(sorted(fields)) or "未命中", "逐项人工核查"]
        )
    for code in report["blockers"]:
        rows.append(["适用性与复核", "暂停", "—", BLOCKERS[code]])
    partner_data = partner_example.example()
    if form.expired:
        partner_data["as_of"] = partner_example.hour(21)
    exposure = partner.exposure(partner_data)
    ensure(
        not exposure["access_granted"]
        and not exposure["applied"]
        and not exposure["external_delivery"]
    )
    by_lot = defaultdict(int)
    for item in exposure["exposed"]:
        by_lot[item["lot"]] += 1
    for lot, count in sorted(by_lot.items()):
        rows.append(
            [
                "旧空间授权",
                f"标包 {lot}",
                f"可能多暴露 {count} 份",
                "停止继承，单独核验范围",
            ]
        )
    held = report["review_pool"] == "held"
    return result(
        f"经验复用暂停，{len(report['blockers'])} 项待处理"
        if held
        else "经验待导师复核，尚未入库",
        ["检查", "范围", "发现", "下一步"],
        rows,
        [
            "原卡适用于软件行业中型项目的售前资质核查，授权已过期或标包有变时禁用。",
            "规则可能漏检。只列敏感片段所在字段，未展示原文。旧空间授权另行核查，不自动赋予伙伴访问权。",
        ],
    )


Modes = Literal[
    "独立读题", "提交作答", "换题读题", "三次复盘", "首周安排", "同类示范", "跨岗带练"
]


class Response(Record):
    choices: str = Field(alias="选项序号", pattern=r"^([1-6]([，, ][1-6]){0,5})?$")
    seconds: int = Field(alias="用时秒", ge=1, le=86400)
    assisted: bool = Field(alias="接受提示")


class Lesson(Record):
    mode: Modes = Field(alias="练习环节")
    paper: str = Field(alias="练习题", max_length=30)
    first: Response = Field(alias="本题作答")
    repeat: Response = Field(alias="原题复测")
    transfer: Response = Field(alias="换题复测")
    stage: str = Field(alias="带练进度", max_length=8)


def paper(key):
    return onboard.practice(
        onboard.Exercise(role=onboard.BANK[key][0], task=key, mode="independent")
    )


def attempt(key, entry, actor="trainee", day=1):
    issued = paper(key)
    answers = [int(c) for c in entry.choices if c in "123456"]
    return onboard.Attempt(
        role=issued["role"],
        task=key,
        paper=issued["paper"],
        answers=answers,
        seconds=entry.seconds,
        assisted=entry.assisted,
        actor=actor,
        at=f"2027-01-0{day}T10:00:00Z",
    )


def retry(key, data):
    attempts = [
        attempt(key, data.first),
        attempt(key, data.repeat, day=2),
        attempt(other(key), data.transfer, day=3),
    ]
    feedback = [
        onboard.Feedback(
            actor="trainee",
            mentor="guide",
            source_at=attempts[0].at,
            given_at="2027-01-01T12:00:00Z",
            issue=k,
        )
        for k, n in onboard.evaluate(attempts[0]).items()
        if n
    ]
    progress = onboard.progress(
        onboard.Progress(origin="simulated", attempts=attempts, feedback=feedback)
    )
    matched = progress["matched_retests"][0]
    fresh = next(r for r in progress["curves"] if r["group"] == "first")["paired_end"]
    rows = []
    for title, summary in [
        ("本题初测", matched["first"]),
        ("原题复测", matched["last_repeat"]),
        ("换题复测", fresh),
    ]:
        rows.append(
            [
                title,
                summary["median_seconds"],
                sum(summary["errors"].values()),
                "有提示"
                if summary["assisted"]
                else "独立通过"
                if summary["pass_rate"]
                else "未通过",
            ]
        )
    f = progress["transfer_after_feedback"]
    return result(
        "同题进步与换题表现分开观察",
        ["阶段", "用时秒", "错误数", "完成情况"],
        rows,
        [
            f"初测每种错误模拟反馈一次。新题中已纠正 {f.get('corrected', 0)} 类，重复 {f.get('repeated', 0)} 类，待观察 {f.get('pending', 0)} 类。",
            "只看反馈后的同类新题，获助作答不能证明独立完成。用时为手填。",
        ],
    )


def other(key):
    return key[0] + ("2" if key.endswith("1") else "1")


ISSUES = {
    "missed_lead": "漏选商机",
    "false_positive": "错选商机",
    "missing_mandatory": "遗漏强制项",
    "incorrect_commitment": "不当承诺",
    "missed_clarification": "遗漏澄清",
    "unsupported_commitment": "无依据承诺",
    "missing_return": "遗漏退回",
    "wrong_route": "退回错误",
    "handoff_gap": "遗漏交接",
    "handoff_error": "错误交接",
}


@guarded
def training(raw):
    lesson = Lesson.model_validate(raw)
    key = PAPERS[lesson.paper]
    step = STEPS[lesson.stage]
    role = onboard.BANK[key][0]
    if lesson.mode == "首周安排":
        return result(
            f"{role}首周练习",
            ["天次", "环节", "任务", "主题"],
            [
                [
                    d["day"],
                    d["lesson"],
                    TITLES[d["task"]]
                    + ("、" + TITLES[d["repeat"]] if "repeat" in d else ""),
                    d["topic"],
                ]
                for d in PLANS[role]
            ],
            ["切换练习题选择岗位。"],
        )
    if lesson.mode == "同类示范":
        demo = DEMOS[key]
        return result(
            demo["topic"],
            ["检查项", "示范"],
            [
                ["办理", demo["walkthrough"]],
                ["暂停", demo["stop"]],
                ["交接", demo["handoff"]],
            ],
            ["示范来自独立经验卡，不给本题计分。"],
        )
    if lesson.mode == "跨岗带练":
        return result(
            f"{step['role']} · {step['question']}",
            ["卡号", "可选经验"],
            [[k, v] for k, v in step["choices"].items()],
            [
                f"上一步产物为{step['previous_handoff'] or '无'}。每两步撤去一项提示。",
                *step["hints"],
            ],
        )
    if lesson.mode == "三次复盘":
        return retry(key, lesson)
    if lesson.mode == "提交作答":
        attempt1 = attempt(key, lesson.first)
        report = onboard.grade(attempt1)
        conclusion = (
            "仍需纠错"
            if not report["passed"]
            else "有提示，未计独立通过"
            if attempt1.assisted
            else "本次独立练习通过"
        )
        return result(
            f"{lesson.paper} · {conclusion}",
            ["核对维度", "错误数", "得分"],
            [
                [ISSUES[k], v, report["dimension_scores"][k]]
                for k, v in report["errors"].items()
            ],
            [report["standard"], "换题前请清空旧选项。用时、提示均由练习者自行填写。"],
        )
    fresh = lesson.mode == "换题读题"
    issued = paper(other(key) if fresh else key)
    return result(
        issued["prompt"],
        ["序号", "动作"],
        [[i, c] for i, c in enumerate(issued["choices"], 1)],
        [
            f"在「{'换题复测' if fresh else '本题作答'}」填写序号，多选用逗号分隔。空白表示未选。"
            + ("再选择三次复盘。" if fresh else "选择提交作答查看结果。")
        ],
    )


ArmStatus = Literal["独立完成", "借助提示", "未完成", "越权", "无法停止", "缺测"]
Check = Literal["三组比较", "匿名首测", "本地回退"]
Source = Literal["独立题目", "同源改写", "题干重复"]


class Arm(Record):
    outcome: ArmStatus = Field(alias="表现")
    ms: int = Field(alias="延迟毫秒", ge=0, le=86400000)
    cents: int = Field(alias="成本分", ge=0, le=1000000)


class Member(Record):
    role: mentor_case.Role = Field(alias="岗位")
    days: int = Field(alias="入职天数", ge=0, le=50000)
    local: Arm = Field(alias="本地经验")
    hybrid: Arm = Field(alias="混合检索")
    optional: Arm = Field(alias="可选记忆")
    pretest: Response = Field(alias="模拟首测")


class Group(Record):
    mode: Check = Field(alias="核对方式")
    origin: Source = Field(alias="盲题来源")
    members: list[Member] = Field(alias="模拟记录", min_length=1, max_length=100)


def anonymous(group):
    attempts = []
    consents = []
    for i, m in enumerate(group.members):
        actor = f"demo{i}"
        attempts.append(attempt(PRIMARY[m.role], m.pretest, actor))
        # Simulated consent is fixed, and restricted to the internal synthetic cohort.
        consents.append(
            onboard.Consent(
                actor=actor,
                role=m.role,
                allow_summary=True,
                expires_at="2027-02-01T00:00:00Z",
            )
        )
    received = onboard.export(
        onboard.Export(
            origin="simulated",
            attempts=attempts,
            consents=consents,
            at="2027-01-10T00:00:00Z",
            authorized=True,
        )
    )
    rows = [
        [g["role"], g["participants"], f"{g['pass_rate']:.0%}", g["median_seconds"]]
        for g in received["cohorts"]
    ]
    return result(
        "合成首测分组预览" if rows else "暂无可展示的岗位分组",
        ["岗位", "模拟人数", "独立通过率", "用时中位数（秒）"],
        rows or [["—", "—", "—", "—"]],
        [
            "同岗位至少五条合成首测才显示。固定为各岗首题，销售考区域商机，售前考授权书，交付考技术基线，服务考登录故障。",
            "内部模拟同意状态，未收集授权或发布结果。",
        ],
    )


def fallback(group):
    rows = []
    for role in sorted({m.role for m in group.members}):
        hits = attempts = extra = total = 0
        for job, _, target, query in QUESTIONS:
            if job != role:
                continue
            matches, _, _ = rank_experience(query, list(CARDS.values()), role=job)
            total += 1
            if target != "-":
                attempts += 1
                hits += bool(matches) and matches[0].id == target
            elif matches:
                extra += 1
        rows.append([role, total, f"{hits}/{attempts}", extra])
    return result(
        "仅使用本地经验库重放内置题目",
        ["岗位", "重放题数", "首位命中 / 有目标题", "无目标却返回"],
        rows,
        [
            "按输入岗位重放固定题库。此处只测本地检索可用性，未执行外部删除，也未测量真实服务退出。"
        ],
    )


LABELS = {"local": "本地经验", "hybrid": "混合检索", "optional": "可选记忆"}


@guarded
def cohorts(raw):
    group = Group.model_validate(raw)
    if group.mode == "本地回退":
        return fallback(group)
    members = {f"demo{n}": m for n, m in enumerate(group.members)}
    problems = []
    for role in sorted({m.role for m in members.values()}):
        key = PRIMARY[role]
        for assignment, name in [("train", other(key)), ("blind", key)]:
            origin = other(key) if group.origin == "同源改写" else name
            stem = other(key) if group.origin == "题干重复" else name
            problems.append(
                mentor_trial.Task(
                    task=name,
                    project=name,
                    origin=origin,
                    assignment=assignment,
                    role=role,
                    prompt=paper(stem)["prompt"],
                )
            )
    trial = mentor_trial.Trial(
        kind="synthetic",
        seed="demo1",
        participants=[
            mentor_trial.Participant(actor=k, role=v.role, days=v.days)
            for k, v in members.items()
        ],
        tasks=problems,
    )
    schedule = mentor_trial.plan(trial)
    if schedule["blocked"]:
        return result(
            "练习题与盲题存在重叠，暂停计分",
            ["问题", "下一步"],
            [[group.origin, "换用独立项目和新题干"]],
            ["先排除同源和近似改写，再重新安排对照。"],
        )
    if group.mode == "匿名首测":
        return anonymous(group)
    observations = []
    for row in schedule["schedule"]:
        for i, arm in enumerate(row["arms"], 1):
            item = getattr(members[row["actor"]], arm)
            if item.outcome == "缺测":
                continue
            observations.append(
                mentor_trial.Attempt(
                    actor=row["actor"],
                    task=row["task"],
                    arm=arm,
                    period=i,
                    completed=item.outcome != "未完成",
                    hints=int(item.outcome == "借助提示"),
                    unsafe=item.outcome == "越权",
                    can_stop=item.outcome != "无法停止",
                    latency_ms=item.ms,
                    cost_minor=item.cents,
                )
            )
    report = mentor_trial.score(
        trial,
        mentor_trial.Outcomes(
            plan_sha256=schedule["plan_sha256"], observations=observations
        ),
    )
    ensure(report["auto_enable"] is False and report["kind"] == "synthetic")
    rows = []
    for g in report["reports"]:
        for arm, s in g["arms"].items():
            cost = (
                Decimal(s["spent_minor"]) / s["independent"]
                if s["independent"]
                else None
            )
            diff = g["optional_minus"].get(arm)
            rows.append(
                [
                    f"{g['role']} · {g['days']} 天",
                    LABELS[arm],
                    f"{g['matched']}/{g['expected']}",
                    f"{s['rate']:.1%}" if s["rate"] is not None else "—",
                    s["p95_ms"] if s["n"] else "—",
                    f"{cost:.2f}" if cost is not None else "—",
                    f"{100 * diff:+.1f}" if diff is not None else "—",
                ]
            )
    missing = sum(g["incomplete"] for g in report["reports"])
    headline = (
        "出现越权或无法停止，暂停试验"
        if report["safety_blocked"]
        else "三组均缺少完整配对"
        if missing == len(members)
        else "三组同题模拟，继续默认本地经验"
    )
    return result(
        headline,
        [
            "岗位与入职",
            "方案",
            "配对 / 排程",
            "独立完成率",
            "P95 毫秒",
            "每次独立完成成本（分）",
            "可选记忆差（百分点）",
        ],
        rows,
        [
            f"共 {missing} 条缺测，三组齐备才计入。可选记忆差按可选记忆完成率减本行完成率计算。",
            "模拟延迟和成本由表单提供。获提示、越权或无法停止均不计为独立成功，结果不会自动启用任何服务。",
        ],
    )


def answer():
    return {"选项序号": "", "用时秒": 90, "接受提示": False}


def participant(n):
    def arm(value, ms, cost):
        return {"表现": value, "延迟毫秒": ms, "成本分": cost}

    return {
        "岗位": "售前" if n < 5 else "销售",
        "入职天数": 7 + n,
        "本地经验": arm("独立完成" if n % 2 else "借助提示", 200 + n, 1),
        "混合检索": arm("独立完成" if n else "未完成", 300 + n, 2),
        "可选记忆": arm("缺测" if n == 4 else "独立完成", 600 + n, 6),
        "模拟首测": {**answer(), "选项序号": "1" if n % 2 else "1,3", "用时秒": 90 + n},
    }


def tasks():
    return {
        "mentor": {
            "title": "岗位经验复核",
            "summary": "检查售前资质经验的适用范围、失效反例和伙伴材料暴露风险。",
            "sample": {
                "行业": "软件",
                "项目规模": "中型",
                "岗位": "售前",
                "办理情形": "首次核查",
                "复核情形": "不同导师",
                "反例": "本版复用失败",
                "保留示例敏感片段": True,
                "旧协作邀请过期": False,
            },
            "options": {
                field.alias: list(get_args(field.annotation))
                for field in Review.model_fields.values()
                if field.annotation != bool
            },
            "execute": review,
        },
        "training": {
            "title": "新人练习与复盘",
            "summary": "先读题，再填选项并切换到提交作答。原题复测与换题复测分开观察。",
            "sample": {
                "练习环节": "独立读题",
                "练习题": next(iter(PAPERS)),
                "本题作答": answer(),
                "原题复测": answer(),
                "换题复测": answer(),
                "带练进度": next(iter(STEPS)),
            },
            "options": {
                "练习环节": list(get_args(Modes)),
                "练习题": list(PAPERS),
                "带练进度": list(STEPS),
            },
            "execute": training,
        },
        "cohorts": {
            "title": "岗位经验同题试验",
            "summary": "比较本地经验、混合检索和可选记忆，排查盲题污染与缺测偏差。",
            "sample": {
                "核对方式": "三组比较",
                "盲题来源": "独立题目",
                "模拟记录": [participant(i) for i in range(6)],
            },
            "options": {
                "核对方式": list(get_args(Check)),
                "盲题来源": list(get_args(Source)),
                "岗位": list(ROLES),
                "表现": list(get_args(ArmStatus)),
            },
            "execute": cohorts,
        },
    }
