"""Synthetic structural data. No local archive or service required."""

from __future__ import annotations

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image

from .catalog import scan
from .model import (
    LAYOUTS,
    bucket,
    contrast,
    family_split,
    fit_colors,
    preference,
    train,
    type_target,
)
from .trials import alternatives, bin_for, brand, choose


def sample(n=55):
    decks = []
    for i in range(n):
        pages = []
        for j in range(12):
            chars = [70, 150, 250][j % 3]
            pages.append(
                {
                    "chars": chars,
                    "pictures": i + 1,
                    "shapes": i * 2 + j,
                    "charts": 0,
                    "blocks": 4,
                    "margin": 0.06,
                    "ink": 0.3,
                    "kind": LAYOUTS[j % 3],
                    "title_pt": 38 - chars / 20,
                    "body_pt": 21 - chars / 28,
                    "accent": "3377DD",
                }
            )
        decks.append({"id": str(i), "data": pages})
    return decks


def test_groups_and_frozen_pilot():
    decks = sample()
    clone = deepcopy(decks[0])
    clone["id"] = "copy"
    clone["data"][0]["ink"] = 0.72
    parts, n = family_split([*decks, clone], {"0", "1", "2", "3", "4", "5"})
    assert n == len(decks)
    groups = [{d["id"] for d in part} for part in parts]
    assert not groups[2] & {"copy", "0", "1", "2", "3", "4", "5"}
    assert sum(bool({"copy", "0"} & group) for group in groups) == 1


def test_calibrated_fitting_stays_bounded_reproducible():
    d = sample()
    profile, report = train(d, [])
    assert train(d[::-1], []) == (profile, report)
    assert report["fit"]["enabled"]
    assert (
        report["fit"]["candidate"]["weighted_log_loss"]
        < report["fit"]["baseline"]["weighted_log_loss"]
    )
    assert all(-8 <= v <= 8 for r in profile["points"] for v in r)
    assert all(m["enabled"] for m in report["typography"].values())
    assert 14 < type_target(report["typography"]["body_pt"], 150, "compare") < 18
    assert set(profile) == {"format", "pages", "decks", "assets", "accent", "points"}
    assert len(report["fit"]["history"]) == 9
    assert len(json.dumps(profile)) < 16384 and contrast(profile["accent"]) >= 4.5


def test_fails_closed_on_shift_and_limits_explicit_votes():
    d = sample()
    past = {x["id"] for x in d[:-12]}
    for r in d[-12:]:
        for p in r["data"]:
            p["kind"] = "journey"
    style, stats = train(d, [], pilot=past)
    assert not stats["fit"]["enabled"]
    assert not any(any(r) for r in style["points"])
    feedback = [{"bin": 0, "winner": "layers", "loser": "brief"}] * 100
    assert preference(style["points"], feedback) == [[-3, 0, 0, 0, 3], [0] * 5, [0] * 5]
    for bad in [
        dict(feedback[0], bin=True),
        dict(feedback[0], raw="secret"),
        dict(feedback[0], winner="brief"),
    ]:
        with pytest.raises(ValueError):
            preference(style["points"], [bad])


def test_assets_influence_centroids_with_contrast():
    a = [
        {"data": {"family": k, "detail": "pixels", "accent": "CC8811"}}
        for k in ["image", "psd", "icon", "3d"]
        for _ in range(5)
    ]
    colors, sources, h = fit_colors(sample(), a)
    assert len(colors) > 1 and set(sources) == {"pages", "3d", "psd", "icon", "image"}
    assert all(contrast(c) >= 4.5 for c in colors) and h[-1] <= h[0]
    with pytest.raises(ValueError):
        brand("AAAAAA")


def test_scan_ignores_symlinks_and_deduplicates_without_paths(tmp_path):
    source = tmp_path / "private-name"
    source.mkdir()
    im = Image.new("RGB", (64, 64), "#2871DF")
    for name in ["secret.png", "second.png", "~$orig.png", ".copy.png"]:
        im.save(source / name)
    (source / "link.png").symlink_to(source / "secret.png")
    out = tmp_path / "features"
    result = scan([source], out, "assets")
    assert result["duplicates"] == 1 and result["unique"] == 1
    raw = (out / "assets.jsonl").read_text()
    assert "private-name" not in raw and "secret" not in raw
    assert scan([source], out, "assets")["reused"] == 1
    with pytest.raises(ValueError):
        scan([source], out, "invalid")


@pytest.mark.parametrize(("n", "i"), [(0, 0), (100, 0), (101, 1), (200, 1), (201, 2)])
def test_thresholds(n, i):
    assert bucket(n) == bin_for({"body": ["   ", "😀" * n + " "]}) == i


