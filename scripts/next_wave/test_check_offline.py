"""Fast negative cases. Running this file does not invoke the native rehearsal."""

import errno
from pathlib import Path

import check_offline as offline
import pytest


def test_fail_closed_without_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(offline, "SANDBOX", tmp_path / "unavailable")
    monkeypatch.setattr(
        offline.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("started without sandbox"),
    )
    with pytest.raises(ValueError, match="requires_macos"):
        offline.execute()


def test_worker_rejects_checkout():
    with pytest.raises(
        ValueError, match="isolated_interpreter_required|unsafe_workspace"
    ):
        offline.worker()


def test_isolated_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///must_not_open.db")
    monkeypatch.setenv("WECHAT_AGENT_AUTO_START", "true")
    monkeypatch.setenv("COMMERCIAL_MEMORY_CONFIG_PATH", "ignore")
    monkeypatch.setenv("EXAMPLE_MARKER", "not inherited")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(offline.shutil, "which", lambda name: "/usr/bin/" + name)
    env = offline.environment(tmp_path)
    assert "EXAMPLE_MARKER" not in env and "PYTHONPATH" not in env
    assert env["DATABASE_URL"] == "sqlite:///" + str(tmp_path / "business.sqlite")
    assert env["HOME"] == env["TMPDIR"] == str(tmp_path)
    assert not env["COMMERCIAL_MEMORY_CONFIG_PATH"]
    assert env["LLM_PROVIDER"] == env["STRATEGY_LLM_PROVIDER"] == "mock"
    for key in (
        "WECHAT_AGENT_AUTO_START",
        "WECHAT_URL_SEARCH_ENABLED",
        "PENDING_ITEM_RECOVERY_ENABLED",
        "RESEARCH_JOB_WORKER_ENABLED",
    ):
        assert env[key] == "false"


def test_staging_excludes_dotenv_and_database(tmp_path, monkeypatch):
    root = tmp_path / "origin"
    monkeypatch.setattr(offline, "ROOT", root)
    files = [
        "backend/alembic.ini",
        "scripts/r15_handoff_store.py",
        "scripts/r15_handoff_worker.py",
        offline.ARTIFACT,
        "backend/app/core.py",
        "backend/alembic/env.py",
    ]
    files.extend("backend/tests/" + f + ".py" for f in offline.FIXTURES)
    for name in files + [
        "backend/.env",
        "backend/.env.local",
        "backend/app/look.sqlite",
        "backend/tests/unrelated.py",
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic test")
    staged = tmp_path / "work"
    manifest = offline.isolate(staged)
    assert manifest["count"] == len(files)
    assert {
        p.relative_to(staged).as_posix() for p in staged.rglob("*") if p.is_file()
    } == set(files)
    (root / "backend" / "app" / "bad.py").symlink_to(root / "backend" / ".env")
    with pytest.raises(ValueError, match="unsafe_source"):
        offline.isolate(tmp_path / "links")


def test_existing_receipt_not_overwritten(monkeypatch, tmp_path):
    file = tmp_path / "existing.json"
    file.write_text("prior")
    monkeypatch.setattr(offline.sys, "argv", ["check_offline", "--output", str(file)])
    monkeypatch.setattr(
        offline, "execute", lambda: pytest.fail("should refuse existing file")
    )
    with pytest.raises(SystemExit):
        offline.main()
    assert file.read_text() == "prior"


def fixture():
    return {
        "schema": "af-640-offline/1",
        "synthetic": True,
        "production_accepted": False,
        "fresh_dependency_install": False,
        "real_model_exit": False,
        "sandbox": "macOS deny network*",
        "programs": ["pdftotext", "soffice", "pdftoppm", "pdffonts"],
        "network_probe_errno": errno.EPERM,
        "network_connects": 0,
        "provider_attempts": 0,
        "memory_requests": 0,
        "revoked_downloads": 0,
        "wechat_enabled": False,
        "database": {
            "engine": "sqlite",
            "integrity": "ok",
            "read_only_reopen": True,
            "empty_to_head": "sample",
        },
        "steps": [
            {"step_id": code, "operator_role": role, "result": "passed"}
            for code, role in zip(
                offline.STEPS,
                ("sales", "sa", "sa", "sales", "sa+sales", "delivery", "service"),
                strict=True,
            )
        ],
        "approved_downloads": 2,
        "revoked_statuses": [403, 404],
        "pdf_pages": 1,
        "visible_chinese_word_boxes": 1,
        "signed_source_verified": True,
        "duplicates_blocked": 1,
        "accepted_items": 1,
        "response_count": 1,
        "self_approval_denied": True,
        "separate_sources": True,
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(network_probe_errno=errno.ECONNREFUSED),
        lambda d: d.update(network_probe_errno=True),
        lambda d: d.update(network_connects=1),
        lambda d: d.update(provider_attempts=1),
        lambda d: d.update(memory_requests=1),
        lambda d: d.update(wechat_enabled=True),
        lambda d: d.update(revoked_downloads=1),
        lambda d: d.update(revoked_statuses=[403, 200]),
        lambda d: d.update(approved_downloads=1),
        lambda d: d.update(programs=["pdftotext"]),
        lambda d: d.update(visible_chinese_word_boxes=0),
        lambda d: d.update(duplicates_blocked=0),
        lambda d: d.update(response_count=2),
        lambda d: d.update(signed_source_verified=False),
        lambda d: d.update(self_approval_denied=False),
        lambda d: d.update(production_accepted=True),
        lambda d: d.update(real_model_exit=True),
        lambda d: d["database"].update(read_only_reopen=False),
        lambda d: d["steps"].pop(),
        lambda d: d["steps"].reverse(),
        lambda d: d["steps"][3].update(operator_role="sa"),
        lambda d: d["steps"][4].update(result="failed"),
    ],
)
def test_incomplete_receipt_not_counted(mutate):
    row = fixture()
    offline.validate(row)
    mutate(row)
    with pytest.raises(ValueError):
        offline.validate(row)
