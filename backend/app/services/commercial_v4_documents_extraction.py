"""Bounded extraction of page and Office provenance. Never execute embedded content."""

import json
import os
import re
import subprocess
from threading import BoundedSemaphore

from app.services import commercial_bid_documents as docs
from app.services.commercial_bidroom import ensure

ONE_PAGE = BoundedSemaphore(1)
S, W = docs.SHEET, docs.WORD
VERSION = "inspection-1/" + docs.VERSION


def _add(out, value, location, **fields):
    old = len(out.rows)
    out.add(value, location)
    if len(out.rows) != old:
        out.rows[-1].update(page=None, **fields)


def _xlsx(archive, out):
    names = set(archive.namelist())
    book = docs._xml(archive, "xl/workbook.xml")
    paths = {
        r.get("Id"): r.get("Target", "")
        for r in docs._xml(archive, "xl/_rels/workbook.xml.rels")
        if r.get("TargetMode") != "External"
    }
    shared = (
        [
            docs._rich_text(e)
            for e in docs._xml(archive, "xl/sharedStrings.xml").findall(S + "si")
        ]
        if "xl/sharedStrings.xml" in names
        else []
    )
    formats = []
    if "xl/styles.xml" in names:
        styles = docs._xml(archive, "xl/styles.xml")
        codes = {
            n.get("numFmtId"): n.get("formatCode", "")[:100]
            for n in styles.iter(S + "numFmt")
        }
        formats = [
            codes.get(n.get("numFmtId"), "builtin-" + n.get("numFmtId", "0"))
            for n in styles.findall(S + "cellXfs/" + S + "xf")
        ]
    seen = set()
    for sheet in book.iter(S + "sheet"):
        title = sheet.get("name", "")
        target = paths.get(sheet.get(docs.REL_ID), "")
        path = target[1:] if target.startswith("/") else "xl/" + target
        ensure(
            re.fullmatch(r"xl/worksheets/[^/]+\.xml", path)
            and path not in seen
            and title
            and len(title) < 101,
            "document_invalid",
            422,
        )
        seen.add(path)
        if sheet.get("state", "visible") != "visible":
            out.warn(title + " · hidden sheet")
            continue
        xml = docs._xml(archive, path)
        merged = {}
        for area in xml.iter(S + "mergeCell"):
            value = area.get("ref", "")
            start, end = value.split(":")
            docs._coordinate(start)
            docs._coordinate(end)
            merged[start] = value
        hidden = [
            (int(c.get("min")), int(c.get("max")))
            for c in xml.iter(S + "col")
            if c.get("hidden") in {"1", "true"}
        ]
        ensure(len(hidden) <= 128, "document_size", 413)
        for row in xml.iter(S + "row"):
            if row.get("hidden") in {"1", "true"}:
                _add(
                    out,
                    "—",
                    title + "!" + row.get("r", "?"),
                    mode="hidden",
                    sheet=title,
                )
                continue
            for cell in row.findall(S + "c"):
                coord = cell.get("r", "")
                docs._coordinate(coord)
                col = 0
                for letter in re.match("[A-Z]+", coord)[0]:
                    col = col * 26 + ord(letter) - 64
                location = title + "!" + coord
                if any(a <= col <= b for a, b in hidden):
                    _add(out, "—", location, mode="hidden", sheet=title)
                    continue
                formula = cell.find(S + "f") is not None
                raw = docs._cell_value(cell, shared, out, location)
                style = int(cell.get("s", "0"))
                if raw or formula:
                    _add(
                        out,
                        raw or "—",
                        location,
                        mode="formula" if formula else "text",
                        sheet=title,
                        number_format=formats[style]
                        if 0 <= style < len(formats)
                        else None,
                        cache_at=None,
                        cached=bool(raw) if formula else None,
                        merge=merged.get(coord),
                    )


