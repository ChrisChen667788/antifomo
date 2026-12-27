import json
from copy import deepcopy

import ops
import ops_store as store
import pytest


@pytest.fixture
def source(tmp_path):
    scope = (tmp_path / "isolated.sqlite", "example", "GB")
    store.create(*scope, store.sample(5))
    return scope


def test_restore_and_true_concurrent_claim(tmp_path):
    run = store.drill(tmp_path, 12)
    assert run["restore_ms"] > 0 and run["attachments"] == run["documents"] == 12
    assert run["lost_at_snapshot"] == 0 and run["post_snapshot_gap"] == 1
    queue = run["queue"]
    assert queue["takeovers"] == queue["committed"] == 1 and queue["stale"] == 2
    assert queue["before"]["urgent"]["lost"] == queue["after"]["urgent"]["retries"] == 1
    assert queue["before"]["urgent"]["alert"] and not queue["before"]["normal"]["alert"]


@pytest.mark.parametrize(
    "field",
    ["source", "source_digest", "attachment", "attachment_digest", "id", "title"],
)
def test_manifest_alone_does_not_validate_individual_files(source, field):
    original = store.export(source)
    copy = deepcopy(original)
    copy["documents"][0][field] = "YQ=="
    copy["digest"] = store.fingerprint({k: v for k, v in copy.items() if k != "digest"})
    with pytest.raises(ValueError):
        store.verify(copy)
    assert store.verify(original) == store.sample(5)


@pytest.mark.parametrize("n", [-2, 0, True, 1.5, 3001])
def test_bounded_synthetic_data(n):
    with pytest.raises(ValueError):
        store.sample(n)


def test_no_override_or_cross_partition(source):
    with pytest.raises(FileExistsError):
        store.create(*source, [])
    for target in ((source[0], "other", "GB"), (source[0], "example", "SG")):
        with pytest.raises(store.Denied):
            store.export(target)
        with pytest.raises(store.Denied):
            store.logs(target)
        with pytest.raises(store.Denied):
            store.submit(target, 1, "urgent", 1, 500)


def test_lease_fences_stale_and_duplicate_commits(source):
    store.submit(source, 1, "normal", 20, 220)
    assert store.claim(source, 1, 19) is None
    assert store.claim(source, 1, 20) == 1
    assert not store.finish(source, 1, 1, 110)
    assert store.claim(source, 1, 110) == 2
    assert not store.finish(source, 1, 2, 109)
    assert not store.finish(source, 1, 1, 111)
    assert store.finish(source, 1, 2, 111)
    assert not store.finish(source, 1, 2, 111)
    assert store.claim(source, 1, 201) is None
    store.submit(source, 2, "urgent", 10, 30)
    assert store.claim(source, 2, 20) == 1
    assert not store.finish(source, 2, 1, 30)
    assert store.claim(source, 2, 31) is None


def test_revoke_and_reenable_still_drops_old_jobs(source):
    store.submit(source, 1, "urgent", 1, 200)
    token = store.claim(source, 1, 3)
    with store.access(*source, write=True, operator=True) as db:
        db.execute("UPDATE acl SET epoch=2")
    assert not store.finish(source, 1, token, 5)
    assert store.claim(source, 1, 100) is None
    assert store.logs(source)[-1] == "stale"


def test_read_only_transition_and_scrubbed_logs(source):
    with store.access(*source, write=True) as db:
        store.telemetry(db, "private.user@example.com raw source")
    assert store.logs(source) == ["operation_failed"]
    with store.access(*source, write=True) as db:
        db.execute("INSERT INTO events VALUES(?)", ("old unredacted document body",))
    assert store.logs(source) == ["operation_failed", "operation_failed"]
    store.toggle(source, True)
    assert store.export(source)["documents"]
    for fn, args in [
        (store.submit, (2, "normal", 1, 4)),
        (store.claim, (1, 2)),
        (store.finish, (1, 1, 2)),
    ]:
        with pytest.raises(store.Denied, match="maintenance"):
            fn(source, *args)


def test_offline_inventory():
    result = ops.preflight()
    assert (
        result["files"]["package-lock.json"]
        and result["files"]["backend/tests/r15_handoff_journey.py"]
    )
    assert result["python_packages"] and result["web_core"]
    assert not result["fresh_install_verified"] and not result["workflow_executed"]


def test_cli_roundtrip_does_not_use_environment_database(tmp_path, monkeypatch):
    db = tmp_path / "unused.sqlite"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(db))
    monkeypatch.setattr("sys.argv", ["ops.py", "export", "6"])
    data = ops.main()
    path = tmp_path / "test.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr("sys.argv", ["ops.py", "verify", str(path)])
    assert ops.main()["verified_attachments"] == 6
    assert not db.exists()


def test_guarded_manifest_and_legacy_drift():
    from ops_plugins import example, report

    data = example()
    row = data["plugins"][0]
    assert report(data)["rows"][0]["issues"] == ["unsupported_old_effect"]
    row["observed"]["effects"].remove("issue.send")
    assert report(data)["rows"][0]["status"] == "manual_review"
    row["observed"]["human_confirmation"] = False
    row["observed"]["optional"] = []
    row["manifest"]["permissions"].append("network.request")
    row["manifest"]["dependencies"] = ["partner"]
    assert set(report(data)["rows"][0]["issues"]) == {
        "manual_step_required",
        "rights_added",
        "arguments_changed",
        "dependency_changed",
    }
    row["manifest"]["human_confirmation"] = False
    assert report(data)["rows"][0]["issues"] == ["invalid_declaration"]
    row["manifest"] = None
    assert report(data)["rows"][0]["issues"] == ["missing_declaration"]
    row["observed"] = None
    assert report(data)["rows"][0]["issues"] == ["missing_inventory"]
    data["plugins"].append(deepcopy(row))
    with pytest.raises(ValueError):
        report(data)
