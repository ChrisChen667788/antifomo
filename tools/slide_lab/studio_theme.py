"""Offline, theme-only transfer. Never opens the source presentation in Office."""

from __future__ import annotations

import argparse
from pathlib import Path
from xml.etree.ElementTree import Element
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import fromstring

_LIMIT = 512 * 1024


def project(source: Path, *, tone: str, number: int = 1):
    """Project only a specific Office theme's color slots and typeface names.

    This is not the same as extracting a visible master. The operator must pick
    polarity. No relationship, page, font binary, graphic or other part is read.
    """
    from app.services.commercial_slides_brand import (
        _A,
        _P,
        Brand,
        _Colors,
        _fonts,
        _readable,
    )

    if (
        tone not in ("light", "dark")
        or type(number) is not int
        or not 1 <= number <= 64
    ):
        raise ValueError("choose theme number and polarity")
    if (
        source.suffix.lower() not in (".pptx", ".potx")
        or source.is_symlink()
        or not source.is_file()
        or not 0 < source.stat().st_size <= 256 * 1024**2
    ):
        raise ValueError("select a local PPTX or POTX up to 256 MiB")
    key = f"ppt/theme/theme{number}.xml"
    with ZipFile(source) as archive:
        matches = [e for e in archive.infolist() if e.filename.casefold() == key]
        if len(matches) != 1 or len(archive.filelist) > 8192:
            raise ValueError("missing or ambiguous theme")
        part = matches[0]
        if (
            part.orig_filename != key
            or part.flag_bits & 1
            or part.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
            or not 0 < part.file_size <= _LIMIT
            or not 0 < part.compress_size <= _LIMIT
        ):
            raise ValueError("unsupported theme")
        with archive.open(part) as stream:
            data = stream.read(_LIMIT + 1)
        if len(data) != part.file_size:
            raise ValueError("truncated theme")
    theme = fromstring(data, forbid_dtd=True)
    if theme.tag != _A + "theme" or len(theme.findall(_A + "themeElements")) != 1:
        raise ValueError("expected an Office theme")
    empty = Element("empty")
    empty.append(Element(_P + "cSld"))
    colors = _Colors(theme, empty, empty)
    paper, ink = ("lt1", "dk1") if tone == "light" else ("dk1", "lt1")
    bg = colors.key(paper, paper)
    heading, latin = _fonts(theme, empty, "major")
    body, text = _fonts(theme, empty, "minor")
    return Brand(
        paper=bg,
        ink=_readable(colors.key(ink, ink), bg),
        accent=_readable(colors.key("accent1", "accent1"), bg),
        heading=heading,
        body=body,
        headingLatin=latin,
        bodyLatin=text,
        themeColors=colors.secondary(empty),
    ).model_dump()


def sample(brand):
    from app.services.commercial_slides_brand import extract_brand
    from app.services.commercial_slides_pptx import export_pptx

    slide = {
        "layout": "evidence",
        "title": "主题预览",
        "body": [
            "标题｜检查字重和层次",
            "正文｜确认字号及对比度",
            "强调色｜检查投影可读性",
        ],
        "treatment": "sectionDark" if dark(brand) else "sectionLight",
        "source": "仅保留主题配色与字体名称",
        "notes": "",
        "locked": False,
        "image": "",
    }
    blob = export_pptx(
        {
            "title": "主题预览",
            "theme": "azure",
            "brand": brand,
            "warnings": [],
            "slides": [slide],
        }
    )
    restored = extract_brand(blob)["brand"]
    if any(restored.get(k) != v for k, v in brand.items()):
        raise ValueError("theme did not survive editor import")
    return blob


def dark(brand):
    from .studio_masters import dark_surface

    return dark_surface(brand["paper"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tone", choices=("light", "dark"), required=True)
    parser.add_argument("--number", type=int, default=1)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pptx":
        parser.error("output must be a new .pptx")
    payload = sample(project(args.source, tone=args.tone, number=args.number))
    with args.output.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main()
