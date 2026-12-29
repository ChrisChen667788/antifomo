"""Rebuild a selected design on a new, editable master and blank layout.

Only validated colors, fonts, edge geometry and a re-encoded header image
cross the extraction boundary. No source XML, text, names, relationships,
embeddings, fonts or original media are ever passed to the object editor.
"""

from __future__ import annotations

import base64
import posixpath
import re
import zlib
from io import BytesIO
from typing import Annotated, Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from lxml.etree import SubElement, tostring
from PIL import Image
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.shapes.picture import CT_Picture
from pptx.util import Pt
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_MAIN = "ppt/presentation.xml"
_MARK = "af:brand:1"
_MAX_PNG = 384000
_MAX_GRAPHICS = 24
_MAX_DESIGNS = 8
_SECONDARY = (
    "dk2",
    "lt2",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
)
_HEX = Annotated[str, Field(pattern="^[0-9A-F]{6}$")]
_FONT = re.compile(r"[\w\u3400-\u9fff][\w .()\-]{0,62}", re.UNICODE)


def _check(ok):
    if not ok:
        raise ValueError("invalid_slide_brand")


def _png(blob):
    from app.services.commercial_slides_pptx import _inspect_image

    _, w, h = _inspect_image(blob)
    _check(w <= 4096 and h <= 2048 and w * h <= 3000000)
    with Image.open(BytesIO(blob), formats=["PNG", "JPEG"]) as image:
        # No EXIF, ICC, descriptions, unknown chunks or appended bytes.
        _check(image.getexif().get(274, 1) == 1)
        rendered = image.convert("RGBA")
        _check(rendered.getbbox())
        rendered.info.clear()
        out = BytesIO()
        rendered.save(out, "PNG")
    _check(out.tell() <= _MAX_PNG)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


class Logo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    image: str = Field(max_length=512032)
    x: float = Field(ge=8, le=946)
    y: float = Field(ge=2, le=26)
    w: float = Field(ge=6, le=210)
    h: float = Field(ge=4, le=28)

    @field_validator("image")
    @classmethod
    def clean_image(cls, image):
        from app.services.commercial_slides_pptx import validate_image

        try:
            return _png(validate_image(image))
        except (OSError, SyntaxError, TypeError, OverflowError, zlib.error) as exc:
            raise ValueError("invalid_slide_brand") from exc

    @field_validator("x", "y", "w", "h")
    @classmethod
    def coordinate(cls, value):
        return round(value, 3)

    @model_validator(mode="after")
    def fits(self):
        _check(self.x + self.w <= 330.0001 or self.x >= 630)
        _check(self.x + self.w <= 952.0001 and self.y + self.h <= 30.0001)
        return self


def _rgb(hexcode):
    return tuple(bytes.fromhex(hexcode))


def _light(hexcode):
    def linear(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, _rgb(hexcode))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def is_light(paper, ink):
    return _light(paper) >= _light(ink)


def _contrast(a, b):
    x, y = sorted((_light(a), _light(b)))
    return (y + 0.05) / (x + 0.05)


