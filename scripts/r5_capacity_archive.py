"""Preserve an active local capacity trial, including a resumable SQLite checkpoint."""

import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import time
from tempfile import NamedTemporaryFile, TemporaryDirectory

from r5_capacity_trial import atomic_json, read_status


def sqlite_backup(source, target):
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        reader = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        writer = sqlite3.connect(tmp)
        try:
            reader.backup(writer, pages=256, sleep=0.05)
        finally:
            writer.close()
            reader.close()
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def checkpoint(source, archive, receipt):
    anchor = archive / "checkpoint.json"
    previous = json.loads(anchor.read_text())["directory"] if anchor.exists() else "b"
    slot = "a" if previous == "b" else "b"
    dest = archive / slot
    dest.mkdir(mode=0o700, exist_ok=True)
    # Completed cycle observations depend on runtime rows. Copy those rows second.
    sqlite_backup(source / "observations.sqlite", dest / "observations.sqlite")
    sqlite_backup(source / "runtime.sqlite", dest / "runtime.sqlite")
    shutil.copyfile(source / "profile.json", dest / "profile.json")
    atomic_json(dest / "receipt.json", receipt)
    atomic_json(anchor, {"directory": slot, "through": receipt["updated_at"]})


def preserve(args):
    archive, source = args.archive.resolve(), args.trial.resolve()
    if source == archive or source in archive.parents or archive in source.parents:
        raise SystemExit("Choose separate source and archive directories.")
    archive.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (archive / ".archive.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen = archive.parent / "frozen"
        expected = json.loads((source / "profile.json").read_text())["file_hashes"]
        if not frozen.exists():
            with TemporaryDirectory(dir=archive.parent) as staging:
                snapshot = Path(staging) / "frozen"
                shutil.copytree(args.frozen, snapshot, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                snapshot.rename(frozen)
        files = {}
        for name in expected:
            parent = "scripts" if name == "r5_capacity_trial.py" else "backend/app/services"
            files[name] = sha256((frozen / parent / name).read_bytes()).hexdigest()
        if files != expected:
            raise SystemExit("Mismatch between frozen archive and original trial deployment.")
        atomic_json(archive / "source.json", {"runtime_directory": str(source)})
        tick = None
        while True:
            receipt = json.loads((source / "receipt.json").read_text())
            if receipt["deployment"] != json.loads((source / "profile.json").read_text()):
                raise SystemExit("The deployment profile does not match the measured receipt.")
            status = read_status(source)
            complete = (
                receipt["status"] == "passed"
                and receipt["continuous_observed_seconds"] >= receipt["target_seconds"]
            )
            if (
                tick is None
                or time.monotonic() - tick >= 600
                or complete
                or status["status"] == "interrupted"
            ):
                checkpoint(source, archive, receipt)
                tick = time.monotonic()
            atomic_json(archive / "status.json", status)
            if complete:
                atomic_json(args.final_receipt, receipt)
                return
            if status["status"] == "interrupted":
                raise SystemExit(
                    "Trial interrupted. Its last checkpoint and status are available in the archive."
                )
            if args.once:
                return
            time.sleep(60)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("--frozen", type=Path, required=True)
    p.add_argument("--final-receipt", type=Path, required=True)
    p.add_argument("--once", action="store_true")
    preserve(p.parse_args())
