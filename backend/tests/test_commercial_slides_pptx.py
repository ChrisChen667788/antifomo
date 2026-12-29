"""Real PowerPoint package and in-memory import checks, no browser or Office process."""

from base64 import b64encode
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Pt

from app.services.commercial_slides_pptx import (
    MAX_BYTES,
    export_pptx,
    import_pptx,
    validate_image,
)


def page(layout="brief", **values):
    return {
        "title": "项目验收条件",
        "layout": layout,
        "body": ["核对范围", "确认签署人", "提交验收单", "复验"],
        "notes": "讲者备注\n明确哪些结论仍需复核。",
        "source": "培训条款 · 卷 2 第 3 页",
        "locked": False,
        "image": "",
        **values,
    }


def deck(*pages, theme="azure"):
    return {
        "title": "项目验收条件",
        "slides": list(pages or [page()]),
        "theme": theme,
        "warnings": [],
    }


def png(width=43, height=56):
    data = BytesIO()
    Image.new("RGB", (width, height), "blue").save(data, format="PNG")
    return data.getvalue()


def save(book):
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def repack(blob, changes):
    buf = BytesIO()
    with ZipFile(BytesIO(blob)) as old, ZipFile(buf, "w", ZIP_DEFLATED) as new:
        for name in old.namelist():
            if name not in changes:
                new.writestr(name, old.read(name))
        for name, content in changes.items():
            new.writestr(name, content)
    return buf.getvalue()


@pytest.mark.parametrize("theme", ["azure", "jade", "midnight"])
def test_all_layouts_reopen_with_sources_notes_and_editable_connections(theme):
    model = deck(
        *(page(l) for l in ("cover", "brief", "compare", "flow", "action")), theme=theme
    )
    raw = export_pptx(model)
    book = Presentation(BytesIO(raw))
    assert book.slide_width * 9 == book.slide_height * 16
    assert len(book.slides) == 5
    for slide in book.slides:
        assert slide.notes_slide.notes_text_frame.text == model["slides"][0]["notes"]
        assert all(
            0 <= s.left <= s.left + s.width <= book.slide_width for s in slide.shapes
        )
        assert all(
            0 <= s.top <= s.top + s.height <= book.slide_height for s in slide.shapes
        )
        assert any(
            s.name == "af:title" and s.text == model["title"] for s in slide.shapes
        )
    flow = book.slides[3]
    assert len(flow._element.xpath(".//p:cxnSp")) == 3
    assert len(flow._element.xpath(".//a:stCxn")) == 3
    assert len(flow._element.xpath(".//a:endCxn")) == 3
    assert len(flow._element.xpath(".//a:tailEnd[@type='triangle']")) == 3
    reread = import_pptx(raw)
    assert reread["theme"] == theme
    assert reread["slides"] == model["slides"]
    assert reread["warnings"]
    # Edits in PowerPoint must take precedence over any original model.
    next(s for s in flow.shapes if s.name == "af:title").text = "经客户更正"
    assert import_pptx(save(book))["slides"][3]["title"] == "经客户更正"


def test_exact_picture_bytes_and_note_removal():
    data = png()
    encoded = "data:image/png;base64," + b64encode(data).decode()
    model = deck(page(image=encoded, notes=""))
    raw = export_pptx(model)
    with ZipFile(BytesIO(raw)) as z:
        assert not any("notesSlides/" in f for f in z.namelist())
        assert z.read("ppt/media/image1.png") == data
    slide = Presentation(BytesIO(raw)).slides[0]
    pic = next(s for s in slide.shapes if s.name == "af:picture")
    assert pic.width / pic.height == pytest.approx(43 / 56)
    assert import_pptx(raw)["slides"][0] == model["slides"][0]


def test_order_skip_hidden_slides_and_real_table_cells():
    book = Presentation()
    for text in ["original one", "private", "original three"]:
        slide = book.slides.add_slide(book.slide_layouts[5])
        slide.shapes.title.text = text
    book.slides[1]._element.set("show", "0")
    book.slides[1].notes_slide.notes_text_frame.text = "never extract this"
    third = book.slides[2]
    table = third.shapes.add_table(2, 2, Pt(40), Pt(90), Pt(300), Pt(88)).table
    table.cell(0, 0).text = "Field"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Pilot"
    table.cell(1, 1).text = "Pending"
    third.notes_slide.notes_text_frame.text = "review these terms"
    order = book.slides._sldIdLst
    order.insert(0, order[-1])
    result = import_pptx(save(book), "en")
    assert [s["title"] for s in result["slides"]] == ["original three", "original one"]
    assert result["slides"][0]["body"] == ["Field | Value", "Pilot | Pending"]
    assert result["slides"][0]["notes"] == "review these terms"
    assert result["slides"][1]["source"] == "Original slide 2"
    assert any("hidden" in w and "3" in w for w in result["warnings"])
    assert "private" not in str(result) and "never extract" not in str(result)