class Graphic(BaseModel):
    """A bounded, opaque shape outside the 90% native content rectangle."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    layer: Literal["master", "layout"]
    shape: Literal["rect", "roundRect", "ellipse"]
    color: str = Field(pattern="^[0-9A-F]{6}$")
    x: float = Field(ge=0, le=960)
    y: float = Field(ge=0, le=540)
    w: float = Field(ge=0.25, le=960)
    h: float = Field(ge=0.25, le=540)

    @field_validator("x", "y", "w", "h")
    @classmethod
    def coordinate(cls, value):
        return round(value, 3)

    @model_validator(mode="after")
    def edge(self):
        right = round(self.x + self.w, 3)
        bottom = round(self.y + self.h, 3)
        _check(right <= 960 and bottom <= 540)
        _check(bottom <= 30 or self.y >= 520 or right <= 24 or self.x >= 936)
        return self


class Brand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    paper: str = Field(pattern="^[0-9A-F]{6}$")
    ink: str = Field(pattern="^[0-9A-F]{6}$")
    accent: str = Field(pattern="^[0-9A-F]{6}$")
    heading: str
    body: str
    headingLatin: str
    bodyLatin: str
    logo: Logo | None = None
    themeColors: dict[str, _HEX] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    graphics: list[Graphic] = Field(
        default_factory=list, max_length=_MAX_GRAPHICS, exclude_if=lambda v: not v
    )

    @field_validator("heading", "body", "headingLatin", "bodyLatin")
    @classmethod
    def check_font(cls, font):
        _check(font == font.strip() and _FONT.fullmatch(font))
        return font

    @model_validator(mode="after")
    def legible(self):
        if self.themeColors is not None:
            _check(set(self.themeColors) == set(_SECONDARY))
        _check(
            _contrast(self.ink, self.paper) >= 4.5
            and _contrast(self.accent, self.paper) >= 3
        )
        return self


def palette(brand):
    """Canvas colors, in the same order as commercial_slides_pptx.THEMES."""
    paper, ink, accent = brand["paper"], brand["ink"], brand["accent"]

    def blend(other, weight):
        return "".join(
            f"{(a * (100 - weight) + b * weight + 50) // 100:02X}"
            for a, b in zip(_rgb(paper), _rgb(other), strict=True)
        )

    tint, dim = blend(accent, 10), blend(ink, 69)
    if min(_contrast(ink, tint), _contrast(accent, tint)) < 4.5:
        tint = paper
    if _contrast(dim, paper) < 4.5:
        dim = ink
    return paper, ink, accent, tint, blend(ink, 24), dim


def _readable(color, paper):
    """Correct imported colors only. Keep the background and as much hue as possible."""
    if _contrast(color, paper) >= 4.5:
        return color
    end = max(("FFFFFF", "000000"), key=lambda c: _contrast(c, paper))
    channels = list(zip(_rgb(color), _rgb(end), strict=True))
    for weight in range(1, 101):
        mix = "".join(
            f"{(a * (100 - weight) + b * weight + 50) // 100:02X}" for a, b in channels
        )
        if _contrast(mix, paper) >= 4.5:
            return mix
    return end


def _refs(links, path):
    return links.get(
        posixpath.join(
            posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels"
        ),
        {},
    )


def _target(links, path, typ, rid=None):
    refs = _refs(links, path)
    if rid is not None:
        _check(rid in refs and refs[rid][0] == typ)
        return refs[rid][1]
    paths = [dst for kind, dst in refs.values() if kind == typ]
    _check(len(paths) == 1)
    return paths[0]


def _xml(archive, path, root):
    _check(path.endswith(".xml") and archive.getinfo(path).file_size <= 4_000_000)
    node = fromstring(archive.read(path), forbid_dtd=True)
    _check(node.tag == root)
    return node


def _designs(parts, links):
    """Visible designs in presentation order, not ZIP or master-list order."""
    main = parts[_MAIN]
    masters = set()
    for item in main.findall(f"{_P}sldMasterIdLst/{_P}sldMasterId"):
        rid = item.get(_R + "id")
        _check(rid)
        masters.add(_target(links, _MAIN, RT.SLIDE_MASTER, rid))
    slides = main.findall(f"{_P}sldIdLst/{_P}sldId")
    _check(len(slides) <= 512)
    designs = {}
    for number, item in enumerate(slides, 1):
        rid = item.get(_R + "id")
        _check(rid)
        path = _target(links, _MAIN, RT.SLIDE, rid)
        if parts[path].get("show", "1").lower() in ("0", "false", "off"):
            continue
        layout = _target(links, path, RT.SLIDE_LAYOUT)
        master = _target(links, layout, RT.SLIDE_MASTER)
        _check(
            master in masters
            and (RT.SLIDE_LAYOUT, layout) in _refs(links, master).values()
        )
        key = master, layout
        first, shared = designs.get(key, (number, True))
        visible = parts[path].get("showMasterSp", "1").lower() not in (
            "0",
            "false",
            "off",
        )
        designs[key] = first, shared and visible
    _check(designs)
    return designs


class _Colors:
    def __init__(self, theme, master, layout):
        self.scheme = theme.find(f"{_A}themeElements/{_A}clrScheme")
        _check(self.scheme is not None)
        mapping = master.find(_P + "clrMap")
        self.aliases = dict(mapping.attrib) if mapping is not None else {}
        override = layout.find(f"{_P}clrMapOvr/{_A}overrideClrMapping")
        if override is not None:
            self.aliases.update(override.attrib)

    @staticmethod
    def read(value):
        _check(value.tag in (_A + "sysClr", _A + "srgbClr") and not len(value))
        color = value.get(
            "lastClr" if value.tag == _A + "sysClr" else "val", ""
        ).upper()
        _check(re.fullmatch("[A-F0-9]{6}", color))
        return color

    def key(self, ref, default):
        slot = self.aliases.get(ref, default)
        _check(re.fullmatch(r"lt[12]|dk[12]|accent[1-6]", slot))
        node = self.scheme.find(_A + slot)
        _check(node is not None and len(node) == 1)
        return self.read(node[0])

    def solid(self, direct, default=None):
        if direct is not None and len(direct) == 1 and not len(direct[0]):
            if direct[0].tag == _A + "schemeClr":
                ref = direct[0].get("val", "")
                return self.key(ref, ref)
            if direct[0].tag in (_A + "sysClr", _A + "srgbClr"):
                return self.read(direct[0])
        return default

    def secondary(self, master):
        # Preserve the other nine native Office color chips, including the
        # two hyperlink *colors*. No hyperlinks or names are read into the deck.
        if (
            master.find(_P + "cSld").get("name") == _MARK
            and self.scheme.get("name") == "Anti-FOMO"
        ):
            return None
        colors = {}
        for key in _SECONDARY:
            node = self.scheme.find(_A + key)
            if node is None or len(node) != 1:
                return None
            try:
                colors[key] = self.read(node[0])
            except ValueError:
                return None
        return colors

    def palette(self, master, layout):
        paper = self.key("bg1", "lt1")
        for owner in (master, layout):
            bg = owner.find(f"{_P}cSld/{_P}bg")
            if bg is not None:
                paper = self.solid(
                    bg.find(f"{_P}bgPr/{_A}solidFill"),
                    self.solid(bg.find(_P + "bgRef"), paper),
                )
        ink = self.solid(
            master.find(
                f"{_P}txStyles/{_P}bodyStyle/{_A}lvl1pPr/{_A}defRPr/{_A}solidFill"
            ),
            self.key("tx1", "dk1"),
        )
        return paper, ink, self.key("accent1", "accent1")


def _fonts(theme, master, role):
    font = theme.find(f"{_A}themeElements/{_A}fontScheme/{_A}{role}Font")
    style = "titleStyle" if role == "major" else "bodyStyle"
    direct = master.find(f"{_P}txStyles/{_P}{style}/{_A}lvl1pPr/{_A}defRPr")

    def lookup(parent, path):
        item = parent.find(_A + path) if parent is not None else None
        value = item.get("typeface", "").strip() if item is not None else ""
        return value if _FONT.fullmatch(value) else ""

    return (
        lookup(direct, "ea")
        or lookup(font, "ea")
        or lookup(font, "font[@script='Hans']")
        or "Microsoft YaHei",
        lookup(direct, "latin") or lookup(font, "latin") or "Arial",
    )


def _bounds(pic, dimensions):
    xfrm = pic.find(f"{_P}spPr/{_A}xfrm")
    _check(
        xfrm is not None
        and all(xfrm.get(a, "0") in ("0", "false") for a in ["rot", "flipH", "flipV"])
    )
    off, ext = xfrm.find(_A + "off"), xfrm.find(_A + "ext")
    _check(off is not None and ext is not None)

    def coord(el, key, side):
        raw = el.get(key, "")
        ref = dimensions.get("c" + side, "")
        _check(
            re.fullmatch(r"[0-9]{1,11}", raw) and re.fullmatch(r"[1-9][0-9]{0,10}", ref)
        )
        return int(raw) * (960 if side == "x" else 540) / int(ref)

    return (
        coord(off, "x", "x"),
        coord(off, "y", "y"),
        coord(ext, "cx", "x"),
        coord(ext, "cy", "y"),
    )


def _logo_pos(pic, dimensions):
    x, y, w, h = _bounds(pic, dimensions)
    _check(
        w >= 6 and h >= 4 and y + h <= 109 and x + w <= 960.01 and w <= 264 and h <= 90
    )
    _check(x + w <= 330 or x >= 630)
    meta = pic.find(f"{_P}nvPicPr/{_P}cNvPr")
    _check(meta is not None and meta.get("hidden", "0") in ("0", "false"))
    labels = " ".join(meta.get(k, "")[:200] for k in ("name", "descr", "title"))
    _check(
        re.search("logo|标志|标识|商标|徽标|企业标|品牌标", labels, re.IGNORECASE)
        or w >= h * 1.7
    )
    crop = pic.find(f"{_P}blipFill/{_A}srcRect")
    _check(crop is None or all(v == "0" for v in crop.attrib.values()))
    scale = min(1, 28 / h, 210 / w)
    if x >= 630:
        x += w * (1 - scale)
    w *= scale
    h *= scale
    x = min(952 - w, max(8, x))
    y = min(30 - h, max(2, y))
    return {"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3)}


def _logos(parts, links, archive, masters):
    dims = parts[_MAIN].find(_P + "sldSz")
    _check(dims is not None)
    seen = {}
    for path, root in masters:
        for pic in root.findall(f"{_P}cSld/{_P}spTree/{_P}pic"):
            try:
                loc = _logo_pos(pic, dims)
                blip = pic.find(f"{_P}blipFill/{_A}blip")
                _check(blip is not None and not len(blip))
                rid = blip.get(_R + "embed")
                _check(rid)
                target = _target(links, path, RT.IMAGE, rid)
                _check(
                    target.startswith("ppt/media/")
                    and target.lower().endswith((".jpg", ".jpeg", ".png"))
                )
                _check(0 < archive.getinfo(target).file_size <= 1500000)
            except ValueError:
                continue
            if target in seen and seen[target] != loc:
                return None
            seen[target] = loc
            if len(seen) > 1:
                return None
    if len(seen) != 1:
        return None
    image, loc = next(iter(seen.items()))
    try:
        return Logo(image=_png(archive.read(image)), **loc).model_dump()
    except (ValueError, OSError, SyntaxError, TypeError):
        return None


def _plain_fill(shape):
    """Only an unambiguous solid shape. Never make hidden artwork visible."""
    props = shape.find(_P + "spPr")
    if props is None:
        return False
    tags = [el.tag for el in props]
    for tag in ("xfrm", "prstGeom", "solidFill"):
        if tags.count(_A + tag) != 1:
            return False
    if set(tags) - {
        _A + k for k in ("xfrm", "prstGeom", "solidFill", "ln", "effectLst")
    }:
        return False
    for effect in props.findall(_A + "effectLst"):
        if len(effect):
            return False
    lines = props.findall(_A + "ln")
    if lines:
        if len(lines) != 1 or len(lines[0]) != 1 or lines[0][0].tag != _A + "noFill":
            return False
    else:
        ref = shape.find(f"{_P}style/{_A}lnRef")
        if ref is not None and ref.get("idx") != "0":
            return False
    return True


def _plain_shape(shape):
    meta = shape.find(f"{_P}nvSpPr/{_P}cNvPr")
    geometry = shape.find(f"{_P}spPr/{_A}prstGeom")
    if (
        meta is None
        or meta.get("hidden", "0").lower() not in ("0", "false")
        or geometry is None
        or any(len(item) for item in geometry)
        or shape.find(f".//{_P}ph") is not None
        or shape.find(f".//{_A}fld") is not None
        or shape.find(f".//{_A}t") is not None
        or shape.find(f".//{_A}hlinkClick") is not None
        or shape.find(f".//{_A}hlinkHover") is not None
        or not _plain_fill(shape)
    ):
        return None
    return geometry


def _backplate(owner, dims, colors):
    """Only the first non-placeholder can supply a full-canvas solid color.

    The shape itself is never transferred. A large foreground object, an
    image, a gradient or a transparent wash cannot set the inherited paper.
    """
    tree = owner.find(f"{_P}cSld/{_P}spTree")
    if tree is None:
        return None, False
    for shape in tree:
        if shape.tag in (_P + "nvGrpSpPr", _P + "grpSpPr"):
            continue
        if (
            shape.tag == _P + "sp"
            and shape.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph") is not None
        ):
            continue
        if shape.tag not in (_P + "sp", _P + "pic"):
            break
        try:
            if _bounds(shape, dims) != (0, 0, 960, 540):
                break
        except ValueError:
            break
        pic = shape.tag == _P + "pic"
        meta = shape.find(
            (_P + "nvPicPr" if pic else _P + "nvSpPr") + "/" + _P + "cNvPr"
        )
        if meta is None or meta.get("hidden", "0").lower() not in ("0", "false"):
            break
        if pic:
            return None, True
        geometry = _plain_shape(shape)
        if geometry is not None and geometry.get("prst") == "rect":
            try:
                fill = colors.solid(shape.find(f"{_P}spPr/{_A}solidFill"))
                if fill is not None:
                    return fill, False
            except ValueError:
                pass
        return None, shape.find(f"{_P}spPr/{_A}noFill") is None
    return None, False


def _graphics(scope, dims, colors):
    shapes = []
    for layer, (_, owner) in scope.items():
        for shape in owner.findall(f"{_P}cSld/{_P}spTree/{_P}sp"):
            geometry = _plain_shape(shape)
            if geometry is None:
                continue
            try:
                x, y, w, h = _bounds(shape, dims)
                color = colors.solid(shape.find(f"{_P}spPr/{_A}solidFill"))
                shapes.append(
                    Graphic(
                        layer=layer,
                        shape=geometry.get("prst"),
                        color=color,
                        x=x,
                        y=y,
                        w=w,
                        h=h,
                    )
                )
            except ValueError:
                continue
            if len(shapes) == _MAX_GRAPHICS:
                return shapes
    return shapes


def _profile(parts, links, archive, master, layout, shared, *, native=False):
    root = _xml(archive, master, _P + "sldMaster")
    design = _xml(archive, layout, _P + "sldLayout")
    refs = _refs(links, master)
    _check(
        any(
            refs.get(item.get(_R + "id")) == (RT.SLIDE_LAYOUT, layout)
            for item in root.findall(f"{_P}sldLayoutIdLst/{_P}sldLayoutId")
        )
    )
    theme = _xml(archive, _target(links, master, RT.THEME), _A + "theme")
    _check(root.find(_P + "cSld") is not None and design.find(_P + "cSld") is not None)
    colors = _Colors(theme, root, design)
    paper, ink, accent = colors.palette(root, design)
    heading, heading_latin = _fonts(theme, root, "major")
    body, body_latin = _fonts(theme, root, "minor")
    logo, graphics = None, []
    background = None
    scope = {"master": (master, root), "layout": (layout, design)}
    for _, owner in scope.values():
        props = owner.find(f"{_P}cSld/{_P}bg/{_P}bgPr")
        if props is not None:
            fill = props.find(_A + "solidFill")
            background = (
                "complex" if fill is None or len(fill) != 1 or len(fill[0]) else None
            )
        group = owner.find(f"{_P}cSld/{_P}spTree/{_P}nvGrpSpPr/{_P}cNvPr")
        if group is not None and group.get("hidden", "0").lower() not in ("0", "false"):
            shared = False
    if shared and design.get("showMasterSp", "1").lower() not in ("0", "off", "false"):
        dims = parts[_MAIN].find(_P + "sldSz")
        _check(dims is not None)
        for owner in (root, design):
            plate, complex_fill = _backplate(owner, dims, colors)
            if plate:
                paper, background = plate, "solid"
            elif complex_fill:
                background = "complex"
            if owner is design and (plate or complex_fill):
                # A layout covering the canvas can hide earlier master artwork.
                scope.pop("master")
        logo = _logos(parts, links, archive, scope.values())
        graphics = _graphics(scope, dims, colors)
    adjusted = ink
    if not native and _contrast(ink, paper) < 4.5:
        # A direct dark master fill can coexist with an old dark body style.
        # Prefer the opposite theme swatch to neutral gray, if available.
        adjusted = _readable(ink, paper)
        for slot in ("lt1", "dk1"):
            other = colors.scheme.find(_A + slot)
            if other is not None and len(other) == 1:
                try:
                    tone = colors.read(other[0])
                except ValueError:
                    continue
                if _contrast(tone, paper) >= 7:
                    adjusted = tone
                    break
    result = Brand(
        paper=paper,
        ink=adjusted,
        accent=accent if native else _readable(accent, paper),
        heading=heading,
        body=body,
        headingLatin=heading_latin,
        bodyLatin=body_latin,
        logo=logo,
        themeColors=colors.secondary(root),
        graphics=graphics,
    ).model_dump()
    return result, ink != result["ink"] or accent != result["accent"], background


def _warnings(result, corrected, en, background):
    n = len(result.get("graphics", []))
    warnings = [
        f"Rebuilt the theme, fonts and {n} supported edge shapes. Check installed fonts. Text, groups and complex artwork are omitted."
        if en
        else f"已重建主题、字体和 {n} 个支持的边缘图形。请检查本机字体，母版文字、组合与复杂装饰未复制。"
    ]
    if background == "complex":
        warnings.append(
            "This design uses a complex background. Only a solid fallback color is shown. Review contrast before applying."
            if en
            else "该版式有复杂背景，预览和导出只使用可解析的纯色底色。套用前请复核文字对比度。"
        )
    if background == "solid":
        warnings.append(
            "A solid, full-page rectangle supplied the background color. No covering object was added."
            if en
            else "已采用纯色整页底板的颜色，导出时不会添加遮挡正文的矩形。"
        )
    if corrected:
        warnings.append(
            "Adjusted text or accent contrast to at least 4.5:1 against the original background. Review the colors."
            if en
            else "保留原底色，已调整文字或强调色，使其与底色的对比度至少为 4.5:1。请复核品牌色。"
        )
    if not result["logo"]:
        warnings.append(
            "No unique supported header logo." if en else "没有找到唯一适用的页眉标识。"
        )
    else:
        warnings.append(
            "Confirm the header image before sharing. Its position is fitted into the safe top margin."
            if en
            else "请确认识别的页眉图片是所需标识。位置已适配顶部留白。"
        )
    return warnings


def extract_brand(raw: bytes, lang: str = "zh") -> dict:
    from app.services.commercial_slides_pptx import MAX_BYTES, _native_charts, _package

    _check(
        isinstance(raw, bytes)
        and 0 < len(raw) <= MAX_BYTES
        and raw.startswith(b"PK\x03\x04")
    )
    en = lang == "en"
    try:
        with ZipFile(BytesIO(raw)) as archive:
            parts, links = _package(archive)
            _native_charts(archive, parts, links)
            designs = _designs(parts, links)
            profiles = []
            for (master, layout), (number, shared) in list(designs.items())[
                :_MAX_DESIGNS
            ]:
                result, corrected, background = _profile(
                    parts, links, archive, master, layout, shared
                )
                if not any(item["brand"] == result for item in profiles):
                    profiles.append(
                        {
                            "brand": result,
                            "firstPage": number,
                            "warnings": _warnings(result, corrected, en, background),
                        }
                    )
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
        raise ValueError("invalid_slide_brand") from exc
    primary = profiles[0]
    if len(designs) > _MAX_DESIGNS:
        primary["warnings"].append(
            "Only the first eight visible layouts were inspected."
            if en
            else "只检查了按放映顺序最先使用的八种可见版式。"
        )
    if len(profiles) > 1:
        primary["alternatives"] = profiles[1:]
    return primary


def native_brand(parts, links, archive):
    """Recover this studio's generated master profile, not arbitrary decorations."""
    if not any(
        root.find(f"{_P}cSld") is not None
        and root.find(f"{_P}cSld").get("name", "").startswith("af:")
        for path, root in parts.items()
        if path.startswith("ppt/slides/")
    ):
        return None
    page = parts[_MAIN].find(f"{_P}sldMasterIdLst/{_P}sldMasterId")
    if page is None or not page.get(_R + "id"):
        return None
    target = _refs(links, _MAIN).get(page.get(_R + "id"))
    if not target or target[0] != RT.SLIDE_MASTER:
        return None
    root = _xml(archive, target[1], _P + "sldMaster")
    cs = root.find(_P + "cSld")
    if cs is None or cs.get("name") != _MARK:
        return None
    designs = _designs(parts, links)
    if len(designs) != 1:
        return None
    (master, layout), (_, shared) = next(iter(designs.items()))
    if master != target[1]:
        return None
    return _profile(parts, links, archive, master, layout, shared, native=True)[0]


