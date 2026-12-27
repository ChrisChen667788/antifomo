"""An isolated POSIX store for verified native static embeddings, never executable archives."""

import argparse
import fcntl
import json
import math
import os
import re
import secrets
import stat
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services import commercial_v4_retrieval as retrieval

MAX = 8_000_000
HEX = re.compile(r"[a-f0-9]{64}")
INPUT = re.compile(r"input-[a-zA-Z0-9_-]{1,48}\.json")
ACTIVE = "active.json"
STATE = "store.json"
FORMAT = "af-static-table/1"
# Distinct surface forms make literal-only matching impossible.
CASES = (("invoice", "发票"), ("acceptance", "验收"), ("renewal", "续约"))


def require(test, code):
    if not test:
        raise ValueError(code)


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate_key")
    return d


def parse(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, ValueError, RecursionError, OverflowError):
        raise ValueError("invalid_json") from None


@contextmanager
def directory(path):
    root = Path(path)
    require(
        root.is_absolute() and len(root.parts) > 1 and ".." not in root.parts,
        "absolute_physical_directory_required",
    )
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in root.parts[1:]:
            new = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = new
        info = os.fstat(fd)
        require(
            info.st_uid == os.geteuid() and info.st_mode & 0o077 == 0,
            "private_directory_required",
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("store_busy") from None
        yield fd
    finally:
        os.close(fd)


def read(fd, name, *, optional=False, limit=MAX):
    require("/" not in name and name not in (".", ".."), "invalid_name")
    try:
        file = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    except FileNotFoundError:
        if optional:
            return None
        raise ValueError("file_missing") from None
    with os.fdopen(file, "rb") as stream:
        info = os.fstat(file)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.geteuid()
            and info.st_nlink == 1
            and not info.st_mode & 0o022,
            "unsafe_file",
        )
        require(0 < info.st_size <= limit, "file_size")
        raw = stream.read(limit + 1)
        require(len(raw) == info.st_size, "file_changed")
        return raw


