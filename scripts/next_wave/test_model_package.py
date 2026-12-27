"""Exercise actual files with the native retrieval API, no provider or system writes."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event

import model_package as app
import pytest


def sample(scale=1, dimension=3):
    vectors = {}
    for i, (term, translation) in enumerate(app.CASES):
        vector = [scale if i == j else 0 for j in range(dimension)]
        vectors[term] = vector
        vectors[translation] = list(vector)
    return {"dimension": dimension, "vectors": vectors}


def candidate(root, name, table, expected="empty"):
    raw = json.dumps(table, ensure_ascii=False).encode()
    file = root / ("input-" + name + ".json")
    file.write_bytes(raw)
    file.chmod(0o600)
    return {
        "source": file.name,
        "target": sha256(raw).hexdigest(),
        "expected": expected,
    }


def reviewed(root, args):
    result = app.execute(root, "preview", **args)
    return {**args, "confirm": result["confirmation"]}


@pytest.fixture
def box(tmp_path):
    root = (tmp_path / "package").resolve()
    root.mkdir(mode=0o700)
    assert app.execute(root, "init")["status"] == "empty"
    return root


@pytest.fixture
def live(box):
    first = candidate(box, "a", sample())
    app.execute(box, "apply", **reviewed(box, first))
    return first


def test_native_file_roundtrip_and_rollback(box, live, monkeypatch):
    old = (box / "active.json").read_bytes()
    target = candidate(box, "b", sample(2), live["target"])
    original_proof = reviewed(box, target)["confirm"]
    monkeypatch.delenv("AF_DOCUMENT_BGE_DIR", raising=False)
    monkeypatch.setenv("AF_DOCUMENT_EMBEDDINGS", str(box / "active.json"))
    for phase, expected in [
        (None, live["target"]),
        (target, target["target"]),
        ({"expected": target["target"], "target": live["target"]}, live["target"]),
    ]:
        if phase:
            proposal = reviewed(box, phase)
            result = app.execute(box, "apply", **proposal)
            assert result["current"]["queries"] == 3 and not result["system_changed"]
        real = app.retrieval._model()
        assert real["id"] == expected and real["dimension"] == 3
        assert app.retrieval.vector("发票", real) == app.retrieval.vector(
            "invoice", real, query=True
        )
    assert (box / "active.json").read_bytes() == old
    assert app.execute(box, "status")["generation"] == 3
    # Returning to the same model does not revive an earlier confirmation.
    with pytest.raises(ValueError, match="review_changed"):
        app.execute(box, "apply", **target, confirm=original_proof)


def test_reject_invalid_new_and_old_model(box, live):
    prior = live["target"]
    args = candidate(box, "b", sample(2), prior)
    with pytest.raises(ValueError, match="old_digest"):
        app.execute(box, "preview", **{**args, "expected": "0" * 64})
    with pytest.raises(ValueError, match="digest_mismatch"):
        app.execute(box, "preview", **{**args, "target": "0" * 64})
    review = reviewed(box, args)
    (box / args["source"]).write_text("{}")
    with pytest.raises(ValueError, match="digest_mismatch"):
        app.execute(box, "apply", **review)
    (box / ("pack-" + prior + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="active_changed"):
        app.execute(box, "status")


@pytest.mark.parametrize(
    "kind",
    [
        "dimensions",
        "mismatch",
        "nonfinite",
        "zero",
        "wrong_neighbor",
        "unknown_key",
        "duplicate",
        "untyped",
        "boolean_dimension",
        "numeric_overflow",
    ],
)
def test_reject_unusable_package(box, live, kind):
    table = sample(2, 4 if kind == "dimensions" else 3)
    if kind == "mismatch":
        table["vectors"]["发票"] = [1, 2]
    if kind == "nonfinite":
        table["vectors"]["发票"] = [1, 2, float("nan")]
    if kind == "zero":
        table["vectors"]["发票"] = [0, 0, 0]
    if kind == "wrong_neighbor":
        table["vectors"]["发票"] = [0, 1, 0]
    if kind == "unknown_key":
        table["program"] = "never executed"
    if kind == "untyped":
        table["vectors"]["发票"] = [1, False, 0]
    if kind == "boolean_dimension":
        table["dimension"] = True
    if kind == "numeric_overflow":
        table["vectors"]["发票"] = [0, 1e9, 0]
    spec = candidate(box, "invalid", table, live["target"])
    if kind == "duplicate":
        bad = b'{"dimension":3,"dimension":3,"vectors":{}}'
        (box / spec["source"]).write_bytes(bad)
        spec["target"] = app.digest(bad)
    with pytest.raises(ValueError):
        app.execute(box, "preview", **spec)
    assert app.execute(box, "status")["current"]["id"] == live["target"]


def test_failed_install_restores_bytes_and_invalidates_confirmation(
    box, live, monkeypatch
):
    old = (box / "active.json").read_bytes()
    args = reviewed(box, candidate(box, "b", sample(2), live["target"]))

    def simulated_failure(fd, state):
        assert app.read(fd, "active.json") != old
        raise RuntimeError("post-install check failed")

    monkeypatch.setattr(app, "postcheck", simulated_failure)
    with pytest.raises(RuntimeError):
        app.execute(box, "apply", **args)
    assert (box / "active.json").read_bytes() == old
    assert app.execute(box, "status")["generation"] == 2
    with pytest.raises(ValueError, match="review_changed"):
        app.execute(box, "apply", **args)


@pytest.mark.parametrize("with_prior", [False, True])
def test_interrupted_commit_requires_recovery(box, monkeypatch, with_prior):
    expected = "empty"
    if with_prior:
        old = candidate(box, "a", sample())
        app.execute(box, "apply", **reviewed(box, old))
        expected = old["target"]
    spec = reviewed(box, candidate(box, "b", sample(2), expected))

    def crash(fd, state):
        raise SystemExit(99)

    monkeypatch.setattr(app, "postcheck", crash)
    with pytest.raises(SystemExit):
        app.execute(box, "apply", **spec)
    assert app.execute(box, "status") == {
        "status": "recovery_required",
        "pending": spec["target"],
        "expected": expected,
    }
    with pytest.raises(ValueError, match="recovery_required"):
        app.execute(box, "apply", **spec)
    with pytest.raises(ValueError, match="recovery_mismatch"):
        app.execute(box, "recover", expected=expected, target="0" * 64)
    result = app.execute(box, "recover", expected=expected, target=spec["target"])
    if with_prior:
        assert result["current"]["id"] == expected
    else:
        assert result["status"] == "empty" and not (box / "active.json").exists()


def test_parallel_install_prevents_second_writer(box, live, monkeypatch):
    waiting = Event()
    release = Event()

    def hold(fd, state):
        waiting.set()
        assert release.wait(10)
        return app.verify(fd, state)

    monkeypatch.setattr(app, "postcheck", hold)
    valid = reviewed(box, candidate(box, "b", sample(2), live["target"]))
    other = reviewed(box, candidate(box, "c", sample(3), live["target"]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(app.execute, box, "apply", **valid)
        try:
            assert waiting.wait(10)
            with pytest.raises(ValueError, match="store_busy"):
                app.execute(box, "apply", **other)
        finally:
            release.set()
        assert first.result()["current"]["id"] == valid["target"]
    with pytest.raises(ValueError, match="old_digest_mismatch"):
        app.execute(box, "apply", **other)


@pytest.mark.parametrize(
    "attack",
    [
        "symlink",
        "hardlink",
        "parent",
        "unsafe_directory",
        "relative",
        "fifo",
        "path",
        "archive",
        "state",
    ],
)
def test_directory_confinement(box, attack):
    args = candidate(box, "good", sample())
    item = box / args["source"]
    outside = box.parent / "outside"
    outside.write_bytes(item.read_bytes())
    original = outside.read_bytes()
    if attack == "symlink":
        item.unlink()
        item.symlink_to(outside)
    if attack == "hardlink":
        item.unlink()
        os.link(outside, item)
    if attack == "fifo":
        item.unlink()
        os.mkfifo(item)
    if attack == "unsafe_directory":
        box.chmod(0o755)
    if attack == "parent":
        link = box.parent / "link"
        link.symlink_to(box, target_is_directory=True)
        box = link
    if attack == "relative":
        box = box.name
    if attack == "path":
        args["source"] = "../outside"
    if attack == "archive":
        (box / app.archived(args["target"])).symlink_to(outside)
    if attack == "state":
        (box / "store.json").unlink()
        (box / "store.json").symlink_to(outside)
    with pytest.raises((OSError, ValueError)):
        app.execute(box, "apply", **reviewed(box, args))
    assert outside.read_bytes() == original


def test_proof_is_bound_to_the_store_and_package_name(box):
    other = box.parent / "other"
    other.mkdir(mode=0o700)
    app.execute(other, "init")
    one = reviewed(box, candidate(box, "one", sample()))
    candidate(other, "one", sample())
    candidate(box, "alias", sample())
    with pytest.raises(ValueError, match="review_changed"):
        app.execute(other, "apply", **one)
    with pytest.raises(ValueError, match="review_changed"):
        app.execute(box, "apply", **{**one, "source": "input-alias.json"})
    assert not (box / "active.json").exists() and not (other / "active.json").exists()


def test_abrupt_interpreter_exit_is_recoverable(box, live):
    command = reviewed(box, candidate(box, "interrupted", sample(2), live["target"]))
    # The child deliberately bypasses all finally blocks and exits with the
    # file lock held after replacement and before committing verified metadata.
    code = """
