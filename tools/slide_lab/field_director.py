"""Opt-in planning for three-point commercial briefs, separate from the review set."""

from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StringConstraints

from .blueprint import Fields, Line, _new_deck
from .catalog import save
from .field_deck_art import document_properties
from .field_deck_proof import render
from .field_layout import draw_excerpt
from .trials import _read

PURPOSE = {"checklist": "layout", "topic": "focus", "section": "contrast"}
STYLE = {
    "layout": ("list", "columns"),
    "focus": ("list", "feature"),
    "contrast": ("light", "dark"),
}
Variant = Annotated[StrictInt, Field(ge=0, le=1)]
Body = Annotated[
    str,
    StringConstraints(
        min_length=2, max_length=110, strip_whitespace=True, pattern=r"^[^\p{Cc}]+$"
    ),
]


class Preset(Fields):
    layout: Variant
    focus: Variant
    contrast: Variant


class Point(Fields):
    label: Line
    detail: Body


class BriefPage(Fields):
    role: Literal["presales", "service"]
    purpose: Literal["checklist", "section", "topic"]
    metaphor: Literal["chip", "headset", "vault", "gate"]
    title: Line
    points: tuple[Point, Point, Point]
    override: Variant | None = None


class Story(Fields):
    pages: Annotated[tuple[BriefPage, ...], Field(min_length=1, max_length=16)]


def direct(story, icons, preset=None):
    deck = _new_deck("商业沟通 · 讨论稿")
    choices = []
    for i, page in enumerate(story.pages, 1):
        axis = PURPOSE[page.purpose]
        if page.override is not None:
            variant = page.override
            method = "explicit"
        elif preset is not None:
            variant = getattr(preset, axis)
            method = "preset"
        else:
            variant = 0
            method = "standard"
        row = {
            "role": page.role,
            "title": page.title,
            "mark": page.metaphor,
            "axis": axis,
            "items": [(p.label, p.detail) for p in page.points],
        }
        try:
            slide = draw_excerpt(
                deck,
                row,
                variant,
                icons,
                footer=f"内部讨论稿      /      {i:02d}    —    {len(story.pages):02d}",
            )
        except ValueError as exc:
            raise ValueError(f"请复核第 {i} 页的图标与文字容量，未删改正文") from exc
        for shape in slide.shapes:
            if shape.name.startswith("原文摘录 "):
                shape.name = shape.name.replace("原文摘录", "讨论要点")
        choices.append(
            {
                "page": i,
                "role": page.role,
                "axis": axis,
                "method": method,
                "variant": variant,
                "design": STYLE[axis][variant],
            }
        )
    document_properties(deck, "内部讨论稿。")
    buf = BytesIO()
    deck.save(buf)
    return buf.getvalue(), choices


def export(story, icons, out, preset=None, fonts=None):
    if out.exists() or out.is_symlink() or not out.parent.is_dir():
        raise ValueError("use a fresh local directory")
    payload, choices = direct(story, icons, preset)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "review"
        stage.mkdir(mode=0o700)
        (stage / "brief.pptx").write_bytes(payload)
        render(payload, stage, stem="brief", fonts=fonts)
        save(stage / "choices.json", choices)
        stage.rename(out)
    return len(choices)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("story", type=Path)
    p.add_argument("--icons", type=Path, required=True)
    p.add_argument("--preset", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fonts", type=Path)
    a = p.parse_args()
    preset = Preset.model_validate(_read(a.preset, 4096)) if a.preset else None
    print(
        export(
            Story.model_validate(_read(a.story, 512000)),
            a.icons,
            a.out,
            preset,
            a.fonts,
        )
    )


if __name__ == "__main__":
    main()
