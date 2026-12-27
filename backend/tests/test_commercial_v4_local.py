"""Bounded OCR / local pinned encoder invariants. No OCR install or tensor runtime needed."""

import subprocess
from datetime import UTC, datetime
from hashlib import sha256
from types import SimpleNamespace

import pytest
from app.services import commercial_v4_bge as bge
from app.services import commercial_v4_documents_extraction as extractor
from app.services import commercial_v4_retrieval as search
from fastapi import HTTPException


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("90", 90),
        ("60", 60),
        ("15", 15),
        ("14", 15),
        ("91", 15),
        ("-1", 15),
        ("NaN", 15),
        ("１8", 15),
    ],
)
def test_ocr_timeout_opt_in_and_release(monkeypatch, raw, expected):
    monkeypatch.setenv("AF_DOCUMENT_OCR_TIMEOUT_SECONDS", raw)
    monkeypatch.setattr(extractor, "renderer", lambda: "/fake")
    calls = []

    def fail(*args, timeout, **kwargs):
        calls.append(timeout)
        raise subprocess.TimeoutExpired("fixture", timeout)

    monkeypatch.setattr(extractor.subprocess, "run", fail)
    for ocr in (True, False):
        with pytest.raises(HTTPException) as unavailable:
            extractor.page(b"fake", 1, 0, ocr=ocr)
        assert unavailable.value.status_code == 503
    assert calls == [expected, 15]


def test_encoder_configuration_is_fixed_and_rechecked(monkeypatch, tmp_path):
    assert not bge.manifest("relative")
    monkeypatch.setenv("AF_DOCUMENT_BGE_DIR", str(tmp_path))
    table = tmp_path / "static.json"
    table.write_text('{"dimension":2,"vectors":{"test":[1,0]}}')
    monkeypatch.setenv("AF_DOCUMENT_EMBEDDINGS", str(table))
    assert search._model() is None
    for name in bge.FILES:
        (tmp_path / name).write_bytes(name.encode())
    assert search._model() is None
    monkeypatch.setattr(
        bge, "FILES", {name: sha256(name.encode()).hexdigest() for name in bge.FILES}
    )
    bge._verified.cache_clear()
    assert search._model()["id"] == bge.IDENTITY
    (tmp_path / "tokenizer.json").write_bytes(b"different")
    assert search._model() is None
    monkeypatch.delenv("AF_DOCUMENT_BGE_DIR")
    assert search._model()["dimension"] == 2


def test_batch_activation_authorization_and_fallback(monkeypatch):
    model = {"id": bge.IDENTITY, "dimension": bge.DIMENSION, "tokenizer": bge.TOKENIZER}
    monkeypatch.setattr(search, "_model", lambda: model)
    now = datetime.now(UTC)
    rows = [
        {
            "ref": str(i),
            "effective": f"training {i}",
            "page": 1,
            "usable": i != 9,
            "mode": "text",
            "location": "p1",
        }
        for i in range(10)
    ]
    source = {"documents": [{"id": "doc", "volume": "a", "rows": rows}]}
    calls = []

    def encode(_model, texts, *, query=False):
        calls.append((query, texts))
        return [[1] + [0] * (bge.DIMENSION - 1) for _ in texts]

    monkeypatch.setattr(bge, "encode", encode)
    state = {}

    def action(verb):
        search.change(SimpleNamespace(action=verb), state, source, {}, None, now)

    action("build")
    with pytest.raises(HTTPException):
        action("activate")
    action("build")
    action("activate")
    assert [len(t) for _, t in calls] == [8, 1]
    assert "9" not in state["active"]["vectors"]
    assert all("training 9" not in t for _, t in calls)
    cmd = SimpleNamespace(
        historical=None,
        volume=None,
        query="training",
        filters=False,
        domain="",
        expand=False,
        hybrid=True,
        rerank=False,
    )
    assert search.query(cmd, state, source, None, now)["path"] == "hybrid"
    assert calls[-1] == (True, ["training"])
    rows[1]["usable"] = False
    assert search.query(cmd, state, source, None, now)["path"] == "fallback"
    assert len(calls) == 3
    rows[1]["usable"] = True
    monkeypatch.setattr(bge, "encode", lambda *a, **kw: None)
    assert search.query(cmd, state, source, None, now)["path"] == "fallback"
    with pytest.raises(HTTPException) as exc:
        action("build")
    assert exc.value.status_code == 503
    assert "shadow" not in state


def test_three_full_bge_indices_fit_in_record_and_fail_closed_on_corruption():
    import json

    vector = [1, -1] + [0] * (bge.DIMENSION - 2)
    packed = bge.pack(vector)
    assert bge.cosine([1] + [0] * (bge.DIMENSION - 1), packed) == pytest.approx(2**-0.5)
    assert bge.unpack(packed[:-1] + "!") is None
    assert bge.unpack("0" * 64 + packed[64:]) is None
    assert bge.unpack(vector) is None
    vectors = {f"{i:064d}": packed for i in range(search.MAX_INDEX)}
    record = {k: {"vectors": vectors} for k in ("active", "shadow", "previous")}
    assert len(json.dumps(record).encode()) < 5500000


@pytest.mark.parametrize(
    "value,expected",
    [
        ("", 0),
        ("0", 0),
        ("-1", 0),
        ("1", 1),
        ("350", 350),
        ("5000", 5000),
        ("5001", 0),
        ("1.1", 0),
        ("７", 0),
    ],
)
def test_encoder_queue_is_opt_in_and_bounded(monkeypatch, value, expected):
    monkeypatch.setenv("AF_DOCUMENT_BGE_QUEUE_MS", value)
    assert bge.queue_ms() == expected


def test_encoder_queue_timeout_and_overflow_are_recoverable(monkeypatch):
    from threading import BoundedSemaphore, Lock

    slots = BoundedSemaphore(3)
    lock = Lock()
    monkeypatch.setattr(bge, "_LOCK", lock)
    monkeypatch.setattr(bge, "_WAITERS", slots)
    monkeypatch.setenv("AF_DOCUMENT_BGE_QUEUE_MS", "1")
    with lock:
        # No encoding, imports or inference when a waiter expires.
        for _ in range(4):
            assert bge.encode({"id": bge.IDENTITY}, ["synthetic"]) is None
        for _ in range(3):
            assert slots.acquire(blocking=False)
        assert not bge._acquire()
        for _ in range(3):
            slots.release()
    assert bge._acquire()
    lock.release()


def test_encoder_skips_wait_when_full_or_disabled(monkeypatch):
    from threading import BoundedSemaphore
    from unittest.mock import Mock, call

    lock = Mock()
    lock.acquire.side_effect = [False, False, False, True]
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(bge, "_LOCK", lock)
    monkeypatch.setattr(bge, "_WAITERS", slots)
    monkeypatch.delenv("AF_DOCUMENT_BGE_QUEUE_MS", raising=False)
    assert not bge._acquire()
    monkeypatch.setenv("AF_DOCUMENT_BGE_QUEUE_MS", "350")
    with slots:
        assert not bge._acquire()
    assert bge._acquire()
    assert lock.acquire.call_args_list == [call(blocking=False)] * 3 + [
        call(timeout=0.35)
    ]
    assert slots.acquire(blocking=False)
    slots.release()
