"""Rebuild only explicitly selected pages. Never merge different source decks."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .blueprint import _new_deck
from .blueprint_proof import _box, _flatten
from .catalog import save
from .field_deck_art import document_properties
from .field_deck_proof import render
from .field_layout import draw_excerpt
from .field_source import extract
from .field_trial import merge, verify
from .panel import _png
from .panel_render import digest
from .trials import _read


def _groups(questions, receipt, rows):
    answers = {r["q"]: r["choice"] for r in receipt["votes"]}
    groups = defaultdict(list)
    if len(questions) != len(rows):
        raise ValueError("unmatched source count")
    for q in questions:
        original = rows[q["index"]]
        if any(
            original[k] != q[k]
            for k in ("source", "project", "page", "body", "role", "axis")
        ):
            raise ValueError("source changed")
        answer = answers.get(q["q"])
        if answer in ("A", "B"):
            side = "AB".index(answer)
            groups[(original["project"], original["source"])].append(
                (original["page"], q["q"], original, q["left"] ^ side, side)
            )
    return groups


def _slide_id(slide):
    """All native shapes, geometry, text runs, and embedded pictures."""
    return (
        slide.part.blob,
        tuple(
            (rel.rId, digest(rel.target_part.blob))
            for rel in slide.part.rels.values()
            if rel.reltype == RT.IMAGE and not rel.is_external
        ),
    )


def _visual(a, b, slide):
    """No artwork change. Tolerate subpixel text rasterization differences only."""
    with (
        Image.open(BytesIO(a), formats=["PNG"]) as left,
        Image.open(BytesIO(b), formats=["PNG"]) as right,
    ):
        if left.size != right.size:
            raise ValueError("render size changed")
        width, height = left.size
        diff = np.any(
            np.asarray(left.convert("RGB")) != np.asarray(right.convert("RGB")), axis=2
        )
    changed = int(diff.sum())
    for shape in _flatten(slide.shapes):
        if shape.has_text_frame and shape.text:
            l, t, r, bottom = _box(shape)
            diff[
                int(t * height / 540) : int(bottom * height / 540) + 1,
                int(l * width / 960) : int(r * width / 960) + 1,
            ] = False
    if diff.any() or changed > width * height * 0.01:
        raise ValueError("unexpected render difference")
    return changed


def _reference(root, k):
    folder = root / str(k)
    payload = (folder / "test.pptx").read_bytes()
    if digest(payload) != _read(folder / "proof.json", 1_000_000)["pptx_sha256"]:
        raise ValueError("source proof changed")
    return Presentation(BytesIO(payload))


def selected(root, receipts, spec, icons, dest, fonts=None):
    """Atomic delivery. Prove that all displayed pixels (not just titles) survive."""
    if dest.exists() or dest.is_symlink() or not dest.parent.is_dir():
        raise ValueError("use a new private output")
    session = verify(root)
    receipt = merge(session, receipts)
    rows = extract(spec)
    keys = [r["mark"] for entry in spec for r in entry["pages"]]
    for row, key in zip(rows, keys, strict=True):
        row["mark"] = key
    groups = _groups(session["rows"], receipt, rows)
    if not groups:
        raise ValueError("no confirmed selection")
    refs = [_reference(root, k) for k in [0, 1]]
    positions = {r["q"]: r["index"] for r in session["rows"]}
    count = 0
    exact = 0
    with TemporaryDirectory(dir=dest.parent) as stage:
        out = Path(stage) / "drafts"
        out.mkdir(mode=0o700)
        manifest = []
        for i, ((alias, _), entries) in enumerate(sorted(groups.items()), 1):
            folder = out / f"{alias}-{i:02d}"
            folder.mkdir(mode=0o700)
            deck = _new_deck("个人选稿 · 内部节选")
            for _, _, row, variant, _ in sorted(entries):
                draw_excerpt(deck, row, variant, icons)
            document_properties(deck, "内部选稿，未获客户确认。")
            stream = BytesIO()
            deck.save(stream)
            payload = stream.getvalue()
            (folder / "selected.pptx").write_bytes(payload)
            render(payload, folder, stem="selected", fonts=fonts)
            for (page, q, _, variant, side), image, slide in zip(
                sorted(entries),
                sorted(folder.glob("page-*.png")),
                Presentation(BytesIO(payload)).slides,
                strict=True,
            ):
                original = root / "blind" / "assets" / f"{q}-{'AB'[side]}.png"
                data = _png(original)
                if _slide_id(slide) != _slide_id(refs[variant].slides[positions[q]]):
                    raise ValueError(f"changed native objects at {q}")
                changed = _visual(data, _png(image), slide)
                exact += int(not changed)
                count += 1
                manifest.append(
                    {
                        "file": folder.name,
                        "source_page": page,
                        "q": q,
                        "original_render": digest(data),
                        "text_box_pixels_changed": changed,
                    }
                )
        save(
            out / "manifest.json",
            {
                "status": "personal_drafts_only",
                "pages": manifest,
                "batch": session["batch"],
            },
        )
        out.rename(dest)
    return {
        "source_decks": len(groups),
        "selected": count,
        "pixel_matches": exact,
        "native_matches": count,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--receipt", type=Path, action="append", required=True)
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--icons", type=Path, required=True)
    p.add_argument("--fonts", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--confirmed-by-reviewer", action="store_true", required=True)
    a = p.parse_args()
    print(
        json.dumps(
            selected(
                a.root,
                [_read(f, 512000) for f in a.receipt],
                _read(a.spec, 1024**2),
                a.icons,
                a.out,
                a.fonts,
            )
        )
    )


if __name__ == "__main__":
    main()
