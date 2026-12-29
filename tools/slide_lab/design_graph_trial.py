"""An offline disposable MemOS graph experiment. No external input journal or DSN."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

from .catalog import save
from .decision import FEATURES, Scope, _hash
from .design_graph import query
from .evolution_runtime import _clean
from .personal import library

SOURCE = Scope("synthetic", "lab", "pilot", "client1", "retail", "review")
TARGET = replace(SOURCE, project="rollout")


def _sample(tag, tick, *, scope=SOURCE, prior=None, **fields):
    def key(part):
        return _hash(f"synthetic-{tag}-{part}".encode())

    return {
        **asdict(scope),
        "at": tick,
        "id": key(tick),
        "subject": key("subject"),
        "family": key("family"),
        "cue": "architecture",
        "selected": key("a"),
        "rejected": key("b"),
        "delta": [0.5] * len(FEATURES),
        "final": "",
        "reason": ["icon"],
        "change": "icon",
        "supersedes": prior["id"] if prior else "",
        "withdraw": False,
        "shared": True,
        **fields,
    }


def stages(root):
    """Append hand-authored test fixtures. Never call the personal training intake."""
    first = _sample("a", 1)
    correction = _sample(
        "a",
        3,
        prior=first,
        selected=first["rejected"],
        rejected=first["selected"],
        reason=["balance", "tone"],
        change="reflow",
        final=_hash(b"synthetic-final"),
    )
    unshared = _sample("a", 5, prior=correction, shared=False)
    restored = _sample("a", 6, prior=unshared, change="palette")
    second = _sample("b", 2, scope=TARGET, reason=["tone"], change="contrast")
    rows = [
        _sample("c", 1, scope=replace(SOURCE, client="client2")),
        _sample("d", 1, scope=replace(SOURCE, industry="telecom")),
        _sample("e", 1, shared=False),
        _sample("f", 2**50),
    ]
    for name, events, expected in (
        ("initial", [first, second], (2, 2, 0)),
        ("correction", [correction], (2, 3, 1)),
        ("revoke", [unshared], (1, 1, 0)),
        ("reconsent", [restored], (2, 2, 0)),
        ("withdraw", [_sample("a", 7, prior=restored, withdraw=True)], (1, 1, 0)),
        (
            "clear",
            [_sample("b", 8, scope=TARGET, prior=second, withdraw=True)],
            (0, 0, 0),
        ),
    ):
        rows.extend(events)
        with library(root, SOURCE.owner, SOURCE.space, SOURCE.audience) as d:
            save(d / "decisions.v1", rows)
        graph = query(root, TARGET, transfer=True)
        counts = graph["summary"]
        if tuple(counts[k] for k in ("subjects", "revisions", "adopted")) != expected:
            raise RuntimeError("unexpected local visibility")
        if any(
            s["subject"] not in {first["subject"], second["subject"]}
            for s in graph["stories"]
        ):
            raise RuntimeError("foreign decision")
        replay = query(root, TARGET, transfer=True, at=1)
        if bool(replay["stories"]) != (name in {"initial", "correction"}):
            raise RuntimeError("revoked history")
        if (
            replay["stories"]
            and replay["stories"][0]["history"][0]["id"] != first["id"]
        ):
            raise RuntimeError("incorrect replay")
        yield name, graph


@contextmanager
def _cluster(work, binaries, user):
    if len(os.fsencode(work / ".s.PGSQL.5432")) >= 104:
        raise ValueError("shorter scratch path required for Unix socket")
    env = _clean(work)
    data = work / "db"
    args = ["-D", str(data)]
    if not data.exists():
        subprocess.run(
            [
                binaries / "initdb",
                *args,
                "--auth-local=trust",
                "--auth-host=reject",
                "-U",
                user,
                "--no-locale",
                "-E",
                "UTF8",
                "--no-sync",
            ],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            timeout=120,
            check=True,
        )
    # No TCP. Only this new 0700 directory can contain the private socket.
    proc = subprocess.Popen(
        [binaries / "postgres", *args, "-p", "5432", "-h", "", "-k", str(work)],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        for _ in range(600):
            if proc.poll() is not None:
                raise RuntimeError("temporary database startup failed")
            pid = data / "postmaster.pid"
            if pid.is_file() and pid.read_text().rstrip().endswith("ready"):
                if not (work / ".s.PGSQL.5432").is_socket():
                    raise RuntimeError("no temporary socket")
                yield
                return
            time.sleep(0.05)
        raise TimeoutError("database not ready")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def run(scratch, binaries, source, deps):
    with tempfile.TemporaryDirectory(prefix="g", dir=scratch) as tmp:
        work = Path(tmp).resolve()
        series = dict(stages(work))
        save(work / "stages.json", series)
        user = "af_trial_" + uuid4().hex
        worker = Path(__file__).resolve().with_name("design_graph_worker.py")
        # Real stop / start, independent interpreters and database pools.
        for phase in ("populate", "resume"):
            with _cluster(work, binaries, user):
                subprocess.run(
                    [sys.executable, "-IB", worker, source, phase, user, *deps],
                    cwd=work,
                    env=_clean(work),
                    stdin=subprocess.DEVNULL,
                    timeout=180,
                    check=True,
                )
        result = json.loads((work / "stats.json").read_text())
        return {"synthetic_only": True, "example": series["correction"], **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("scratch", "binaries", "source", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--deps", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("use a new output path")
    data = run(
        *[p.resolve(strict=True) for p in (args.scratch, args.binaries, args.source)],
        [p.resolve(strict=True) for p in args.deps],
    )
    with args.output.open("x") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