def _word(archive, out):
    def walk(node, path, role):
        kind = node.tag.removeprefix(W)
        if kind in {"ins", "del", "moveFrom", "moveTo"}:
            role = {
                "del": "deleted",
                "moveFrom": "deleted",
                "ins": "inserted",
                "moveTo": "inserted",
            }[kind]
        if kind == "p":
            style = node.find(W + "pPr/" + W + "pStyle")
            if style is not None:
                path += "/" + style.get(W + "val", "")[:60]
        if kind in {"t", "delText"} and node.text:
            _add(out, node.text, path, mode="deleted" if kind == "delText" else role)
        for n, child in enumerate(node, 1):
            label = child.tag.removeprefix(W)
            if label in {
                "p",
                "tbl",
                "tr",
                "tc",
                "comment",
                "footnote",
                "endnote",
                "ins",
                "del",
                "r",
            }:
                walk(child, f"{path}/{label}.{n}", role)
            elif label in {
                "body",
                "t",
                "delText",
                "sdt",
                "sdtContent",
                "moveFrom",
                "moveTo",
                "hyperlink",
            }:
                walk(child, path, role)

    for name, mode in (
        ("document", "text"),
        ("comments", "comment"),
        ("footnotes", "footnote"),
        ("endnotes", "footnote"),
    ):
        path = f"word/{name}.xml"
        if name == "document" or path in archive.namelist():
            walk(docs._xml(archive, path), name, mode)


def extract(name, raw):
    fmt = name.rsplit(".", 1)[-1].lower()
    ensure(fmt in {"pdf", "docx", "xlsx"}, "document_format", 422)
    if fmt == "pdf":
        result = docs.inspect_document(name, raw, details=True)
        ensure(result["pages"], "document_invalid", 422)
        return {
            "pages": result["pages"],
            "rows": [{**r, "mode": "text"} for r in result["rows"]],
            "warnings": result["warnings"],
            "limited": result["limited"],
        }
    out = docs._Report()
    try:
        docs._office(raw, fmt, out, indexer=_word if fmt == "docx" else _xlsx)
    except Exception:  # noqa: BLE001 - keep document parser diagnostics local
        ensure(False, "document_invalid", 422)
    ensure(out.rows and not out.limited, "document_invalid", 422)
    return {
        "pages": [],
        "rows": out.rows,
        "warnings": out.warnings,
        "limited": out.limited,
    }


def renderer():
    path = os.getenv("AF_DOCUMENT_VISION", "")
    return (
        path
        if os.path.isabs(path) and os.path.isfile(path) and os.access(path, os.X_OK)
        else None
    )


def _ocr_timeout():
    # The opt-in accurate Vision engine can spend >15 s on a cold start.
    value = os.getenv("AF_DOCUMENT_OCR_TIMEOUT_SECONDS", "")
    return int(value) if re.fullmatch(r"(?:1[5-9]|[2-8]\d|90)", value, re.ASCII) else 15


def page(raw, number, rotation, ocr=False):
    path = renderer()
    ensure(path, "inspection_unavailable", 503)
    ensure(ONE_PAGE.acquire(blocking=False), "inspection_busy", 429)
    try:
        result = subprocess.run(
            [path, str(number), "ocr" if ocr else "text"],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=_ocr_timeout() if ocr else 15,
            env={"PATH": "/usr/bin:/bin"},
        )
        view = json.loads(result.stdout)
        ensure(
            view["physical"] == number
            and rotation == view["rotation"]
            and rotation in {0, 90, 180, 270},
            "inspection_page",
            422,
        )
        ensure(
            len(view["lines"]) <= 500 and len(view["png"]) <= 8000000,
            "document_size",
            413,
        )
        for line in view["lines"]:
            text = line["text"]
            ensure(
                len(text) <= 1200 and not docs.CONTROLS.search(text),
                "document_invalid",
                422,
            )
            for item in [line, *line.get("words", [])]:
                box = item["bbox"]
                if (
                    len(box) != 4
                    or not all(0 <= x <= 1 for x in box)
                    or box[0] + box[2] > 1.001
                    or box[1] + box[3] > 1.001
                ):
                    item["bbox"] = []
        return view
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        ensure(False, "inspection_unavailable", 503)
    finally:
        ONE_PAGE.release()