def replace(fd, name, raw):
    temp = ".afstage-" + secrets.token_hex(16)
    file = os.open(
        temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd
    )
    try:
        with os.fdopen(file, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(file)
        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def model(raw, identity):
    require(digest(raw) == identity, "digest_mismatch")
    data = parse(raw)
    require(type(data) is dict and set(data) == {"dimension", "vectors"}, "table_shape")
    dim, vectors = data["dimension"], data["vectors"]
    require(
        type(dim) is int and 2 <= dim <= 256 and type(vectors) is dict and vectors,
        "dimension",
    )
    for key, values in vectors.items():
        require(1 <= len(key) <= 64 and retrieval.tokens(key) == {key}, "token")
        require(
            type(values) is list
            and len(values) == dim
            and all(
                type(v) in (int, float) and abs(v) <= 1e6 and math.isfinite(v)
                for v in values
            )
            and any(values),
            "invalid_vector",
        )
    return {**data, "tokenizer": retrieval.TOKENIZER, "id": identity}


def health(raw, identity):
    table = model(raw, identity)
    rows = {
        doc: {"text": doc, "ref": doc, "volume": "fixture", "negative": False}
        for _, doc in CASES
    }
    index = {
        "id": table["id"],
        "dimension": table["dimension"],
        "mark": retrieval.mark(rows),
        "tokenizer": retrieval.TOKENIZER,
        "vectors": {d: retrieval.vector(d, table) for d in rows},
    }
    require(retrieval.compatible(index, table, rows), "index_incompatible")
    for query, doc in CASES:
        result = retrieval.rank(rows, query, "fixture", [], {}, index, table)
        require(
            result["vector_used"] and not result["original"] and result["top"] == [doc],
            "semantic_health_failed",
        )
    return {
        "id": identity,
        "dimension": table["dimension"],
        "tokens": len(table["vectors"]),
        "tokenizer": retrieval.TOKENIZER,
        "queries": len(CASES),
    }


def archived(identity):
    require(isinstance(identity, str) and HEX.fullmatch(identity), "bad_identity")
    return "pack-" + identity + ".json"


def store(fd, state):
    replace(fd, STATE, encoded({"state": state, "checksum": digest(encoded(state))}))


def load(fd):
    envelope = parse(read(fd, STATE, limit=4096))
    require(
        type(envelope) is dict and set(envelope) == {"state", "checksum"},
        "invalid_store",
    )
    state = envelope["state"]
    require(
        type(state) is dict and envelope["checksum"] == digest(encoded(state)),
        "invalid_store",
    )
    require(
        set(state) == {"format", "nonce", "generation", "current", "prior", "pending"}
        and state["format"] == FORMAT
        and type(state["generation"]) is int
        and state["generation"] >= 0
        and isinstance(state["nonce"], str)
        and HEX.fullmatch(state["nonce"]),
        "invalid_store",
    )
    for k in ("current", "prior", "pending"):
        if state[k] is not None:
            archived(state[k])
    return state


def verify(fd, state):
    require(not state["pending"], "recovery_required")
    current = state["current"]
    raw = read(fd, ACTIVE, optional=True)
    if current is None:
        require(raw is None and state["prior"] is None, "unexpected_active")
        return None
    require(raw is not None and raw == read(fd, archived(current)), "active_changed")
    summary = health(raw, current)
    if state["prior"]:
        health(read(fd, archived(state["prior"])), state["prior"])
    return summary


def recover(fd, state):
    pending = state["pending"]
    require(pending, "nothing_to_recover")
    current = state["current"]
    data = read(fd, ACTIVE, optional=True)
    require(data is None or digest(data) in {current, pending}, "unexpected_active")
    if current:
        previous = read(fd, archived(current))
        health(previous, current)
        replace(fd, ACTIVE, previous)
    elif data is not None:
        os.unlink(ACTIVE, dir_fd=fd)
        os.fsync(fd)
    restored = {**state, "generation": state["generation"] + 1, "pending": None}
    verify(fd, restored)
    store(fd, restored)
    return restored


def prepare(fd, state, source, expected, target):
    require(expected == (state["current"] or "empty"), "old_digest_mismatch")
    if source is None:
        require(state["prior"] and target == state["prior"], "wrong_rollback_target")
        name = archived(target)
    else:
        require(INPUT.fullmatch(source), "invalid_input_name")
        name = source
    require(
        isinstance(target, str)
        and HEX.fullmatch(target)
        and target != state["current"],
        "bad_target",
    )
    raw = read(fd, name)
    summary = health(raw, target)
    if state["current"]:
        previous = health(read(fd, archived(state["current"])), state["current"])
        require(previous["dimension"] == summary["dimension"], "dimension_changed")
    handle = os.fstat(fd)
    binding = [
        FORMAT,
        handle.st_dev,
        handle.st_ino,
        state,
        name,
        summary,
        CASES,
        "rollback" if source is None else "install",
    ]
    return {
        "confirmation": digest(encoded(binding)),
        "target": summary,
        "mode": "rollback" if source is None else "install",
    }, raw


def postcheck(fd, updated):
    return verify(fd, updated)


def activate(fd, state, raw, target):
    immutable = archived(target)
    saved = read(fd, immutable, optional=True)
    if saved is None:
        replace(fd, immutable, raw)
    require(read(fd, immutable) == raw, "archive_changed")
    pending = {**state, "pending": target}
    store(fd, pending)
    try:
        replace(fd, ACTIVE, raw)
        updated = {
            **state,
            "generation": state["generation"] + 1,
            "current": target,
            "prior": state["current"],
        }
        postcheck(fd, updated)
        store(fd, updated)
    except Exception:
        # If the final metadata rename finished before fsync failed, leave the
        # verified new state intact. Otherwise restore only the saved good bytes.
        if load(fd) == pending:
            recover(fd, pending)
        raise
    return updated


def execute(root, action, *, source=None, expected=None, target=None, confirm=None):
    with directory(root) as fd:
        if action == "init":
            require(not os.listdir(fd), "directory_not_empty")
            state = {
                "format": FORMAT,
                "nonce": secrets.token_hex(32),
                "generation": 0,
                "current": None,
                "prior": None,
                "pending": None,
            }
            store(fd, state)
        else:
            state = load(fd)
        if action == "recover":
            require(
                expected == (state["current"] or "empty")
                and target == state["pending"],
                "recovery_mismatch",
            )
            state = recover(fd, state)
        if action == "status" and state["pending"]:
            return {
                "status": "recovery_required",
                "expected": state["current"] or "empty",
                "pending": state["pending"],
            }
        current = verify(fd, state)
        if action in {"preview", "apply"}:
            proposal, raw = prepare(fd, state, source, expected, target)
            if action == "preview":
                return {
                    **proposal,
                    "current": current,
                    "generation": state["generation"],
                }
            require(confirm == proposal["confirmation"], "review_changed")
            state = activate(fd, state, raw, target)
            current = verify(fd, state)
        else:
            require(action in {"status", "init", "recover"}, "unknown_action")
        return {
            "status": "ready" if current else "empty",
            "current": current,
            "prior": state["prior"],
            "generation": state["generation"],
            "embedding_file": ACTIVE if current else None,
            "system_changed": False,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "action", choices=["init", "status", "preview", "apply", "recover"]
    )
    cli.add_argument("directory")
    for name in ("source", "expected", "target", "confirm"):
        cli.add_argument("--" + name)
    args = vars(cli.parse_args())
    try:
        result = execute(args.pop("directory"), **args)
    except (ValueError, OSError, TypeError, OverflowError) as exc:
        reason = (
            str(exc)
            if isinstance(exc, ValueError) and re.fullmatch("[a-z_]+", str(exc))
            else "invalid_or_unsafe_store"
        )
        print(json.dumps({"status": "blocked", "reason": reason}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