def _theme(master, brand):
    # Here the template is the library's trusted blank presentation. No user
    # XML is passed into lxml or into the package writer.
    part = master.part.part_related_by(RT.THEME)
    theme = parse_xml(part.blob)
    colors = theme.find(f"{_A}themeElements/{_A}clrScheme")
    extras = brand.get("themeColors") or {}
    colors.set("name", "Anti-FOMO inherited" if extras else "Anti-FOMO")
    light = is_light(brand["paper"], brand["ink"])
    paper, ink = ("lt1", "dk1") if light else ("dk1", "lt1")
    aliases = master._element.find(_P + "clrMap")
    aliases.set("bg1", paper)
    aliases.set("tx1", ink)
    swatches = {
        ink: brand["ink"],
        paper: brand["paper"],
        "accent1": brand["accent"],
        **extras,
    }
    for slot, rgb in swatches.items():
        node = colors.find(_A + slot)
        node.clear()
        SubElement(node, _A + "srgbClr", val=rgb)
    for role, key in (("majorFont", "heading"), ("minorFont", "body")):
        font = theme.find(f"{_A}themeElements/{_A}fontScheme/{_A}{role}")
        font.find(_A + "latin").set("typeface", brand[key + "Latin"])
        font.find(_A + "ea").set("typeface", brand[key])
        for item in font.findall(_A + "font"):
            if item.get("script") == "Hans":
                item.set("typeface", brand[key])
    part.blob = tostring(theme, encoding="UTF-8", xml_declaration=True, standalone=True)
    master._element.cSld.set("name", _MARK)
    for item in brand.get("graphics", []):
        owner = master if item["layer"] == "master" else master.slide_layouts[6]
        tree = owner._element.cSld.spTree
        next_id = max(int(s.get("id")) for s in tree.iter(_P + "cNvPr")) + 1
        shape = tree.add_autoshape(
            next_id,
            f"af:brand:{item['layer']}:{next_id}",
            item["shape"],
            *(round(item[k] * 12700) for k in ("x", "y", "w", "h")),
        )
        for tag in ("style", "txBody"):
            shape.remove(shape.find(_P + tag))
        fill = SubElement(shape.spPr, _A + "solidFill")
        SubElement(fill, _A + "srgbClr", val=item["color"])
        SubElement(SubElement(shape.spPr, _A + "ln"), _A + "noFill")
    if logo := brand.get("logo"):
        tree = master._element.cSld.spTree
        image = base64.b64decode(logo["image"].partition(",")[2], validate=True)
        _, rid = master.part.get_or_add_image_part(BytesIO(image))
        next_id = max(int(s.get("id")) for s in tree.iter(_P + "cNvPr")) + 1
        pic = CT_Picture.new_pic(
            next_id,
            "af:brand:logo",
            "Brand logo",
            rid,
            *(Pt(logo[k]) for k in ("x", "y", "w", "h")),
        )
        tree.insert_element_before(pic, "p:extLst")


