"""Local synthetic fixtures only. Office binaries and rendered assets are optional."""

import json
from zipfile import ZipFile

import pytest
from PIL import Image, PngImagePlugin
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Pt
from pydantic import ValidationError

from .blueprint import _new_deck
from .blueprint_proof import _flatten
from .field_deck import Brief, build, example, export, inspect_direction
from .field_deck_art import FONT, ICON_NAMES, icon, text
from .field_deck_proof import _profile


@pytest.fixture
def icons(tmp_path):
    root = tmp_path / "local-art"
    root.mkdir()
    meta = PngImagePlugin.PngInfo()
    meta.add_text("source", "never-export-this-provenance")
    for i, key in enumerate(ICON_NAMES):
        tile = Image.new("RGBA", (100, 100))
        tile.paste((0, 34 * i, 170, 255), (20, 20, 80, 80))
        tile.save(root / f"{key}.png", pnginfo=meta)
    return root


def _copy(slide):
    return "".join(s.text for s in _flatten(slide.shapes) if s.has_text_frame)


def test_editable_export_and_sequence(icons, tmp_path):
    out = tmp_path / "review"
    source = example()
    export(source, icons, out)
    deck = Presentation(out / "field-deck.pptx")
    assert (deck.slide_width, deck.slide_height) == (Pt(960), Pt(540))
    assert len(deck.slides) == 8
    assert deck.core_properties.last_modified_by == "Anti-FOMO"
    direction = json.loads((out / "direction.json").read_bytes())
    assert not direction["issues"]
    assert [p["anchor"] for p in direction["pages"]] == [
        "image-right",
        "image-left",
        "architecture",
        "image-right",
        "image-left",
        "architecture",
        "matrix",
        "decision",
    ]
    assert Brief.model_validate_json((out / "case.json").read_bytes()) == source
    labels = [_copy(page) for page in deck.slides]
    assert all("模拟案例" in label for label in labels)
    assert all(f"{i:02} / 08" in label for i, label in enumerate(labels[1:], 2))
    assert all(
        page.has_notes_slide and page.notes_slide.notes_text_frame.text
        for page in deck.slides
    )
    assert "内部演练" in labels[0] and "复验通过再评审" in labels[-1]
    assert "暂停条件" in labels[6] and "预期行为" in labels[6]
    assert "客服复核" in labels[2] and "模拟发送" in labels[2]
    assert "退回整改" in labels[5]
    assert [i for i, t in enumerate(labels, 1) if source.request in t] == [5, 7]
    for slide in deck.slides:
        shapes = list(_flatten(slide.shapes))
        assert len({s.shape_id for s in shapes}) == len(shapes)
        assert any(s.shape_type == MSO_SHAPE_TYPE.GROUP for s in shapes)
        for s in shapes:
            if s.has_text_frame and s.text:
                run = s.text_frame.paragraphs[0].runs[0]
                assert run.font.name == FONT
                assert run._r.xpath("./a:rPr/a:ea/@typeface") == [FONT]
    with ZipFile(out / "field-deck.pptx") as z:
        assert b"<Slides>8</Slides>" in z.read("docProps/app.xml")
        assert b"16:9" in z.read("docProps/app.xml")
        assert "docProps/thumbnail.jpeg" not in z.namelist()
        assert sum(n.startswith("ppt/media/") for n in z.namelist()) == 4
        for part in z.namelist():
            data = z.read(part)
            assert b"never-export-this-provenance" not in data
            assert str(tmp_path).encode() not in data
            if part.endswith(".rels"):
                assert b'TargetMode="External"' not in data
    with pytest.raises(FileExistsError):
        export(source, icons, out)


def test_variant_keeps_conditions_on_screen(icons):
    case = Brief.model_validate(
        dict(
            example().model_dump(),
            question="换货后还能退吗？",
            request="A-9922",
            condition="确认商品为音箱，按换货后条款处理",
            source="《换货后退货规则》第三条",
            draft="音箱可以提交申请，需复核换货单。",
        )
    )
    deck = build(case, icons)
    words = _copy(deck.slides[1])
    assert all(
        t in words for t in (case.question, case.draft, case.source, case.condition)
    )
    assert case.request in _copy(deck.slides[4]) and case.request in _copy(
        deck.slides[6]
    )
    assert not any("Q-017" in _copy(s) for s in deck.slides)


@pytest.mark.parametrize(
    "key,value",
    [
        ("source", example().restricted),
        ("request", "Q-17"),
        ("approved", True),
        ("condition", "换行\n未授权"),
        ("draft", example().clarification),
    ],
)
def test_invalid_case(key, value):
    with pytest.raises(ValidationError):
        Brief.model_validate({**example().model_dump(), key: value})


def test_overflow_rejected_before_writing(icons, tmp_path):
    oversized = Brief.model_validate(
        dict(example().model_dump(), draft="限制条件" * 10)
    )
    with pytest.raises(ValueError, match="文字超出版心"):
        export(oversized, icons, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_direction_detects_repetition_and_excess_load():
    deck = _new_deck("合成检查")
    for i in range(3):
        s = deck.slides.add_slide(deck.slide_layouts[6]).shapes
        text(s, 40, 20, 400, "模拟案例" if i != 1 else "省略标识", 28)
        for j in range(26):
            text(s, 40, 64 + 17 * j, 400, "长表格", 11)
    issues = " ".join(inspect_direction(deck)["issues"])
    assert (
        "重复主视觉" in issues
        and "连续三页信息密集" in issues
        and "缺少模拟标识" in issues
    )


def test_no_transparent_subject_or_symlink(icons):
    deck = _new_deck("图标")
    shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    Image.new("RGB", (120, 120), "blue").save(icons / "chip.png")
    with pytest.raises(ValueError, match="透明背景"):
        icon(shapes, icons, "chip", 1, 1, 50)
    (icons / "gate.png").unlink()
    (icons / "gate.png").symlink_to(icons / "vault.png")
    with pytest.raises(ValueError, match="符号链接"):
        icon(shapes, icons, "gate", 1, 1, 50)
    with pytest.raises(ValueError, match="用途"):
        icon(shapes, icons, "../unknown", 1, 1, 50)


def test_font_links_are_profile_only(tmp_path):
    original = tmp_path / "fonts"
    original.mkdir()
    names = ("msyh.ttc", "msyhbd.ttc")
    for name in names:
        (original / name).write_bytes(b"fixture")
    profile = _profile(tmp_path / "worker", original)
    for name in names:
        link = profile / "user" / "fonts" / name
        assert link.is_symlink() and link.resolve() == original / name
    (original / names[0]).unlink()
    with pytest.raises(ValueError, match="微软雅黑"):
        _profile(tmp_path / "second", original)
