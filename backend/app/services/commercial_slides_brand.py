"""Project a template's theme and simple header logo onto a fresh, editable master.

Never open a user's template with the object editor. Only normalized color, font
and logo fields cross the extraction boundary. Notes, layouts, external media,
embedded fonts, master text, relationship IDs and other parts are never copied.
"""

from __future__ import annotations

import base64
import posixpath
import re
import zlib
from io import BytesIO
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


def _contrast(a, b):
    x, y = sorted((_light(a), _light(b)))
    return (y + 0.05) / (x + 0.05)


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

    @field_validator("heading", "body", "headingLatin", "bodyLatin")
    @classmethod
    def check_font(cls, font):
        _check(font == font.strip() and _FONT.fullmatch(font))
        return font

    @model_validator(mode="after")
    def legible(self):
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

    return paper, ink, accent, blend(accent, 10), blend(ink, 24), blend(ink, 69)


def _refs(links, path):
    return links.get(
        posixpath.join(
            posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels"
        ),
        {},
    )


def _target(links, path, typ, rid=None):
    refs = _refs(links, path)
    paths = [
        dst
        for key, (kind, dst) in refs.items()
        if kind == typ and (rid is None or key == rid)
    ]
    _check(len(paths) == 1)
    return paths[0]


def _xml(archive, path, root):
    _check(path.endswith(".xml") and archive.getinfo(path).file_size <= 4_000_000)
    node = fromstring(archive.read(path), forbid_dtd=True)
    _check(node.tag == root)
    return node


def _master(parts, links):
    main = parts[_MAIN]
    records = main.findall(f"{_P}sldMasterIdLst/{_P}sldMasterId")
    _check(records and records[0].get(_R + "id"))
    master = _target(links, _MAIN, RT.SLIDE_MASTER, records[0].get(_R + "id"))
    layouts = []
    shared_header = True
    slides = main.findall(f"{_P}sldIdLst/{_P}sldId")
    _check(len(slides) <= 512)
    for item in slides:
        _check(item.get(_R + "id"))
        path = _target(links, _MAIN, RT.SLIDE, item.get(_R + "id"))
        if parts[path].get("show", "1").lower() in ("0", "false", "off"):
            continue
        layout = _target(links, path, RT.SLIDE_LAYOUT)
        linked = _target(links, layout, RT.SLIDE_MASTER)
        if not layouts:
            _check((RT.SLIDE_MASTER, linked) in _refs(links, _MAIN).values())
            master = linked
        if linked != master or parts[path].get("showMasterSp", "1").lower() in (
            "0",
            "false",
            "off",
        ):
            shared_header = False
        if linked == master and layout not in layouts:
            _check((RT.SLIDE_LAYOUT, layout) in _refs(links, linked).values())
            layouts.append(layout)
    _check(layouts)
    return master, layouts if shared_header else None


def _colors(theme, master):
    scheme = theme.find(f"{_A}themeElements/{_A}clrScheme")
    _check(scheme is not None)
    mapping = master.find(_P + "clrMap")
    aliases = mapping.attrib if mapping is not None else {}

    def read(item):
        _check(item is not None and len(item) == 1)
        value = item[0]
        _check(value.tag in (_A + "sysClr", _A + "srgbClr") and not len(value))
        color = value.get(
            "lastClr" if value.tag == _A + "sysClr" else "val", ""
        ).upper()
        _check(re.fullmatch("[A-F0-9]{6}", color))
        return color

    def key(ref, default):
        slot = aliases.get(ref, default)
        _check(re.fullmatch(r"lt[12]|dk[12]|accent[1-6]", slot))
        return read(scheme.find(_A + slot))

    def solid(path, default):
        direct = master.find(path)
        if direct is not None and len(direct) == 1:
            if direct[0].tag == _A + "schemeClr" and not len(direct[0]):
                ref = direct[0].get("val", "")
                return key(ref, ref)
            if direct[0].tag in (_A + "sysClr", _A + "srgbClr"):
                return read(direct)
        return default

    paper = solid(f"{_P}cSld/{_P}bg/{_P}bgPr/{_A}solidFill", key("bg1", "lt1"))
    ink = solid(
        f"{_P}txStyles/{_P}bodyStyle/{_A}lvl1pPr/{_A}defRPr/{_A}solidFill",
        key("tx1", "dk1"),
    )
    return paper, ink, key("accent1", "accent1")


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


def _logo_pos(pic, dimensions):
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

    x, y, w, h = (
        coord(off, "x", "x"),
        coord(off, "y", "y"),
        coord(ext, "cx", "x"),
        coord(ext, "cy", "y"),
    )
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