def test_hard_gate_and_protected_slides():
    page = {
        "title": "主题",
        "locked": False,
        "image": "",
        "body": ["a", "b"],
        "layout": "brief",
    }

    def check(_, n, total):
        return {}, ("retrieval", n, total)

    candidates, specific = alternatives(page, SimpleNamespace(fields=check))
    assert candidates == ["brief", "layers", "evidence"]
    reports = [
        SimpleNamespace(
            stats={
                "effectiveLayout": k,
                "score": 100,
                "collisions": 0,
                "blocked": k == "layers",
            }
        )
        for k in candidates
    ]
    style = {"points": [[0, 0, 0, 0, 8]] * 3}
    assert choose(page, candidates, specific, style, reports) == 0
    for key in ("locked", "chart", "image"):
        assert alternatives({**page, key: True}, None) == (["brief"], None)


def test_optical_rules_do_not_bind_dates_or_assume_approval():
    from .badges import measure_assets, roles_for

    assert roles_for(["退回条件｜缺附件", "验收标准｜原始记录", "负责人｜服务"]) == (
        "return",
        "accept",
        "owner",
    )
    assert roles_for(["Owner｜Ops", "Review｜Validate", "Source｜Protocol"]) == (
        "owner",
        "inspect",
        "policy",
    )
    assert not roles_for(["Owner｜Ops", "review｜Check", "do not review｜unsure"])
    assert not roles_for(["运营", "交付", "门店"])
    assert not roles_for(["运营｜制度", "制度｜规则", "交付｜办理"])
    assert not measure_assets([])
    profile = measure_assets(
        [{"data": {"family": "icon", "detail": "pixels", "coverage": 0.2}}] * 20
    )
    assert 54 <= profile["size"] <= 66 and profile["offset"] == 3


def test_review_data_and_profile_restrict_fields(tmp_path):
    from .review import review, valid_profile

    profile, _ = train(sample(), [])
    assert valid_profile(profile)
    for altered in (
        {"accent": "FFFFFF"},
        {"extra": "secret"},
        {"decks": False},
        {"points": [[0] * 5] * 4},
        {"pages": 1},
    ):
        assert not valid_profile({**profile, **altered})
    row = SimpleNamespace(
        stats={"blocked": False}, preview="data:image/jpeg;base64,AAAA"
    )
    assert (
        review(
            tmp_path,
            profile,
            [{"page": 2, "bin": 1, "secret": "private"}],
            [(("brief", row), ("layers", row))],
        )
        == 1
    )
    html = (tmp_path / "review.html").read_text()
    assert "private" not in html and "__REVIEW_DATA__" not in html
    row.stats["blocked"] = True
    assert not review(
        tmp_path, profile, [{"page": 2, "bin": 1}], [(("brief", row), ("layers", row))]
    )


def test_projection_never_shrinks_item_copy_and_keeps_locked_slides():
    from pptx import Presentation
    from pptx.util import Pt

    from .trials import typesetter

    book = Presentation()
    pages = []
    for count in (4, 8, 4):
        pages.append(
            {
                "layout": "layers",
                "title": "图示",
                "body": ["内容"],
                "locked": len(pages) == 2,
                "image": "",
            }
        )
        sl = book.slides.add_slide(book.slide_layouts[6])
        for size in (14, 17, 16):
            label = sl.shapes.add_textbox(Pt(407), Pt(0), Pt(176), Pt(56))
            label.name = "af:item-label"
            label.text = "层" * count
            box = sl.shapes.add_textbox(Pt(590), Pt(0), Pt(334), Pt(56))
            box.name = "af:item-copy"
            box.text = "内容"
            box.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    typesetter(
        {
            "title_pt": {"enabled": False},
            "body_pt": {"enabled": True, "coefficients": [0] * 8},
        }
    )(book, pages)
    assert [sl.shapes[1].left.pt for sl in book.slides] == [504, 590, 590]
    for i, sl in enumerate(book.slides):
        assert [
            sl.shapes[k].text_frame.paragraphs[0].runs[0].font.size.pt
            for k in (1, 3, 5)
        ] == [14 if i == 2 else 15, 17, 16]
        assert sl.shapes[1].left.pt + sl.shapes[1].width.pt == 924


def test_native_symbols_do_not_embed_source_assets():
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    from .badges import symbol

    book = Presentation()
    slide = book.slides.add_slide(book.slide_layouts[6])
    for i, name in enumerate(
        ("owner", "accept", "return", "inspect", "store", "policy")
    ):
        symbol(slide, 100 + i * 80, 135, name, "3C77A4", {"size": 61, "offset": 3})
        group = slide.shapes[-1]
        assert group.shape_type == MSO_SHAPE_TYPE.GROUP
        assert group.name == "af:role-" + name and "a:blip" not in group._element.xml
        assert all(s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE for s in group.shapes)
    with pytest.raises(ValueError):
        symbol(slide, 100, 100, "owner", "3C77A4", {"size": 555, "offset": 2})
