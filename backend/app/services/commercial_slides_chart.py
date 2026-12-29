"""A bounded editable PowerPoint chart. Import reads caches, never opens Excel."""

from __future__ import annotations

import math
import re
import zlib
from decimal import Decimal
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_DATA_LABEL_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_LABEL_POSITION,
    XL_TICK_MARK,
)
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from xlsxwriter import Workbook

from app.services.commercial_slides_master import axis as axis_scale

MAX_PART_BYTES = 256 * 1024
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_AF = "{urn:anti-fomo:slides:chart:1}measure"
_EXT = "{09434A5F-A38E-42E3-8329-840ACB917AAC}"
_CHARTS = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS}


def _require(ok):
    if not ok:
        raise ValueError("invalid_slide_chart")


def _text(value, limit, required=True):
    _require(
        isinstance(value, str)
        and (value or not required)
        and len(value) <= limit
        and value == value.strip()
        and value.isprintable()
        and not value.startswith(("=", "+", "-", "@"))
    )


def _digits(x):
    return max(0, -Decimal(str(x)).normalize().as_tuple().exponent)


def validate_chart(chart: dict) -> None:
    _require(
        isinstance(chart, dict) and set(chart) == {"kind", "unit", "series", "points"}
    )
    _require(chart["kind"] in ("column", "line"))
    _text(chart["series"], 28)
    _text(chart["unit"], 8, required=False)
    points = chart["points"]
    _require(isinstance(points, list) and 2 <= len(points) <= 6)
    seen = set()
    for point in points:
        _require(isinstance(point, dict) and set(point) == {"label", "value"})
        _text(point["label"], 12)
        _require(point["label"] not in seen)
        seen.add(point["label"])
        x = point["value"]
        _require(
            type(x) in (float, int)
            and -1_000_000_000 <= x <= 1_000_000_000
            and _digits(x) <= 4
        )


class _LiteralData(CategoryChartData):
    """Keep labels literal, including strings Excel might recognize as URLs."""

    def __init__(self, chart, values, fmt):
        super().__init__(number_format=fmt)
        self.spec = chart
        self.categories = [p["label"] for p in chart["points"]]
        self.add_series(chart["series"], values)

    @property
    def xlsx_blob(self):
        out = BytesIO()
        with Workbook(out, {"in_memory": True}) as workbook:
            sheet = workbook.add_worksheet("Sheet1")
            sheet.set_column(0, 1, 28)
            sheet.write_string(0, 1, self.spec["series"])
            for i, p in enumerate(self.spec["points"], 1):
                sheet.write_string(i, 0, p["label"])
                sheet.write_number(i, 1, p["value"])
        return out.getvalue()


def _format(places):
    return "0" + ("." + "0" * places if places else "")


def _font(font, size, color, bold=False):
    font.name = "Microsoft YaHei"
    font.size = Pt(size)
    font.bold = bold
    font.color.rgb = RGBColor.from_string(color)


def _solid(fill, color):
    fill.solid()
    fill.fore_color.rgb = RGBColor.from_string(color)


def _fill_properties(bg):
    props = OxmlElement("c:spPr")
    color = OxmlElement("a:srgbClr")
    color.set("val", bg)
    props.append(OxmlElement("a:solidFill"))
    props[0].append(color)
    props.append(OxmlElement("a:ln"))
    props[1].append(OxmlElement("a:noFill"))
    return props


def _chart_fields(space, unit, bg):
    # Preserve the actual numbers and series name (including percentages).
    space.insert(space.index(space.find(_C + "txPr")), _fill_properties(bg))
    ext_list = OxmlElement("c:extLst")
    ext = OxmlElement("c:ext")
    ext.set("uri", _EXT)
    ext.append(space.makeelement(_AF, {"unit": unit}))
    ext_list.append(ext)
    space.append(ext_list)


