"""Blinded test on approved local excerpts. No training, network or default changes."""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .catalog import atomic, save
from .decision import _pixels, vector
from .field_deck_art import ICON_NAMES
from .field_deck_proof import render
from .field_layout import manuscript
from .field_source import AXES, ROLES, extract
from .panel import _identity, _png, images, validate_receipt
from .panel_render import digest
from .trials import _read

FORMAT = "af-field-v1"


def _order(cases, rng):
    buckets = defaultdict(list)
    for i, row in enumerate(cases):
        buckets[row["role"], row["axis"]].append(i)
    out = []
    for indices in buckets.values():
        rng.shuffle(indices)
        side = rng.randrange(2)
        out.extend((idx, (n + side) % 2) for n, idx in enumerate(indices))
    rng.shuffle(out)
    return out


def _screen(rows, batch):
    manifest = {
        "batch": batch,
        "items": [
            {
                "q": r["q"],
                "role": ROLES[r["role"]],
                "domain": "售前" if r["role"] == "presales" else "服务",
                "context": "请比较呈现方式，原文为商业稿节选",
            }
            for r in rows
        ],
    }
    template = Path(__file__).with_name("panel.html").read_text()
    if "全部为虚构演练" not in template or "__PANEL__" not in template:
        raise ValueError("review the current template first")
    template = template.replace("演示稿盲选", "内部评审 · 请勿转发").replace(
        "af-panel-", "af-field-"
    )
    template = template.replace(
        "平局、跳过和撤回不进入训练。", "全部选择仅用于本次检验。"
    ).replace("全部为虚构演练，部分题目预留给独立检验。", "含内部材料，不得转发。")
    return template.replace(
        "__PANEL__", json.dumps(manifest, ensure_ascii=True).replace("<", "\\u003c")
    )


def _predict(pair, weights):
    w = np.asarray(weights, dtype=float)
    if w.shape != (17,) or not np.isfinite(w).all() or not np.any(w):
        raise ValueError("invalid frozen weights")
    margin = float(w @ (np.array(vector(pair[0])) - vector(pair[1])))
    if not np.isfinite(margin):
        raise ValueError("invalid margin")
    return "tie" if abs(margin) <= 1e-8 else ("A" if margin > 0 else "B")


def _model_frames(folder):
    """Reproduce the training render resolution, independently of the zoom UI."""
    from app.services import commercial_slides_proof as proof

    path = folder / "test.pdf"
    report = _read(folder / "proof.json", 1_000_000)
    if (
        report["passed"] is not True
        or report["pdf_sha256"] != digest(path.read_bytes())
        or report["pptx_sha256"] != digest((folder / "test.pptx").read_bytes())
    ):
        raise ValueError("missing or changed office proof")
    proof._run(
        [proof._tools().bitmap, "-scale-to", "768", "-png", "test.pdf", "model"],
        folder,
        time.monotonic() + 65,
    )
    return sorted(folder.glob("model-*.png"))


def _seal(dest, rows, checkpoint, frames, small, *, rng):
    if not rows or any(len(set_) != len(rows) for set_ in (*frames, *small)):
        raise ValueError("proof count mismatch")
    out = dest / "blind"
    (out / "assets").mkdir(parents=True, mode=0o700)
    manifest = []
    seen = set()
    for n, (idx, left) in enumerate(_order(rows, rng), 1):
        r = rows[idx]
        q = f"Q{n:03d}"
        hi = []
        lo = []
        for tag, side in zip("AB", (left, 1 - left), strict=True):
            data = _png(frames[side][idx])
            fingerprint = _pixels(data)
            if fingerprint in seen:
                raise ValueError("duplicate candidate")
            seen.add(fingerprint)
            hi.append(digest(data))
            lo.append(_png(small[side][idx]))
            (out / "assets" / f"{q}-{tag}.png").write_bytes(data)
        manifest.append(
            dict(
                q=q,
                left=left,
                images=hi,
                model_images=[digest(v) for v in lo],
                index=idx,
                pick=_predict(lo, checkpoint["weights"]),
                **{
                    k: r[k]
                    for k in ("project", "role", "axis", "source", "page", "body")
                },
            )
        )
    session = {"rows": manifest, "frozen": _identity(checkpoint), "format": FORMAT}
    if "comparison" in checkpoint:
        session["comparison"] = checkpoint["comparison"]
    batch = _identity(session)
    save(dest / "session.json", dict(**session, batch=batch))
    atomic(out / "index.html", _screen(manifest, batch))
    return {
        "pairs": len(manifest),
        "decks": len({r["source"] for r in rows}),
        "batch": batch[:12],
    }


