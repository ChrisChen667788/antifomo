"""Bounded BGE / SQLite checkpoint exercise using the actual V4 service and only synthetic evidence."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from math import ceil
from pathlib import Path
from threading import Barrier
from time import monotonic
from types import SimpleNamespace

from v4_retrieval import ROOT

N = 1200
TEMPLATES = [
    "出具验收报告",
    "确认回款时间",
    "补充投标材料",
    "审核报价折扣",
    "跟进售后工单",
    "核查项目范围",
    "确认故障响应",
    "复核迁移记录",
]


def source():
    return {
        "documents": [
            {
                "id": "synthetic",
                "volume": "one",
                "rows": [
                    {
                        "ref": str(i),
                        "effective": f"P-{i:04d} {TEMPLATES[i % len(TEMPLATES)]}",
                        "location": str(i),
                        "mode": "text",
                        "usable": True,
                        "page": i // 10 + 1,
                    }
                    for i in range(N)
                ],
            }
        ]
    }


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def save(conn, state, snapshot):
    payload = json.dumps(
        [state, snapshot], ensure_ascii=False, separators=(",", ":")
    ).encode()
    checksum = sha256(payload).hexdigest()
    with conn:
        conn.execute(
            "insert or replace into fixture values(1,?,?)", (payload, checksum)
        )
    return {"bytes": len(payload), "sha256": checksum}


def read(conn):
    raw, expected = conn.execute(
        "select body,checksum from fixture where id=1"
    ).fetchone()
    check(sha256(raw).hexdigest() == expected, "corrupt checkpoint")
    return json.loads(raw)


def query(state, snapshot, text):
    from app.services import commercial_v4_retrieval as r

    cmd = SimpleNamespace(
        historical=None,
        volume=None,
        query=text,
        filters=False,
        domain="",
        expand=False,
        hybrid=True,
        rerank=False,
    )
    start = monotonic()
    result = r.query(cmd, state, snapshot, None, datetime.now(UTC))
    view = result["groups"][0]
    return {
        "ms": round((monotonic() - start) * 1000),
        "path": result["path"],
        "semantic": view["semantic"],
        "top": view["top"],
    }


def change(action, state, snapshot):
    from app.services import commercial_v4_retrieval as r

    r.change(
        SimpleNamespace(action=action), state, snapshot, {}, None, datetime.now(UTC)
    )


def saturation(state, snapshot):
    """Controlled busy encoder and full queue, only in this isolated process."""
    from app.services import commercial_v4_bge as bge

    previous = os.getenv("AF_DOCUMENT_BGE_QUEUE_MS")
    try:
        with bge._LOCK:
            os.environ["AF_DOCUMENT_BGE_QUEUE_MS"] = "25"
            expired = query(state, snapshot, "验收报告")
            check(
                expired["ms"] >= 24
                and expired["path"] == "fallback"
                and expired["top"],
                "timeout",
            )
            with bge._WAITERS, bge._WAITERS, bge._WAITERS:
                os.environ["AF_DOCUMENT_BGE_QUEUE_MS"] = "5000"
                full = query(state, snapshot, "验收报告")
                check(
                    full["ms"] < 5000 and full["path"] == "fallback" and full["top"],
                    "queue full",
                )
    finally:
        if previous is None:
            os.environ.pop("AF_DOCUMENT_BGE_QUEUE_MS", None)
        else:
            os.environ["AF_DOCUMENT_BGE_QUEUE_MS"] = previous
    recovered = query(state, snapshot, "验收报告")
    check(
        recovered["path"] == "hybrid" and recovered["semantic"] > 0, "did not recover"
    )
    return {
        "controlled": True,
        "wait_25ms": expired,
        "three_waiters": full,
        "recovered": recovered,
    }


def build(conn):
    import torch

    torch.set_num_threads(1)
    from app.services import commercial_v4_retrieval as r

    conn.execute("create table fixture(id integer primary key,body blob,checksum text)")
    state, snapshot = {}, source()
    start = monotonic()
    for i in range(0, N, 8):
        change("build", state, snapshot)
        if i in (0, 8, 24) or (i + 8) % 80 == 0:
            print("built", i + 8, "in", round(monotonic() - start, 2), flush=True)
    change("activate", state, snapshot)
    activated = state["active"]
    check(
        activated["id"] == r.bge.IDENTITY and len(activated["vectors"]) == N,
        "BGE unavailable",
    )
    distinct = len(set(activated["vectors"].values()))
    footprint = len(
        json.dumps(
            {
                **snapshot,
                "retrieval": {
                    name: activated for name in ("active", "shadow", "previous")
                },
            },
            ensure_ascii=False,
        ).encode()
    )
    check(footprint < 6000000, "document record budget exceeded")
    elapsed = round((monotonic() - start) * 1000)
    result = {
        "model": activated["id"],
        "queue_ms": r.bge.queue_ms(),
        "dimension": activated["dimension"],
        "count": N,
        "format": r.bge.FORMAT,
        "three_index_record_bytes": footprint,
        "distinct": distinct,
        "elapsed_ms": elapsed,
        "checkpoint": save(conn, state, snapshot),
    }
    recovered, docs = read(conn)
    check(recovered == state and docs == snapshot, "restore")
    serial = query(recovered, docs, "验收报告")
    check(serial["path"] == "hybrid" and serial["semantic"] > 0, "semantic search")
    result["serial"] = serial
    bursts = []
    width = 4
    rounds = 4
    with ThreadPoolExecutor(max_workers=width) as pool:

        def run(index):
            barrier.wait(timeout=60)
            return query(recovered, docs, TEMPLATES[index % len(TEMPLATES)])

        for batch in range(rounds):
            barrier = Barrier(width)
            bursts.extend(pool.map(run, range(batch * width, (batch + 1) * width)))
    times = sorted(r["ms"] for r in bursts)
    result["concurrency"] = {
        "clients": width,
        "rounds": rounds,
        "paths": dict(Counter(v["path"] for v in bursts)),
        "p50_ms": times[ceil(len(times) * 0.5) - 1],
        "p95_ms": times[ceil(len(times) * 0.95) - 1],
        "all_nonempty": all(v["top"] for v in bursts),
        "rows": bursts,
    }
    check(result["concurrency"]["all_nonempty"], "empty result")
    result["saturation"] = saturation(recovered, docs)
    check(query(recovered, docs, "P-0000")["top"] == ["0"], "missing positive control")
    docs["documents"][0]["rows"][0]["usable"] = False
    blocked = query(recovered, docs, "P-0000")
    check(not blocked["top"] and blocked["path"] == "fallback", "stale permission")
    result["revoked"] = blocked
    result["revoked_checkpoint"] = save(conn, recovered, docs)
    return result


def remove(conn):
    state, snapshot = read(conn)
    check("0" in state["active"]["vectors"], "missing stale control")
    stale = query(state, snapshot, "P-0000")
    check(stale["path"] == "fallback" and not stale["top"], "reopened stale index")
    change("purge", state, snapshot)
    snapshot["documents"][0]["rows"].pop(0)
    return {"after_restart": stale, "purged_checkpoint": save(conn, state, snapshot)}


def verify(conn):
    state, snapshot = read(conn)
    check(not state and len(snapshot["documents"][0]["rows"]) == N - 1, "purge failed")
    removed = query(state, snapshot, "P-0000")
    survivor = query(state, snapshot, "P-0001")
    check(
        removed["path"] == "fallback"
        and not removed["top"]
        and survivor["top"] == ["1"],
        "restart mismatch",
    )
    return {
        "after_second_restart": removed,
        "survivor": survivor,
        "remaining": N - 1,
        "active_indices": len(state),
        "integrity": conn.execute("pragma integrity_check").fetchone()[0],
    }


def main():
    name = (
        "v4-scale-queue.json"
        if os.getenv("AF_DOCUMENT_BGE_QUEUE_MS")
        else "v4-scale.json"
    )
    output = ROOT / "output/acceptance" / name
    output.parent.mkdir(parents=True, exist_ok=True)
    functions = {"build": build, "remove": remove, "verify": verify}
    if len(sys.argv) == 1:
        result = {
            "synthetic": True,
            "embeddings": "BGE-large-zh",
            "storage": "isolated SQLite checkpoint",
        }
        with tempfile.TemporaryDirectory() as work:
            for stage in functions:
                subprocess.run(
                    [sys.executable, "-B", str(Path(__file__).resolve()), stage],
                    cwd=work,
                    check=True,
                    timeout=1200,
                )
                result[stage] = json.loads((Path(work) / stage).read_text())
                output.write_text(
                    json.dumps(result, ensure_ascii=False, indent=2) + "\n"
                )
        print("passed", flush=True)
        return
    stage = sys.argv[1]
    check(
        os.getcwd().startswith(str(Path(tempfile.gettempdir()).resolve()) + os.sep),
        "not temporary",
    )
    connection = sqlite3.connect("isolated.sqlite")
    try:
        connection.execute("pragma synchronous=FULL")
        checkpoint = functions[stage](connection)
        Path(stage).write_text(json.dumps(checkpoint))
    finally:
        connection.close()


if __name__ == "__main__":
    main()
