"""All files and permissions below belong to test-only temporary stores."""

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import derived_store as store
import pytest
import retention


def project(n=2):
    doc = retention.example()
    t = store.now()
    doc["as_of"] = store.stamp(t)
    doc["grant"].update(
        valid_from=store.stamp(t - timedelta(hours=1)),
        expires_at=store.stamp(t + timedelta(hours=1)),
    )
    doc["rules"] = doc["rules"][1:]
    doc["rules"][0]["at"] = store.stamp(t + timedelta(minutes=30))
    doc["projects"][0]["ledger"]["entries"][0]["title"] = "Not for the inventory"
    doc["copies"] = [
        {
            "address": doc["address"],
            "copy_id": str(uuid4()),
            "expires_at": store.stamp(t + timedelta(minutes=10)),
        }
        for _ in range(n)
    ]
    return doc


def withdrawn(doc):
    return {**doc, "grant": None, "projects": []}


@pytest.fixture
def cache(tmp_path):
    path = tmp_path / "preview"
    doc = project()
    assert store.initialize(path, doc)["created"]
    assert store.sync(path, doc) == {"created": 2, "active": 2}
    return path, doc


def test_immediate_read_fence_and_separate_worker(cache):
    path, doc = cache
    key = doc["copies"][0]["copy_id"]
    assert store.query(path, doc, copy_id=key) == {"preview": "test"}
    assert store.query(path, doc, phrase="TEsT") == {"matches": ["test", "test"]}
    assert store.query(path, doc, phrase="testing") == {"matches": []}
    assert store.sync(path, doc)["created"] == 0
    assert store.sync(path, withdrawn(doc)) == retention.denied()
    assert store.query(path, doc, phrase="test") == retention.denied()
    assert store.query(path, doc, copy_id=key) == retention.denied()
    assert store.sync(path, doc) == retention.denied()
    report = store.verify(path, manifest=True)
    assert report["closed"] and report["files"]["pending"] == 2
    assert all(r["physical"] == "matched" for r in report["manifest"])
    assert "Not for" not in str(report) and key not in str(report)
    assert len(list(path.glob("*.preview"))) == 2
    with closing(sqlite3.connect(path / store.DB)) as db:
        assert not db.execute("SELECT * FROM lookup").fetchall()
    assert store.sweep(path, 1) == {"processed": 1, "held": False}
    assert not store.verify(path)["purged"]
    assert store.sweep(path)["processed"] == 1
    assert store.verify(path)["purged"]
    assert store.sweep(path)["processed"] == 0
    assert not list(path.glob("*.preview"))


@pytest.mark.parametrize("change", ["body", "acl", "withdraw", "scope", "copy"])
def test_changed_sources_remove_query_results(cache, change):
    path, doc = cache
    updated = deepcopy(doc)
    row = updated["projects"][0]["ledger"]["entries"][0]
    if change == "body":
        row["text"] = "edited body"
    elif change == "acl":
        updated["grant"] = None
    elif change == "withdraw":
        row["event"] = {"withdrawn": True}
    elif change == "scope":
        updated["projects"][0]["ledger"]["snapshot"] = "2" * 64
    else:
        updated["copies"] = []
    assert store.query(path, updated, phrase="test").get("matches", []) == []
    assert store.verify(path)["files"]["pending"] == 2
    assert store.sweep(path)["processed"] == 2
    assert store.verify(path)["purged"]


def test_only_one_copy_expires_per_batch(cache):
    path, doc = cache
    first, second = doc["copies"]
    updated = {**doc, "copies": [second]}
    store.sync(path, updated)
    assert store.query(path, updated, copy_id=first["copy_id"]) == retention.denied()
    assert store.query(path, updated, copy_id=second["copy_id"]) == {"preview": "test"}
    assert store.sweep(path)["processed"] == 1
    assert store.sync(path, doc) == {"created": 0, "active": 1}


