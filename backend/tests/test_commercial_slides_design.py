"""Synthetic masters, layouts, colors and native editor round trips."""

from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml.etree import SubElement
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.parts.slide import SlideLayoutPart, SlideMasterPart
from pptx.util import Pt
from pydantic import ValidationError
from test_commercial_slides_brand import deck, save, template

from app.services import commercial_slides_brand as branding
from app.services import commercial_slides_pptx as office
from app.services import commercial_slides_scene as scene
from app.services.commercial_slides_brand import _A, _P, _R


def edge(owner, form="rect", color="803341", *, x=25, y=522):
    tree = owner._element.cSld.spTree
    item = tree.add_autoshape(
        1000 + len(tree), "NOT_FOR_EXPORT", form, Pt(x), Pt(y), Pt(14), Pt(14)
    )
    item.remove(item.find(_P + "style"))
    fill = SubElement(item.spPr, _A + "solidFill")
    SubElement(fill, _A + ("schemeClr" if color == "accent1" else "srgbClr"), val=color)
    SubElement(SubElement(item.spPr, _A + "ln"), _A + "noFill")
    return item


def example():
    book = Presentation(BytesIO(template()))
    edge(book.slide_master)
    edge(book.slides[0].slide_layout, "ellipse", "accent1", x=44)
    return book


def second_master(book):
    """Link a separate master, layout and theme. No slide is attached yet."""
    pkg = book.part.package
    source = book.slide_master
    base = source.slide_layouts[6]
    clean = Presentation().slide_master
    master = SlideMasterPart(
        PackURI("/ppt/slideMasters/slideMaster2.xml"),
        source.part.content_type,
        pkg,
        deepcopy(clean._element),
    )
    layout = SlideLayoutPart(
        PackURI("/ppt/slideLayouts/slideLayout12.xml"),
        base.part.content_type,
        pkg,
        deepcopy(clean.slide_layouts[6]._element),
    )
    original = source.part.part_related_by(RT.THEME)
    theme = Part(
        PackURI("/ppt/theme/theme3.xml"),
        original.content_type,
        pkg,
        original.blob.replace(b"126F48", b"8B2650"),
    )
    master.relate_to(theme, RT.THEME)
    children = master._element.find(_P + "sldLayoutIdLst")
    children.clear()
    layout_id = SubElement(children, _P + "sldLayoutId", id="2147483671")
    layout_id.set(_R + "id", master.relate_to(layout, RT.SLIDE_LAYOUT))
    layout.relate_to(master, RT.SLIDE_MASTER)
    masters = book._element.find(_P + "sldMasterIdLst")
    rid = SubElement(masters, _P + "sldMasterId", id="2147483670")
    rid.set(_R + "id", book.part.relate_to(master, RT.SLIDE_MASTER))
    return layout.slide_layout


def test_designs_follow_visible_use_and_do_not_combine_brands():
    book = example()
    second = second_master(book)
    edge(second, "roundRect", "873366")
    book.slides.add_slide(second)._element.set("show", "0")
    assert "alternatives" not in branding.extract_brand(save(book))
    book.slides.add_slide(second)
    book.slides.add_slide(book.slide_layouts[6])
    result = branding.extract_brand(save(book))
    assert result["firstPage"] == 1
    assert result["brand"]["accent"] == "126F48" and result["brand"]["logo"]
    (alt,) = result["alternatives"]
    assert alt["firstPage"] == 3 and alt["brand"]["accent"] == "8B2650"
    assert not alt["brand"]["logo"]
    assert [g["color"] for g in alt["brand"]["graphics"]] == ["873366"]
    book.slides[0]._element.set("show", "0")
    assert branding.extract_brand(save(book))["brand"] == alt["brand"]


def test_only_visible_solid_unrotated_shapes_in_used_layers_are_rebuilt():
    book = example()
    master = book.slide_master
    edge(book.slide_layouts[0], color="123456")
    edge(book.slides[0], color="123456")
    edge(master, y=280)
    edge(master, x=950)
    edge(master, form="star5")
    edge(master).xpath("./p:nvSpPr/p:cNvPr")[0].set("hidden", "1")
    edge(master).xpath("./p:spPr/a:xfrm")[0].set("rot", "350000")
    edge(master).xpath("./p:spPr/a:xfrm")[0].set("flipH", "1")
    SubElement(
        edge(master).xpath("./p:spPr/a:solidFill/a:srgbClr")[0], _A + "alpha", val="0"
    )
    SubElement(
        edge(master).xpath("./p:txBody/a:p")[0], _A + "t"
    ).text = "NOT_FOR_EXPORT"
    line = edge(master).xpath("./p:spPr/a:ln")[0]
    line.clear()
    SubElement(SubElement(line, _A + "solidFill"), _A + "srgbClr", val="334455")
    profile = branding.extract_brand(save(book))["brand"]
    assert [(g["layer"], g["shape"], g["color"]) for g in profile["graphics"]] == [
        ("master", "rect", "803341"),
        ("layout", "ellipse", "126F48"),
    ]
    spec = deck(profile)
    blob = office.export_pptx(spec)
    assert office.import_pptx(blob)["brand"] == profile
    assert branding.extract_brand(blob)["brand"] == profile
    with ZipFile(BytesIO(blob)) as archive:
        assert all(b"NOT_FOR_EXPORT" not in archive.read(k) for k in archive.namelist())
        assert b"af:brand:master:" in archive.read("ppt/slideMasters/slideMaster1.xml")
        assert b"af:brand:layout:" in archive.read("ppt/slideLayouts/slideLayout7.xml")
        assert b"af:brand:" not in archive.read("ppt/slides/slide1.xml")
    book.slides[0]._element.set("showMasterSp", "false")
    assert "graphics" not in branding.extract_brand(save(book))["brand"]


