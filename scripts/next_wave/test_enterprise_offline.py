"""Offline media boundary tests. No package installation or live service is used."""

import subprocess
from hashlib import sha256
from pathlib import Path

import check_offline as journey
import enterprise_offline as media
import pytest


@pytest.fixture
def directory(tmp_path, monkeypatch):
    lock = tmp_path / "native.lock"
    lock.write_text("sample-zip==1.2 \\\n  --hash=sha256:" + "f" * 64 + "\n")
    monkeypatch.setattr(media, "LOCK", lock)
    destination = tmp_path / "approved"
    destination.mkdir()
    (destination / "sample_zip-1.2-py3-none-any.whl").write_bytes(b"media")
    return destination


def test_pins_and_local_digest(directory):
    inventory = media.inventory(directory)
    approved = sha256(media.raw(inventory)).hexdigest()
    assert media.verify(directory, approved) == inventory
    next(directory.iterdir()).write_bytes(b"replacement")
    with pytest.raises(ValueError, match="media_changed"):
        media.verify(directory, approved)


@pytest.mark.parametrize(
    "wrong",
    [
        "extra-1.0-cp311-none-any.whl",
        "sample_zip-1.3-py3-none-any.whl",
        "sample_zip-1.2-cp311-none-any.whl",
        "unknown.whl",
    ],
)
def test_ambiguous_or_extra_package_rejected(directory, wrong):
    (directory / wrong).write_bytes(b"x")
    with pytest.raises(ValueError):
        media.inventory(directory)


def test_missing_pin_and_symlink_rejected(directory, tmp_path):
    wheel = next(directory.iterdir())
    wheel.rename(tmp_path / "moved")
    with pytest.raises(ValueError, match="missing_wheel"):
        media.inventory(directory)
    wheel.symlink_to(tmp_path / "moved")
    with pytest.raises(ValueError, match="invalid_wheel"):
        media.inventory(directory)


def test_wheel_changed_before_copy_prevents_install(directory, tmp_path, monkeypatch):
    info = media.inventory(directory)
    next(directory.iterdir()).write_bytes(b"changed")
    stages = []

    def mock(stage, cmd, **kwargs):
        stages.append(stage)
        assert cmd[0] == str(media.SANDBOX) and "(deny network*)" in cmd[2]
        assert "(deny file-write*)" in cmd[2]
        assert kwargs["env"]["UV_CACHE_DIR"] == str(tmp_path / "uv-cache")
        assert "PYTHONPATH" not in kwargs["env"]
        return b"[]" if stage == "inventory" else b""

    monkeypatch.setattr(media, "_runner", mock)
    monkeypatch.setattr(media.shutil, "which", lambda _: "/opt/bin/uv")
    with pytest.raises(ValueError, match="media_changed"):
        media.install(directory, info, tmp_path)
    assert stages == ["network_probe", "venv", "inventory"]


def test_existing_runtime_rejected(directory, tmp_path, monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda _: "/opt/bin/uv")
    (tmp_path / "runtime").mkdir()
    with pytest.raises(ValueError, match="existing_environment"):
        media.install(directory, media.inventory(directory), tmp_path)


def test_failure_is_sanitized(monkeypatch, tmp_path):
    monkeypatch.setattr(
        media.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(
            args=["private"], returncode=2, stdout=b"sensitive", stderr=b"internal"
        ),
    )
    with pytest.raises(ValueError, match="^install_failed$"):
        media._runner("install", ["private"], cwd=tmp_path, env={})


def test_stops_before_install_without_network_sandbox(monkeypatch, directory):
    monkeypatch.setattr(media, "SANDBOX", Path("/nonexistent/sandbox"))
    with pytest.raises(ValueError, match="requires_macos_sandbox"):
        media.exercise(directory, "0" * 64)


@pytest.mark.parametrize("character", ['"', chr(92), chr(10), chr(13)])
def test_unsafe_sandbox_path(monkeypatch, tmp_path, character):
    root = tmp_path / ("test" + character + "path")
    root.mkdir()
    monkeypatch.setenv("AF_OFFLINE_TMP", str(root))
    with pytest.raises(ValueError, match="invalid_offline_root"):
        media.safe_base()


@pytest.mark.parametrize("budget", ["299", "1801"])
def test_budget_only_adjusts_outer_worker(monkeypatch, tmp_path, budget):
    monkeypatch.setenv("AF_OFFLINE_TMP", str(tmp_path))
    monkeypatch.setenv("AF_OFFLINE_TIMEOUT", budget)
    monkeypatch.setattr(journey.sys, "platform", "darwin")
    monkeypatch.setattr(journey, "SANDBOX", Path(__file__))
    with pytest.raises(ValueError, match="invalid_offline_timeout"):
        journey.execute()


@pytest.mark.parametrize(
    "mutation",
    [
        {"operator": "sa"},
        {"assignee": "sales"},
        {"same_project": False},
        {"assignment_count": 2},
        {"visit_count": 0},
        {"source_pinned": False},
        {"retry_equal": False},
    ],
)
def test_visit_receipt_requires_the_same_project_and_one_assignment(mutation):
    visit = {
        "operator": "sales",
        "assignee": "sa",
        "same_project": True,
        "source_pinned": True,
        "visit_count": 1,
        "assignment_count": 1,
        "retry_equal": True,
    }
    journey.validate_visit({"first_visit": visit})
    with pytest.raises(ValueError, match="first_visit_incomplete"):
        journey.validate_visit({"first_visit": {**visit, **mutation}})
