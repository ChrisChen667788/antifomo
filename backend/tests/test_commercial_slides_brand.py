"""Synthetic 16:9 templates only. No external files, execution or downloads."""

from base64 import b64decode, b64encode
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.shapes.picture import CT_Picture
from pptx.util import Pt
from pydantic import ValidationError

from app.services import commercial_slides_brand as branding
from app.services import commercial_slides_pptx as office


def save(book):
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def icon(tone="blue"):
    graphics = Image.new("RGBA", (200, 40), tone)
    info = PngInfo()
    info.add_text("private", "NOT_FOR_EXPORT")
    out = BytesIO()
    graphics.save(out, "PNG", pnginfo=info)
    return out.getvalue()


def add_image(owner, key, x=778, y=6, tone="blue", form="normal"):
    _, rid = owner.part.get_or_add_image_part(BytesIO(icon(tone)))
    pic = CT_Picture.new_pic(
        key, "Logo", "NOT_FOR_EXPORT", rid, Pt(x), Pt(y), Pt(100), Pt(20)
    )
    if form == "hidden":
        pic.xpath("./p:nvPicPr/p:cNvPr")[0].set("hidden", "1")
    if form == "tilt":
        pic.xpath("./p:spPr/a:xfrm")[0].set("rot", "90000")
    owner._element.cSld.spTree.append(pic)


def template(mode="master"):
    book = Presentation()
    book.slide_width = Pt(960)
    book.slide_height = Pt(540)
    layout = book.slide_layouts[6]
    master = layout.slide_master
    part = master.part.part_related_by(RT.THEME)
    # Author a fixture without using the application exporter.
    part.blob = (
        part.blob.replace(b"4F81BD", b"126F48")
        .replace(b"Calibri", b"Example Head", 1)
        .replace(b"Calibri", b"Example Text")
    )
    if mode == "unsafe_font":
        part.blob = part.blob.replace(b"Example Head", b"url(bad);/*")
    page = book.slides.add_slide(layout)
    page.shapes.add_textbox(Pt(34), Pt(150), Pt(770), Pt(50)).text = "NOT_FOR_EXPORT"
    page.notes_slide.notes_text_frame.text = "NOT_FOR_EXPORT"
    if mode in ("slide", "layout"):
        add_image(page if mode == "slide" else layout, 100, x=36)
    if mode not in ("slide", "layout", "none"):
        add_image(master, 100, y=176 if mode == "outside" else 6, form=mode)
    if mode in ("duplicate", "ambiguous"):
        add_image(layout, 101, x=35, tone="green" if mode == "ambiguous" else "blue")
    return save(book)


def deck(profile, theme="azure"):
    page = {
        "title": "退款制度答疑 / pilot",
        "layout": "brief",
        "body": ["确认版本", "复查订单"],
        "source": "sample",
        "notes": "",
        "locked": False,
        "image": "",
    }
    other = {
        **page,
        "chart": {
            "kind": "column",
            "series": "耗时",
            "unit": "分钟",
            "points": [{"label": "A", "value": 1}, {"label": "B", "value": 2}],
        },
    }
    return {
        "brand": profile,
        "title": "Test deck",
        "theme": theme,
        "warnings": [],
        "slides": [page, other],
    }


@pytest.mark.parametrize("mode", ["master", "layout"])
def test_extracts_only_a_unique_header_logo_and_script_fonts(mode):
    result = branding.extract_brand(template(mode))
    profile = result["brand"]
    assert profile["accent"] == "126F48"
    assert profile["headingLatin"] == "Example Head"
    assert profile["bodyLatin"] == "Example Text"
    assert profile["body"] and profile["heading"]
    assert profile["paper"] == "FFFFFF"
    assert profile["ink"] == "000000"
    assert profile["logo"]["x"] == (778 if mode == "master" else 36)
    assert profile["logo"]["w"] == 100
    assert b"NOT_FOR_EXPORT" not in b64decode(profile["logo"]["image"].split(",")[1])
    assert "NOT_FOR_EXPORT" not in str(result)
    assert branding.Brand.model_validate(profile).model_dump() == profile


@pytest.mark.parametrize(
    "mode", ["slide", "hidden", "outside", "tilt", "duplicate", "ambiguous", "none"]
)
def test_ignores_slide_artwork_and_ambiguous_or_unsupported_master_pictures(mode):
    raw = template(mode)
    info = branding.extract_brand(raw, lang="en")
    assert info["brand"]["logo"] is None
    assert "No unique" in info["warnings"][-1]
    assert not office.import_pptx(raw).get("brand")


@pytest.mark.parametrize("theme", ["azure", "jade", "midnight"])
def test_rebuilds_native_master_and_checks_visible_text_and_chart(theme):
    raw = template()
    profile = branding.extract_brand(raw)["brand"]
    spec = deck(profile, theme)
    blob = office.export_pptx(spec)
    recovered = office.import_pptx(blob)
    assert recovered["brand"] == profile
    assert recovered["slides"] == spec["slides"]
    assert branding.extract_brand(blob)["brand"] == profile
    with ZipFile(BytesIO(blob)) as package:
        assert not any(b"NOT_FOR_EXPORT" in package.read(k) for k in package.namelist())
        assert b"af:brand:logo" in package.read("ppt/slideMasters/slideMaster1.xml")
        assert b"126F48" in package.read("ppt/charts/chart1.xml")
        assert b"Example Text" in package.read("ppt/charts/chart1.xml")
    book = Presentation(BytesIO(blob))
    for page in book.slides:
        assert not page._element.xpath(".//p:pic")
        title = next(shape for shape in page.shapes if shape.name == "af:title")
        assert title.text_frame.paragraphs[0].runs[0].font.name == "Example Head"
        for shape in page.shapes:
            assert shape.top >= Pt(32)
            assert shape.top + shape.height <= book.slide_height
            assert shape.left >= 0 and shape.left + shape.width <= book.slide_width


