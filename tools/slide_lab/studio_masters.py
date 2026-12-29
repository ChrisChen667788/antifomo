"""Original, editable design systems for the cross-master experiment.

Only generate new slides. No importing unknown XML or reading client decks.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from xml.etree import ElementTree as ET

from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.xmlchemy import OxmlElement
from pptx.shapes.shapetree import SlideShapes

from .blueprint import _new_deck
from .blueprint_art import box
from .field_deck_art import (
    AQUA,
    BLUE,
    FONT,
    INK,
    LINE,
    NAVY,
    TEAL,
    WHITE,
    document_properties,
)
from .field_layout import ICE, draw_excerpt


@dataclass(frozen=True)
class House:
    name: str
    background: str
    ink: str
    primary: str
    secondary: str
    muted: str
    line: str
    tint: str
    wash: str
    night: str
    night_end: str
    on_night: str


HOUSES = {
    "retail": House(
        "栖屿零售",
        "FFFDFF",
        "24193E",
        "6134AE",
        "B84462",
        "655679",
        "DFD8EB",
        "F6F2FF",
        "EAE0FC",
        "261639",
        "543184",
        "F6CBFB",
    ),
    "tech": House(
        "澄星计算",
        "09182D",
        "F2F8FF",
        "69E8DC",
        "89B9FF",
        "A3BED9",
        "294566",
        "EFF8FF",
        "D7F5FF",
        "102949",
        "103A51",
        "76F3E9",
    ),
    "industry": House(
        "砺石工程",
        "F8F9FA",
        "1F2B38",
        "A13B09",
        "305B77",
        "515F6C",
        "C9CDD1",
        "FFF4E8",
        "F5E7DB",
        "192835",
        "344756",
        "FFC691",
    ),
    "finance": House(
        "松衡金融",
        "FFFDF7",
        "172E2A",
        "00624E",
        "805C24",
        "52675B",
        "D6D8CC",
        "F3F5E9",
        "E4EEE3",
        "072F2C",
        "145849",
        "FBDD99",
    ),
}


def dark_surface(rgb):
    """WCAG relative luminance midpoint where black/white have equal contrast."""
    if len(rgb) != 6:
        raise ValueError("expected RGB")
    v = [int(rgb[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    y = sum(
        a * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
        for a, x in zip((0.2126, 0.7152, 0.0722), v, strict=True)
    )
    return y < 0.17913


def choose(axis, background, *, override=None):
    """In the opt-in three-point collection, use the master tone on section pages."""
    if axis not in ("layout", "focus", "contrast"):
        raise ValueError("unknown axis")
    if override is not None:
        if type(override) is not int or override not in (0, 1):
            raise ValueError("unknown variant")
        return override
    if axis == "contrast":
        return int(dark_surface(background))
    return int(axis == "focus")


def _theme(deck, house):
    part = deck.slide_master.part.part_related_by(RT.THEME)
    root = ET.fromstring(part.blob)
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    colors = root.find(".//" + ns + "clrScheme")
    dark = dark_surface(house.background)
    if dark:
        mapping = deck.slide_master._element.xpath("./p:clrMap")[0]
        mapping.set("bg1", "dk1")
        mapping.set("tx1", "lt1")
    colors.set("name", house.name)
    for key, hex_value in {
        "dk1": house.background if dark else house.ink,
        "lt1": house.ink if dark else house.background,
        "dk2": house.night,
        "lt2": house.tint,
        "accent1": house.primary,
        "accent2": house.secondary,
        "accent3": house.muted,
        "accent4": house.night_end,
        "accent5": house.on_night,
        "accent6": house.line,
    }.items():
        child = colors.find(ns + key)
        child.clear()
        ET.SubElement(child, ns + "srgbClr", val=hex_value)
    for family in ("majorFont", "minorFont"):
        for elem in root.find(".//" + ns + family):
            if elem.tag in (ns + "latin", ns + "ea") or elem.get("script") == "Hans":
                elem.set("typeface", FONT)
    part.blob = ET.tostring(root, encoding="utf-8", xml_declaration=True)


def create(name):
    house = HOUSES[name]
    deck = _new_deck(house.name + "  /  方案评审")
    _theme(deck, house)
    master = deck.slide_master
    layout = deck.slide_layouts[6]
    base = master._element.cSld
    base.set("name", house.name)
    layout._element.cSld.set("name", house.name + " · 正文")
    bg = base.xpath("./p:bg")[0]
    bg.clear()
    prop = OxmlElement("p:bgPr")
    bg.append(prop)
    fill = OxmlElement("a:solidFill")
    prop.append(fill)
    color = OxmlElement("a:srgbClr")
    color.set("val", house.background)
    fill.append(color)
    mark = SlideShapes(master.shapes.element, master)
    trim = SlideShapes(layout.shapes.element, layout)
    # Keep the native signature in the footer only, including at 16:9 scaling.
    if name == "finance":
        box(mark, 852, 524, 60, 2, house.secondary, "金线")
        box(mark, 852, 528, 60, 1, house.primary, "副线")
    else:
        for j, h in enumerate(
            {"retail": (9, 9, 9), "tech": (4, 11, 7, 4), "industry": (4, 7, 10)}[name]
        ):
            box(
                mark,
                870 + j * 12,
                533 - h,
                9,
                h,
                house.primary if j != 1 else house.secondary,
                "标识",
                ellipse=name == "retail",
            )
    box(trim, 918, 520, 4, 13, house.secondary, "版式标识")
    return deck


def paint(deck, name, row, variant, icons):
    h = HOUSES[name]
    page = draw_excerpt(
        deck, row, variant, icons, footer=h.name + "    /    方案评审    ·    模拟案例"
    )
    dark = dark_surface(h.background)
    mapping = {
        INK: h.ink,
        BLUE: h.primary,
        TEAL: h.secondary,
        LINE: h.line,
        "4A6583": h.muted,
        NAVY: h.night,
        "124795": h.night_end,
        AQUA: h.on_night,
        WHITE: WHITE,
        ICE: h.tint,
        "DDEFFF": h.wash,
        "E4F0FE": h.night if dark else h.wash,
        "EFF6FF": h.night_end if dark else h.tint,
    }
    for sh in page.shapes:
        colors = mapping
        if row["axis"] == "contrast" and not variant and dark and sh.top / 12700 < 158:
            colors = {**mapping, INK: h.night, TEAL: h.night_end, BLUE: h.night_end}
        if row["axis"] == "focus" and variant and dark and sh.left / 12700 < 355:
            colors = {**mapping, INK: WHITE, TEAL: h.on_night, BLUE: h.on_night}
        for rgb in sh._element.xpath(".//a:srgbClr"):
            if rgb.get("val") in colors:
                rgb.set("val", colors[rgb.get("val")])
    return page


def build(name, rows, variants, icons):
    deck = create(name)
    for row, variant in zip(rows, variants, strict=True):
        paint(deck, name, row, variant, icons)
    if not deck.slides:
        raise ValueError("empty deck")
    document_properties(deck, "原创虚构品牌。仅用于版式复核。")
    out = BytesIO()
    deck.save(out)
    return out.getvalue()
