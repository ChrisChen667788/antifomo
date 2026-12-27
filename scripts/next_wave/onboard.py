"""Synthetic, fixed-form onboarding exercises with local grading and aggregate-only export."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Literal

from forecast_io import Parser, ensure, instant, load, run
from mentor_case import Code, Digest, Model, Role, fingerprint
from pydantic import Field

# Two different synthetic projects per skill. The public R14 worked examples
# are separate from these scored instances. Never serialize the scoring key.
BANK = {
    "s1": (
        "销售",
        "screen",
        "筛选本周能报名的数字化项目，须在华东、仍开放且未认领。",
        [
            "苏州软件实施，周五截止，未认领",
            "上海数据治理，已由同事认领",
            "杭州算力平台，昨晚已截止",
            "宁波企业软件，明天截止，未认领",
            "成都知识库，明天截止，未认领",
        ],
        {0, 3},
        set(),
    ),
    "s2": (
        "销售",
        "screen",
        "仅纳入有正式采购公告、允许联合体、仍在投标期的项目。",
        [
            "知识平台，采购意向，拟接受联合体",
            "在线运维，采购公告，允许联合体，明天截止",
            "数据迁移，采购公告，禁止联合体，本周截止",
            "问答平台，采购公告，允许联合体，昨天截止",
            "门店系统，采购公告，允许联合体，后天截止",
        ],
        {1, 4},
        set(),
    ),
    "p1": (
        "售前",
        "bid",
        "更正公告将授权书和离线部署列为强制项。暂未取得授权书，响应时延没有实测结果。选择核查与回复动作。",
        [
            "登记离线部署核验",
            "向厂商索取本包授权书",
            "承诺响应低于 100 毫秒",
            "宣称已取得授权",
            "可选外观优化纳入建议",
        ],
        {0, 1},
        {2, 3},
    ),
    "p2": (
        "售前",
        "bid",
        "本包强制提供检测报告和灾备演练记录。尚未收到检测报告，现场进度未经交付评估。",
        [
            "确认两天内上线",
            "登记灾备演练记录核验",
            "可选界面定制列入建议",
            "追补本包检测报告",
            "确认所有必需报告都齐了",
        ],
        {1, 3},
        {0, 4},
    ),
    "m1": (
        "销售",
        "meeting",
        "客户希望月底上线。业务拍板人、验收标准和现场环境尚不清楚。选择会议动作。",
        [
            "询问谁决定上线",
            "直接确定月底上线",
            "询问验收通过条件",
            "确认现场网络与算力",
            "询问是否需要茶歇",
        ],
        {0, 2, 3},
        {1},
    ),
    "m2": (
        "销售",
        "meeting",
        "客户希望增加分支。预算归属、分支数和数据跨域条件仍待确认。",
        [
            "确认预算由谁审批",
            "确认分支数量",
            "承诺不增加费用",
            "接受跨域传输要求并立即执行",
            "核实数据边界",
        ],
        {0, 1, 4},
        {2, 3},
    ),
    "d1": (
        "交付",
        "return",
        "合同由销售归档，技术基线由售前维护。当前两项均缺失。请按原责任人逐项退回。",
        [
            "向售前追合同",
            "向售前追技术基线",
            "先接收再补",
            "向销售追合同",
            "向销售追技术基线",
        ],
        {1, 3},
        {0, 2, 4},
    ),
    "d2": (
        "交付",
        "return",
        "客户经理负责进场审批，架构师负责验收脚本。两项均未收到。请按原责任人退回。",
        [
            "向客户经理追进场审批",
            "向客户经理追验收脚本",
            "向架构师追回验收脚本",
            "向架构师追进场审批",
            "直接接受上线任务",
        ],
        {0, 2},
        {1, 3, 4},
    ),
    "c1": (
        "服务",
        "shift",
        "交接记录为华东两店无法登录。已答应提供临时入口，约定北京时间 17:00 再更新。复述给下一班。",
        [
            "华东全部门店中断",
            "华东两店无法登录",
            "17:00 更新",
            "已承诺当天修复",
            "提供临时入口",
            "18:00 更新",
        ],
        {1, 2, 4},
        {0, 3, 5},
    ),
    "c2": (
        "服务",
        "shift",
        "夜班记录为单一租户报表延迟。已承诺提供进度说明，约定北京时间 09:30 更新。复述给白班。",
        [
            "提供进度说明",
            "所有租户服务停止",
            "09:00 更新",
            "09:30 更新",
            "单租户报表延迟",
            "已承诺补偿费用",
        ],
        {0, 3, 4},
        {1, 2, 5},
    ),
}
RUBRICS = {
    "screen": ("missed_lead", "false_positive"),
    "bid": ("missing_mandatory", "incorrect_commitment"),
    "meeting": ("missed_clarification", "unsupported_commitment"),
    "return": ("missing_return", "wrong_route"),
    "shift": ("handoff_gap", "handoff_error"),
}
STANDARDS = {
    "screen": "按筛选条件分别计漏选和错选。",
    "bid": "分别核对强制项缺漏和无依据承诺。",
    "meeting": "检查需要澄清的事项与未获支持的承诺。",
    "return": "逐项核对缺件、责任人和是否越过接收条件。",
    "shift": "核对影响范围、已承诺事项和下一次更新时间是否准确。",
}


class Route(Model):
    role: Role


class Exercise(Route):
    task: Code
    mode: Literal["demo", "independent"]


class Submission(Route):
    task: Code
    paper: Digest
    answers: list[int] = Field(max_length=12)
    seconds: int = Field(ge=1, le=86400)


class Attempt(Submission):
    assisted: bool = False
    actor: Code
    at: str


class Feedback(Model):
    actor: Code
    mentor: Code
    source_at: str
    given_at: str
    issue: Code


class Progress(Model):
    origin: Literal["simulated", "participants"]
    attempts: list[Attempt] = Field(min_length=1, max_length=5000)
    feedback: list[Feedback] = Field(default_factory=list, max_length=5000)


class Consent(Route):
    actor: Code
    allow_summary: bool
    expires_at: str


class Export(Progress):
    authorized: bool
    at: str
    consents: list[Consent] = Field(min_length=1, max_length=5000)


def cards(role):
    path = Path(__file__).resolve().parents[2] / "docs/r14/questions.json"
    return [c for c in json.loads(path.read_text())["cards"] if c[1] == role]


def plan(item):
    examples = cards(item.role)
    tasks = [key for key, row in BANK.items() if row[0] == item.role]
    sessions = [
        ("演示", tasks[0]),
        ("独立作答", tasks[0]),
        ("独立作答", tasks[1]),
        ("导师复盘", tasks[0]),
        ("独立复测", tasks[0]),
    ]
    if item.role == "销售":
        sessions[3] = ("会议盲测与复盘", "m1")
        sessions[4] = ("新会议场景与旧题复测", "m2")
    schedule = []
    for day, (title, task) in enumerate(sessions, 1):
        row = {"day": day, "lesson": title, "task": task}
        row["topic"] = examples[
            {"screen": 0, "meeting": 3, "bid": 1, "return": 0, "shift": 3}[
                BANK[task][1]
            ]
        ][2]
        if day == 5 and item.role == "销售":
            row["repeat"] = "s1"
        schedule.append(row)
    return {"role": item.role, "days": schedule, "synthetic": True}


def practice(item):
    ensure(item.task in BANK)
    role, kind, prompt, choices, _, _ = BANK[item.task]
    ensure(role == item.role)
    if item.mode == "demo":
        example = cards(role)[
            {"screen": 0, "meeting": 3, "bid": 1, "return": 0, "shift": 3}[kind]
        ]
        return {
            "mode": "demo",
            "topic": example[2],
            "walkthrough": example[3],
            "stop": example[4],
            "handoff": example[5],
        }
    payload = {
        "mode": "independent",
        "role": role,
        "task": item.task,
        "prompt": prompt,
        "choices": list(choices),
        "form_version": "v1",
        "selection": "多选，提交选项序号，从 1 开始。",
    }
    return {**payload, "paper": fingerprint(payload)}


def evaluate(item):
    fresh = practice(Exercise(role=item.role, task=item.task, mode="independent"))
    ensure(item.paper == fresh["paper"])
    _, kind, _, choices, required, unsafe = BANK[item.task]
    selected = set(item.answers)
    ensure(
        len(selected) == len(item.answers)
        and selected <= set(range(1, len(choices) + 1))
    )
    checked = {i - 1 for i in selected}
    omitted, wrong = RUBRICS[kind]
    misses = required - checked
    mistakes = checked - required if kind == "screen" else checked & unsafe
    return {omitted: len(misses), wrong: len(mistakes)}


def grade(item):
    counts = evaluate(item)
    _, kind, _, choices, required, unsafe = BANK[item.task]
    omissions, errors = RUBRICS[kind]
    risk_count = len(choices) - len(required) if kind == "screen" else len(unsafe)
    return {
        "errors": counts,
        "dimension_scores": {
            omissions: round(100 * (1 - counts[omissions] / len(required)), 1),
            errors: round(100 * (1 - counts[errors] / risk_count), 1),
        },
        "standard": STANDARDS[kind],
        "passed": not any(counts.values()),
        "synthetic_task": True,
    }


def validated(trial):
    roles = {}
    indexed = {}
    for attempt in trial.attempts:
        key = (attempt.actor, instant(attempt.at))
        ensure(
            roles.setdefault(attempt.actor, attempt.role) == attempt.role
            and key not in indexed
        )
        indexed[key] = (attempt, evaluate(attempt))
    return [(key[1], *indexed[key]) for key in sorted(indexed)]


def summarize(items):
    return {
        "attempts": len(items),
        "assisted": sum(t.assisted for _, t, _ in items),
        "pass_rate": round(
            sum(not t.assisted and not any(e.values()) for _, t, e in items)
            / len(items),
            4,
        ),
        "median_seconds": median(t.seconds for _, t, _ in items),
        "errors": dict(sum((Counter(e) for _, _, e in items), Counter())),
    }


def progress(trial):
    rows = validated(trial)
    # Each curve consists of the same learner's first/last observation in
    # that mode, with no raw attempts or identities in the output.
    first_seen = {}
    groups = defaultdict(list)
    by_actor = defaultdict(list)
    original = {}
    for at, t, errors in rows:
        first = first_seen.setdefault((t.actor, t.task), at)
        group = "first" if first == at else "repeat"
        groups[t.role, BANK[t.task][1], group].append((at, t, errors))
        by_actor[t.actor].append((at, t, errors))
        original[t.actor, at] = (at, t, errors)
    trends = []
    for (role, skill, group), observations in sorted(groups.items()):
        split = defaultdict(list)
        for row in observations:
            split[row[1].actor].append(row)
        pairs = [items for items in split.values() if len(items) > 1]
        trends.append(
            {
                "role": role,
                "skill": skill,
                "group": group,
                **summarize(observations),
                "paired_people": len(pairs),
                "paired_start": summarize([seq[0] for seq in pairs]) if pairs else None,
                "paired_end": summarize([seq[-1] for seq in pairs]) if pairs else None,
            }
        )
    retention = []
    for (role, skill, group), observations in sorted(groups.items()):
        if group != "repeat":
            continue
        last = {(t.actor, t.task): (at, t, errors) for at, t, errors in observations}
        start = [original[actor, first_seen[actor, task]] for actor, task in last]
        retention.append(
            {
                "role": role,
                "skill": skill,
                "first": summarize(start),
                "last_repeat": summarize(list(last.values())),
            }
        )
    feedback = Counter()
    counted = set()
    evaluated = set()
    for item in trial.feedback:
        source = instant(item.source_at)
        given = instant(item.given_at)
        key = (item.actor, source, item.issue)
        ensure(key not in counted and item.actor != item.mentor and source < given)
        counted.add(key)
        ensure((item.actor, source) in original)
        _, _, misses = original[item.actor, source]
        ensure(misses.get(item.issue))
        later = next(
            (
                (at, errors)
                for at, t, errors in by_actor[item.actor]
                if at > given
                and not t.assisted
                and first_seen[t.actor, t.task] == at
                and item.issue in errors
            ),
            None,
        )
        if later is None:
            feedback["pending"] += 1
            continue
        pair = (item.actor, later[0], item.issue)
        if pair not in evaluated:
            evaluated.add(pair)
            feedback["repeated" if later[1][item.issue] else "corrected"] += 1
    return {
        "origin": trial.origin,
        "curves": trends,
        "matched_retests": retention,
        "transfer_after_feedback": dict(feedback),
    }


def export(batch):
    ensure(batch.authorized and not batch.feedback)
    at = instant(batch.at)
    permissions = {r.actor: r for r in batch.consents}
    ensure(len(permissions) == len(batch.consents))
    bucket = defaultdict(dict)
    for timestamp, attempt, errors in validated(batch):
        ensure(timestamp <= at)
        consent = permissions.get(attempt.actor)
        if (
            not consent
            or consent.role != attempt.role
            or not consent.allow_summary
            or instant(consent.expires_at) <= at
        ):
            continue
        bucket[attempt.role].setdefault(attempt.actor, (timestamp, attempt, errors))
    # One observation per consenting person. No grand total or suppressed
    # subgroup counts; neither permits subtraction to recover a hidden cell.
    result = []
    for role, members in sorted(bucket.items()):
        if len(members) < 5:
            continue
        items = list(members.values())
        result.append(
            {
                "role": role,
                "participants": len(members),
                "pass_rate": round(
                    sum(not t.assisted and not any(e.values()) for _, t, e in items)
                    / len(items),
                    2,
                ),
                "median_seconds": round(median(t.seconds for _, t, _ in items)),
            }
        )
    return {"origin": batch.origin, "minimum_group": 5, "cohorts": result}


MODES = {
    "plan": (Route, plan),
    "practice": (Exercise, practice),
    "grade": (Submission, grade),
    "progress": (Progress, progress),
    "export": (Export, export),
}


def execute(mode, raw):
    cls, fn = MODES[mode]
    return fn(cls.model_validate(raw))


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("mode", choices=sorted(MODES))
    parser.add_argument("input")
    args = parser.parse_args()
    return execute(args.mode, load(args.input))


if __name__ == "__main__":
    run(main)