def _fit(root, scale):
    # Scale every generated shape as one composition. Only change the outer
    # transform, not local freeform geometry or source picture pixels.
    for xf in (
        root.find(_P + "spPr/" + _A + "xfrm"),
        root.find(_P + "grpSpPr/" + _A + "xfrm"),
        root.find(_P + "xfrm"),
    ):
        if xf is None:
            continue
        off = xf.find(_A + "off")
        ext = xf.find(_A + "ext")
        for axis, offset in (("x", round((1 - scale) * 480, 3)), ("y", 32.4)):
            if off is not None:
                off.set(axis, str(round(int(off.get(axis)) * scale + Pt(offset))))
            if ext is not None:
                key = "c" + axis
                ext.set(key, str(round(int(ext.get(key)) * scale)))
    for box in root.iter(_A + "bodyPr"):
        for key in ("lIns", "rIns", "tIns", "bIns"):
            if box.get(key) is not None:
                box.set(key, str(round(int(box.get(key)) * scale)))
    for point in root.iter(_A + "spcPts"):
        point.set("val", str(round(int(point.get("val")) * scale)))


def _style(root, brand, heading, scale):
    family = "heading" if heading else "body"
    for node in root.iter(_A + "rPr", _A + "defRPr", _A + "endParaRPr"):
        if node.get("sz") is not None:
            node.set("sz", str(round(int(node.get("sz")) * scale)))
        for script, key in (("latin", family + "Latin"), ("ea", family)):
            found = node.find(_A + script)
            if found is None:
                found = SubElement(node, _A + script)
            found.set("typeface", brand[key])


