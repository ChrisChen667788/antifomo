"""Stateless PowerPoint interchange. Only the authored slide model can be exported.

Never pass user-supplied archives to an Office process or to python-pptx. Read
bounded XML, copy supported content only, and rebuild a clean OOXML package.
"""

from __future__ import annotations

import base64
import binascii
import posixpath
import re
import unicodedata
import zlib
from io import BytesIO
from urllib.parse import unquote
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from app.services import commercial_slides_brand as branding
from app.services import commercial_slides_chart as charts
from app.services import commercial_slides_master as master
from app.services import commercial_slides_scene as scene

MAX_BYTES = 10 * 1024 * 1024
IMAGE_LIMIT = 1_500_000
TOTAL_IMAGES = 6_000_000
THEMES = {
    # background, heading, accent, tinted panel, divider, footnote
    "azure": ("FFFFFF", "122950", "185ADB", "E9F0FD", "CFDAEC", "4D668A"),
    "jade": ("FBFAF6", "163833", "087765", "E2F1E8", "C8DDD2", "4C6B63"),
    "midnight": ("0D1C38", "F0F6FF", "70B8FF", "1D365E", "324F7C", "AFC7E8"),
}
LAYOUTS = {
    "evidence",
    "journey",
    "layers",
    "cover",
    "brief",
    "flow",
    "compare",
    "action",
}
_UNSAFE_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def _require(ok, why="invalid_pptx"):
    if not ok:
        raise ValueError(why)


def _inspect_image(data: bytes) -> tuple[str, int, int]:
    _require(0 < len(data) <= IMAGE_LIMIT, "invalid_slide_image_size")
    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            w, h = image.size
            _require(
                max(w, h) <= 8192
                and w * h <= 16_000_000
                and not getattr(image, "is_animated", False),
                "invalid_slide_image_dimensions",
            )
            fmt = image.format.lower()
            image.verify()
        # Verify pixel data as well as container headers, before embedding.
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            image.load()
        return fmt, w, h
    except (OSError, SyntaxError, Image.DecompressionBombError, zlib.error) as exc:
        raise ValueError("invalid_slide_image") from exc


def validate_image(data_url: str) -> bytes:
    """Verify the supplied media and its declared type. Return the original bytes."""
    prefix, _, encoded = data_url.partition(",")
    _require(
        prefix in ("data:image/jpeg;base64", "data:image/png;base64")
        and 0 < len(encoded) <= 2_000_000,
        "invalid_slide_image",
    )
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error as exc:
        raise ValueError("invalid_slide_image") from exc
    fmt = _inspect_image(data)[0]
    _require(prefix == f"data:image/{fmt};base64", "invalid_slide_image")
    return data


def _unit_width(c):
    if unicodedata.east_asian_width(c) in ("W", "F") or c in "MW@%":
        return 1.04
    if c in ".,:;! iljtfr":
        return 0.38
    return 0.75


def _size(text: str, width: float, height: float, preferred: int) -> int:
    # A conservative cross-platform estimate. Leave room for fallback CJK fonts.
    widths = [sum(map(_unit_width, row)) for row in text.split("\n")]
    length = max(widths)
    # Avoid short Chinese labels wrapping just their last character.
    if 0.95 * width <= length * preferred <= 1.20 * width and preferred >= 16:
        preferred = max(14, int(0.94 * width / length))
    for size in range(preferred, 6, -1):
        lines = sum(1 + int(value * size / (width * 0.93)) for value in widths)
        if size * lines * 1.32 <= height:
            return size
    raise ValueError("slide_text_too_dense")


def _colour(value):
    return RGBColor.from_string(value)