def add_chart(slide, chart: dict, theme: str):
    """Paint only the left panel. The host slide draws the caption and source."""
    from app.services.commercial_slides_pptx import THEMES

    validate_chart(chart)
    bg, ink, accent, _, rule, dim = THEMES[theme]
    values = [p["value"] for p in chart["points"]]
    places = max(map(_digits, values))
    fmt = _format(places)
    frame = slide.shapes.add_chart(
        _CHARTS[chart["kind"]],
        Pt(40),
        Pt(114),
        Pt(574),
        Pt(331),
        _LiteralData(chart, values, fmt),
    )
    frame.name = "af:chart"
    native = frame.chart
    native.has_legend = False
    native.has_title = False
    _font(native.font, 11, ink)
    plot = native.plots[0]
    series = native.series[0]
    category, axis = native.category_axis, native.value_axis
    for item in (category, axis):
        item.major_tick_mark = item.minor_tick_mark = XL_TICK_MARK.NONE
        item.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        item.format.line.fill.background()
    _font(category.tick_labels.font, 11, ink)
    _font(axis.tick_labels.font, 10, dim)
    axis.minimum_scale, axis.maximum_scale, axis.major_unit = axis_scale(
        values, chart["unit"]
    )
    # Axis precision depends on the tick spacing, not on the input series.
    axis.tick_labels.number_format = _format(_digits(axis.major_unit))
    axis.has_major_gridlines = True
    grid = axis.major_gridlines.format.line
    grid.color.rgb = RGBColor.from_string(rule)
    grid.width = Pt(0.7)
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = fmt
    labels.show_value = True
    longest = max(len(f"{v:.{places}f}") for v in values)
    size = max(8, min(12, 760 // (len(values) * longest)))
    _font(labels.font, size, ink, True)
    labels._element.insert_element_before(_fill_properties(bg), "c:txPr")
    if chart["kind"] == "column":
        # LibreOffice otherwise renders some negative columns as positive.
        series.invert_if_negative = False
        plot.gap_width = 70
        _solid(series.format.fill, accent)
        series.format.line.fill.background()
        labels.position = XL_DATA_LABEL_POSITION.OUTSIDE_END
    else:
        series.smooth = False
        series.format.line.color.rgb = RGBColor.from_string(accent)
        series.format.line.width = Pt(2.8)
        series.marker.style = XL_MARKER_STYLE.CIRCLE
        series.marker.size = 8
        _solid(series.marker.format.fill, accent)
        series.marker.format.line.color.rgb = RGBColor.from_string(bg)
        labels.position = XL_DATA_LABEL_POSITION.ABOVE
        for i, value in enumerate(values):
            neighbors = values[max(i - 1, 0) : i] + values[i + 1 : i + 2]
            if value < min(neighbors) and value > axis.minimum_scale:
                # Keep the override with the plot-level labels. Series-level
                # overrides hide other values on some Office readers.
                node = OxmlElement("c:dLbl")
                for name, val in (
                    ("idx", str(i)),
                    ("dLblPos", "b"),
                    ("showLegendKey", "0"),
                    ("showVal", "1"),
                    ("showCatName", "0"),
                    ("showSerName", "0"),
                    ("showPercent", "0"),
                    ("showBubbleSize", "0"),
                ):
                    item = OxmlElement("c:" + name)
                    item.set("val", val)
                    node.append(item)
                labels._element.insert_element_before(node, "c:numFmt")
    _chart_fields(native._chartSpace, chart["unit"], bg)
    return frame


def _xml(data):
    _require(isinstance(data, bytes) and 0 < len(data) <= MAX_PART_BYTES)
    xml = iterparse(BytesIO(data), events=("start", "end"), forbid_dtd=True)
    depth = count = 0
    try:
        for event, node in xml:
            if event == "start":
                depth += 1
                count += 1
                _require(
                    depth <= 48
                    and count <= 4096
                    and "{" + _R + "}link" not in node.attrib
                )
            else:
                depth -= 1
    except (DefusedXmlException, ParseError, LookupError, UnicodeError) as exc:
        raise ValueError("invalid_slide_chart") from exc
    return xml.root


def _one(root, tag):
    nodes = root.findall(_C + tag)
    _require(len(nodes) == 1)
    return nodes[0]


def _cache(series, field, kind, address):
    source = _one(series, field)
    _require(len(source) == 1)
    ref = _one(source, kind + "Ref")
    cache = _one(ref, kind + "Cache")
    pts = cache.findall(_C + "pt")
    n = len(pts)
    _require(1 <= n <= 6 and _one(cache, "ptCount").get("val") == str(n))
    _require(_one(ref, "f").text in ("Sheet1!" + address(n), "'Sheet1'!" + address(n)))
    values = []
    for i, pt in enumerate(pts):
        _require(pt.get("idx") == str(i))
        value = _one(pt, "v")
        _require(len(value) == 0)
        values.append(value.text or "")
    return values


def _number(text):
    _require(
        len(text) <= 32
        and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?", text)
    )
    decimal = Decimal(text)
    value = float(decimal)
    _require(math.isfinite(value) and Decimal(str(value)) == decimal)
    return value


def read_chart(xml: bytes) -> dict:
    """Read only this editor's single-series chart cache, never formula results."""
    root = _xml(xml)
    _require(
        root.tag == _C + "chartSpace" and len(list(root.iter(_C + "externalData"))) == 1
    )
    meta = [
        node
        for node in _one(root, "extLst")
        if node.tag == _C + "ext" and node.get("uri") == _EXT
    ]
    _require(len(meta) == 1 and len(meta[0]) == 1 and meta[0][0].tag == _AF)
    unit = meta[0][0].get("unit")
    external = _one(root, "externalData")
    _require(
        external.get("{" + _R + "}id")
        and _one(external, "autoUpdate").get("val") in ("0", "false")
    )
    plot = _one(_one(root, "chart"), "plotArea")
    charts = [n for n in root.iter() if n.tag.endswith("Chart")]
    _require(len(charts) == 1 and charts[0] in plot)
    graph = charts[0]
    if graph.tag == _C + "barChart":
        _require(
            _one(graph, "barDir").get("val") == "col"
            and _one(graph, "grouping").get("val") == "clustered"
        )
        kind = "column"
    else:
        _require(
            graph.tag == _C + "lineChart"
            and _one(graph, "grouping").get("val") == "standard"
        )
        kind = "line"
    _require(
        len(list(root.iter(_C + "ser"))) == 1 and len(list(root.iter(_C + "f"))) == 3
    )
    series = _one(graph, "ser")
    names = _cache(series, "tx", "str", lambda _: "$B$1")
    labels = _cache(series, "cat", "str", lambda n: f"$A$2:$A${n + 1}")
    raw = _cache(series, "val", "num", lambda n: f"$B$2:$B${n + 1}")
    _require(len(names) == 1 and len(labels) == len(raw))
    chart = {
        "kind": kind,
        "series": names[0],
        "unit": unit,
        "points": [
            {"label": label, "value": _number(number)}
            for label, number in zip(labels, raw, strict=True)
        ],
    }
    validate_chart(chart)
    return chart


# Chart data embeds exactly one plain worksheet with no code or calculated cells.
_MIME = "application/vnd.openxmlformats-officedocument."
_BOOK_TYPES = {
    "/xl/workbook.xml": _MIME + "spreadsheetml.sheet.main+xml",
    "/xl/worksheets/sheet1.xml": _MIME + "spreadsheetml.worksheet+xml",
    "/xl/sharedStrings.xml": _MIME + "spreadsheetml.sharedStrings+xml",
    "/xl/styles.xml": _MIME + "spreadsheetml.styles+xml",
    "/xl/theme/theme1.xml": _MIME + "theme+xml",
    "/docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml",
    "/docProps/app.xml": _MIME + "extended-properties+xml",
}
_BOOK_LINKS = {
    "_rels/.rels": {
        _R + "/officeDocument": "xl/workbook.xml",
        _R + "/extended-properties": "docProps/app.xml",
        _REL + "/metadata/core-properties": "docProps/core.xml",
    },
    "xl/_rels/workbook.xml.rels": {
        _R + "/worksheet": "worksheets/sheet1.xml",
        _R + "/theme": "theme/theme1.xml",
        _R + "/styles": "styles.xml",
        _R + "/sharedStrings": "sharedStrings.xml",
    },
}
_TYPES = "[Content_Types].xml"
_BOOK_FILES = {_TYPES, *_BOOK_LINKS, *(x[1:] for x in _BOOK_TYPES)}
_BLOCKED = {
    "definedName",
    "externalReference",
    "externalLink",
    "externalBook",
    "externalData",
    "oleObject",
    "oleLink",
    "ddeLink",
    "connection",
    "f",
    "formula",
    "formula1",
    "formula2",
    "hyperlink",
    "hlinkClick",
    "hlinkHover",
    "queryTable",
    "webPublishObject",
    "control",
}


def _book_part(path, root):
    if path in _BOOK_LINKS:
        expected = _BOOK_LINKS[path]
        _require(
            root.tag == "{" + _REL + "}Relationships" and len(root) == len(expected)
        )
        _require(len({r.get("Id") for r in root}) == len(root))
        _require({r.get("Type"): r.get("Target") for r in root} == expected)
        _require(
            all(
                rel.tag == "{" + _REL + "}Relationship"
                and rel.get("Id")
                and rel.get("TargetMode", "Internal") == "Internal"
                and not len(rel)
                for rel in root
            )
        )
    elif path == _TYPES:
        ns = "{http://schemas.openxmlformats.org/package/2006/content-types}"
        _require(root.tag == ns + "Types" and len(root) == len(_BOOK_TYPES) + 2)
        _require(
            {
                n.get("PartName"): n.get("ContentType")
                for n in root
                if n.tag == ns + "Override"
            }
            == _BOOK_TYPES
        )
        _require(
            {
                n.get("Extension"): n.get("ContentType")
                for n in root
                if n.tag == ns + "Default"
            }
            == {
                "xml": "application/xml",
                "rels": "application/vnd.openxmlformats-package.relationships+xml",
            }
        )
    elif path == "xl/workbook.xml":
        sheets = list(root.iter(_X + "sheet"))
        _require(
            root.tag == _X + "workbook"
            and len(sheets) == 1
            and sheets[0].get("name") == "Sheet1"
        )
    elif path == "xl/worksheets/sheet1.xml":
        _require(root.tag == _X + "worksheet")
        cells = list(root.iter(_X + "c"))
        _require(
            5 <= len(cells) <= 14
            and len({cell.get("r") for cell in cells}) == len(cells)
        )
        _require(
            all(
                re.fullmatch("[AB][1-7]", c.get("r", ""))
                and c.get("t", "n") in {"n", "s"}
                for c in cells
            )
        )
    for node in root.iter():
        _require(
            node.tag.rsplit("}", 1)[-1] not in _BLOCKED
            and node.get("TargetMode", "Internal") == "Internal"
        )


def _match_cache(sheet, strings, chart):
    """Reject split-brain workbooks instead of silently showing stale numbers."""
    _require(strings.tag == _X + "sst")
    names = []
    for entry in strings:
        _require(entry.tag == _X + "si" and len(entry) == 1)
        item = entry[0]
        _require(item.tag == _X + "t" and not len(item))
        # XlsxWriter escapes literal Excel control-code lookalikes once.
        names.append(re.sub(r"_x005F_(?=x[0-9A-Fa-f]{4}_)", "_", item.text or ""))
    expected = {"B1": chart["series"]}
    for i, point in enumerate(chart["points"], 2):
        expected[f"A{i}"] = point["label"]
        expected[f"B{i}"] = point["value"]
    cells = {c.get("r"): c for c in sheet.iter(_X + "c")}
    _require(cells.keys() == expected.keys())
    for address, target in expected.items():
        cell = cells[address]
        _require(len(cell) == 1 and cell[0].tag == _X + "v" and not len(cell[0]))
        raw = cell[0].text or ""
        if isinstance(target, str):
            _require(cell.get("t") == "s" and re.fullmatch(r"[0-9]{1,2}", raw))
            _require(int(raw) < len(names) and names[int(raw)] == target)
        else:
            _require(cell.get("t", "n") == "n" and _number(raw) == target)


def validate_workbook(data: bytes, expected: dict | None = None) -> None:
    """Accept a bounded literal workbook. Never evaluate, extract or copy it."""
    _require(isinstance(data, bytes) and 0 < len(data) <= MAX_PART_BYTES)
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            _require(
                len(entries) == len(_BOOK_FILES)
                and set(archive.namelist()) == _BOOK_FILES
            )
            _require(sum(e.file_size for e in entries) <= 1024 * 1024)
            parts = {}
            for entry in entries:
                _require(
                    entry.filename == entry.orig_filename
                    and not entry.flag_bits & 1
                    and entry.compress_type in (ZIP_DEFLATED, ZIP_STORED)
                    and 0 < entry.file_size <= MAX_PART_BYTES
                )
                root = _xml(archive.read(entry))
                _book_part(entry.filename, root)
                parts[entry.filename] = root
            if expected is not None:
                _match_cache(
                    parts["xl/worksheets/sheet1.xml"],
                    parts["xl/sharedStrings.xml"],
                    expected,
                )
    except (OSError, EOFError, BadZipFile, RuntimeError, zlib.error) as exc:
        raise ValueError("invalid_slide_chart") from exc
