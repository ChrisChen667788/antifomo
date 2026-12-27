import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest
import ref_store as store
from references import plan
from test_references import sample


def setup_db(tmp_path, n=2):
    data = {"projects": [], "legacy": []}
    for _ in range(n):
        part = sample()
        for key in part:
            data[key].extend(part[key])
    db = tmp_path / "audit.sqlite"
    source = tmp_path / "ledger.json"
    source.write_text(json.dumps(data))
    store.create(db, source)
    return db, source, data


def cli(*args):
    return subprocess.run(
        [sys.executable, "-B", str(Path(store.__file__)), *args],
        capture_output=True,
        text=True,
        timeout=18,
        check=False,
    )


def test_fresh_workers_resume_then_read_and_rollback(tmp_path):
    db, source, data = setup_db(tmp_path)
    with pytest.raises(FileExistsError):
        store.create(db, source)
    for cursor in (1, 2):
        result = cli("step", db, source, "--size", "1")
        assert result.returncode == 0 and json.loads(result.stdout)["cursor"] == cursor
        if cursor == 1:
            with pytest.raises(ValueError):
                store.transaction(db, source, "switch")
    assert store.transaction(db, source, "switch")["phase"] == "active"
    for row in plan(data)["rows"]:
        req = {"start": 0, "end": 3, "address": row["address"]}
        result = store.transaction(db, source, "read", request=req)
        assert (
            result["space_id"] == req["address"]["space_id"]
            and not result["access_granted"]
        )
        assert "do not disclose" not in str(result)
    req["address"].pop("lot")
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(req))
    rejected = cli("read", db, source, "--request", path)
    assert (
        rejected.returncode == 2
        and json.loads(rejected.stdout)["example"]["address"]["lot"]
    )
    assert b"do not disclose" not in db.read_bytes()
    source.unlink()
    assert store.transaction(db, None, "rollback")["phase"] == "rolled_back"
    for action in ("switch", "rollback"):
        with pytest.raises((ValueError, FileNotFoundError)):
            store.transaction(db, source, action)


def test_atomic_parallel_step_and_changed_projection(tmp_path):
    db, source, _data = setup_db(tmp_path, 12)
    with ThreadPoolExecutor(max_workers=4) as pool:
        steps = list(
            pool.map(lambda _: store.transaction(db, source, "step", 3), range(4))
        )
    assert sorted(x["cursor"] for x in steps) == [3, 6, 9, 12]
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE shadow SET address=NULL WHERE line=3")
    with pytest.raises(ValueError):
        store.transaction(db, source, "switch")


def test_exit_during_step_leaves_last_complete_batch(tmp_path):
    db, source, _ = setup_db(tmp_path, 6)
    store.transaction(db, source, "step", size=2)
    stop = """import os, sqlite3, sys
db=sqlite3.connect(sys.argv[1])
db.execute("BEGIN IMMEDIATE")
db.execute("INSERT INTO shadow VALUES (3,'candidate',NULL)")
db.execute("UPDATE checkpoint SET cursor=3")
os._exit(17)"""
    assert (
        subprocess.run(
            [sys.executable, "-B", "-c", stop, db], timeout=10, check=False
        ).returncode
        == 17
    )
    assert store.transaction(db, source, "compare")["cursor"] == 2
    assert store.transaction(db, source, "step")["dual_read_match"]


def test_revision_changed_between_reads_aborts_and_reports_only_current_scope(
    tmp_path, monkeypatch
):
    db, source, data = setup_db(tmp_path)
    old = source.read_bytes()
    first = data["projects"][0]
    first["ledger"]["entries"][0]["event"] = {"action": "withdraw"}
    hidden = data["projects"].pop()
    data["legacy"][1]["lot"] = "B"
    counter = 0

    def read(path):
        nonlocal counter
        counter += 1
        return json.loads(old) if counter == 1 else data

    with monkeypatch.context() as patch:
        patch.setattr(store, "load", read)
        with pytest.raises(store.Changed) as e:
            store.transaction(db, source, "step")
    assert e.value.diff == {
        "changed_lines": [2],
        "changed_projects": [first["space_id"] + "/" + first["project_id"]],
        "removed_project_count": 1,
    }
    assert hidden["space_id"] not in str(e.value.diff)
    assert store.transaction(db, source, "compare")["cursor"] == 0


def test_no_guess_when_ambiguous(tmp_path):
    data = sample()
    rows = data["projects"][0]["ledger"]["entries"]
    rows.append(dict(rows[0], ref="a" * 64))
    source = tmp_path / "data"
    source.write_text(json.dumps(data))
    db = tmp_path / "test.db"
    store.create(db, source)
    assert store.transaction(db, source, "step")["blocked"] == [
        {"line": 1, "state": "ambiguous"}
    ]
    with pytest.raises(ValueError):
        store.transaction(db, source, "switch")


def test_spot_check_reopens_text_and_binary(tmp_path):
    data = sample()
    row = data["projects"][0]["ledger"]["entries"][0]
    row["document"] = data["legacy"][0]["document"] = sha256(b"binary").hexdigest()
    doc = tmp_path / (row["document"] + ".bin")
    text = tmp_path / (row["text_digest"] + ".txt")
    assert store.audit(data, tmp_path, 1)["sample"][0]["attachment"] == "missing"
    doc.write_bytes(b"binary")
    text.write_text(row["text"])
    assert store.audit(data, tmp_path, 1)["all_verified"]
    text.write_text("wrong")
    assert store.audit(data, tmp_path, 1)["sample"][0]["text"] == "changed"
    doc.unlink()
    doc.symlink_to(text)
    assert store.audit(data, tmp_path, 1)["sample"][0]["attachment"] == "missing"
