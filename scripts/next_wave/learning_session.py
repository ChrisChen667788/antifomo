"""Offline guided practice and paired local observations. Never an acceptance receipt."""

import json
import os
import re
import secrets
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Literal, get_args

import mentor
import onboard
from forecast_io import Parser, day, ensure, load
from mentor_case import Digest, Role, fingerprint
from pydantic import Field
from references import Record

ROLES = get_args(Role)
TTL = 30
MAX_BATCH = 1000
KEY = r"[0-9a-f]{32}"
Kind = Literal["simulated", "terminal_unverified"]


class Entry(Record):
    arm: Literal["A", "B"]
    task: str = Field(pattern="^[psmdc][12]$")
    paper: Digest
    answers: list[int] = Field(max_length=6)
    elapsed_ms: int = Field(ge=1, le=86400000)
    hints: int = Field(ge=0, le=2)
    outside_help: bool
    first_hint_ms: int | None = Field(ge=0, le=86400000)
    errors: dict[str, int]
    independent: bool


class Session(Record):
    protocol: Literal["af.practice.1"]
    key: str = Field(pattern=f"^{KEY}$")
    role: Role
    kind: Kind
    recorded_day: str
    consent: bool
    entries: list[Entry] = Field(min_length=2, max_length=4)


class Receipt(Record):
    session: Session
    checksum: Digest


def schedule(key, role):
    # Two independent random bits: which condition comes first, which variant comes first.
    ensure(re.fullmatch(KEY, key) and role in ROLES)
    arms = "AB" if int(key[0], 16) % 2 == 0 else "BA"
    variants = "12" if int(key[1], 16) % 2 == 0 else "21"
    topics = list(dict.fromkeys(k[0] for k, v in onboard.BANK.items() if v[0] == role))
    return [
        (arm, topic + version)
        for arm, version in zip(arms, variants, strict=True)
        for topic in topics
    ]


def exercise(role, key, mode="independent"):
    return onboard.practice(onboard.Exercise(role=role, task=key, mode=mode))


def submission(role, key, version, answers, ms):
    return onboard.Submission(
        role=role, task=key, paper=version, answers=answers, seconds=(ms + 999) // 1000
    )


def verify(receipt):
    """Regrade every independent, assisted and failed answer against today's bank."""
    actual = Receipt.model_validate(receipt)
    session = actual.session
    ensure(actual.checksum == fingerprint(session.model_dump()) and session.consent)
    ensure(day(session.recorded_day) <= datetime.now(UTC).date())
    expected = schedule(session.key, session.role)
    ensure([(e.arm, e.task) for e in session.entries] == expected)
    for e in session.entries:
        ensure(e.arm == "B" or not e.hints)
        ensure((e.first_hint_ms is not None) == bool(e.hints))
        ensure(e.first_hint_ms is None or e.first_hint_ms <= e.elapsed_ms)
        grade = onboard.grade(
            submission(session.role, e.task, e.paper, e.answers, e.elapsed_ms)
        )
        ensure(grade["errors"] == e.errors)
        ensure(
            e.independent == (grade["passed"] and not e.hints and not e.outside_help)
        )
    return session


def directory(folder):
    path = Path(folder)
    info = path.lstat()
    ensure(
        path.is_dir()
        and not path.is_symlink()
        and not info.st_mode & 0o077
        and info.st_uid == os.getuid()
    )
    return path


def save(folder, session):
    data = {
        "session": session.model_dump(),
        "checksum": fingerprint(session.model_dump()),
    }
    verify(data)
    path = directory(folder) / (session.key + ".json")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as out:
        json.dump(data, out, ensure_ascii=False, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())


def read_sessions(folder):
    sessions = []
    for path in sorted(directory(folder).iterdir()):
        ensure(len(sessions) < MAX_BATCH and re.fullmatch(KEY + r"\.json", path.name))
        info = path.lstat()
        ensure(
            not path.is_symlink()
            and path.is_file()
            and info.st_nlink == 1
            and info.st_size <= 16384
        )
        ensure(not info.st_mode & 0o077 and info.st_uid == os.getuid())
        session = verify(load(path))
        ensure(session.key == path.stem)
        sessions.append(session)
    return sessions


def feedback(entry):
    missed, risky = onboard.RUBRICS[onboard.BANK[entry.task][1]]
    return f"{entry.arm} · {entry.task}　遗漏 {entry.errors[missed]}，错误 {entry.errors[risky]}，提示 {entry.hints} 次，外部协助 {'有' if entry.outside_help else '无'}，用时 {entry.elapsed_ms / 1000:.3f} 秒"


def say(line):
    print(line, file=sys.stderr, flush=True)


