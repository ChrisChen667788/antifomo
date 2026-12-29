import json
from hashlib import sha256

import enterprise_checks as audit
import enterprise_soak as soak
import pytest
from test_check_offline import fixture
from test_readiness import DOC


def test_640_offline_requires_fresh_install_and_one_assignment():
    data = fixture()
    data["database"]["empty_to_head"] = "20261227_0055"
    data["first_visit"] = {
        "operator": "sales",
        "assignee": "sa",
        "same_project": True,
        "source_pinned": True,
        "visit_count": 1,
        "assignment_count": 1,
        "retry_equal": True,
    }
    receipt = {
        "schema": "af.enterprise.offline.1",
        "synthetic": True,
        "production_accepted": False,
        "media_sha256": "c" * 64,
        "install_ms": 1,
        "journey_ms": 2,
        "lock_sha256": audit.installer.digest(audit.installer.LOCK),
        "package_count": 79,
        "journey": data,
        "fresh_python_install": True,
        "install_sandbox": data["sandbox"],
        "office_and_poppler_preinstalled": True,
        "python_runtime_preinstalled": True,
    }
    assert audit.offline(receipt)["steps"] == 7
    for field, value in [
        ("fresh_python_install", False),
        ("lock_sha256", "0" * 64),
        ("package_count", 80),
    ]:
        with pytest.raises(ValueError):
            audit.offline(dict(receipt, **{field: value}))
    data["first_visit"]["assignment_count"] = 2
    with pytest.raises(ValueError):
        audit.offline(receipt)


def local_case():
    return {
        "synthetic": True,
        "storage": "local_sqlite_wal",
        "network_partition": "simulated",
        "isolation": {
            "processes": 4,
            "concurrent_connections": 8,
            "tenants": 2,
            "committed": 128,
            "replayed": 128,
            "attempts": 256,
            "cross_reads_blocked": 256,
            "cross_writes_blocked": 256,
            "elapsed_seconds": 3.5,
        },
        "recovery": {
            "committed": 3,
            "replayed_receipts": 2,
            "crash_before_commit": 1,
            "lost_ack_after_commit": 1,
            "rejoined_writer": "fenced",
            "takeover_contenders": 2,
            "elected": 1,
            "generation": 2,
        },
    }


@pytest.mark.parametrize(
    "fault",
    [
        "cross_reads_blocked",
        "cross_writes_blocked",
        "committed",
        "replayed",
        "concurrent_connections",
    ],
)
def test_643_count_ownership_and_replays(fault):
    case = local_case()
    assert audit.replica(case)["cross_denied"] == 512
    case["isolation"][fault] -= 1
    with pytest.raises(ValueError):
        audit.replica(case)


def test_644_requires_full_reopen_and_reassignment(tmp_path):
    path = DOC / "volume-reopened.json"
    hexdigest = sha256(path.read_bytes()).hexdigest()
    assert audit.verify("transactions", path, hexdigest)["summary"]["revision"] == 1212
    bad = tmp_path / "bad.json"
    data = json.loads(path.read_bytes())
    data["checkpoints"][2] = 600
    bad.write_text(json.dumps(data))
    for pin in (hexdigest, sha256(bad.read_bytes()).hexdigest()):
        with pytest.raises(ValueError):
            audit.verify("transactions", bad, pin)
    data["checkpoints"][2] = 599
    data["reopened_approved"] = 599
    with pytest.raises(ValueError):
        audit.transactions(data)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("elected", 2),
        ("elected", True),
        ("rejoined_writer", "allowed"),
        ("replayed_receipts", 1),
        ("committed", 4),
    ],
)
def test_645_reject_split_brain_and_duplicate_actions(field, bad):
    case = local_case()
    case["recovery"][field] = bad
    with pytest.raises(ValueError):
        audit.replica(case)