def compare(previous, rows, policy):
    """A prospective design hypothesis. Do not refit the personal model."""
    if set(policy) != set(AXES) or not all(
        type(x) is int and x in (0, 1) for x in policy.values()
    ):
        raise ValueError("specify one preset per axis")
    for key in ("source", "project", "body"):
        if {r[key] for r in previous["rows"]} & {r[key] for r in rows}:
            raise ValueError(f"reuse of {key} between rounds")
    return {"excluded_batch": previous["batch"], "policy": policy}


def build(spec, checkpoint, icons, dest, fonts=None, *, previous=None, policy=None):
    if dest.exists() or dest.is_symlink():
        raise ValueError("use an empty new private folder")
    rows = extract(spec)
    if previous is not None or policy is not None:
        if previous is None or policy is None:
            raise ValueError("provide a previous trial and a fixed comparison policy")
        checkpoint = {**checkpoint, "comparison": compare(previous, rows, policy)}
    elif "comparison" in checkpoint:
        raise ValueError("provide comparison through the explicit policy argument")
    marks = [page["mark"] for entry in spec for page in entry["pages"]]
    if any(m not in ICON_NAMES for m in marks):
        raise ValueError("unsupported icon")
    for row, mark in zip(rows, marks, strict=True):
        row["mark"] = mark
    dest.mkdir(mode=0o700)
    save(dest / "frozen.json", checkpoint)
    frames = []
    small = []
    for side in range(2):
        folder = dest / str(side)
        folder.mkdir(mode=0o700)
        data = manuscript(rows, side, icons)
        (folder / "test.pptx").write_bytes(data)
        render(data, folder, stem="test", fonts=fonts)
        frames.append(sorted(folder.glob("page-*.png")))
        small.append(_model_frames(folder))
    return _seal(dest, rows, checkpoint, frames, small, rng=random.SystemRandom())


def verify(root):
    """Bind the presentation images, original prediction, and exact model inputs."""
    session = _read(root / "session.json", 1024**2)
    if session.get("format") != FORMAT or session.get("batch") != _identity(
        {k: v for k, v in session.items() if k != "batch"}
    ):
        raise ValueError("session changed")
    checkpoint = _read(root / "frozen.json", 16384)
    if session["frozen"] != _identity(checkpoint):
        raise ValueError("checkpoint changed")
    if checkpoint.get("comparison") != session.get("comparison"):
        raise ValueError("changed policy")
    rows = session["rows"]
    if not 0 < len(rows) <= 100 or sorted(r["index"] for r in rows) != list(
        range(len(rows))
    ):
        raise ValueError("manifest indices")
    screen = root / "blind"
    doc = screen / "index.html"
    if doc.is_symlink() or doc.read_text() != _screen(rows, session["batch"]):
        raise ValueError("review page changed")
    small = []
    for k in range(2):
        folder = root / str(k)
        files = sorted(folder.glob("model-*.png"))
        if len(files) != len(rows) or folder.is_symlink():
            raise ValueError("model frames missing")
        small.append(files)
    for i, r in enumerate(rows, 1):
        if r["q"] != f"Q{i:03d}" or r["left"] not in (0, 1):
            raise ValueError("unexpected pairing")
        images(screen, r)
        pair = [_png(small[side][r["index"]]) for side in (r["left"], 1 - r["left"])]
        if [digest(x) for x in pair] != r["model_images"] or _predict(
            pair, checkpoint["weights"]
        ) != r["pick"]:
            raise ValueError("model input mismatch")
    return session


