"""Local inspection and explicit one-page preference receipts for Studio Loop."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .catalog import atomic
from .decision import Scope, vote
from .trials import _read


def _digest(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 12 * 1024**2:
        raise ValueError("expected private proof")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(folder):
    if folder.is_symlink() or (folder / "proofs").is_symlink():
        raise ValueError("local folder")
    trace = _read(folder / "trace.json", 4 * 1024**2)
    pages = trace["pages"]
    if not 1 <= len(pages) <= 32:
        raise ValueError("invalid page count")
    for i, page in enumerate(pages, 1):
        if page["page"] != i or not 1 <= len(page["alternatives"]) <= 5:
            raise ValueError("invalid trace")
        for j, item in enumerate(page["alternatives"]):
            if item["proof"] != f"proofs/{i}-{j}.png":
                raise ValueError("unexpected proof path")
            item["hash"] = _digest(folder / item["proof"])
    return {
        "pages": pages,
        "batch": hashlib.sha256(json.dumps(pages, sort_keys=True).encode()).hexdigest(),
    }


def board(folder):
    data = manifest(folder)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    atomic(
        folder / "review.html",
        template.replace(
            "__MANIFEST__",
            json.dumps(data, ensure_ascii=True, allow_nan=False).replace(
                "<", "\\u003c"
            ),
        ),
    )


def accept(
    folder, receipt, root, scope, *, family, cue, confirmed, shared=False, supersedes=""
):
    data = manifest(folder)
    if (
        set(receipt)
        != {"batch", "page", "selected", "rejected", "reasons", "change", "confirmed"}
        or receipt["batch"] != data["batch"]
        or receipt["confirmed"] is not True
        or confirmed is not True
        or not isinstance(receipt["reasons"], list)
        or any(type(receipt[k]) is not int for k in ("page", "selected", "rejected"))
        or not 1 <= receipt["page"] <= len(data["pages"])
    ):
        raise ValueError("invalid confirmation")
    page = data["pages"][receipt["page"] - 1]

    def image(index):
        if not 0 <= index < len(page["alternatives"]) or page["protected"]:
            raise ValueError("invalid choice")
        candidate = page["alternatives"][index]
        if candidate["rejected"]:
            raise ValueError("unsafe candidate")
        bits = (folder / candidate["proof"]).read_bytes()
        if hashlib.sha256(bits).hexdigest() != candidate["hash"]:
            raise ValueError("changed proof")
        return bits

    return vote(
        root,
        scope,
        family=family,
        cue=cue,
        selected=image(receipt["selected"]),
        rejected=image(receipt["rejected"]),
        reason=receipt["reasons"],
        change=receipt["change"],
        shared=shared,
        confirmed=True,
        supersedes=supersedes,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--context", type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--family")
    parser.add_argument("--supersedes", default="")
    parser.add_argument("--cross-project", action="store_true")
    parser.add_argument("--confirm-personal-choice", action="store_true")
    args = parser.parse_args()
    if not args.receipt:
        board(args.folder)
        return
    if not args.context or not args.private or not args.family:
        parser.error("context, private folder and family required")
    ctx = _read(args.context, 8192)
    receipt = _read(args.receipt, 8192)
    i = receipt.get("page")
    if type(i) is not int or not 1 <= i <= len(ctx["cues"]):
        raise ValueError("page scope")
    print(
        accept(
            args.folder,
            receipt,
            args.private,
            Scope(**ctx["scope"]),
            family=args.family,
            cue=ctx["cues"][i - 1],
            confirmed=args.confirm_personal_choice,
            shared=args.cross_project,
            supersedes=args.supersedes,
        )
    )


if __name__ == "__main__":
    main()
