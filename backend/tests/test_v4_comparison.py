"""Fixed synthetic input and fake local transports only. No live listener or model process."""

import hashlib
import json
from uuid import uuid4

import pytest
from app.services import commercial_v4_comparison as audit
from app.services import commercial_v4_llama as llama
from app.services import commercial_v4_runtime as rt
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r21_promises import office as office  # noqa: PLC0414
from test_v4_runner import host


def register(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    binary = root / "llama-server"
    model = root / "sample.gguf"
    binary.write_bytes(b"synthetic nonexecutable contents")
    binary.chmod(0o700)
    model.write_bytes(b"GGUFsynthetic")
    model.chmod(0o600)
    for name, value in {
        "ENABLED": "1",
        "BINARY": str(binary),
        "MODEL": str(model),
        "PID": "123",
        "BINARY_SHA256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "MODEL_SHA256": hashlib.sha256(model.read_bytes()).hexdigest(),
    }.items():
        monkeypatch.setenv(llama.PREFIX + name, value)
    return model


def test_412_explicit_direct_loopback_only(tmp_path, monkeypatch):
    monkeypatch.delenv(llama.PREFIX + "ENABLED", raising=False)
    assert llama.configured() is None
    model = register(tmp_path, monkeypatch)
    for k, v in (
        ("HOST", "0.0.0.0"),
        ("FORWARD", "https://invalid.example"),
        ("MODEL", "../outside.gguf"),
    ):
        with monkeypatch.context() as m:
            m.setenv(llama.PREFIX + k, v)
            assert llama.configured() is None
    pins = llama.configured()
    monkeypatch.setattr(llama, "_linux", lambda *_: None)
    monkeypatch.setattr(llama, "_darwin", lambda *_: None)
    assert llama.attest(pins)
    model.write_bytes(b"GGUFmodified")
    with pytest.raises(rt.adapter.Unavailable, match="not_verified"):
        llama.attest(pins)


def test_412_unverified_peer_never_receives_request(monkeypatch):
    sent = []

    class Connection:
        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 18080

        def connect(self):
            self.sock = self

        def getpeername(self):
            return ("127.0.0.1", 18080)

        def getsockname(self):
            return ("127.0.0.1", 41005)

        def request(self, *args):
            sent.append(args)

        def close(self):
            pass

    monkeypatch.setattr(llama, "HTTPConnection", Connection)

    def reject(_, peer):
        assert peer == 41005
        raise rt.adapter.Unavailable("not_verified")

    monkeypatch.setattr(llama, "attest", reject)
    with pytest.raises(rt.adapter.Unavailable, match="not_verified"):
        llama._request(None, {"messages": []})
    assert not sent


def test_412_413_schema_and_failure_denominator(tmp_path, monkeypatch):
    register(tmp_path, monkeypatch)
    item = {
        "finish_reason": "stop",
        "message": {"role": "assistant", "content": '{"1":["payment"]}'},
    }
    payload = {"model": llama.ALIAS, "choices": [item]}
    assert llama.decode(payload, rt.clauses.TOPICS, 1) == {(1, "payment")}
    for content in (
        '{"1":["approve"]}',
        '{"2":[]}',
        '{"1":[],"extra":[]}',
        '{"1":[],"1":[]}',
    ):
        with pytest.raises(rt.adapter.Unavailable):
            llama.decode(
                {
                    **payload,
                    "choices": [
                        {**item, "message": {**item["message"], "content": content}}
                    ],
                },
                rt.clauses.TOPICS,
                1,
            )

    def timeout(_):
        raise rt.adapter.Unavailable("timeout")

    monkeypatch.setattr(rt, "identity", timeout)
    report = audit.compare(rt.configuration(), rt.configuration(llama.NAME))
    assert (
        report["candidate"]["unavailable"]
        == report["current"]["unavailable"]
        == len(audit.CASES)
    )
    assert "unavailable" in report["blocked"] and "hard_missed" in report["blocked"]
    assert not any(
        text in json.dumps(report, ensure_ascii=False)
        for _, _, text, _, _ in audit.CASES
    )


def test_412_413_owner_compare_activate_recheck_and_restore(
    office, monkeypatch, tmp_path
):
    calls = host(monkeypatch)
    w = office
    board = w["send"]("submit")
    path = w["endpoint"] + "/local-runner"

    def send(action, rev, actor="admin", **fields):
        return w["request"](
            actor,
            "POST",
            path,
            {
                "action": action,
                "expected_revision": board["revision"],
                "signal_revision": board["signal"]["revision_id"],
                "profile_revision": rev,
                "idempotency_key": str(uuid4()),
                **fields,
            },
        )

    def view():
        return ok(w["request"]("admin", "GET", path))

    ok(send("migrate", 0))
    ok(send("probe", 1))
    assert send("compare", 2).status_code == 409
    model = register(tmp_path, monkeypatch)
    monkeypatch.setattr(llama, "_linux", lambda *_: None)
    monkeypatch.setattr(llama, "_darwin", lambda *_: None)
    assert send("compare", 2, "legal").status_code == 403
    assert send("activate_candidate", 2).status_code == 409
    assert send("compare", 2, endpoint="https://invalid.example").status_code == 422
    mode = ["miss"]
    original = rt.adapter.classify

    def fixed(lines, topics):
        if len(lines) != len(audit.CASES):
            return original(lines, topics)
        assert lines == [row[2] for row in audit.CASES]
        calls.append("fixed")
        return {
            (i, topic) for i, row in enumerate(audit.CASES, 1) for topic in row[3]
        }, {}

    monkeypatch.setattr(rt.adapter, "classify", fixed)

    def local_request(_, payload):
        calls.append(payload["messages"][-1]["content"])
        assert "tools" not in payload and not payload["stream"]
        sample = (
            {str(i): list(row[3]) for i, row in enumerate(audit.CASES, 1)}
            if len(payload["response_format"]["json_schema"]["schema"]["required"]) == 8
            else {"1": ["payment"]}
        )
        if mode[0] == "miss":
            sample["1"] = []
        return {
            "model": llama.ALIAS,
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(sample)},
                }
            ],
        }

    monkeypatch.setattr(llama, "_request", local_request)
    ok(send("compare", 2))
    assert "hard_missed" in view()["comparison"]["blocked"]
    assert send("activate_candidate", 3).status_code == 409
    mode[0] = "pass"
    ok(send("compare", 3))
    assert not view()["comparison"]["blocked"]
    assert "Payment within thirty days." not in str(calls)
    assert ok(send("activate_candidate", 4))["runtime"] == llama.NAME
    row = ok(send("queue", 5, selected=[2]))
    reply = ok(send("run", 5, job_id=row["id"]))
    assert reply["state"] == "complete" and reply["matches"][0]["line"] == 2
    model.write_bytes(b"GGUFother")
    stale = ok(send("queue", 5, selected=[2]))
    result = ok(send("run", 5, job_id=stale["id"]))
    assert result["state"] == "fallback" and not any(
        m["model"] for m in result["matches"]
    )
    assert ok(send("restore_ollama", 5))["runtime"] == "ollama"