def _tally(questions, choices):
    decisive = [
        (r, choices[r["q"]]) for r in questions if choices.get(r["q"]) in ("A", "B")
    ]
    hits = sum(r["pick"] == vote for r, vote in decisive)
    base = sum("AB"[r["left"]] == vote for r, vote in decisive)
    projects = defaultdict(list)
    for r, vote in decisive:
        projects[r["project"]].append(int(r["pick"] == vote))
    return {
        "total": len(questions),
        "decisive": len(decisive),
        "hits": hits,
        "standard": base,
        "alternative": len(decisive) - base,
        "left": sum(v == "A" for _, v in decisive),
        "model_abstained": sum(r["pick"] == "tie" for r, _ in decisive),
        "projects": len(projects),
        "macro": round(
            sum(sum(v) / len(v) for v in projects.values()) / len(projects), 5
        )
        if projects
        else None,
    }


def merge(session, receipts):
    """One reviewer's snapshots from this exact trial, independent of file order."""
    if not receipts:
        raise ValueError("missing receipt")
    versions = {}
    latest = {}
    for receipt in receipts:
        validate_receipt(session["rows"], session["batch"], receipt, FORMAT)
        for vote in receipt["votes"]:
            key = (vote["q"], vote["revision"])
            if versions.setdefault(key, vote) != vote:
                raise ValueError("conflicting revision")
            if latest.get(key[0], {}).get("revision", 0) < key[1]:
                latest[key[0]] = vote
    return {
        "batch": session["batch"],
        "format": FORMAT,
        "confirmed": True,
        "votes": [latest[k] for k in sorted(latest)],
    }


def score(session, receipt):
    questions = session["rows"]
    validate_receipt(questions, session["batch"], receipt, FORMAT)
    votes = {v["q"]: v["choice"] for v in receipt["votes"]}

    def tally(group, answers):
        summary = _tally(group, answers)
        if "comparison" in session:
            rule = session["comparison"]["policy"]
            summary["policy_hits"] = sum(
                answers.get(r["q"]) == "AB"[rule[r["axis"]] ^ r["left"]] for r in group
            )
        return summary

    def by(key, keys):
        return {k: tally([q for q in questions if q[key] == k], votes) for k in keys}

    return {
        "status": "evaluation_only",
        "training_updates": 0,
        "overall": tally(questions, votes),
        "unanswered": len(questions) - len(votes),
        "responses": dict(Counter(votes.values())),
        "roles": by("role", ROLES),
        "axes": by("axis", AXES),
        "breakdown": {
            k: {
                axis: tally(
                    [q for q in questions if q["role"] == k and q["axis"] == axis],
                    votes,
                )
                for axis in AXES
            }
            for k in ROLES
        },
    }


def main():
    from .panel_eval import calibration

    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True, dest="action")
    for name in ("build", "score"):
        op = sub.add_parser(name)
        op.add_argument("folder", type=Path)
        op.add_argument(
            "--calibration",
            type=Path,
            required=True,
            help="private synthetic panel folder",
        )
        op.add_argument("--owner", required=True)
        op.add_argument("--space", required=True)
        if name == "build":
            op.add_argument("--spec", type=Path, required=True)
            op.add_argument("--icons", type=Path, required=True)
            op.add_argument("--fonts", type=Path)
            op.add_argument("--previous", type=Path)
            op.add_argument("--policy", type=Path)
        else:
            op.add_argument("--receipt", type=Path, required=True, action="append")
            op.add_argument(
                "--confirmed-by-reviewer", action="store_true", required=True
            )
    a = p.parse_args()
    root = a.calibration
    weights, n = calibration(
        _read(root / "session.json", 2_000_000), root, owner=a.owner, space=a.space
    )
    if a.action == "build":
        result = build(
            _read(a.spec, 1024**2),
            {"weights": weights.tolist(), "training": n},
            a.icons,
            a.folder,
            a.fonts,
            previous=verify(a.previous) if a.previous else None,
            policy=_read(a.policy, 4096) if a.policy else None,
        )
    else:
        saved = _read(a.folder / "frozen.json", 16384)
        if n != saved["training"] or not np.allclose(
            weights, saved["weights"], rtol=0, atol=1e-10
        ):
            raise ValueError("calibration changed or revoked")
        session = verify(a.folder)
        result = score(session, merge(session, [_read(f, 512_000) for f in a.receipt]))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
