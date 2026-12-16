"""Portable negative controls. No install, network or desktop tools are launched."""

import json
import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def native(monkeypatch, tmp_path):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "scripts"))
    import r16_native as run

    monkeypatch.setattr(run.shutil, "which", lambda cmd: "/tools/" + cmd)
    monkeypatch.setattr(run.subprocess, "check_output", lambda *a, **kw: "v22.0.0")
    monkeypatch.setattr(run.sys, "version_info", (3, 11, 7))
    for item in (run.TEMPLATE, run.LOCK):
        (tmp_path / item).parent.mkdir(exist_ok=True)
    (tmp_path / run.TEMPLATE).write_bytes((root / run.TEMPLATE).read_bytes())
    (tmp_path / run.LOCK).write_text("demo==1 --hash=sha256:" + run.digest(b"wheel"))
    (tmp_path / "demo.whl").write_bytes(b"wheel")
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {"": {}}}))
    (tmp_path / "regular.ttf").write_bytes(b"1")
    (tmp_path / "bold.ttf").write_bytes(b"2")
    return run


def check(native, path):
    return native.preflight(
        path,
        dict(
            required_tools=["soffice"],
            build_digest="a",
            schema_revision="b",
            version="2.157.1",
            files={},
        ),
        path,
        path,
    )


def test_offline_preflight_rejects_substitution(native, tmp_path):
    assert check(native, tmp_path)["ok"]
    (tmp_path / "demo.whl").write_bytes(b"wrong")
    (tmp_path / "bold.ttf").unlink()
    (tmp_path / "bold.ttf").symlink_to(tmp_path / "regular.ttf")
    (tmp_path / "package.json").write_text('{"dependencies":{"extra":"*"}}')
    with (tmp_path / native.TEMPLATE).open("a") as file:
        file.write("\nCOMMERCIAL_MEMORY_CONFIG_PATH=unknown\n")
    item = check(native, tmp_path)
    assert not item["ok"] and item["missing_wheels"] == ["demo"]
    assert {k for k, v in item["checks"].items() if not v} == {
        "font_pair",
        "locked_wheels",
        "native_only",
        "npm_lock",
    }
    assert str(tmp_path) not in json.dumps(item)


def test_refuses_to_reuse_or_unpack_bad_digest(native, tmp_path):
    with pytest.raises(ValueError, match="environment_exists"):
        native.install(tmp_path, tmp_path, tmp_path)
    bundle = tmp_path / "unknown.zip"
    bundle.write_bytes(b"untrusted")
    with pytest.raises(ValueError):
        native.extract(bundle, "0" * 64, tmp_path / "target")
    assert not (tmp_path / "target").exists()


def test_lost_ack_is_bound_to_receipt_and_not_copied_to_report(native):
    from r15_handoff_store import pending_writes

    with sqlite3.connect(":memory:") as db:
        db.execute(
            "CREATE TABLE commercial_memory_receipts (id TEXT, status TEXT, operation_key TEXT)"
        )
        db.execute(
            "INSERT INTO commercial_memory_receipts VALUES ('1','unknown','private-operation')"
        )
        before = pending_writes(db)
        assert before["unknown"] == 1 and "private-operation" not in str(before)
        db.execute("UPDATE commercial_memory_receipts SET operation_key='changed'")
        assert pending_writes(db) != before
        db.execute("UPDATE commercial_memory_receipts SET status='completed'")
        assert pending_writes(db)["unresolved"] == 0