import json,os,sys
sys.path.insert(0,sys.argv[1])
import model_package as app
def stop(fd,updated):
    os._exit(73)
app.postcheck=stop
app.execute(sys.argv[2],"apply",**json.loads(sys.argv[3]))
"""
    child = subprocess.run(
        [
            sys.executable,
            "-B",
            "-I",
            "-c",
            code,
            str(Path(__file__).resolve().parent),
            str(box),
            json.dumps(command),
        ],
        capture_output=True,
        check=False,
        timeout=45,
    )
    assert child.returncode == 73, child.stderr[:250]
    assert app.digest((box / "active.json").read_bytes()) == command["target"]
    assert app.execute(box, "status")["status"] == "recovery_required"
    recovered = app.execute(
        box, "recover", expected=live["target"], target=command["target"]
    )
    assert recovered["current"]["id"] == live["target"]
    assert (box / "active.json").read_bytes() == (box / live["source"]).read_bytes()


def test_init_does_not_overwrite_and_store_tampering_blocks_writes(box, live):
    before = (box / "active.json").read_bytes()
    with pytest.raises(ValueError, match="directory_not_empty"):
        app.execute(box, "init")
    state = box / "store.json"
    value = json.loads(state.read_text())
    value["state"]["current"] = "0" * 64
    state.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="invalid_store"):
        app.execute(box, "status")
    assert (box / "active.json").read_bytes() == before


def test_previous_pack_must_match_before_rollback(box, live):
    newer = candidate(box, "new", sample(2), live["target"])
    app.execute(box, "apply", **reviewed(box, newer))
    args = {"expected": newer["target"], "target": live["target"]}
    proposal = reviewed(box, args)
    (box / app.archived(live["target"])).write_bytes((box / "active.json").read_bytes())
    with pytest.raises(ValueError, match="digest_mismatch"):
        app.execute(box, "apply", **proposal)
    assert app.digest((box / "active.json").read_bytes()) == newer["target"]


def test_declines_malformed_tokens_and_recursive_state(box, live):
    spec = sample()
    spec["vectors"]["A/B"] = spec["vectors"]["invoice"]
    with pytest.raises(ValueError, match="token"):
        app.execute(box, "preview", **candidate(box, "bad", spec, live["target"]))
    (box / "store.json").write_bytes(b"[" * 1100 + b"]" * 1100)
    with pytest.raises(ValueError, match="invalid_json|invalid_store"):
        app.execute(box, "status")