def test_remove_logo_releases_header_and_cleans_image_metadata():
    profile = branding.extract_brand(template())["brand"]
    profile["logo"]["image"] = "data:image/png;base64," + b64encode(icon()).decode()
    safe = branding.Brand.model_validate(profile).model_dump()
    assert b"NOT_FOR_EXPORT" not in b64decode(safe["logo"]["image"].split(",")[1])
    spec = deck({**profile, "logo": None})
    result = office.export_pptx(spec)
    assert office.import_pptx(result)["brand"] == spec["brand"]
    book = Presentation(BytesIO(result))
    assert min(shape.top for shape in book.slides[0].shapes) == Pt(29)
    assert not book.slide_master._element.xpath(".//p:pic")


@pytest.mark.parametrize(
    "key,wrong",
    [
        ("ink", "EEEEEE"),
        ("accent", "FFFFFF"),
        ("paper", "bogus"),
        ("body", "bad;"),
        ("headingLatin", "url(abc) !important"),
        ("heading", "a" * 64),
        ("unexpected", {}),
    ],
)
def test_refuses_invalid_or_unreadable_theme(key, wrong):
    profile = branding.extract_brand(template("none"))["brand"]
    profile[key] = wrong
    with pytest.raises(ValidationError):
        branding.Brand.model_validate(profile)


def test_skips_non_font_syntax():
    assert (
        branding.extract_brand(template("unsafe_font"))["brand"]["headingLatin"]
        == "Arial"
    )


@pytest.mark.parametrize(
    "change",
    [
        {"w": 1000},
        {"h": 30},
        {"y": 25},
        {"x": 410},
        {"x": False},
        {"x": float("nan")},
        {"image": "https://example.invalid/logo.png"},
    ],
)
def test_tampered_coordinates_and_images_never_render(change):
    profile = branding.extract_brand(template())["brand"]
    profile["logo"].update(change)
    with pytest.raises(ValidationError):
        branding.Brand.model_validate(profile)


@pytest.mark.parametrize(
    "part,marker,evil",
    [
        (
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            b"Target=",
            b'TargetMode="External" Target=',
        ),
        ("ppt/theme/theme1.xml", b"<a:theme ", b"<!DOCTYPE bad><a:theme "),
        (
            "ppt/slideMasters/slideMaster1.xml",
            b"<p:sldMaster ",
            b"<!DOCTYPE bad><p:sldMaster ",
        ),
    ],
)
def test_template_obeys_same_package_guards_as_pptx_import(part, marker, evil):
    data = BytesIO()
    with (
        ZipFile(BytesIO(template())) as original,
        ZipFile(data, "w", ZIP_DEFLATED) as updated,
    ):
        for name in original.namelist():
            entry = original.read(name)
            if name == part:
                assert marker in entry
                entry = entry.replace(marker, evil, 1)
            updated.writestr(name, entry)
    with pytest.raises(ValueError):
        branding.extract_brand(data.getvalue())


def test_master_can_override_title_font_and_body_ink_for_dark_templates():
    book = Presentation(BytesIO(template()))
    master = book.slide_master._element
    master.xpath("./p:clrMap")[0].set("bg1", "dk1")
    master.xpath("./p:txStyles/p:bodyStyle/a:lvl1pPr/a:defRPr/a:solidFill/a:schemeClr")[
        0
    ].set("val", "lt1")
    master.xpath("./p:txStyles/p:titleStyle/a:lvl1pPr/a:defRPr/a:latin")[0].set(
        "typeface", "Display Font"
    )
    master.xpath("./p:txStyles/p:bodyStyle/a:lvl1pPr/a:defRPr/a:ea")[0].set(
        "typeface", "苹方"
    )
    part = book.slide_master.part.part_related_by(RT.THEME)
    part.blob = part.blob.replace(b"126F48", b"7CC7EC")
    profile = branding.extract_brand(save(book))["brand"]
    assert profile["ink"] == "FFFFFF" and profile["paper"] == "000000"
    assert profile["headingLatin"] == "Display Font" and profile["body"] == "苹方"
    assert branding.extract_brand(office.export_pptx(deck(profile)))["brand"] == profile


@pytest.mark.parametrize("where", ["slide", "layout"])
def test_header_suppressed_by_layout_or_visible_slide_is_not_exported(where):
    book = Presentation(BytesIO(template()))
    slide = book.slides[0]
    (slide if where == "slide" else slide.slide_layout)._element.set(
        "showMasterSp", "0"
    )
    assert branding.extract_brand(save(book))["brand"]["logo"] is None


def test_ignore_hidden_master_until_first_visible_slide():
    book = Presentation(BytesIO(template()))
    book.slides[0]._element.set("show", "0")
    with pytest.raises(ValueError):
        branding.extract_brand(save(book))
    for _ in range(31):
        book.slides.add_slide(book.slide_layouts[6])._element.set("show", "0")
    book.slides.add_slide(book.slide_layouts[6])._element.set("showMasterSp", "0")
    assert branding.extract_brand(save(book))["brand"]["logo"] is None
