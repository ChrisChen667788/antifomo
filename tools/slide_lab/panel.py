"""Local blind sessions. Published HTML contains neither votes nor the answer key."""

from __future__ import annotations

import argparse
import json
import random
import secrets
from collections import Counter
from pathlib import Path

from .catalog import atomic, save
from .decision import REASONS, Scope, _hash, _ledger, _pixels, vector, vote, withdraw
from .panel_render import briefs, digest
from .personal import library
from .trials import _read

FORMAT = "af-panel-v1"
# Fixed before collecting any responses. Neither split is selected by score.
HOLD_CLIENT = {"demo05", "demo07", "demo09", "demo12"}
HOLD_TOPIC = {"exception", "metrics", "hosting", "retrieval"}


def split(row):
    client = row["client"] in HOLD_CLIENT
    topic = row["family"] in HOLD_TOPIC
    return (
        ("both" if topic else "client") if client else ("topic" if topic else "train")
    )


def _order(rows, seed):
    """Interleave roles and clients. Show every topic before repeating one."""
    rng = random.Random(seed)
    by_topic = {}
    for row in rows:
        by_topic.setdefault(row["family"], []).append(row)
    for bucket in by_topic.values():
        rng.shuffle(bucket)
    order = []
    while any(by_topic.values()):
        names = [k for k, v in by_topic.items() if v]
        rng.shuffle(names)
        while names:
            best = None
            for name in names:
                for n, row in enumerate(by_topic[name]):
                    same = sum(
                        (p["client"] == row["client"]) * 3
                        + (p["audience"] == row["audience"]) * 2
                        + (p["axis"] == row["axis"])
                        for p in order[-2:]
                    )
                    if best is None or same < best[0]:
                        best = same, name, n
            _, name, n = best
            order.append(by_topic[name].pop(n))
            names.remove(name)
    sides = [0, 1] * ((len(order) + 1) // 2)
    rng.shuffle(sides)
    return [(row, sides[i]) for i, row in enumerate(order)]


def _identity(rows):
    return digest(json.dumps(rows, sort_keys=True, allow_nan=False).encode())


def _png(file):
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 8 * 1024**2:
        raise ValueError("invalid slide")
    return file.read_bytes()


def separate(public, *private):
    public = public.resolve()
    for p in private:
        other = p.resolve()
        if other.is_relative_to(public) or public.is_relative_to(other):
            raise ValueError("keep private data outside published files")


def build(work, public, key, *, seed=None):
    separate(public, work, key)
    if key.exists() or public.exists() or work.is_symlink():
        raise ValueError("use fresh output paths")
    cases = list(briefs())
    proofs = {}
    for path in sorted(work.glob("*.json")):
        for name, meta in _read(path, 1024**2)["rows"].items():
            idx = (name, meta["side"])
            if idx in proofs:
                raise ValueError("duplicate proof")
            proofs[idx] = meta
    allowed = []
    excluded = Counter()
    seen = set()
    for row in cases:
        a, b = (proofs[row["id"], side] for side in (0, 1))
        if (a["page"], a["deck"].rsplit("-", 1)[0]) != (
            b["page"],
            b["deck"].rsplit("-", 1)[0],
        ):
            raise ValueError("different footers")
        if any(p["fail"] or "empty" in p["optical"]["issues"] for p in (a, b)):
            excluded["office"] += 1
            continue
        data = [_png(work / f"{row['id']}-{side}.png") for side in (0, 1)]
        if [digest(x) for x in data] != [a["sha"], b["sha"]]:
            raise ValueError("changed source")
        ids = {_pixels(x) for x in data}
        if len(ids) < 2 or ids & seen or vector(data[0]) == vector(data[1]):
            excluded["equivalent"] += 1
            continue
        seen.update(ids)
        allowed.append(row)
    if not allowed:
        raise ValueError("no safe pairs")
    (public / "assets").mkdir(parents=True)
    rows = []
    for n, (row, left) in enumerate(
        _order(allowed, secrets.randbits(128) if seed is None else seed), 1
    ):
        q = f"Q{n:03d}"
        images = []
        for tag, side in zip("AB", (left, 1 - left), strict=True):
            data = _png(work / f"{row['id']}-{side}.png")
            if digest(data) != proofs[row["id"], side]["sha"]:
                raise ValueError("changed during export")
            (public / "assets" / f"{q}-{tag}.png").write_bytes(data)
            images.append(digest(data))
        rows.append(dict(**row, q=q, images=images, left=left, partition=split(row)))
    session = {"batch": _identity(rows), "rows": rows}
    manifest = {
        "batch": session["batch"],
        "items": [{k: r[k] for k in ("q", "context", "role", "domain")} for r in rows],
    }
    template = Path(__file__).with_suffix(".html").read_text()
    atomic(
        public / "index.html",
        template.replace(
            "__PANEL__", json.dumps(manifest, ensure_ascii=True).replace("<", "\\u003c")
        ),
    )
    save(key, session)
    return {
        "pairs": len(rows),
        "excluded": dict(excluded),
        "strata": Counter(r["partition"] for r in rows),
        "axes": Counter(r["axis"] for r in rows),
    }


def verify(session):
    rows = session["rows"]
    if session["batch"] != _identity(rows) or not 0 < len(rows) <= 1000:
        raise ValueError("invalid local key")
    if any(
        row["q"] != f"Q{i:03d}" or row["partition"] != split(row)
        for i, row in enumerate(rows, 1)
    ):
        raise ValueError("invalid question")
    return rows


def images(public, row):
    if public.is_symlink() or (public / "assets").is_symlink():
        raise ValueError("invalid folder")
    pair = [_png(public / "assets" / f"{row['q']}-{tag}.png") for tag in "AB"]
    if [digest(x) for x in pair] != row["images"]:
        raise ValueError("proof mismatch")
    return pair


def validated(session, receipt):
    return validate_receipt(verify(session), session["batch"], receipt, FORMAT)


def validate_receipt(questions, batch, receipt, schema):
    rows = {r["q"]: r for r in questions}
    if (
        not isinstance(receipt, dict)
        or set(receipt) != {"format", "batch", "confirmed", "votes"}
        or receipt["format"] != schema
        or receipt["confirmed"] is not True
        or receipt["batch"] != batch
        or not isinstance(receipt["votes"], list)
        or not 0 < len(receipt["votes"]) <= len(rows)
    ):
        raise ValueError("wrong or unconfirmed ballot")
    seen = set()
    for v in receipt["votes"]:
        if (
            not isinstance(v, dict)
            or set(v) != {"q", "choice", "reasons", "revision"}
            or not isinstance(v["q"], str)
            or v["q"] not in rows
            or v["q"] in seen
            or v["choice"] not in ("A", "B", "tie", "skip", "withdraw")
            or type(v["revision"]) is not int
            or not 1 <= v["revision"] <= 1_000_000
            or not isinstance(v["reasons"], list)
            or not all(isinstance(x, str) and x in REASONS for x in v["reasons"])
            or len(set(v["reasons"])) != len(v["reasons"])
            or (v["choice"] not in ("A", "B") and v["reasons"])
        ):
            raise ValueError("invalid choice")
        seen.add(v["q"])
    return rows


def scope_for(owner, space, row):
    return Scope(
        owner, space, row["project"], row["client"], row["industry"], row["audience"]
    )


def _current(root, scope, family, pair):
    with library(root, scope.owner, scope.space, scope.audience) as folder:
        _, _, current = _ledger(folder, scope)
    found = [
        v
        for v in current.values()
        if v["project"] == scope.project
        and v["client"] == scope.client
        and v["industry"] == scope.industry
        and v["family"] == _hash(family.encode())
        and set(pair) == {v["selected"], v["rejected"]}
    ]
    if len(found) > 1:
        raise ValueError("ambiguous comparison")
    return found[0] if found else None


def import_votes(session, receipt, public, root, *, owner, space, confirmed):
    """Import into an isolated experiment. All validations precede writes.

    A local per-batch register tracks monotone edits, including abstentions. Only
    training votes enter the preference journal. A retry after a crash reconciles
    already committed journal writes before applying pending items.
    """
    if confirmed is not True:
        raise ValueError("operator confirmation required")
    separate(public, root)
    rows = validated(session, receipt)
    with library(root, owner, space, "review") as folder:
        # Use a distinct session lock below, never hold an audience lock recursively.
        path = folder / ("panel-" + session["batch"] + ".json")
    import fcntl
    import os

    with os.fdopen(
        os.open(
            path.with_suffix(".lock"), os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600
        ),
        "w",
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        register = _read(path, 1024**2) if path.exists() else {}
        journal = path.with_suffix(".pending")
        if journal.exists():
            interrupted = _read(journal, 1024**2)
            validated(session, interrupted)
            _apply(
                interrupted, path, journal, register, public, rows, root, owner, space
            )
            journal.unlink()
        changed = _apply(
            receipt, path, journal, register, public, rows, root, owner, space
        )
        journal.unlink(missing_ok=True)
        return {"changed": changed, **counts(session, register)}


def _apply(receipt, path, journal, register, public, rows, root, owner, space):
    pending = {}
    # A receipt and the private register may differ only in reason ordering.
    for v in receipt["votes"]:
        v = {**v, "reasons": sorted(v["reasons"])}
        q = v["q"]
        old = register.get(q)
        if old:
            before = old["vote"]
            if before == v:
                continue
            if before["revision"] >= v["revision"]:
                raise ValueError("stale or conflicting ballot")
        r = rows[q]
        scope = scope_for(owner, space, r)
        # Check every referenced image even for a test-only vote.
        images(public, r)
        pending[q] = (v, scope)
    if not pending:
        return 0
    save(journal, receipt)
    for q, (v, scope) in pending.items():
        r = rows[q]
        event = ""
        if r["partition"] == "train":
            pair = [sha[:32] for sha in r["images"]]
            prev = _current(root, scope, r["family"], pair)
            event = prev["id"] if prev else ""
            if v["choice"] in ("A", "B"):
                n = int(v["choice"] == "B")
                if (
                    not prev
                    or prev["withdraw"]
                    or prev["selected"] != pair[n]
                    or prev["reason"] != sorted(v["reasons"])
                ):
                    a, b = images(public, r)
                    event = vote(
                        root,
                        scope,
                        family=r["family"],
                        cue=r["cue"],
                        selected=(a, b)[n],
                        rejected=(b, a)[n],
                        confirmed=True,
                        reason=v["reasons"],
                        supersedes=event,
                    )
            elif prev and not prev["withdraw"]:
                event = withdraw(root, scope, event)
        register[q] = {"vote": v, "event": event}
    save(path, register)
    return len(pending)


def counts(session, register):
    rows = {r["q"]: r for r in verify(session)}
    decided = [
        rows[q]
        for q, entry in register.items()
        if entry["vote"]["choice"] in ("A", "B")
    ]
    return {
        "reviewed": sum(
            item["vote"]["choice"] != "withdraw" for item in register.values()
        ),
        "decisive": len(decided),
        "partitions": Counter(r["partition"] for r in decided),
        "clients": len({r["client"] for r in decided}),
        "industries": len({r["industry"] for r in decided}),
        "audiences": Counter(r["audience"] for r in decided),
        "topics": len({r["family"] for r in decided}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("work", type=Path)
    a = sub.add_parser("accept")
    a.add_argument("receipt", type=Path)
    a.add_argument("root", type=Path)
    a.add_argument("--owner", required=True)
    a.add_argument("--space", required=True)
    a.add_argument("--confirmed", action="store_true", required=True)
    for command in (b, a):
        command.add_argument("public", type=Path)
        command.add_argument("key", type=Path)
    args = parser.parse_args()
    separate(args.public, args.key)
    if args.command == "build":
        result = build(args.work, args.public, args.key)
    else:
        result = import_votes(
            _read(args.key, 4 * 1024**2),
            _read(args.receipt, 1024**2),
            args.public,
            args.root,
            owner=args.owner,
            space=args.space,
            confirmed=args.confirmed,
        )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