def test_cropped_picture_never_exposes_unseen_pixels():
    book = Presentation()
    slide = book.slides.add_slide(book.slide_layouts[5])
    slide.shapes.title.text = "Demo"
    picture = slide.shapes.add_picture(BytesIO(png()), Pt(2), Pt(4))
    picture.crop_left = 0.5
    result = import_pptx(save(book), "en")
    assert result["slides"][0]["image"] == ""
    assert any("cropped" in text for text in result["warnings"])


def test_long_paragraphs_split_without_dropping_the_last_claim():
    book = Presentation()
    slide = book.slides.add_slide(book.slide_layouts[5])
    slide.shapes.title.text = "Test"
    text = "字" * 845 + "END"
    slide.shapes.add_textbox(Pt(0), Pt(0), Pt(10), Pt(10)).text = text
    result = import_pptx(save(book))
    assert len(result["slides"]) == 2
    assert "".join(x for s in result["slides"] for x in s["body"]) == text
    assert any("拆为多页" in w for w in result["warnings"])


def test_all_hidden_and_too_many_pages_refused():
    book = Presentation()
    slide = book.slides.add_slide(book.slide_layouts[6])
    slide._element.set("show", "0")
    with pytest.raises(ValueError, match="no_visible"):
        import_pptx(save(book))
    for _ in range(32):
        book.slides.add_slide(book.slide_layouts[6])
    with pytest.raises(ValueError, match="slide_count"):
        import_pptx(save(book))


@pytest.mark.parametrize(
    "patch",
    [
        {"../out.xml": b"<x/>"},
        {"ppt/embeddings/book.xlsx": b"unexpected"},
        {"ppt/vbaProject.bin": b"unexpected"},
        {"ppt/slides/slide1.xml": b"<!DOCTYPE slide><slide/>"},
        {"ppt/unused.xml": b"<x>" * 70 + b"</x>" * 70},
        {"ppt/unused.xml": b" " * 4_000_001},
        {"ppt/unused.xml": b"<x>"},
        {
            "ppt/_rels/presentation.xml.rels": b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" TargetMode="External" Target="https://example.org/image.png"/></Relationships>'
        },
    ],
)
def test_import_fails_closed_on_unsafe_or_malformed_package(patch):
    raw = export_pptx(deck())
    with pytest.raises(ValueError):
        import_pptx(repack(raw, patch))


def test_resource_limits_and_image_type():
    for data in (
        "https://example.org/asset",
        "data:image/png;base64,abc",
        "data:image/jpeg;base64," + b64encode(png()).decode(),
        "data:image/png;base64," + b64encode(png(8193, 1)).decode(),
    ):
        with pytest.raises(ValueError):
            validate_image(data)
    for raw in (b"PK\x03\x04garbage", b"x" * (MAX_BYTES + 1)):
        with pytest.raises(ValueError):
            import_pptx(raw)


def test_round_trip_preserves_deck_title_and_only_explicit_edit_locks():
    model = deck(page("cover", locked=True), page("action"), theme="jade")
    model["title"] = "单独命名的演示文稿"
    reread = import_pptx(export_pptx(model))
    assert reread["title"] == model["title"]
    assert reread["theme"] == "jade"
    assert reread["slides"] == model["slides"]


def test_maximum_content_round_trip_without_silent_truncation():
    original = page(
        title="标" * 96, body=["议" * 140] * 6, source="据" * 280, notes="记" * 1800
    )
    source = deck(original)
    assert import_pptx(export_pptx(source))["slides"] == source["slides"]


def test_intentional_line_breaks_remain_within_the_same_native_shape():
    model = deck(
        page(
            "flow",
            title="试点\n复核",
            body=["店长\n核对原文", "复测"],
            source="顾客原话\n第 2 行",
        )
    )
    assert import_pptx(export_pptx(model))["slides"] == model["slides"]
    with pytest.raises(ValueError, match="slide_text_too_dense"):
        export_pptx(deck(page(title="问题\n" * 25)))