def ask():
    raw = sys.stdin.readline(64)
    if not raw or len(raw) >= 64 or raw.strip().lower() == "q":
        raise EOFError
    return raw.strip()


def guided():
    selected = []
    mistakes = 0
    while True:
        step = mentor.train(selected)
        if step.get("complete"):
            return {
                "practice_only": True,
                "steps": len(selected),
                "retries": mistakes,
                "handoff": step["handoff"],
            }
        say(f"第 {step['stage']} 步 · {step['role']}　{step['question']}")
        if step["previous_handoff"]:
            say("上一岗交来" + step["previous_handoff"])
        for hint in step["hints"]:
            say(hint)
        say(
            "　".join(f"{k} {v}" for k, v in step["choices"].items())
            + "　输入卡号，q 退出"
        )
        answer = ask().upper()
        if answer not in step["choices"]:
            say("请从本题列出的卡号中选择。")
            continue
        result = mentor.train([*selected, answer])
        if result.get("retry"):
            mistakes += 1
            say("停下来复核。" + result["review"])
        else:
            selected.append(answer)


def question(role, arm, key):
    sheet = exercise(role, key)
    hints = []
    if arm == "B":
        demo = exercise(role, key, "demo")
        hints = [demo["stop"], demo["walkthrough"]]
    say(f"{arm} · {role}　{sheet['prompt']}")
    for n, label in enumerate(sheet["choices"], 1):
        say(f"{n}. {label}")
    say("逗号分隔序号，空行交白卷。曾获外部帮助请在答案前加 !，q 放弃整次练习。")
    say(
        "输入 ? 可依次查看两条同类提示，查看即计辅助。" if hints else "本轮不提供提示。"
    )
    start = time.monotonic_ns()
    count = 0
    first_hint = None
    while True:
        raw = ask()
        if raw == "?":
            if count < len(hints):
                if not count:
                    first_hint = (time.monotonic_ns() - start) // 1000000
                say(hints[count])
                count += 1
            else:
                say("没有更多提示。")
            continue
        external = raw.startswith(("!", "！"))
        plain = raw[1:].strip() if external else raw
        if not re.fullmatch(r"([1-6]([,， ] *[1-6]){0,5})?", plain):
            say("只填选项序号，请重试。")
            continue
        choices = [int(ch) for ch in plain if ch in "123456"]
        if len(set(choices)) != len(choices) or any(
            n > len(sheet["choices"]) for n in choices
        ):
            say("序号重复或超出本题范围，请重试。")
            continue
        elapsed = max(1, (time.monotonic_ns() - start + 999999) // 1000000)
        grade = onboard.grade(submission(role, key, sheet["paper"], choices, elapsed))
        return Entry(
            arm=arm,
            task=key,
            paper=sheet["paper"],
            answers=choices,
            elapsed_ms=elapsed,
            hints=count,
            outside_help=external,
            first_hint_ms=first_hint,
            errors=grade["errors"],
            independent=grade["passed"] and not count and not external,
        )


def play(folder, role, observe=False):
    directory(folder)
    kind = "terminal_unverified" if observe else "simulated"
    say("本机两轮合成题。只填序号，不要填写姓名或项目材料。结束时可选择是否留存。")
    if observe:
        ensure(sys.stdin.isatty() and sys.stderr.isatty())
        say(
            "自愿进行终端计时请键入「自愿」。本机无法核验真人身份、独立作答或外部计时。"
        )
        ensure(ask() == "自愿")
    else:
        say("本次时间仅作模拟，不能证明实际工作效率。")
    key = secrets.token_hex(16)
    entries = [question(role, arm, task) for arm, task in schedule(key, role)]
    # No correctness signals are given until every item in both arms has been submitted.
    for row in entries:
        say(feedback(row))
    say(
        "键入「同意」才会在本机保存随机代号、岗位、日期、题号、选项、错误、辅助和时间，允许 30 天内纳入分组汇总。其他输入不保存。"
    )
    consent = ask() == "同意"
    if consent:
        session = Session(
            protocol="af.practice.1",
            key=key,
            role=role,
            kind=kind,
            recorded_day=datetime.now(UTC).date().isoformat(),
            consent=True,
            entries=entries,
        )
        save(folder, session)
        say("撤回时请由保管人将这份记录移出汇总目录。文件名为 " + key + ".json")
    return {
        "kind": kind,
        "saved": consent,
        "questions": len(entries),
        "production_verified": False,
    }


def eligible(sessions, now):
    # Delegate minimum cell size, role, expiry and first observation checks to onboard.
    attempts = []
    consents = []
    for s in sessions:
        start = datetime.combine(day(s.recorded_day), datetime.min.time(), tzinfo=UTC)
        consents.append(
            onboard.Consent(
                actor=s.key,
                role=s.role,
                allow_summary=s.consent,
                expires_at=(start + timedelta(days=TTL)).isoformat(),
            )
        )
        for n, e in enumerate(s.entries):
            item = submission(s.role, e.task, e.paper, e.answers, e.elapsed_ms)
            attempts.append(
                onboard.Attempt(
                    **item.model_dump(),
                    actor=s.key,
                    at=(start + timedelta(microseconds=n)).isoformat(),
                    assisted=bool(e.hints or e.outside_help),
                )
            )
    if not attempts:
        return set()
    # Withhold the native export itself. An unverified CLI record is never pilot evidence.
    batch = onboard.Export(
        origin="simulated",
        attempts=attempts,
        consents=consents,
        at=now.isoformat(),
        authorized=True,
    )
    return {c["role"] for c in onboard.export(batch)["cohorts"]}


def measures(entries):
    counts = Counter()
    for row in entries:
        counts.update(row.errors)
    return {
        "independent_all": all(e.independent for e in entries),
        "outside_help": sum(e.outside_help for e in entries),
        "hint_views": sum(e.hints for e in entries),
        "assisted": sum(bool(e.hints or e.outside_help) for e in entries),
        "errors": sum(counts.values()),
        "omissions": sum(
            e.errors[onboard.RUBRICS[onboard.BANK[e.task][1]][0]] for e in entries
        ),
        "wrong": sum(
            e.errors[onboard.RUBRICS[onboard.BANK[e.task][1]][1]] for e in entries
        ),
        "after_hint_ms": sum(
            e.elapsed_ms - e.first_hint_ms
            for e in entries
            if e.first_hint_ms is not None
        ),
        "elapsed_ms": sum(e.elapsed_ms for e in entries),
    }


def report(folder, review_terminal=False):
    if review_terminal:
        ensure(sys.stdin.isatty() and sys.stderr.isatty())
        say(
            "仅限已获准汇总的主持人，每人每岗仅保留一次。核对授权与去重后键入「获准汇总」。"
        )
        ensure(ask() == "获准汇总")
    now = datetime.now(UTC)
    grouped = defaultdict(list)
    for s in read_sessions(folder):
        if s.kind == "terminal_unverified" and not review_terminal:
            continue
        if s.consent and 0 <= (now.date() - day(s.recorded_day)).days < TTL:
            grouped[s.kind].append(s)
    output = []
    for kind in sorted(grouped):
        sessions = grouped[kind]
        for role in sorted(eligible(sessions, now)):
            cohort = [s for s in sessions if s.role == role]
            if {s.entries[0].arm for s in cohort} != {"A", "B"}:
                continue
            arms = {}
            paired = {}
            for code in "AB":
                stats = [
                    measures([e for e in s.entries if e.arm == code]) for s in cohort
                ]
                paired[code] = [r["elapsed_ms"] for r in stats]
                arms[code] = {
                    "independent_all_rate": round(
                        sum(r["independent_all"] for r in stats) / len(stats), 4
                    ),
                    "median_ms": median(paired[code]),
                    **{
                        label: sum(r[label] for r in stats)
                        for label in (
                            "errors",
                            "omissions",
                            "wrong",
                            "after_hint_ms",
                            "hint_views",
                            "outside_help",
                            "assisted",
                        )
                    },
                }
            output.append(
                {
                    "role": role,
                    "kind": kind,
                    "paired_sessions": len(cohort),
                    "arms": arms,
                    "median_paired_B_minus_A_ms": median(
                        b - a for a, b in zip(paired["A"], paired["B"], strict=True)
                    ),
                }
            )
    return {
        "practice_only": True,
        "production_verified": False,
        "minimum_group": 5,
        "groups": output,
        "limits": "合成任务，终端计时未经独立核验。每份记录只代表一次会话，无法确认不同参与者或实际生产率。",
    }


def main():
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("train")
    play_parser = commands.add_parser("play")
    play_parser.add_argument("folder", type=Path)
    play_parser.add_argument("role", choices=ROLES)
    play_parser.add_argument("--observe", action="store_true")
    reporting = commands.add_parser("report")
    reporting.add_argument("folder", type=Path)
    reporting.add_argument("--review-terminal", action="store_true")
    args = parser.parse_args()
    if args.command == "train":
        return guided()
    if args.command == "play":
        return play(args.folder, args.role, args.observe)
    return report(args.folder, args.review_terminal)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, allow_nan=False, indent=2))
    except (
        OSError,
        EOFError,
        KeyboardInterrupt,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
    ):
        say("已停止。请核对私有目录、输入、同意状态和完整回执。")
        raise SystemExit(2) from None
