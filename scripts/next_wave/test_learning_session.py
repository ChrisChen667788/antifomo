import io
import json
import socket
import sys
from datetime import UTC, datetime, timedelta

import learning_session as trial
import onboard
import pytest
import readiness
from pydantic import ValidationError


@pytest.fixture
def folder(tmp_path):
    tmp_path.chmod(0o700)
    return tmp_path


class Terminal(io.StringIO):
    def isatty(self):
        return True


def keyboard(monkeypatch, lines, interactive=False):
    monkeypatch.setattr(
        sys,
        "stdin",
        (Terminal if interactive else io.StringIO)("\n".join(lines) + "\n"),
    )
    monkeypatch.setattr(sys, "stderr", Terminal())


def record(folder, monkeypatch, n=0, role="售前", observed=False, wrong=False):
    token = f"{n % 2}{(n // 2) % 2}{n:030x}"
    monkeypatch.setattr(trial.secrets, "token_hex", lambda _: token)
    lines = ["自愿"] if observed else []
    clock = []
    for arm, task in trial.schedule(token, role):
        choices = onboard.BANK[task][4]
        answer = ",".join(str(x + 1) for x in sorted(choices))
        if arm == "B":
            lines.append("?")
            clock.extend([0, 500000000, 2500000000])
        else:
            clock.extend([0, 1000000000])
        lines.append("" if wrong and arm == "A" else answer)
    keyboard(monkeypatch, lines + ["同意"], interactive=observed)
    with monkeypatch.context() as sub:
        sub.setattr(
            trial, "time", type("Clock", (), {"monotonic_ns": iter(clock).__next__})
        )
        result = trial.play(folder, role, observe=observed)
    assert result["saved"] and not result["production_verified"]
    return folder / (token + ".json")


@pytest.mark.parametrize("role", trial.ROLES)
def test_paired_terminal_flow_different_tasks_with_identical_skills(
    folder, monkeypatch, role
):
    monkeypatch.setattr(socket, "socket", lambda *_: pytest.fail("network"))
    path = record(folder, monkeypatch, role=role)
    assert path.stat().st_mode & 0o777 == 0o600
    session = trial.read_sessions(folder)[0]
    a = [e for e in session.entries if e.arm == "A"]
    b = [e for e in session.entries if e.arm == "B"]
    assert [e.task[0] for e in a] == [e.task[0] for e in b]
    assert len({e.task for e in session.entries}) == len(session.entries)
    assert all(e.independent and e.elapsed_ms == 1000 for e in a)
    assert all(not e.independent and e.hints == 1 and e.first_hint_ms == 500 for e in b)
    assert trial.report(folder)["groups"] == []


def test_guided_retry_and_previous_handoff(monkeypatch):
    keyboard(monkeypatch, ["S2", "S1", "S3", "P1", "P3", "D1", "C3"])
    result = trial.guided()
    assert result["steps"] == 6 and result["retries"] == 1
    assert (
        "停下来复核" in sys.stderr.getvalue() and "上一岗交来" in sys.stderr.getvalue()
    )


def test_self_reported_help_and_invalid_answers_do_not_leak(monkeypatch):
    keyboard(monkeypatch, ["?", "1,1", "6", "secret-marker", "！1，2"])
    entry = trial.question("售前", "A", "p1")
    assert not entry.independent and entry.outside_help and entry.hints == 0
    assert "secret" not in sys.stderr.getvalue() + str(entry)


def test_small_cells_crossovers_expiry_and_no_readiness_claim(folder, monkeypatch):
    for n in range(4):
        record(folder, monkeypatch, n)
    record(folder, monkeypatch, 12, "销售")
    assert trial.report(folder)["groups"] == []
    path = record(folder, monkeypatch, 4, wrong=True)
    report = trial.report(folder)
    assert len(report["groups"]) == 1 and "销售" not in str(report)
    row = report["groups"][0]
    assert row["paired_sessions"] == 5 and row["median_paired_B_minus_A_ms"] == 1500
    assert row["arms"]["B"]["after_hint_ms"] == 10000
    assert row["arms"]["A"]["independent_all_rate"] == 0.8
    assert row["arms"]["A"]["omissions"] == 2
    assert row["arms"]["B"]["independent_all_rate"] == 0
    assert not any(
        word in str(report) for word in [path.stem, "answers", "paper", "participants"]
    )
    with pytest.raises(ValidationError):
        readiness.Trial.model_validate(report)
    data = json.loads(path.read_text())
    data["session"]["recorded_day"] = (
        datetime.now(UTC).date() - timedelta(days=30)
    ).isoformat()
    data["checksum"] = trial.fingerprint(data["session"])
    path.write_text(json.dumps(data))
    assert not trial.report(folder)["groups"]


def test_order_imbalance_and_separate_unverified_terminal_observations(
    folder, monkeypatch
):
    for n in range(5):
        record(folder, monkeypatch, 2 * n)
        record(folder, monkeypatch, n + 20, observed=True)
    assert trial.report(folder)["groups"] == []
    keyboard(monkeypatch, ["获准汇总"])
    with pytest.raises(ValueError):
        trial.report(folder, True)
    keyboard(monkeypatch, ["获准汇总"], True)
    reports = trial.report(folder, True)["groups"]
    assert len(reports) == 1 and reports[0]["kind"] == "terminal_unverified"


@pytest.mark.parametrize(
    "change",
    [
        "drop",
        "days",
        "assistance",
        "wrong",
        "origin",
        "time",
        "paper",
        "arm",
        "id",
        "withdraw",
        "checksum",
    ],
)
def test_tampering_rejected_even_after_recalculating_checksum(
    folder, monkeypatch, change
):
    path = record(folder, monkeypatch)
    raw = json.loads(path.read_text())
    body = raw["session"]
    first = body["entries"][0]
    if change == "drop":
        body["entries"].pop()
    elif change == "days":
        body["recorded_day"] = "9999-01-01"
    elif change == "assistance":
        first["hints"] = 1
    elif change == "wrong":
        first["answers"] = []
    elif change == "origin":
        body["kind"] = "participants"
    elif change == "time":
        first["elapsed_ms"] = True
    elif change == "paper":
        first["paper"] = "a" * 64
    elif change == "arm":
        first["arm"] = "B"
    elif change == "id":
        body["name"] = "secret"
    elif change == "withdraw":
        body["consent"] = False
    raw["checksum"] = "a" * 64 if change == "checksum" else trial.fingerprint(body)
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        trial.report(folder)


def test_no_authorization_or_interruption_writes_nothing(folder, monkeypatch):
    keyboard(monkeypatch, ["自愿"])
    with pytest.raises(ValueError):
        trial.play(folder, "交付", True)
    keyboard(monkeypatch, ["1", "q"])
    with pytest.raises(EOFError):
        trial.play(folder, "售前")
    keyboard(monkeypatch, ["1", "1", "拒绝"])
    assert not trial.play(folder, "售前")["saved"] and not list(folder.iterdir())


def test_private_folder_only_and_no_overwrite(folder, monkeypatch):
    path = record(folder, monkeypatch)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        record(folder, monkeypatch)
    assert before == path.read_bytes()
    path.chmod(0o644)
    with pytest.raises(ValueError):
        trial.report(folder)
    path.chmod(0o600)
    (folder / ("b" * 32 + ".json")).symlink_to(path)
    with pytest.raises(ValueError):
        trial.report(folder)
    folder.chmod(0o755)
    with pytest.raises(ValueError):
        trial.report(folder)
