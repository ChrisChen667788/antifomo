"""Synthetic tests only. No Office executable or external data required."""

from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pydantic import ValidationError

from .blueprint import Blueprint, build, example, export
from .blueprint_art import ICONS, icon
from .blueprint_proof import _box, _flatten, _line_mismatches, _outside


def test_office_native_groups_and_no_media(tmp_path):
    out = tmp_path / "sample"
    export(example(), out)
    assert (
        Blueprint.model_validate_json((out / "blueprint.json").read_bytes())
        == example()
    )
    with pytest.raises(FileExistsError):
        export(example(), out)
    deck = Presentation(out / "blueprint.pptx")
    assert len(deck.slides) == 4
    count = 0
    for slide in deck.slides:
        items = list(_flatten(slide.shapes))
        assert len({sh.shape_id for sh in items}) == len(items)
        assert all(not _outside(_box(sh), 960, 540) for sh in items)
        count += sum(sh.name.startswith("图标 · ") for sh in items)
    assert count == 6
    with ZipFile(out / "blueprint.pptx") as z:
        assert not any(p.startswith("ppt/media/") for p in z.namelist())
        assert not any(
            b'TargetMode="External"' in z.read(n)
            for n in z.namelist()
            if n.endswith(".rels")
        )


def _variant(count):
    data = example().model_dump(mode="json")
    if count == 3:
        data["systems"].pop(1)
        data["exceptions"].pop(0)
        data["payloads"] = ["咨询单", "检索结果"]
    elif count == 5:
        data["systems"].insert(
            2, {"name": "订单中心", "action": "核对下单人", "icon": "paper"}
        )
        data["exceptions"].insert(
            1, {"condition": "无订单", "owner": "客服", "action": "补订单"}
        )
        data["payloads"] = ["工号", "权限", "日期", "制度"]
    return Blueprint.model_validate(data)


@pytest.mark.parametrize("count", [3, 4, 5])
def test_semantic_links_and_responsibility(count):
    spec = _variant(count)
    deck = build(spec)
    for page, links in (
        (
            2,
            [(s, False) for s in spec.payloads]
            + [(h.condition, True) for h in spec.exceptions]
            + [(spec.reviewer.condition, False)],
        ),
        (3, [(spec.approved.condition, False), (spec.rejected.condition, True)]),
    ):
        items = list(_flatten(deck.slides[page - 1].shapes))
        arrows = [sh for sh in items if sh.shape_type == MSO_SHAPE_TYPE.LINE]
        assert len(arrows) == len(links)
        labels = [sh.text for sh in items if sh.has_text_frame]
        for label, exception in links:
            assert label in labels
            prefix = "异常分支 · " if exception else "正常传递 · "
            [edge] = [sh for sh in arrows if sh.name == prefix + label]
            assert edge._element.xpath("./p:spPr/a:ln/a:tailEnd/@type") == ["triangle"]
            assert not edge._element.xpath("./p:spPr/a:ln/a:headEnd")
            assert (
                bool(edge._element.xpath('./p:spPr/a:ln/a:prstDash[@val="dash"]'))
                == exception
            )
        assert all(not _outside(_box(sh), 960, 540) for sh in items)
        assert spec.reviewer.owner in "".join(labels)


@pytest.mark.parametrize(
    "error", ["branch", "payload", "component", "approval", "note", "link", "empty"]
)
def test_invalid_or_incomplete_input(error):
    data = example().model_dump(mode="json")
    if error == "branch":
        data["exceptions"].pop()
    elif error == "payload":
        data["payloads"].pop()
    elif error == "component":
        data["systems"][1]["name"] = data["systems"][0]["name"]
    elif error == "approval":
        data["approved"]["condition"] = data["rejected"]["condition"]
    elif error == "note":
        data["notes"] = "unrequested metadata"
    elif error == "link":
        data["systems"][0]["icon"] = "https://example.invalid/logo"
    else:
        data["exceptions"][0]["owner"] = "  "
    with pytest.raises(ValidationError):
        Blueprint.model_validate(data)


def test_no_clipping_on_overflow(tmp_path):
    data = example().model_dump(mode="json")
    data["cover"][0] = "长" * 12
    with pytest.raises(ValueError, match="文字超出版心"):
        export(Blueprint.model_validate(data), tmp_path / "rejected")
    assert not (tmp_path / "rejected").exists()


def test_icons_are_grouped_and_in_their_optical_boxes():
    deck = Presentation()
    shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    for i, kind in enumerate(ICONS):
        x = 60 * i
        group = icon(shapes, x, 0, 48, kind)
        assert group.shape_type == MSO_SHAPE_TYPE.GROUP
        assert len(group.shapes) >= 4
        l, t, r, b = _box(group)
        assert x <= l < r <= x + 48 and 0 <= t < b <= 48


def test_real_line_alignment_rejects_lost_qualifiers_or_wrong_order():
    lines = [((0, 0, 80, 16), "未经批准"), ((0, 20, 80, 40), "不得发送")]
    rects = [(0, 1, 20, 13), (24, 1, 40, 13), (1, 21, 70, 39)]
    words = [SimpleNamespace(text=t) for t in ("未经", "批准", "不得发送")]
    assert _line_mismatches(lines, rects, words) == (0, 0)
    assert _line_mismatches(lines, rects[1:], words[1:]) == (1, 0)
    assert _line_mismatches(lines, rects, [words[1], words[0], words[2]]) == (1, 0)
    assert _line_mismatches(lines, [*rects[:2], (1, 41, 68, 50)], words) == (1, 1)


def test_native_icon_pairs_have_matching_names_and_no_rasterized_art():
    from .blueprint import icon_sheet

    [page] = icon_sheet().slides
    groups = [
        shape for shape in page.shapes if shape.shape_type == MSO_SHAPE_TYPE.GROUP
    ]
    assert [g.name for g in groups] == [
        "图标 · " + key for key in ICONS for _ in range(2)
    ]
    assert all(sh.shape_type != MSO_SHAPE_TYPE.PICTURE for sh in _flatten(page.shapes))