@pytest.mark.parametrize(
    "bad",
    [
        {"x": -1},
        {"x": 950},
        {"h": 45},
        {"y": 300},
        {"y": True},
        {"w": float("inf")},
        {"color": "url(bad)"},
        {"layer": "slide"},
        {"shape": "line"},
        {"name": "unsafe"},
    ],
)
def test_graphics_are_revalidated_at_the_render_boundary(bad):
    profile = branding.extract_brand(save(example()))["brand"]
    profile["graphics"][0].update(bad)
    with pytest.raises(ValidationError):
        office.export_pptx(deck(profile))


def test_dark_background_kept_and_insufficient_contrast_corrected():
    book = example()
    bg = book.slide_master._element.cSld.bg
    bg.clear()
    fill = SubElement(SubElement(bg, _P + "bgPr"), _A + "solidFill")
    SubElement(fill, _A + "srgbClr", val="122333")
    result = branding.extract_brand(save(book))
    assert any("4.5:1" in warning for warning in result["warnings"])
    paper, ink, accent, tint, _, dim = branding.palette(result["brand"])
    assert paper == "122333"
    assert min(branding._contrast(c, paper) for c in (ink, accent, dim)) >= 4.5
    assert min(branding._contrast(c, tint) for c in (ink, accent)) >= 4.5
    assert result["brand"]["graphics"][1]["color"] == "126F48"
    blob = office.export_pptx(deck(result["brand"]))
    assert office.import_pptx(blob)["brand"] == result["brand"]
    exported = Presentation(BytesIO(blob))
    assert exported.slide_master._element.find(_P + "clrMap").get("bg1") == "dk1"
    assert all(page.follow_master_background for page in exported.slides)


@pytest.mark.parametrize("dark", [True, False])
def test_triple_layouts_have_editable_text_and_respect_effective_brand(dark):
    profile = branding.extract_brand(save(example()))["brand"]
    if dark:
        profile.update(paper="0D192B", ink="F2FAFF", accent="7BDAEF")
    spec = deck(profile, theme="azure" if dark else "midnight")
    page = dict(
        spec["slides"][0],
        layout="evidence",
        locked=True,
        transition="fade",
        body=["查阅｜原始记录", "核对时间和人员", "提醒｜保留交接限制"],
    )
    spec["slides"] = [{**page, "treatment": kind} for kind in scene.TREATMENTS]
    fallback = set()
    raw = office.export_pptx(spec, fallback_pages=fallback)
    assert not fallback and office.import_pptx(raw)["slides"] == spec["slides"]
    for item, slide in zip(
        spec["slides"], Presentation(BytesIO(raw)).slides, strict=True
    ):
        kind = item["treatment"]
        assert scene.fields(item, 1, 1)[1] == (kind, 3, False)
        for shape in slide.shapes:
            assert Pt(48) <= shape.left <= shape.left + shape.width <= Pt(912)
            assert Pt(32) <= shape.top <= shape.top + shape.height <= Pt(519)
        if kind.startswith("section"):
            title = next(shape for shape in slide.shapes if shape.name == "af:title")
            key = "paper" if (kind == "sectionLight") == dark else "ink"
            assert (
                str(title.text_frame.paragraphs[0].runs[0].font.color.rgb)
                == profile[key]
            )
    for kind in scene.TRIPLE:
        partial = {**page, "body": page["body"][:2], "treatment": kind}
        assert scene.fields(partial, 1, 1)[1] == ("evidence", 2, False)