class _Canvas:
    """All coordinates are in points on a 960 × 540 canvas."""

    def __init__(self, slide, theme, brand=None):
        self.shapes = slide.shapes
        self.bg, self.ink, self.accent, self.tint, self.rule, self.dim = THEMES[theme]
        paper, ink = (brand["paper"], brand["ink"]) if brand else (self.bg, self.ink)
        self.light, self.dark = (
            (self.bg, self.ink)
            if branding.is_light(paper, ink)
            else (self.ink, self.bg)
        )
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = _colour(self.bg)

    def block(self, x, y, w, h, colour, form=MSO_SHAPE.RECTANGLE):
        shape = self.shapes.add_shape(form, Pt(x), Pt(y), Pt(w), Pt(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = _colour(colour)
        shape.line.fill.background()
        shape.shadow.inherit = False
        shape._element.xpath("./p:style/a:effectRef")[0].set("idx", "0")
        shape.name = "af:decoration"
        return shape

    def label(
        self,
        text,
        x,
        y,
        w,
        h,
        size,
        *,
        name="af:index",
        colour=None,
        bold=False,
        align=PP_ALIGN.LEFT,
        panel=None,
        inset=0,
        form=MSO_SHAPE.RECTANGLE,
        offset=0,
        measured=False,
    ):
        text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        box = (
            self.block(x, y, w, h, panel, form)
            if panel
            else self.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
        )
        box.name = name
        frame = box.text_frame
        frame.clear()
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = Pt(inset)
        frame.margin_top, frame.margin_bottom = Pt(offset), Pt(0)
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        paragraph = frame.paragraphs[0]
        paragraph.alignment = align
        paragraph.space_after = paragraph.space_before = Pt(0)
        paragraph._p.get_or_add_pPr().set("latinLnBrk", "1")
        actual = size if measured else _size(text, w - 2 * inset, h - offset, size)
        paragraph.line_spacing = Pt(actual * 1.21)
        for i, line in enumerate(text.split("\n")):
            if i:
                paragraph.add_line_break()
            run = paragraph.add_run()
            run.text = line
            run.font.name = "Arial"
            east_asian = OxmlElement("a:ea")
            east_asian.set("typeface", "Microsoft YaHei")
            run._r.get_or_add_rPr().append(east_asian)
            run.font.size = Pt(actual)
            run.font.bold = bold
            run.font.color.rgb = _colour(colour or self.ink)
        return box

    def frame(self, number, total, source):
        self.block(48, 31, 864, 1, self.rule)
        self.block(48, 29, 78, 6, self.accent)
        self.block(48, 490, 864, 1, self.rule)
        if source:
            self.label(source, 48, 493, 768, 42, 12, name="af:source", colour=self.dim)
        self.label(
            f"{number:02} / {total:02}",
            818,
            493,
            94,
            42,
            12,
            colour=self.accent,
            bold=True,
            align=PP_ALIGN.RIGHT,
            name="af:folio",
        )

    def picture(self, data, cover):
        with Image.open(BytesIO(data)) as img:
            w, h = img.size
        top = 65 if cover else 141
        height = 472 - top
        scale = min(378 / w, height / h)
        width, shown = w * scale, h * scale
        pic = self.shapes.add_picture(
            BytesIO(data),
            Pt(534 + (378 - width) / 2),
            Pt(top + (height - shown) / 2),
            Pt(width),
            Pt(shown),
        )
        pic.name = "af:picture"

    def cover(self, title, body, illustrated):
        width = 450 if illustrated else 612
        if not illustrated:
            self._paint(scene.recipe("cover", 0, False), {}, {})
        self.label(
            title,
            48,
            65 if illustrated else 100,
            width,
            110,
            44,
            name="af:title",
            bold=True,
        )
        if body:
            h = 238 / len(body)
            for i, item in enumerate(body):
                step = min(58, h) if all(len(b) < 25 for b in body) else h
                self.label(
                    item,
                    48,
                    226 + i * step,
                    width,
                    step,
                    24 if i == 0 else 20,
                    name="af:body",
                    colour=self.dim if i else self.accent,
                    bold=i == 0,
                )

    def marker(self, n, x, y, inverse=False):
        self.label(
            f"{n:02}",
            x,
            y,
            29,
            29,
            14,
            panel=self.accent if inverse else self.tint,
            form=MSO_SHAPE.OVAL,
            align=PP_ALIGN.CENTER,
            colour=self.bg if inverse else self.accent,
            bold=True,
        )

    def rows(
        self,
        body,
        x=48,
        y=141,
        w=864,
        h=331,
        *,
        action=False,
        start=0,
        compare=False,
        inverse=False,
    ):
        height = h / len(body)
        offset = 0 if compare else 80 if action else 43
        for index, item in enumerate(body):
            top = y + height * index
            if index:
                self.block(x, top, w, 0.75, self.bg if inverse else self.rule)
            if action:
                self.label(
                    f"{index + 1:02}",
                    x,
                    top,
                    67,
                    height,
                    42,
                    colour=self.accent,
                    bold=True,
                )
            elif not compare:
                self.marker(start + index + 1, x, top + height / 2 - 14.5)
            self.label(
                item,
                x + offset,
                top,
                w - offset,
                height - 1,
                23,
                name="af:body",
                colour=self.bg if inverse else self.ink,
            )

    def columns(self, body, compare):
        split = (len(body) + 1) // 2
        for col, items in enumerate((body[:split], body[split:])):
            x = 48 + col * 445
            if compare:
                self.block(x, 141, 419, 331, self.accent if col else self.tint)
                self.block(x, 141, 419, 6, self.accent if col else self.rule)
                self.rows(items, x + 20, 156, 379, 301, compare=True, inverse=bool(col))
            else:
                self.rows(items, x, 141, 419, 331, start=col * split)

    def flow(self, body):
        cols = min(3, len(body))
        width = (864 - (cols - 1) * 32) / cols
        height = 149 if len(body) > 3 else 331
        prev = None
        for i, item in enumerate(body):
            col = i if i < 3 else 5 - i
            x = 48 + col * (width + 32)
            y = 141 if i < 3 else 322
            box = self.label(
                item,
                x,
                y,
                width,
                height,
                21,
                panel=self.tint,
                name="af:body",
                inset=13,
                offset=52,
            )
            self.block(x, y, width, 4, self.accent)
            self.marker(i + 1, x + 13, y + 14, True)
            if prev is not None:
                a, b = (3, 1) if i < 3 else ((2, 0) if i == 3 else (1, 3))
                line = self.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
                line.begin_connect(prev, a)
                line.end_connect(box, b)
                line.line.color.rgb = _colour(self.accent)
                line.line.width = Pt(2.2)
                arrow = OxmlElement("a:tailEnd")
                arrow.set("type", "triangle")
                line._element.spPr.get_or_add_ln().append(arrow)
            prev = box

    def crafted(self, page, number, count):
        values, profile = scene.fields(page, number, count)
        if profile is None:
            return False
        ops = scene.recipe(*profile)
        # Keep sibling labels and paragraphs at a shared point size. Preflight
        # all regions before painting, so fallback never leaves partial objects.
        sizes = {}
        try:
            for kind, _, _, _, width, height, *args in ops:
                if kind != "text" or not (value := values[args[0]]):
                    continue
                pt = _size(value, width, height, args[1])
                if profile[0] == "indicators" and args[0].startswith("text"):
                    pt = min(pt, int(0.92 * width / sum(map(_unit_width, value))))
                if pt < 10:
                    return False
                family = args[0].rstrip("0123456789")
                sizes[family] = min(sizes.get(family, pt), pt)
        except ValueError:
            return False
        self._paint(ops, values, sizes)
        return True

    def _paint(self, ops, values, sizes):
        for kind, shade, x, y, w, h, *args in ops:
            if kind == "symbol":
                start = len(self.shapes)
                symbol = shade
                continue
            if kind == "end":
                group = self.shapes.add_group_shape(list(self.shapes)[start:])
                group.name = "af:symbol-" + symbol
                continue
            colour = getattr(self, shade)
            if kind == "path":
                coords = [w, h, *args]
                pen = self.shapes.build_freeform(Pt(x), Pt(y))
                pen.add_line_segments(
                    [(Pt(a), Pt(b)) for a, b in zip(coords[::2], coords[1::2])],
                    close=True,
                )
                obj = pen.convert_to_shape()
                obj.fill.solid()
                obj.fill.fore_color.rgb = _colour(colour)
                obj.line.fill.background()
                obj.shadow.inherit = False
                for item in obj._element.xpath("./p:style/a:effectRef"):
                    item.set("idx", "0")
                obj.name = "af:decoration"
            elif kind == "text":
                key, _pt, weight, center = args
                value = values[key]
                if not value:
                    continue
                base = key.rstrip("0123456789")
                role = {
                    "num": "index",
                    "date": "event-date" if values.get("moved" + key[4:]) else "index",
                    "lead": "body",
                    "decision": "body",
                    "plain": "body",
                    "head": "item-label",
                    "text": "item-copy",
                    "tail": "item-tail",
                }.get(base, base)
                if base == "head":
                    role = {"：": "label-zh", ": ": "label-en"}.get(
                        values.get("join" + key[4:]), role
                    )
                self.label(
                    value,
                    x,
                    y,
                    w,
                    h,
                    sizes[base],
                    name="af:" + role,
                    measured=True,
                    colour=colour,
                    bold=bool(weight),
                    align=PP_ALIGN.CENTER if center else PP_ALIGN.LEFT,
                )
            else:
                self.block(
                    x,
                    y,
                    w,
                    h,
                    colour,
                    MSO_SHAPE.OVAL if kind == "oval" else MSO_SHAPE.RECTANGLE,
                )

    def chart_panel(self, page, number, count):
        chart = page["chart"]
        self.block(36, 27, 5, 30, self.accent)
        self.label(page["title"], 53, 14, 868, 56, 30, name="af:title", bold=True)
        caption = chart["series"] + (f"（{chart['unit']}）" if chart["unit"] else "")
        self.label(caption, 40, 69, 572, 40, 17, bold=True)
        lines = [s for s in page["body"] if s.strip()]
        if lines:
            self.block(640, 95, 284, 371, self.tint)
            self.block(640, 95, 284, 4, self.accent)
            spacing = 351 / len(lines)
            # Do not silently lose annotations or turn them into tiny type.
            pt = min(_size(line, 254, spacing - 10, 16) for line in lines)
            _require(pt >= 10, "slide_text_too_dense")
            for index, line in enumerate(lines):
                top = 105 + index * spacing
                if index:
                    self.block(655, top, 254, 1, self.rule)
                self.label(
                    line,
                    655,
                    top + 5,
                    254,
                    spacing - 10,
                    pt,
                    name="af:body",
                    measured=True,
                )
        self.block(36, 491, 888, 1, self.rule)
        if page["source"]:
            self.label(
                page["source"], 36, 494, 786, 40, 11, name="af:source", colour=self.dim
            )
        self.label(
            f"{number:02} / {count:02}",
            824,
            494,
            100,
            40,
            12,
            name="af:folio",
            colour=self.accent,
            bold=True,
            align=PP_ALIGN.RIGHT,
        )

    def content(self, data, image):
        layout, title = data["layout"], data["title"]
        body = [item for item in data["body"] if item.strip()]
        if image:
            self.picture(image, layout == "cover")
        if layout == "cover":
            self.cover(title, body, bool(image))
            return
        self.label(title, 48, 52, 864, 80, 34, name="af:title", bold=True)
        if not body:
            return
        if image:
            self.rows(body, w=460)
        elif layout == "flow":
            self.flow(body)
        elif len(body) > 1 and (
            layout == "compare" or (layout == "brief" and len(body) > 3)
        ):
            self.columns(body, layout == "compare")
        else:
            self.rows(body, action=layout == "action")


def export_pptx(
    deck: dict, *, fallback_pages: set[int] | None = None, _format_trial=None
) -> bytes:
    """Create a new presentation. The calling service validates the deck schema."""
    book = Presentation()
    book.slide_width, book.slide_height = Pt(960), Pt(540)
    book._element.sldSz.set("type", "screen16x9")
    _require(not _UNSAFE_TEXT.search(deck["title"]), "invalid_slide_text")
    book.core_properties.title = deck["title"]
    book.core_properties.author = "Anti-FOMO"
    book.core_properties.last_modified_by = ""
    book.core_properties.comments = ""
    theme = deck["theme"]
    pages = deck["slides"]
    _require(1 <= len(pages) <= 32 and theme in THEMES)
    total = 0
    for page_no, data in enumerate(pages, 1):
        _require(data["layout"] in LAYOUTS)
        image = validate_image(data["image"]) if data.get("image") else None
        total += len(image or b"")
        _require(total <= TOTAL_IMAGES, "too_many_slide_images")
        texts = [data["title"], data["notes"], data["source"], *data["body"]]
        _require(not any(_UNSAFE_TEXT.search(s) for s in texts), "invalid_slide_text")
        slide = book.slides.add_slide(book.slide_layouts[6])
        # Editor metadata is a convenience for round-trips, never an ACL.
        locked = ":locked" if data.get("locked") else ""
        selected = data.get("treatment")
        _require(selected is None or selected in scene.TREATMENTS)
        treatment = f":{selected}" if selected else ""
        slide._element.cSld.set(
            "name", f"af:{theme}:{data['layout']}{locked}{treatment}"
        )
        canvas = _Canvas(slide, theme, deck.get("brand"))
        if data.get("chart") is not None:
            _require(not image, "one_main_visual")
            charts.add_chart(slide, data["chart"], theme)
            canvas.chart_panel(data, page_no, len(pages))
        elif not (
            (data["layout"] in scene.LAYOUTS or data["layout"] == "compare")
            and not image
            and canvas.crafted(data, page_no, len(pages))
        ):
            if (
                fallback_pages is not None
                and not image
                and data["layout"] in scene.LAYOUTS
            ):
                fallback_pages.add(page_no - 1)
            canvas.frame(page_no, len(pages), data["source"])
            canvas.content(
                data
                if data["layout"] not in scene.LAYOUTS
                else {**data, "layout": "brief"},
                image,
            )
        master.write_transition(slide._element, data.get("transition"))
        if data["notes"]:
            slide.notes_slide.notes_text_frame.text = data["notes"]
    out = BytesIO()
    if deck.get("brand"):
        branding.apply_brand(book, deck["brand"], theme)
    # A local Python caller can calibrate native font runs before both proof and export.
    # No format callbacks or paths are accepted from a deck or an HTTP request.
    if _format_trial is not None:
        _format_trial(book, pages)
    book.save(out)
    _require(out.tell() <= MAX_BYTES, "pptx_too_large")
    return out.getvalue()


_NS = {
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
_P = "{" + _NS["p"] + "}"
_A = "{" + _NS["a"] + "}"
_R = "{" + _NS["r"] + "}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_MAIN = "ppt/presentation.xml"


def _relations(root, file, names):
    """Resolve package references only, never filesystem paths or URLs."""
    _require(root.tag == _REL + "Relationships")
    links = {}
    folder = posixpath.dirname(posixpath.dirname(file))
    for rel in root:
        raw = unquote(rel.get("Target", ""))
        _require(
            rel.tag == _REL + "Relationship"
            and rel.get("TargetMode", "Internal") == "Internal"
            and not raw.startswith("//")
            and not re.search(r"[:\\?#\x00-\x1f]", raw),
            "external_slide_reference",
        )
        path = posixpath.normpath(posixpath.join(folder, raw)).lstrip("/")
        key = rel.get("Id")
        _require(key and key not in links and path in names)
        links[key] = (rel.get("Type", ""), path)
    return links


_BOOK_PART = re.compile(r"ppt/embeddings/Microsoft_Excel_Sheet[1-9][0-9]{0,3}\.xlsx")
_CHART_PART = re.compile(r"ppt/charts/chart[1-9][0-9]{0,3}\.xml")


def _native_charts(archive, parts, links):
    """Allow a bounded one-to-one slide -> chart -> workbook graph only.

    Never open embedded programs or trust a marker alone. Workbook data is
    checked and discarded. The plotted cache is the sole source on import.
    """
    books = {p for p in archive.namelist() if _BOOK_PART.fullmatch(p)}
    _require(len(books) <= 32)
    result = {}
    claimed = set()
    charts_seen = set()
    for path, root in parts.items():
        if not path.startswith("ppt/slides/") or root.tag != _P + "sld":
            continue
        cs = root.find("p:cSld", _NS)
        if cs is None or not cs.get("name", "").startswith("af:"):
            continue
        tree = cs.find("p:spTree", _NS)
        if tree is None:
            continue
        objects = _objects(tree)
        for shape, name in objects:
            if name != "af:chart" or shape.tag != _P + "graphicFrame":
                continue
            _require(path not in result and len(result) < 32)
            targets = shape.findall("a:graphic/a:graphicData/c:chart", _NS)
            _require(len(targets) == 1)
            relpath = "ppt/slides/_rels/" + posixpath.basename(path) + ".rels"
            kind, target = links.get(relpath, {}).get(
                targets[0].get(_R + "id"), ("", "")
            )
            _require(
                kind == _NS["r"] + "/chart"
                and _CHART_PART.fullmatch(target)
                and target not in charts_seen
            )
            charts_seen.add(target)
            _require(archive.getinfo(target).file_size <= 262144)
            data = archive.read(target)
            chart = charts.read_chart(data)
            external = parts[target].find("c:externalData", _NS)
            _require(external is not None)
            chart_links = links.get(
                "ppt/charts/_rels/" + posixpath.basename(target) + ".rels", {}
            )
            kind, book = chart_links.get(external.get(_R + "id"), ("", ""))
            _require(
                len(chart_links) == 1
                and kind == _NS["r"] + "/package"
                and book in books
                and book not in claimed
            )
            charts.validate_workbook(archive.read(book), chart)
            claimed.add(book)
            result[path] = chart
    _require(books == claimed)
    incoming = [
        target
        for refs in links.values()
        for kind, target in refs.values()
        if target in books or target in charts_seen
    ]
    _require(len(incoming) == len(books) + len(charts_seen))
    return result


def _package(archive):
    entries = archive.infolist()
    _require(0 < len(entries) <= 2048, "pptx_too_large")
    _require(sum(i.file_size for i in entries) <= 48_000_000, "pptx_too_large")
    names = set(archive.namelist())
    _require(len({name.casefold() for name in names}) == len(entries))
    pages = {}
    links = {}
    nodes = 0
    for entry in entries:
        path = entry.filename
        lower = path.lower()
        _require(
            path == entry.orig_filename
            and not path.startswith("/")
            and not re.search(r"[\\:\x00-\x1f]", path)
            and not ({"..", "."} & set(path.split("/")))
            and not entry.flag_bits & 1
            and entry.compress_type in (ZIP_DEFLATED, ZIP_STORED)
            and not lower.startswith("ppt/activex/")
            and (
                not lower.startswith("ppt/embeddings/")
                or (_BOOK_PART.fullmatch(path) and entry.file_size <= 262144)
            )
            and "vbaproject" not in lower
        )
        if not lower.endswith((".xml", ".rels")):
            continue
        _require(entry.file_size <= 4_000_000, "pptx_too_large")
        # Check depth and node counts while parsing, before materialising a
        # complete tree. Never expand entities or process external resources.
        with archive.open(entry) as stream:
            xml = iterparse(stream, events=("start", "end"), forbid_dtd=True)
            depth = 0
            for event, elem in xml:
                if event == "start":
                    depth += 1
                    nodes += 1
                    _require(depth <= 64 and nodes <= 300_000, "pptx_too_large")
                    _require(
                        elem.tag != _P + "oleObj" and _R + "link" not in elem.attrib,
                        "external_slide_reference",
                    )
                else:
                    depth -= 1
        root = xml.root
        if lower.endswith(".rels"):
            links[path] = _relations(root, path, names)
        elif path == "[Content_Types].xml":
            types = {n.get("PartName"): n.get("ContentType", "") for n in root}
            _require(
                types.get("/" + _MAIN)
                == "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
            )
        elif (
            path in (_MAIN, "docProps/core.xml")
            or _CHART_PART.fullmatch(path)
            or path.startswith(("ppt/slides/", "ppt/notesSlides/"))
        ):
            pages[path] = root
    _require("[Content_Types].xml" in names and _MAIN in pages)
    _require(
        (_NS["r"] + "/officeDocument", _MAIN) in links.get("_rels/.rels", {}).values()
    )
    _require(pages[_MAIN].tag == _P + "presentation")
    return pages, links


def _lines(text_body):
    if text_body is None:
        return []
    result = []
    for para in text_body.findall("a:p", _NS):
        text = "".join(
            "\n" if node.tag == _A + "br" else (node.text or "")
            for node in para.iter()
            if node.tag in (_A + "t", _A + "br")
        )
        result.extend(line.strip() for line in text.splitlines() if line.strip())
    return result


def _objects(tree):
    for obj in tree:
        nv = obj.find("*/p:cNvPr", _NS)
        if nv is not None and nv.get("hidden", "").lower() in ("1", "true", "on"):
            continue
        if obj.tag == _P + "grpSp":
            yield from _objects(obj)
        elif nv is not None:
            yield obj, nv.get("name", "")


def _placeholder(shape):
    ph = shape.find("*/p:nvPr/p:ph", _NS)
    return ph.get("type", "") if ph is not None else ""


def _notes(parts, relations):
    notes = [
        path for kind, path in relations.values() if kind == _NS["r"] + "/notesSlide"
    ]
    if not notes:
        return ""
    _require(len(notes) == 1 and notes[0].startswith("ppt/notesSlides/"))
    root = parts[notes[0]]
    _require(root.tag == _P + "notes")
    lines = []
    tree = root.find("p:cSld/p:spTree", _NS)
    _require(tree is not None)
    for shape, _ in _objects(tree):
        if _placeholder(shape) == "body":
            lines.extend(_lines(shape.find("p:txBody", _NS)))
    result = "\n".join(lines)
    _require(len(result) <= 1800, "slide_notes_too_long")
    return result


def _picture(obj, links):
    # A cropped photo may intentionally hide sensitive regions; never reveal
    # its original pixels when reconstructing the page.
    fill = obj.find("p:blipFill", _NS)
    if fill is None:
        return None
    crop = fill.find("a:srcRect", _NS)
    if crop is not None and any(v != "0" for v in crop.attrib.values()):
        return None
    ref = fill.find("a:blip", _NS)
    if ref is None:
        return None
    kind, path = links.get(ref.get(_R + "embed"), ("", ""))
    if kind != _NS["r"] + "/image" or not path.startswith("ppt/media/"):
        return None
    ext = obj.find("p:spPr/a:xfrm/a:ext", _NS)
    area = int(ext.get("cx", "0")) * int(ext.get("cy", "0")) if ext is not None else 0
    return area, path


def _extract(tree, links, native):
    title, source = "", ""
    items = []
    images = []
    flattened = False
    previous_label = False
    pending_date = None
    for shape, name in _objects(tree):
        if shape.tag == _P + "pic":
            images.append(_picture(shape, links))
            continue
        if shape.tag == _P + "graphicFrame":
            table = shape.find("a:graphic/a:graphicData/a:tbl", _NS)
            if table is not None:
                flattened = True
                for row in table.findall("a:tr", _NS):
                    cells = [
                        " ".join(_lines(tc.find("a:txBody", _NS)))
                        for tc in row.findall("a:tc", _NS)
                    ]
                    if any(cells):
                        items.append(" | ".join(cells))
            continue
        lines = _lines(shape.find("p:txBody", _NS))
        ph = _placeholder(shape)
        if not lines or ph in ("dt", "sldNum", "hdr", "ftr"):
            continue
        if native and name in ("af:folio", "af:index"):
            continue
        if native and name == "af:item-tail" and items and "｜" in items[-1]:
            items[-1] += "\n".join(lines)
            previous_label = False
            continue
        if native and name == "af:event-date":
            # Retain an edited or orphaned date even when its label was deleted.
            items.append("\n".join(lines))
            pending_date = len(items) - 1
            previous_label = False
            continue
        if native and name in ("af:item-label", "af:label-zh", "af:label-en"):
            items.append("\n".join(lines))
            previous_label = {"af:label-zh": "：", "af:label-en": ": "}.get(name, "｜")
            continue
        if previous_label and native and name == "af:item-copy" and items:
            prefix = ""
            if pending_date == len(items) - 2:
                prefix = items.pop(-2) + "，"
            pending_date = None
            items[-1] += previous_label + prefix + "\n".join(lines)
            previous_label = False
            continue
        previous_label = False
        if native and name == "af:source" and not source:
            source = "\n".join(lines)
            _require(len(source) <= 280)
        elif not title and (
            (native and name == "af:title") or ph in ("title", "ctrTitle")
        ):
            title = ("\n" if native else " ").join(lines)
        elif native and name == "af:body":
            items.append("\n".join(lines))
        else:
            items.extend(lines)
    if not title and items:
        title = items.pop(0)
    wrapped = len(title) > 96 or any(len(s) > 140 for s in items)
    if len(title) > 96:
        items.insert(0, title[96:])
        title = title[:96]
    chunks = [
        s[i : i + 140].strip()
        for s in items
        for i in range(0, len(s), 140)
        if s[i : i + 140].strip()
    ]
    return title, source, chunks, images, flattened, wrapped


def _read(archive, lang):
    parts, rels = _package(archive)
    native_charts = _native_charts(archive, parts, rels)
    order = parts[_MAIN].findall("p:sldIdLst/p:sldId", _NS)
    _require(0 < len(order) <= 32, "slide_count_limit")
    deck = {"title": "", "theme": "azure", "slides": [], "warnings": []}
    brand = branding.native_brand(parts, rels, archive)
    if brand is not None:
        deck["brand"] = brand
    messages = deck["warnings"]
    seen = set()
    image_bytes = 0

    def tr(zh, en):
        return en if lang == "en" else zh

    messages.append(
        tr(
            "按放映顺序重排文字和每页一张主图。仅恢复本工作台支持的图表与转场。限工作台生成的品牌主题可恢复。外部母版、版式、对象动画、音视频和批注不保留。请复核文字顺序和讲者备注。",
            "Reflowed text and up to one main image per slide in presentation order. Only supported studio charts and transitions are restored. Only studio brand profiles are restored. External masters, layout, object animations, AV and comments are not retained. Review reading order and notes.",
        )
    )
    main = rels.get("ppt/_rels/presentation.xml.rels", {})
    for number, item in enumerate(order, 1):
        kind, path = main.get(item.get(_R + "id"), ("", ""))
        _require(
            kind == _NS["r"] + "/slide"
            and path.startswith("ppt/slides/")
            and path not in seen
        )
        seen.add(path)
        root = parts[path]
        _require(root.tag == _P + "sld")
        locator = tr(f"原稿第 {number} 页", f"Original slide {number}")
        if root.get("show", "1").lower() in ("0", "false", "off"):
            messages.append(
                locator + tr("为隐藏页，未导入。", " was hidden and skipped.")
            )
            continue
        cs = root.find("p:cSld", _NS)
        _require(cs is not None)
        shape_tree = cs.find("p:spTree", _NS)
        _require(shape_tree is not None)
        refs = rels.get("ppt/slides/_rels/" + posixpath.basename(path) + ".rels", {})
        marker = cs.get("name", "").split(":")
        treatment = (
            marker.pop()
            if len(marker) in (4, 5) and marker[-1] in scene.TREATMENTS
            else None
        )
        native = (
            (len(marker) == 3 or (len(marker) == 4 and marker[3] == "locked"))
            and marker[0] == "af"
            and marker[1] in THEMES
            and marker[2] in LAYOUTS
        )
        title, source, body, pictures, table, wrapped = _extract(
            shape_tree, refs, native
        )
        chart = native_charts.get(path)
        _require(chart is None or (native and not pictures))
        transition = master.read_transition(root) if native else None
        layout = marker[2] if native else ("cover" if not deck["slides"] else "brief")
        if native and not deck["slides"]:
            deck["theme"] = marker[1]
            core = parts.get("docProps/core.xml")
            if core is not None:
                original_title = core.findtext(
                    "{http://purl.org/dc/elements/1.1/}title", ""
                ).strip()
                if 0 < len(original_title) <= 120:
                    deck["title"] = original_title
        notes = _notes(parts, refs)
        image = ""
        alerts = []
        candidates = [p for p in pictures if p is not None]
        if candidates:
            _, target = max(candidates)
            if archive.getinfo(target).file_size <= min(
                IMAGE_LIMIT, TOTAL_IMAGES - image_bytes
            ):
                blob = archive.read(target)
                try:
                    fmt = _inspect_image(blob)[0]
                except ValueError:
                    pass
                else:
                    image_bytes += len(blob)
                    image = f"data:image/{fmt};base64," + base64.b64encode(blob).decode(
                        "ascii"
                    )
        if len(pictures) > int(bool(image)):
            alerts.append(
                tr(
                    "已忽略附图、裁剪图或不支持的图片",
                    "extra, cropped or unsupported images skipped",
                )
            )
        if table:
            alerts.append(tr("表格按行转为文字", "table rows converted to text"))
        if wrapped:
            alerts.append(
                tr(
                    "长标题或段落已拆分，请核对分行",
                    "long passages split, review line breaks",
                )
            )
        if len(body) > 6:
            alerts.append(tr("长内容已拆为多页", "content split across slides"))
        if not title:
            alerts.append(
                tr("未提取到标题，请检查原稿", "no title extracted, review original")
            )
        title = title or locator
        if alerts:
            messages.append(locator + " · " + " / ".join(alerts))
        for i in range(0, max(1, len(body)), 6):
            _require(len(deck["slides"]) < 32, "slide_count_limit")
            deck["slides"].append(
                {
                    "title": title,
                    **({"chart": chart} if chart and not i else {}),
                    **({"transition": transition} if transition and not i else {}),
                    "layout": layout if not i else "brief",
                    "body": body[i : i + 6],
                    "notes": notes if not i else "",
                    "source": source if native else locator,
                    "locked": native and len(marker) == 4,
                    **(
                        {"treatment": treatment}
                        if native and treatment and not i
                        else {}
                    ),
                    "image": image if not i else "",
                }
            )
    _require(deck["slides"], "no_visible_slides")
    deck["title"] = deck["title"] or deck["slides"][0]["title"]
    if image_bytes:
        messages.append(
            tr(
                "图片按原始字节保留，可能包含元数据。请在外发前检查。",
                "Images retain original bytes, including possible metadata. Review before sharing.",
            )
        )
    return deck


def import_pptx(raw: bytes, lang: str = "zh") -> dict:
    """Reconstruct a bounded review draft from supported, visible slide content."""
    _require(0 < len(raw) <= MAX_BYTES and raw.startswith(b"PK\x03\x04"))
    try:
        with ZipFile(BytesIO(raw)) as archive:
            return _read(archive, lang)
    except (
        BadZipFile,
        DefusedXmlException,
        ParseError,
        OverflowError,
        RuntimeError,
        OSError,
        EOFError,
        LookupError,
        zlib.error,
    ) as exc:
        raise ValueError("invalid_pptx") from exc