@pytest.mark.parametrize("decision", ["hold", "minimum", "conflict"])
def test_preservation_blocks_physical_purge(cache, decision):
    path, doc = cache
    policy = deepcopy(doc)
    rule = {"address": doc["address"], "rule_id": str(uuid4()), "kind": "hold"}
    if decision != "hold":
        rule.update(
            kind="keep_until",
            at=store.stamp(
                store.now() + timedelta(minutes=40 if decision == "conflict" else 10)
            ),
        )
    policy["rules"].append(rule)
    store.sync(path, policy)
    store.sync(path, withdrawn(policy))
    assert store.sweep(path) == {"processed": 0, "held": True}
    assert store.verify(path)["files"]["pending"] == 2
    assert store.query(path, withdrawn(policy), phrase="test") == retention.denied()
    assert store.sync(path, doc) == retention.denied()
    assert store.sweep(path)["held"]
    fresh = {**doc, "as_of": store.stamp(store.now())}
    assert store.sync(path, fresh) == retention.denied()
    assert store.sweep(path)["processed"] == 2


@pytest.mark.parametrize(
    "change", ["text", "replaced", "link", "hardlink", "directory", "permissions"]
)
def test_refuse_modified_or_replaced_and_foreign_files(cache, tmp_path, change):
    path, doc = cache
    f = next(path.glob("*.preview"))
    unknown = path / "not-created-by-tool.preview"
    unknown.write_bytes(b"private")
    source = tmp_path / "source.txt"
    source.write_bytes(b"original")
    store.sync(path, withdrawn(doc))
    if change == "text":
        f.write_bytes(b"changed")
    elif change == "permissions":
        f.chmod(0o640)
    else:
        f.unlink()
        if change == "link":
            f.symlink_to(source)
        if change == "hardlink":
            os.link(source, f)
        if change == "replaced":
            f.write_bytes(b"test")
            f.chmod(0o600)
        if change == "directory":
            f.mkdir()
    store.sweep(path)
    report = store.verify(path)
    assert report["files"]["blocked"] == 1 and report["files"]["removed"] == 1
    assert not report["purged"] and report["unmanaged"] == 1
    assert (
        f.exists()
        and source.read_bytes() == b"original"
        and unknown.read_bytes() == b"private"
    )
    assert store.sweep(path)["processed"] == 0


@pytest.mark.parametrize(
    "key", ["subject", "project_id", "space_id", "lot", "document"]
)
def test_isolation_and_monotonicity(cache, key):
    path, doc = cache
    altered = deepcopy(withdrawn(doc))
    if key == "subject":
        altered["subject"] = str(uuid4())
    else:
        altered["address"][key] = str(uuid4()) if key.endswith("_id") else "0" * 64
    with pytest.raises(ValueError):
        store.sync(path, altered)
    with pytest.raises(ValueError):
        store.sync(
            path,
            {
                **withdrawn(doc),
                "as_of": store.stamp(store.now() - timedelta(minutes=1)),
            },
        )
    assert store.verify(path)["files"]["active"] == 2


def test_expiry_sweep_and_snapshot_age(cache, monkeypatch):
    path, doc = cache
    later = store.instant(doc["copies"][0]["expires_at"])
    monkeypatch.setattr(store, "now", lambda: later)
    with pytest.raises(ValueError):
        store.query(path, doc, phrase="test")
    assert store.verify(path)["files"]["pending"] == 2
    assert store.sweep(path)["processed"] == 2


def test_restart_verifies_absence_and_reappeared_name(cache):
    path, doc = cache
    store.sync(path, withdrawn(doc))
    file = next(path.glob("*.preview"))
    file.unlink()
    assert store.sweep(path)["processed"] == 2
    assert store.verify(path)["purged"]
    file.write_bytes(b"new user data")
    assert not store.verify(path)["purged"]
    assert store.sweep(path)["processed"] == 0
    assert file.read_bytes() == b"new user data"