def test_secondary_palette_rebuilt_without_template_names_or_links():
    book = example()
    theme = book.slide_master.part.part_related_by(RT.THEME)
    theme.blob = theme.blob.replace(b"C0504D", b"3269E8").replace(b"8064A2", b"F19142")
    profile = branding.extract_brand(save(book))["brand"]
    assert profile["themeColors"]["accent2"] == "3269E8"
    assert profile["themeColors"]["accent4"] == "F19142"
    assert len(profile["themeColors"]) == 9
    blob = office.export_pptx(deck(profile))
    assert office.import_pptx(blob)["brand"] == profile
    with ZipFile(BytesIO(blob)) as archive:
        colors = archive.read("ppt/theme/theme1.xml")
        assert b"3269E8" in colors and b"F19142" in colors
    unsafe = deepcopy(profile)
    unsafe["themeColors"]["hlink"] = "https://example.invalid/"
    with pytest.raises(ValidationError):
        branding.Brand.model_validate(unsafe)
    unsafe["themeColors"]["hlink"] = "000000"
    unsafe["themeColors"]["extra"] = "000000"
    with pytest.raises(ValidationError):
        branding.Brand.model_validate(unsafe)
    del profile["themeColors"]
    assert office.import_pptx(office.export_pptx(deck(profile)))["brand"] == profile


def backdrop(owner, color="142A42"):
    item = edge(owner, x=0, y=0, color=color)
    ext = item.xpath("./p:spPr/a:xfrm/a:ext")[0]
    ext.set("cx", str(Pt(960)))
    ext.set("cy", str(Pt(540)))
    return item


def test_solid_backplate_becomes_master_paper_never_a_slide_overlay():
    book = Presentation(BytesIO(template("none")))
    backdrop(book.slide_master)
    edge(book.slide_master, color="437071")
    first = book.slides[0].slide_layout
    second = book.slide_layouts[0]
    backdrop(second, "F0F9EC")
    edge(second, color="663399")
    book.slides.add_slide(second)
    result = branding.extract_brand(save(book))
    profile = result["brand"]
    assert profile["paper"] == "142A42"
    assert not branding.is_light(profile["paper"], profile["ink"])
    assert any("整页底板" in w for w in result["warnings"])
    assert [item["color"] for item in profile["graphics"]] == ["437071"]
    rebuilt = office.export_pptx(deck(profile))
    assert office.import_pptx(rebuilt)["brand"] == profile
    assert all(
        page.follow_master_background for page in Presentation(BytesIO(rebuilt)).slides
    )
    (alternative,) = result["alternatives"]
    assert alternative["brand"]["paper"] == "F0F9EC"
    assert [g["layer"] for g in alternative["brand"]["graphics"]] == ["layout"]
    first._element.set("showMasterSp", "0")
    assert branding.extract_brand(save(book))["brand"]["paper"] == "FFFFFF"


@pytest.mark.parametrize(
    "variant", ["partial", "hidden", "transparent", "rotated", "foreground"]
)
def test_partial_or_ambiguous_canvas_cover_never_changes_background(variant):
    book = Presentation(BytesIO(template("none")))
    if variant == "foreground":
        edge(book.slide_master)
    item = backdrop(book.slide_master)
    if variant == "partial":
        item.xpath("./p:spPr/a:xfrm/a:ext")[0].set("cx", str(Pt(959)))
    if variant == "hidden":
        item.xpath("./p:nvSpPr/p:cNvPr")[0].set("hidden", "1")
    if variant == "rotated":
        item.xpath("./p:spPr/a:xfrm")[0].set("rot", "5400000")
    if variant == "transparent":
        SubElement(
            item.xpath("./p:spPr/a:solidFill/a:srgbClr")[0], _A + "alpha", val="45000"
        )
    assert branding.extract_brand(save(book))["brand"]["paper"] == "FFFFFF"


def test_complex_background_reports_fallback_without_exporting_it():
    book = Presentation(BytesIO(template("none")))
    bg = book.slide_master._element.cSld.bg
    bg.clear()
    SubElement(SubElement(bg, _P + "bgPr"), _A + "gradFill")
    result = branding.extract_brand(save(book), "en")
    assert result["brand"]["paper"] == "FFFFFF"
    assert any("complex background" in warning for warning in result["warnings"])


def test_layout_backdrop_does_not_reveal_covered_master_art():
    book = Presentation(BytesIO(template()))
    edge(book.slide_master, color="563788")
    layout = book.slides[0].slide_layout
    panel = backdrop(layout)
    fill = panel.spPr.find(_A + "solidFill")
    fill.clear()
    fill.tag = _A + "gradFill"
    stops = SubElement(fill, _A + "gsLst")
    for pos, tone in (("0", "143165"), ("100000", "5380A1")):
        SubElement(SubElement(stops, _A + "gs", pos=pos), _A + "srgbClr", val=tone)
    edge(layout, "ellipse", color="765341")
    result = branding.extract_brand(save(book))
    assert result["brand"]["logo"] is None
    assert [item["layer"] for item in result["brand"]["graphics"]] == ["layout"]
    assert any("复杂背景" in warning for warning in result["warnings"])