def _profile(parts, links, archive, master, layout_paths, root):
    theme = _xml(archive, _target(links, master, RT.THEME), _A + "theme")
    paper, ink, accent = _colors(theme, root)
    heading, heading_latin = _fonts(theme, root, "major")
    body, body_latin = _fonts(theme, root, "minor")
    scope = [
        (master, root),
        *((p, _xml(archive, p, _P + "sldLayout")) for p in layout_paths or []),
    ]
    logo = None
    if layout_paths is not None and all(
        layout.get("showMasterSp", "1").lower() not in ("0", "off", "false")
        for _, layout in scope
    ):
        logo = _logos(parts, links, archive, scope)
    return Brand(
        paper=paper,
        ink=ink,
        accent=accent,
        heading=heading,
        body=body,
        headingLatin=heading_latin,
        bodyLatin=body_latin,
        logo=logo,
    ).model_dump()


def extract_brand(raw: bytes, lang: str = "zh") -> dict:
    from app.services.commercial_slides_pptx import MAX_BYTES, _native_charts, _package

    _check(
        isinstance(raw, bytes)
        and 0 < len(raw) <= MAX_BYTES
        and raw.startswith(b"PK\x03\x04")
    )
    try:
        with ZipFile(BytesIO(raw)) as archive:
            parts, links = _package(archive)
            _native_charts(archive, parts, links)
            master, layouts = _master(parts, links)
            root = _xml(archive, master, _P + "sldMaster")
            result = _profile(parts, links, archive, master, layouts, root)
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
    en = lang == "en"
    warnings = [
        "Using the first visible slide’s master, theme colors and fonts. Check installed fonts. Custom graphics are not copied."
        if en
        else "采用首张可见页的母版主题色与字体。请检查本机字体，复杂母版装饰不会复制。"
    ]
    if not result["logo"]:
        warnings.append(
            "No unique supported header logo. Applied colors and fonts only."
            if en
            else "没有找到唯一适用的页眉标识，仅采用颜色和字体。"
        )
    else:
        warnings.append(
            "Confirm the header image before sharing. Its position is fitted into the safe top margin."
            if en
            else "请确认识别的页眉图片是所需标识。位置已适配顶部留白。"
        )
    return {"brand": result, "warnings": warnings}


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
    return _profile(parts, links, archive, target[1], [], root)


def _theme(master, brand):
    # Here the template is the library's trusted blank presentation. No user
    # XML is passed into lxml or into the package writer.
    part = master.part.part_related_by(RT.THEME)
    theme = parse_xml(part.blob)
    colors = theme.find(f"{_A}themeElements/{_A}clrScheme")
    colors.set("name", "Anti-FOMO")
    for slot, key in (("dk1", "ink"), ("lt1", "paper"), ("accent1", "accent")):
        node = colors.find(_A + slot)
        node.clear()
        SubElement(node, _A + "srgbClr", val=brand[key])
    for role, key in (("majorFont", "heading"), ("minorFont", "body")):
        font = theme.find(f"{_A}themeElements/{_A}fontScheme/{_A}{role}")
        font.find(_A + "latin").set("typeface", brand[key + "Latin"])
        font.find(_A + "ea").set("typeface", brand[key])
        for item in font.findall(_A + "font"):
            if item.get("script") == "Hans":
                item.set("typeface", brand[key])
    part.blob = tostring(theme, encoding="UTF-8", xml_declaration=True, standalone=True)
    master._element.cSld.set("name", _MARK)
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
    for xf in (root.find(_P + "spPr/" + _A + "xfrm"), root.find(_P + "xfrm")):
        if xf is None:
            continue
        off = xf.find(_A + "off")
        ext = xf.find(_A + "ext")
        for axis, offset in (("x", 28.8), ("y", 32.4)):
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
    scale = 0.94 if profile.get("logo") else 1
    for slide in book.slides:
        for node in slide._element.iter(_A + "srgbClr"):
            c = node.get("val")
            if c in mapping:
                node.set("val", mapping[c])
        for shape in slide.shapes:
            if profile.get("logo"):
                _fit(shape._element, scale)
            _style(shape._element, profile, shape.name == "af:title", scale)
            if shape.has_chart:
                space = shape.chart._chartSpace
                for node in space.iter(_A + "srgbClr"):
                    c = node.get("val")
                    if c in mapping:
                        node.set("val", mapping[c])
                _style(space, profile, False, scale)