def probe(invoke):
    cases = [
        ("a", "sa", "handover", ["scope"], ["scope"]),
        ("b", "service", "02:00", [], []),
    ]
    report = soak.measure(
        cases, 4, invoke, lambda text: {"scope"} if text == "handover" else set()
    )
    return dict(
        report,
        schema="af.local-fifo.1",
        model="qwen3.5:0.8b",
        manifest="a" * 64,
        model_digest="b" * 64,
        runtime_digest="c" * 64,
        release_observed=False,
    )


def test_646_fair_fifo_and_real_metrics():
    data = probe(lambda text: ({"scope"}, "ok", True))
    assert [x["size"] for x in data["rows"]] == ["short", "long", "long", "short"]
    result = audit.model(data)
    assert (
        result["complete"]
        and not result["released"]
        and not result["long_term_verified"]
    )
    for group in result["groups"].values():
        assert (group["native_exact"], group["exact"], group["valid"]) == (2, 1, 2)
    data["groups"]["short"]["valid"] = 0
    with pytest.raises(ValueError):
        audit.model(data)


def test_646_timeout_cancels_waiters_and_preserves_native_outcome():
    data = probe(lambda text: (None, "timeout", False))
    result = audit.model(data)
    assert result["attempts"] == 1 and not result["complete"]
    assert (
        data["rows"][0]["native_exact"] and result["groups"]["short"]["fallback"] == 1
    )
    with pytest.raises(ValueError):
        audit.model(dict(data, complete=True))


def test_646_invalid_can_continue_but_cannot_claim_hit():
    data = probe(lambda text: (None, "invalid", True))
    assert audit.model(data)["groups"]["long"]["fallback"] == 2
    data["rows"][0]["exact"] = True
    with pytest.raises(ValueError):
        audit.model(data)


def test_649_sqlite_only_does_not_pass_both_engine_gate():
    data = json.loads((DOC / "upgrade-rollback.json").read_bytes())
    data.update(
        cases=[x for x in data["cases"] if x["engine"] == "sqlite"],
        tested_engines=["sqlite"],
        production_approved=False,
    )
    assert audit.readiness.sqlite_rollback(data)["cold_restore_paths"] == 2
    with pytest.raises(ValueError):
        audit.readiness.rollback(data)
    data["cases"][1]["rollback"]["old_application"]["outsider_status"] = 200
    with pytest.raises(ValueError):
        audit.readiness.sqlite_rollback(data)


def test_646_offline_weights_and_binary_are_pinned_before_spawn(tmp_path):
    from enterprise_llama_trial import pinned, trial

    binary = tmp_path / "llama-server"
    binary.write_bytes(b"not executable")
    model = tmp_path / "test.gguf"
    model.write_bytes(b"GGUF-test")
    expected = sha256(model.read_bytes()).hexdigest()
    assert pinned(model, expected) == expected
    digest = sha256(binary.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        trial(binary, model, "a" * 64, expected, 2)
    model.write_bytes(b"different model")
    with pytest.raises(ValueError):
        trial(binary, model, digest, expected, 2)


def test_646_pinned_cpu_runtime_and_failure_are_distinct():
    data = probe(lambda text: (set(), "ok", True))
    data.update(
        model="operator-pinned-gguf", runtime="llama.cpp-cpu", release_observed=True
    )
    assert audit.model(data)["critical_misses_on_valid"] == 2
    with pytest.raises(ValueError):
        audit.model(dict(data, runtime="bad"))
    result = audit.model(
        {
            "schema": "af.local-fifo.1",
            "production_approved": False,
            "requested": 16,
            "complete": False,
            "release_observed": False,
            "groups": {},
            "stopped": "preload_failed",
            "rows": [],
        }
    )
    assert result["attempts"] == 0 and not result["complete"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        '{"t":"11111"}',
        '{"t":"10000x"}',
        '{"t":"100000","t":"000000"}',
        '{"t":"111111","other":2}',
    ],
)
def test_646_six_bit_model_profile_refuses_corruption(value):
    from enterprise_llama_trial import bits

    row = {"finish_reason": "stop", "message": {"content": '{"t":"110001"}'}}
    assert bits(row) == {"payment", "acceptance", "service"}
    row["message"]["content"] = value
    with pytest.raises(ValueError):
        bits(row)