def test_412_kernel_metadata_for_macos_rejects_wrong_peer(tmp_path, monkeypatch):
    """Feed synthetic ps/lsof lines, never inspect a real process."""
    import os

    register(tmp_path, monkeypatch)
    pins = llama.configured()

    def listing(*argv):
        if argv[0] == "/bin/ps":
            return [" ".join([str(os.getuid()), *pins.argv])]
        if "-d" in argv:
            return [
                f"i{pins.binary.stat().st_ino}",
                f"n{pins.binary}",
                f"i{pins.weights.stat().st_ino}",
                f"n{pins.weights}",
            ]
        return ["n127.0.0.1:18080->127.0.0.1:42424"]

    monkeypatch.setattr(llama, "_listing", listing)
    llama._darwin(pins, 42424)
    with pytest.raises(rt.adapter.Unavailable):
        llama._darwin(pins, 42425)


def test_412_kernel_metadata_for_linux_rejects_forwarder(tmp_path, monkeypatch):
    """Synthetic process files model both ends of one connected peer."""
    import os
    from pathlib import Path

    register(tmp_path, monkeypatch)
    pins = llama.configured()
    root = tmp_path / "synthetic"
    proc = root / str(pins.pid)
    (proc / "net").mkdir(parents=True)
    (proc / "fd").mkdir()
    (proc / "exe").symlink_to(pins.binary)
    (proc / "cmdline").write_bytes("\0".join(pins.argv).encode() + b"\0")
    weights = pins.weights.stat()
    (proc / "maps").write_text(f"0-9 r--p 0 00:00 {weights.st_ino} {pins.weights}\n")
    (proc / "net/tcp").write_text(
        f"0 0100007F:{llama.PORT:04X} 0100007F:{42424:04X} 01 0 0 0 0 0 12\n"
    )
    (proc / "fd/4").symlink_to("socket:[12]")
    monkeypatch.setattr(
        llama, "Path", lambda path: root if path == "/proc" else Path(path)
    )
    monkeypatch.setattr(os, "major", lambda _: 0, raising=False)
    monkeypatch.setattr(os, "minor", lambda _: 0, raising=False)
    llama._linux(pins, 42424)
    (proc / "fd/4").unlink()
    with pytest.raises(rt.adapter.Unavailable):
        llama._linux(pins, 42424)
