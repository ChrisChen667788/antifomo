"""Local, explicitly supervised pairwise ranking over actual slide renders.

This is an offline operator tool. Project codes are not an access-control system.
Use pseudonyms, one OS account per operator, and a separate private root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .catalog import save
from .personal import AUDIENCES, CUES, _slug, library
from .trials import _read
from .vision import _samples, inspect_image

REASONS = {
    "tone",
    "balance",
    "icon",
    "composition",
    "readability",
    "meaning",
    "brand",
    "density",
    "material",
    "hierarchy",
}
CHANGES = {
    "light",
    "dark",
    "reflow",
    "exception",
    "enlarge",
    "reduce",
    "contrast",
    "restore",
    "icon",
    "grid",
    "sequence",
    "palette",
    "layout",
    "none",
}
FEATURES = (
    "light",
    "chroma",
    "cool",
    "left_emphasis",
    "right_emphasis",
    "central_mass",
    "center_x",
    "center_y",
    "negative_space",
    "occupancy",
    "detail",
    "contrast_risk",
    "compact",
    "tight",
    "focal_peak",
    "bilateral",
    "vertical_rhythm",
)
DAY = 86400


@dataclass(frozen=True)
class Scope:
    owner: str
    space: str
    project: str
    client: str
    industry: str
    audience: str

    def __post_init__(self):
        for code in asdict(self).values():
            _slug(code)
        if self.audience not in AUDIENCES:
            raise ValueError("audience")


def vector(png: bytes):
    """No embeddings of names, text, votes or page position. All scalar features in [0,1]."""
    rgb = _samples(png)[0].astype(np.float32) / 255
    m = inspect_image(png)["metrics"]
    saturation = rgb.max(2) - rgb.min(2)
    # Relative visual emphasis. Color within the middle of the page is a
    # proxy for illustration placement, not a prediction of what the icon is.
    mid = rgb[122:398]
    base = np.median(np.concatenate([rgb[0], rgb[-1]]), axis=0)
    mass = np.linalg.norm(mid - base, axis=2) + 2 * saturation[122:398]
    shares = np.array([part.sum() for part in np.array_split(mass, 5, axis=1)])
    shares /= max(1, float(shares.sum()))
    rows = np.array([part.mean() for part in np.array_split(mass, 12, axis=0)])
    return (
        np.clip(
            [
                np.mean(rgb),
                4 * saturation.mean(),
                5 * (rgb[:, :, 2] - rgb[:, :, 0]).mean(),
                shares[0],
                shares[-1],
                shares[2],
                m["center_x"],
                m["center_y"],
                m["quiet_fraction"],
                m["occupied_fraction"],
                m["detail_fraction"],
                m["weak_detail_fraction"],
                m["compact_fraction"],
                m["tight_fraction"],
                shares.max(),
                1 - abs(shares[0] - shares[-1]),
                rows.std(),
            ],
            0,
            1,
        )
        .round(6)
        .tolist()
    )


def _key(text):
    if not isinstance(text, str) or not re.fullmatch("[0-9a-f]{32}", text):
        raise ValueError("identifier")
    return text


def _hash(data):
    return hashlib.sha256(data).hexdigest()[:32]


def _same_scope(row, scope):
    return all(row[key] == getattr(scope, key) for key in Scope.__annotations__)


def _pixels(data):
    # The display fingerprint ignores file metadata and PNG re-encoding.
    return _hash(_samples(data)[0].tobytes())


def _pairs(row):
    """Both old byte digests and new visible fingerprints, independent of family."""
    ids = [(row["selected"], row["rejected"], row["final"])]
    if "pixels" in row:
        ids.append(row["pixels"])
    return {
        frozenset((pick, rejected))
        for selected, rejected, final in ids
        for pick in (selected, final)
        if pick
    }


def _valid_delta(values):
    return (
        isinstance(values, list)
        and len(values) == len(FEATURES)
        and all(type(x) in (float, int) and -1 <= x <= 1 for x in values)
    )


def _validate(row):
    required = set(Scope.__annotations__) | {
        "id",
        "at",
        "family",
        "cue",
        "reason",
        "change",
        "selected",
        "rejected",
        "delta",
        "supersedes",
        "withdraw",
        "shared",
        "subject",
        "final",
    }
    if not isinstance(row, dict) or set(row) - {"pixels", "final_delta"} != required:
        raise ValueError("event schema")
    Scope(**{k: row[k] for k in Scope.__annotations__})
    for k in ["id", "family", "subject", "selected", "rejected"]:
        _key(row[k])
    for field in ("supersedes", "final"):
        if row[field] != "":
            _key(row[field])
    if "pixels" in row:
        pixels = row["pixels"]
        if (
            not isinstance(pixels, list)
            or len(pixels) != 3
            or pixels[0] == pixels[1]
            or pixels[2] == pixels[1]
            or bool(row["final"]) != bool(pixels[2])
        ):
            raise ValueError("render identities")
        for item in pixels[:2]:
            _key(item)
        if pixels[2] != "":
            _key(pixels[2])
    if "pixels" in row and bool(row["final"]) != ("final_delta" in row):
        raise ValueError("missing final features")
    if "final_delta" in row and (
        not row["final"]
        or row["final"] == row["rejected"]
        or not _valid_delta(row["final_delta"])
        or not any(row["final_delta"])
    ):
        raise ValueError("final preference")
    if (
        row["cue"] not in CUES
        or type(row["at"]) is not int
        or row["at"] <= 0
        or type(row["shared"]) is not bool
        or type(row["withdraw"]) is not bool
        or not isinstance(row["reason"], list)
        or len(row["reason"]) > len(REASONS)
        or not set(row["reason"]) <= REASONS
        or row["change"] not in CHANGES
        or row["selected"] == row["rejected"]
        or not _valid_delta(row["delta"])
    ):
        raise ValueError("event values")
    return row


def _ledger(folder, scope):
    path = folder / "decisions.v1"
    rows = _read(path, 8 * 1024**2) if path.exists() else []
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("journal")
    current = {}
    seen = set()
    for r in rows:
        _validate(r)
        if any(r[k] != getattr(scope, k) for k in ("owner", "space", "audience")):
            raise ValueError("wrong library")
        prev = current.get(r["subject"])
        if (
            r["id"] in seen
            or r["supersedes"] != (prev["id"] if prev else "")
            or (r["withdraw"] and (not prev or prev["withdraw"]))
            or (
                prev
                and (
                    prev["at"] > r["at"]
                    or any(prev[k] != r[k] for k in (*Scope.__annotations__, "family"))
                )
            )
        ):
            raise ValueError("broken history")
        seen.add(r["id"])
        current[r["subject"]] = r
    return path, rows, current


def vote(
    root,
    scope,
    *,
    family,
    cue,
    selected,
    rejected,
    confirmed,
    reason=(),
    change="none",
    final=None,
    shared=False,
    supersedes="",
):
    """One distinct comparison per subject. A revision must name its predecessor."""
    if confirmed is not True:
        raise ValueError("personal confirmation required")
    family = _hash(_slug(family).encode())
    a, b = _hash(selected), _hash(rejected)
    subject = _hash(
        json.dumps([asdict(scope), family, sorted([a, b])], sort_keys=True).encode()
    )
    rejected_vector = np.array(vector(rejected))
    diff = (vector(selected) - rejected_vector).round(6).tolist()
    pixels = [_pixels(selected), _pixels(rejected), ""]
    extra = {}
    if final is not None:
        pixels[2] = _pixels(final)
        if pixels[2] == pixels[1]:
            raise ValueError(
                "final slide was rejected; explicitly reverse the decision"
            )
        extra["final_delta"] = (vector(final) - rejected_vector).round(6).tolist()
    if not any(diff):
        raise ValueError("no measurable difference")
    event = _validate(
        dict(
            **asdict(scope),
            id=_hash(os.urandom(32)),
            subject=subject,
            family=family,
            cue=cue,
            at=int(time.time()),
            selected=a,
            rejected=b,
            reason=sorted(set(reason)),
            change=change,
            delta=diff,
            shared=shared,
            supersedes=supersedes,
            withdraw=False,
            final=_hash(final) if final is not None else "",
            pixels=pixels,
            **extra,
        )
    )
    with library(root, scope.owner, scope.space, scope.audience) as folder:
        path, rows, current = _ledger(folder, scope)
        if supersedes:
            prev = next((r for r in current.values() if r["id"] == supersedes), None)
            if (
                not prev
                or not _same_scope(prev, scope)
                or prev["family"] != family
                or prev["at"] > event["at"]
            ):
                raise ValueError("duplicate or stale revision")
            # Keep the journal identity stable even after a redesigned candidate.
            event["subject"] = prev["subject"]
        elif subject in current:
            raise ValueError("duplicate or stale revision")
        pairs = _pairs(event)
        if any(
            not r["withdraw"]
            and r["subject"] != event["subject"]
            and _same_scope(r, scope)
            and _pairs(r) & pairs
            for r in current.values()
        ):
            raise ValueError("duplicate comparison")
        if len(rows) >= 5000:
            raise ValueError("journal full")
        save(path, [*rows, event])
    return event["id"]


def withdraw(root, scope, event, *, erase=False):
    """Purge the full chain on erase. A tombstone never restores a prior decision."""
    with library(root, scope.owner, scope.space, scope.audience) as folder:
        path, rows, current = _ledger(folder, scope)
        old = next(
            (
                r
                for r in current.values()
                if r["id"] == _key(event) and _same_scope(r, scope)
            ),
            None,
        )
        if not old:
            raise ValueError("not current")
        if erase:
            rows = [r for r in rows if r["subject"] != old["subject"]]
        else:
            if old["withdraw"] or len(rows) >= 5000:
                raise ValueError("invalid withdrawal")
            rows.append(
                {
                    **old,
                    "id": _hash(os.urandom(32)),
                    "withdraw": True,
                    "at": max(old["at"], int(time.time())),
                    "supersedes": event,
                }
            )
        save(path, rows)
        return None if erase else rows[-1]["id"]


def recall(root, scope, *, transfer=False, at=None):
    """Only same client and industry. Both writer and reader must opt in to cross projects."""
    with library(root, scope.owner, scope.space, scope.audience) as folder:
        _, rows, _ = _ledger(folder, scope)
    now = int(time.time()) if at is None else at
    visible = {}
    for row in rows:
        if row["industry"] != scope.industry or row["client"] != scope.client:
            continue
        subject = row["subject"]
        # A later withdrawal or loss of sharing revokes past access too. Future
        # re-consent cannot restore a revoked historical vote.
        permitted = row["project"] == scope.project or (
            transfer is True and row["shared"]
        )
        if row["withdraw"] or not permitted:
            visible.pop(subject, None)
        elif row["at"] <= now:
            visible[subject] = row
    return list(visible.values())


def _effective(row):
    # v1 recorded only the final digest. Preserve the actual initial A/B
    # comparison when no final features exist, never invent a missing vector.
    return row.get("final_delta", row["delta"])


def _independent(rows, now):
    """Deduplicate legacy and transferred votes before scoring or fitting."""
    seen, result = set(), []
    fields = [key for key in Scope.__annotations__ if key != "project"]
    if len({tuple(row[k] for k in fields) for row in rows}) > 1:
        raise ValueError("mixed preference scopes")
    # Later journal entries win timestamp ties, even within the same second.
    chronological = sorted(rows, key=lambda r: r["at"])
    for row in reversed(chronological):
        if _validate(row)["withdraw"] or row["at"] > now:
            raise ValueError("stale input")
        keys = _pairs(row)
        if not seen.intersection(keys) and row["final"] != row["rejected"]:
            result.append(row)
        seen.update(keys)
    return result[::-1]


def _folds(rows):
    """Group connected families, including shared rendered assets across families."""
    roots = list(range(len(rows)))

    def root(i):
        while roots[i] != i:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    seen = {}
    for i, row in enumerate(rows):
        keys = [("family", row["family"])]
        keys.extend(
            ("render", k)
            for k in (
                row["selected"],
                row["rejected"],
                row["final"],
                *row.get("pixels", ()),
            )
            if k
        )
        for k in keys:
            roots[root(i)] = root(seen.setdefault(k, i))
    return [root(i) for i in range(len(rows))]


def fit(rows, *, cue="general", now=None):
    """Regularized Bradley-Terry, no intercept. One independent vote per family in aggregate."""
    if cue not in CUES:
        raise ValueError("cue")
    now = int(time.time()) if now is None else now
    rows = _independent(rows, now)
    if not rows:
        return np.zeros(len(FEATURES))
    from collections import Counter

    counts = Counter(r["family"] for r in rows)
    x = np.asarray([_effective(r) for r in rows]) * 4
    wt = np.array(
        [
            2 ** (-(now - r["at"]) / (180 * DAY))
            * (1 if cue in ("general", r["cue"]) else 0.4)
            / counts[r["family"]]
            for r in rows
        ]
    )
    w = np.zeros(x.shape[1])
    for _ in range(16):
        p = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        h = np.eye(x.shape[1]) * 2 + x.T @ ((wt * p * (1 - p))[:, None] * x)
        w += np.linalg.solve(h, x.T @ (wt * p) - 2 * w)
    return w


def evaluate(rows):
    now = int(time.time())
    rows = _independent(rows, now)
    folds = _folds(rows)
    correct = abstain = 0
    models = {}
    for i, r in enumerate(rows):
        key = folds[i], r["cue"]
        if key not in models:
            train = [x for j, x in enumerate(rows) if folds[i] != folds[j]]
            models[key] = fit(train, cue=r["cue"], now=now)
        margin = float(models[key] @ np.array(_effective(r)) * 4)
        abstain += abs(margin) < 0.05
        correct += margin >= 0.05
    return {
        "pairs": len(rows),
        "families": len({r["family"] for r in rows}),
        "independent_folds": len(set(folds)),
        "projects": len({r["project"] for r in rows}),
        "correct": correct,
        "abstain": abstain,
        "wrong": len(rows) - abstain - correct,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["vote", "withdraw", "erase", "report"])
    p.add_argument("root", type=Path)
    for name in Scope.__annotations__:
        p.add_argument("--" + name, required=True)
    p.add_argument("--family")
    p.add_argument("--cue", choices=CUES, default="general")
    p.add_argument("--reason", action="append", choices=sorted(REASONS), default=[])
    p.add_argument("--change", choices=sorted(CHANGES), default="none")
    for key in ("selected", "rejected", "final"):
        p.add_argument("--" + key, type=Path)
    p.add_argument("--confirm-personal-choice", action="store_true")
    p.add_argument("--cross-project", action="store_true")
    p.add_argument("--id", default="")
    a = p.parse_args()
    scope = Scope(**{k: getattr(a, k) for k in Scope.__annotations__})
    if a.action == "report":
        print(json.dumps(evaluate(recall(a.root, scope, transfer=a.cross_project))))
    elif a.action == "vote":

        def image(file):
            if (
                not file
                or file.is_symlink()
                or not file.is_file()
                or file.stat().st_size > 12 * 1024**2
            ):
                raise ValueError("local render required")
            data = file.read_bytes()
            _samples(data)
            return data

        print(
            vote(
                a.root,
                scope,
                family=a.family,
                cue=a.cue,
                selected=image(a.selected),
                rejected=image(a.rejected),
                confirmed=a.confirm_personal_choice,
                reason=a.reason,
                change=a.change,
                shared=a.cross_project,
                supersedes=a.id,
                final=image(a.final) if a.final else None,
            )
        )
    else:
        print(withdraw(a.root, scope, a.id, erase=a.action == "erase"))


if __name__ == "__main__":
    main()
