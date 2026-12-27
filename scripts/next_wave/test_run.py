"""The catalog must stay side-effect free, even for help on network commands."""

import ast
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import run as entry


def run_process(*args, folder=None, isolated=False):
    cmd = [sys.executable, "-B"]
    if isolated:
        cmd.extend(("-I", "-S"))
    return subprocess.run(
        [*cmd, str(entry.HERE / "run.py"), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=folder,
        timeout=15,
    )


@pytest.mark.parametrize("tool", entry.TOOLS, ids=lambda tool: tool.command)
def test_static_help_never_dispatches(monkeypatch, capsys, tool):
    def forbidden(*args, **kwargs):
        pytest.fail("help spawned a process")

    monkeypatch.setattr(entry.subprocess, "run", forbidden)
    for args in (
        [tool.command],
        [tool.key, "--help"],
        ["help", tool.command],
        ["--help", tool.key],
        [tool.command, "run", "--confirm", "SECRET", "-h"],
    ):
        assert entry.main(args) == 0
        out = capsys.readouterr()
        assert tool.info()["guide"] in out.out and "SECRET" not in out.out
        assert not out.err
    assert (entry.DOCS / (tool.doc + ".md")).is_file()
    source = ast.parse(tool.path.read_text())
    options = {
        node.args[0].value
        for node in ast.walk(source)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_argument"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
        and node.args[0].value.startswith("--")
    }
    assert all(flag in " ".join(tool.usage) for flag in options)


def test_discovery_runs_without_site_packages_or_project_imports(tmp_path):
    result = run_process("list", "--json", folder=tmp_path, isolated=True)
    assert result.returncode == 0 and not result.stderr
    rows = json.loads(result.stdout)
    assert len(rows) == len(entry.TOOLS) == len({t["command"] for t in rows})
    assert all(row["guide"].endswith(".md") for row in rows)
    result = run_process("regions", "run", "--help", folder=tmp_path, isolated=True)
    assert (
        result.returncode == 0
        and "--confirm" in result.stdout
        and not list(tmp_path.iterdir())
    )


@pytest.mark.parametrize(
    "words,expected",
    [
        (["采购", "公告"], "notices"),
        (["售前", "证明"], "amendment"),
        (["ＣＰＶ"], "regions"),
        (["crm"], "v5-audit"),
        (["费用"], "v5-audit"),
        (["岗位", "联系"], "handoff"),
        (["Excel"], "office-review"),
        (["旧引用"], "references"),
        (["forecast_review"], "forecast-review"),
    ],
)
def test_business_lookup(words, expected):
    results = {t.command for t in entry.search(words)}
    if expected:
        assert expected in results
    else:
        assert not results


def test_no_network_or_writes_filter(capsys):
    assert entry.main(["list", "--offline", "--read-only", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows and all(not r["may_write"] and not r["may_connect"] for r in rows)
    assert not {"regions", "verify-distribution", "radar-recheck", "service-review"} & {
        r["command"] for r in rows
    }


@pytest.mark.parametrize(
    "argv",
    [
        ["../anything", "x"],
        ["test_run", "--help"],
        ["/tmp/script.py"],
        ["quotes.py", "demo"],
        ["--help", "unknown"],
        ["sh", "-c", "echo private"],
        ["list", "--unknown"],
        ["search"],
        ["search", "--bad"],
    ],
)
def test_only_explicit_commands(monkeypatch, capsys, argv):
    monkeypatch.setattr(
        entry.subprocess, "run", lambda *a, **k: pytest.fail("dispatched")
    )
    assert entry.main(argv) == 2
    assert "private" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("command", "args", "net", "write"),
    [
        ("upgrade-chain", ["demo"], False, True),
        ("pagination", ["sample"], False, False),
        ("sales-bridge", ["--prepare"], True, False),
        ("learning-session", ["train"], False, False),
        ("learning-session", ["play"], False, True),
        ("learning-session", ["report"], False, False),
        ("ref-store", ["audit", "folder", "manifest"], False, False),
        ("ref-store", ["switch", "db", "file"], False, True),
        ("inference", ["baseline"], False, False),
        ("inference", ["claims", "file"], False, False),
        ("inference", ["interactive", "db"], False, True),
        ("inference", ["batch", "db"], True, True),
        ("inference", ["probe"], True, False),
        ("scan", ["example", "folder"], False, True),
        ("regions", ["plan", "file"], False, True),
        ("regions", ["status", "file"], False, False),
        ("regions", ["run", "file"], True, True),
        ("regions", ["pause", "file"], False, True),
        ("regions", ["retry", "file"], True, True),
        ("regions", ["resume", "file"], True, True),
        ("regions", ["review", "file"], False, False),
        ("service-review", ["export"], False, True),
        ("service-review", ["check"], False, False),
        ("release-archive", ["FILE", "--rest=new.zip"], False, True),
        ("release-archive", ["FILE", "--expected", "X"], False, False),
        ("radar-quality", ["--blind=sample.json"], False, True),
        ("radar-quality", ["--replay"], False, False),
        ("radar-recheck", ["--recheck-first", "1"], True, False),
        ("verify-distribution", ["REV"], True, False),
        ("verify-distribution", ["REV", "--output", "FILE"], True, True),
    ],
)
def test_command_specific_side_effects(command, args, net, write):
    actual = entry.effects(entry.COMMANDS[command], args)
    assert ("联网" in actual) == net and ("写文件" in actual) == write


def test_native_argv_streams_and_environment(monkeypatch, capsys):
    calls = []

    def record(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=17)

    monkeypatch.setattr(entry.subprocess, "run", record)
    args = ["resume", "a b; $(untouched)", "--confirm", "NeverEcho", "--requests", "4"]
    assert entry.main(["regions", *args]) == 17
    cmd, options = calls[0]
    assert cmd == [sys.executable, "-B", str(entry.HERE / "regions.py"), *args]
    assert (
        not options.get("shell")
        and options["env"]["DATABASE_URL"] == "sqlite:///:memory:"
    )
    output = capsys.readouterr()
    assert not output.out and "NeverEcho" not in output.err and "联网" in output.err


def test_json_and_child_status_from_any_directory(tmp_path):
    path = tmp_path / "cost with spaces.json"
    prep = run_process("quotes", "example", "matched", folder=tmp_path)
    assert prep.returncode == 0
    path.write_text(prep.stdout)
    check = run_process("quotes", "check", path.name, folder=tmp_path)
    assert check.returncode == 0 and "只读" in check.stderr
    assert json.loads(check.stdout)["status"] == "arithmetic_match"
    mismatch = run_process("quotes", "demo", "difference", folder=tmp_path)
    assert (
        mismatch.returncode == 2 and json.loads(mismatch.stdout)["status"] == "review"
    )
    assert list(tmp_path.iterdir()) == [path]


def test_symbolic_link_cannot_substitute_tool(monkeypatch, tmp_path):
    monkeypatch.setattr(entry, "HERE", tmp_path)
    (tmp_path / "quotes.py").symlink_to(Path(__file__))
    monkeypatch.setattr(
        entry.subprocess, "run", lambda *a, **k: pytest.fail("unexpected")
    )
    assert entry.main(["quotes", "demo"]) == 2
