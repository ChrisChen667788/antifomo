"""Render newly generated blueprints in isolation and compare every native line to PDF text."""

from __future__ import annotations

import hashlib
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

import numpy as np
from defusedxml.ElementTree import fromstring
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .catalog import save


def _flatten(shapes):
    # Generated groups retain the slide's coordinate system. This is intentionally
    # not an importer for third-party, rotated or manually transformed decks.
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _flatten(shape.shapes)


def _compact(value):
    return "".join(normalize("NFKC", value).split())


def _box(shape):
    return tuple(
        x / 12700
        for x in (
            shape.left,
            shape.top,
            shape.left + shape.width,
            shape.top + shape.height,
        )
    )


def _outside(rect, w, h):
    x, y, r, b = rect
    return x < -0.1 or y < -0.1 or r > w + 0.1 or b > h + 0.1


def _line_mismatches(lines, rects, words):
    fragments = [[] for _ in lines]
    unassigned = 0
    for (x, y, r, b), word in zip(rects, words, strict=True):
        cx, cy = (x + r) / 2, (y + b) / 2
        hit = [
            i
            for i, ((l, t, right, bottom), _) in enumerate(lines)
            if l <= cx <= right and t <= cy <= bottom
        ]
        if len(hit) != 1:
            unassigned += 1
        else:
            fragments[hit[0]].append((x, word.text or ""))
    missed = 0
    for (_, label), parts in zip(lines, fragments, strict=True):
        restored = "".join(txt for _, txt in sorted(parts))
        missed += _compact(label) != _compact(restored)
    return missed, unassigned


def _inspect_page(index, slide, page, pixels):
    from app.services import commercial_slides_proof as proof

    w, h = float(page.get("width")), float(page.get("height"))
    shapes = list(_flatten(slide.shapes))
    lines = [(_box(sh), sh.text) for sh in shapes if sh.has_text_frame and sh.text]
    words = list(page.iter(proof._NS + "word"))
    rects = [
        tuple(float(word.get(k)) for k in ("xMin", "yMin", "xMax", "yMax"))
        for word in words
    ]
    missed, unassigned = _line_mismatches(lines, rects, words)
    with Image.open(BytesIO(pixels), formats=["PNG"]) as img:
        faint = proof._faint_words(np.asarray(img.convert("L")), rects, words, w, h)
    errors = {
        "off_slide_shapes": sum(_outside(_box(sh), w, h) for sh in shapes),
        "off_slide_words": sum(_outside(r, w, h) for r in rects),
        "overlapping_word_pairs": proof._overlaps(rects),
        "low_contrast_detected": faint,
        "unassigned_words": unassigned,
        "unmatched_text_lines": missed,
    }
    links = [sh for sh in shapes if sh.shape_type == MSO_SHAPE_TYPE.LINE]
    return {
        "page": index,
        "text_lines": len(lines),
        "groups": sum(sh.shape_type == MSO_SHAPE_TYPE.GROUP for sh in shapes),
        "icon_groups": sum(sh.name.startswith("图标 · ") for sh in shapes),
        "connectors": len(links),
        "exception_connectors": sum(sh.name.startswith("异常分支 · ") for sh in links),
        "checks": errors,
        "passed": not any(errors.values()),
    }


def _inspect(payload, folder, deadline):
    from app.services import commercial_slides_proof as proof

    deck = Presentation(BytesIO(payload))
    tools = proof._tools()
    proof._run([tools.words, "-bbox", "blueprint.pdf", "words.xml"], folder, deadline)
    doc = fromstring(proof._read(folder / "words.xml", 2_000_000))
    pages = list(doc.iter(proof._NS + "page"))
    frames = sorted(folder.glob("page-*.png"))
    if len(pages) != len(deck.slides) or len(frames) != len(pages):
        raise ValueError("渲染页数与源文件不一致")
    rows = [
        _inspect_page(i, slide, page, proof._read(frame, 8_000_000))
        for i, (slide, page, frame) in enumerate(
            zip(deck.slides, pages, frames, strict=True), 1
        )
    ]
    return {
        "engine": "LibreOffice Impress / Poppler",
        "pptx_sha256": hashlib.sha256(payload).hexdigest(),
        "pdf_sha256": hashlib.sha256(
            proof._read(folder / "blueprint.pdf", 48_000_000)
        ).hexdigest(),
        "pages": rows,
        "passed": all(row["passed"] for row in rows),
    }


def _render(payload, out):
    """Only called with a freshly authored in-memory deck, never an imported binary."""
    from app.services import commercial_slides_proof as proof

    deadline = time.monotonic() + 70
    tools = proof._tools()
    with TemporaryDirectory(dir=out, prefix="office-") as tmp:
        folder = Path(tmp).resolve()
        (folder / "blueprint.pptx").write_bytes(payload)
        proof._run(
            [
                tools.office,
                "-env:UserInstallation=" + (folder / "profile").as_uri(),
                "--headless",
                "--norestore",
                "--nodefault",
                "--nofirststartwizard",
                "--convert-to",
                "pdf",
                "--outdir",
                str(folder),
                "blueprint.pptx",
            ],
            folder,
            deadline,
        )
        proof._run(
            [tools.bitmap, "-scale-to", "1920", "-png", "blueprint.pdf", "page"],
            folder,
            deadline,
        )
        report = _inspect(payload, folder, deadline)
        for path in (folder / "blueprint.pdf", *folder.glob("page-*.png")):
            path.rename(out / path.name)
        save(out / "proof.json", report)
        if not report["passed"]:
            raise ValueError("渲染核对有异常，请查看输出目录下的 proof.json 和对应页")