def test_concurrent_workers_process_each_job_once(tmp_path):
    path = tmp_path / "bulk"
    doc = project(25)
    store.initialize(path, doc)
    store.sync(path, doc)
    store.sync(path, withdrawn(doc))
    with ThreadPoolExecutor(max_workers=5) as pool:
        processed = list(
            pool.map(lambda _: store.sweep(path, 4)["processed"], range(10))
        )
    assert sum(processed) == 25
    assert store.verify(path)["purged"]


def test_store_refuses_unrelated_paths(cache, tmp_path):
    path, doc = cache
    with pytest.raises(FileExistsError):
        store.initialize(path, doc)
    alias = tmp_path / "alias"
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        store.sweep(alias)
    d = tmp_path / "other"
    d.mkdir(mode=0o700)
    (d / store.DB).symlink_to(path / store.DB)
    with pytest.raises(ValueError):
        store.sweep(d)


def test_cli_without_worker_or_outbound_calls(tmp_path):
    args = [sys.executable, "-B", store.__file__]
    path = tmp_path / "store"
    src = tmp_path / "source.json"
    doc = project(1)
    src.write_text(json.dumps(doc))

    def run(*parts):
        return json.loads(subprocess.check_output([*args, *parts], text=True))

    assert run("init", path, src)["created"]
    assert run("sync", path, src)["created"] == 1
    assert run("find", path, src, "TEST")["matches"] == ["test"]
    src.write_text(json.dumps(withdrawn(doc)))
    assert run("sync", path, src) == retention.denied()
    assert run("manifest", path)["manifest"][0]["state"] == "pending"
    assert run("sweep", path)["processed"] == 1
    assert run("verify", path)["purged"]


def test_expiration_during_read_suppresses_preview(cache, monkeypatch):
    path, doc = cache
    probe = store.probe
    until = store.instant(doc["copies"][0]["expires_at"])

    def finish(*args):
        result = probe(*args)
        monkeypatch.setattr(store, "now", lambda: until)
        return result

    monkeypatch.setattr(store, "probe", finish)
    assert (
        store.query(path, doc, copy_id=doc["copies"][0]["copy_id"])
        == retention.denied()
    )
    assert store.verify(path)["files"]["pending"] == 2


def test_earliest_deadline_never_extended_by_later_refresh(cache, monkeypatch):
    path, doc = cache
    deadline = store.now() + timedelta(seconds=30)
    short = deepcopy(doc)
    short["rules"][0]["at"] = store.stamp(deadline)
    store.sync(path, short)
    store.sync(path, doc)
    monkeypatch.setattr(store, "now", lambda: deadline)
    assert store.query(path, doc, phrase="test") == {"matches": []}
    assert store.verify(path)["files"]["pending"] == 2


def test_manifest_without_file_identity_is_not_accepted(cache, tmp_path):
    from shutil import copytree

    path, doc = cache
    store.sync(path, withdrawn(doc))
    clone = copytree(path, tmp_path / "clone")
    with pytest.raises(ValueError):
        store.sweep(clone)
    assert len(list(clone.glob("*.preview"))) == 2
    assert store.verify(path)["files"]["pending"] == 2


def test_foreign_sqlite_sidecar_is_not_processed(cache):
    path, _ = cache
    file = path / (store.DB + "-journal")
    file.write_bytes(b"unknown")
    with pytest.raises(ValueError):
        store.sweep(path)
    assert file.read_bytes() == b"unknown"


def test_incomplete_inventory_stops_lookup_and_holds_cleanup(cache):
    path, doc = cache
    doc["coverage"]["retention"] = False
    assert store.sync(path, doc)["active"] == 0
    assert store.query(path, doc, phrase="test") == {"matches": []}
    assert store.sweep(path) == {"held": True, "processed": 0}
    assert store.verify(path)["files"]["pending"] == 2
