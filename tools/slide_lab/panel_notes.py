"""One explicit explanation for a group, never additional pairwise targets."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .catalog import digest, save
from .panel import _current, scope_for
from .panel_eval import _register
from .personal import library
from .trials import _read

PROBES = {
    "rim_highlight": "rims",
    "overall_light": "lighting",
    "tone": "palette",
    "silhouette": "small_size",
}


def _events(session, root, owner, space, finish):
    rows, register = _register(session, root, owner, space)
    ids = set()
    for row in rows:
        if row["partition"] != "train" or row["axis"] != "material":
            continue
        record = register.get(row["q"])
        if not record or record["vote"]["choice"] not in ("A", "B"):
            continue
        n = int(record["vote"]["choice"] == "B")
        if ("sapphire" if n != row["left"] else "porcelain") != finish:
            continue
        pair = [k[:32] for k in row["images"]]
        ev = _current(root, scope_for(owner, space, row), row["family"], pair)
        if (
            ev
            and not ev["withdraw"]
            and ev["id"] == record["event"]
            and ev["selected"] == pair[n]
        ):
            ids.add(ev["id"])
    return ids


def _file(folder, session):
    return folder / ("explanation-" + session["batch"] + ".json")


def annotate(session, root, *, owner, space, finish, reason, confirmed):
    if (
        confirmed is not True
        or finish not in ("sapphire", "porcelain")
        or reason not in PROBES
    ):
        raise ValueError("confirmed explanation required")
    ids = sorted(_events(session, root, owner, space, finish))
    if not ids:
        raise ValueError("no current matching training choices")
    with library(root, owner, space, "review") as folder:
        path = _file(folder, session)
        notes = _read(path, 1024**2) if path.exists() else []
        note = {"events": ids, "reason": reason, "finish": finish}
        if notes and all(notes[-1][k] == v for k, v in note.items()):
            return False
        save(path, [*notes, {**note, "at": int(time.time())}])
    return True


def read(session, root, *, owner, space):
    """Do not revive an older explanation on later withdrawal or reversal."""
    from .panel import verify

    verify(session)
    with library(root, owner, space, "review") as folder:
        path = _file(folder, session)
        notes = _read(path, 1024**2) if path.exists() else []
    if not notes:
        return None
    note = notes[-1]
    current = _events(session, root, owner, space, note["finish"])
    if not current or current != set(note["events"]):
        return None
    return {
        "scope": "clause_search_icon",
        "reason": note["reason"],
        "finish": note["finish"],
        "training_references": len(current),
        "additional_votes": 0,
        "suggested_test": PROBES[note["reason"]],
        "outcome": note.get("outcome", "unreviewed"),
        "adopted": note.get("outcome") in ("polish", "satin"),
        "final_sha256": note.get("proofs", {}).get(note.get("outcome")),
    }


def complete(session, root, *, owner, space, study, outcome, confirmed):
    """Attach a verified render pair to the explanation; never infer adoption."""
    if confirmed is not True or outcome not in ("satin", "polish", "defer", "reject"):
        raise ValueError("explicit result required")
    current = read(session, root, owner=owner, space=space)
    if not current or current["suggested_test"] != "rims":
        raise ValueError("requires a current highlight explanation")
    results = _read(study / "verification.json", 256 * 1024)
    proofs = {}
    for finish in ("satin", "polish"):
        filename = finish + ".png"
        sha = digest(study / filename)
        row = results[finish]
        if row["recipe"]["finish"] != finish or row["files"][filename] != sha:
            raise ValueError("different finish")
        proofs[finish] = sha
    if proofs["satin"] == proofs["polish"]:
        raise ValueError("identical alternatives")
    ids = sorted(_events(session, root, owner, space, current["finish"]))
    with library(root, owner, space, "review") as folder:
        path = _file(folder, session)
        notes = _read(path, 1024**2)
        prior = notes[-1]
        if not ids or prior["events"] != ids or prior["reason"] != current["reason"]:
            raise ValueError("stale explanation")
        if prior.get("outcome") == outcome and prior.get("proofs") == proofs:
            return False
        save(
            path,
            [
                *notes,
                {
                    **prior,
                    "at": int(time.time()),
                    "change": "rim_roughness",
                    "proofs": proofs,
                    "outcome": outcome,
                },
            ],
        )
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--owner", required=True)
    p.add_argument("--space", required=True)
    p.add_argument("--finish", choices=("porcelain", "sapphire"))
    p.add_argument("--reason", choices=sorted(PROBES))
    p.add_argument("--confirmed", action="store_true")
    p.add_argument("--erase", action="store_true")
    p.add_argument("--study", type=Path)
    p.add_argument("--outcome", choices=("satin", "polish", "defer", "reject"))
    a = p.parse_args()
    session = _read(a.key, 4 * 1024**2)
    scope = {"owner": a.owner, "space": a.space}
    if a.study or a.outcome:
        if not a.study or not a.outcome or a.reason or a.finish or a.erase:
            p.error("specify only --study and --outcome with explicit confirmation")
        complete(
            session,
            a.root,
            **scope,
            study=a.study,
            outcome=a.outcome,
            confirmed=a.confirmed,
        )
    elif a.erase:
        from .panel import verify

        verify(session)
        if not a.confirmed or a.reason or a.finish:
            p.error("erasure requires explicit confirmation alone")
        with library(a.root, a.owner, a.space, "review") as folder:
            _file(folder, session).unlink(missing_ok=True)
    elif a.reason or a.finish:
        annotate(
            session,
            a.root,
            **scope,
            finish=a.finish,
            reason=a.reason,
            confirmed=a.confirmed,
        )
    print(json.dumps(read(session, a.root, **scope)))


if __name__ == "__main__":
    main()