def apply_brand(book, brand: dict, theme: str) -> None:
    """Re-theme a fresh studio deck in-place, before saving with python-pptx."""
    from app.services.commercial_slides_pptx import THEMES

    profile = Brand.model_validate(brand).model_dump()
    _check(theme in THEMES)
    mapping = dict(zip(THEMES[theme], palette(profile), strict=True))
    _theme(book.slide_master, profile)
    scale = 0.90 if profile.get("graphics") else 0.94 if profile.get("logo") else 1
    for slide in book.slides:
        # Let PowerPoint inherit bg1 from the new master. Per-slide solid
        # overrides would mask subsequent background edits by the author.
        cs = slide._element.cSld
        if cs.bg is not None:
            cs.remove(cs.bg)
        for node in slide._element.iter(_A + "srgbClr"):
            c = node.get("val")
            if c in mapping:
                node.set("val", mapping[c])
        for shape in slide.shapes:
            if scale != 1:
                _fit(shape._element, scale)
            _style(shape._element, profile, shape.name == "af:title", scale)
            if shape.has_chart:
                space = shape.chart._chartSpace
                for node in space.iter(_A + "srgbClr"):
                    c = node.get("val")
                    if c in mapping:
                        node.set("val", mapping[c])
                _style(space, profile, False, scale)
