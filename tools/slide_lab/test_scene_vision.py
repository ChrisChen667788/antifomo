"""Fast signal/geometry tests. See scene_vision_trial for actual model evaluation."""

from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from . import scene_vision as vision

_COLORS = ("#1556EB", "#A24258", "#408437", "#A67022")


def _tile(color=_COLORS[0]):
    im = Image.new("RGBA", (128, 128))
    ImageDraw.Draw(im).ellipse((26, 26, 102, 102), color)
    return im


@pytest.fixture()
def probe(tmp_path, monkeypatch):
    """Constant synthetic vectors isolate control flow, not recognizer quality."""

    class TestEncoder:
        def __init__(self, folder):
            self.folder = folder

        def encode(self, png):
            color = vision._png(png).getpixel((64, 64))[:3]
            colors = [_tile(c).getpixel((64, 64))[:3] for c in _COLORS]
            return (
                np.eye(4)[colors.index(color)] if color in colors else np.ones(4) * 0.5
            )

    monkeypatch.setattr(vision, "SlideEncoder", TestEncoder)
    for name, color in zip(vision._NAMES, _COLORS, strict=True):
        _tile(color).save(tmp_path / f"{name}.png")
    return vision.SceneVision("test", tmp_path)


def test_assigned_label_does_not_steer_image_prediction(probe):
    png = vision._bytes(_tile())
    view = probe.inspect(png, expected="headset", text="算力")
    swap = probe.inspect(png, expected="chip", text="查阅档案")
    assert view["observed"] == swap["observed"] == "chip"
    assert view["similarity"] == swap["similarity"] == 1
    assert "wrong_icon" in view["issues"] and "text_icon_mismatch" not in view["issues"]
    assert "text_icon_mismatch" in swap["issues"] and "wrong_icon" not in swap["issues"]
    assert "查阅档案" not in json.dumps(swap, ensure_ascii=False, allow_nan=False)


def test_unknown_or_empty_does_not_echo_the_brief(probe):
    for im in (
        _tile("#9966AA"),
        Image.new("RGBA", (96, 96)),
        Image.new("RGB", (96, 96), "white"),
    ):
        result = probe.inspect(vision._bytes(im), expected="chip", text="芯片")
        assert result["observed"] is None
        assert "unrecognized" in result["issues"]
        assert result["status"] == "review"


def test_absolute_and_relative_rejection():
    assert vision._rank(np.array([0.72, 0.4, 0.2, 0.1]), 0.75, 0.1)[0] is None
    assert vision._rank(np.array([0.91, 0.85, 0.2, 0.1]), 0.75, 0.1)[0] is None
    with pytest.raises(ValueError):
        vision._rank(np.array([np.nan, 0.8, 0.1, 0.2]), 0.75, 0.1)


@pytest.mark.parametrize("text", ["客服与权限", "不要用芯片", "年终总结"])
def test_no_unjustified_text_assignment(probe, text):
    result = probe.inspect(vision._bytes(_tile()), text=text)
    assert not result["intent"]["label"] and "unclear_intent" in result["issues"]


def test_overlap_is_with_visible_ink_and_union_not_sum(probe):
    data = vision._bytes(_tile())
    box = (50, 60, 128, 128)
    pad = probe.inspect(data, icon_box=box, text_boxes=[(50, 60, 20, 20)])
    collision = probe.inspect(data, icon_box=box, text_boxes=[box, box])
    assert "text_overlap" not in pad["issues"]
    assert collision["spatial"]["text_overlap_fraction"] == 1
    assert "text_overlap" in collision["issues"]


def test_nearest_caption_clipping_and_stretch(probe):
    png = vision._bytes(_tile())
    result = probe.inspect(
        png,
        icon_box=(880, 50, 210, 128),
        text_boxes=[(0, 0, 80, 18), (780, 70, 66, 30)],
        caption_index=0,
    )
    assert {"caption_detached", "clipped", "distorted"} <= set(result["issues"])
    assert result["spatial"]["nearest_text"] == 1
    in_padding = probe.inspect(png, icon_box=(-15, 50, 128, 128))
    assert "clipped" not in in_padding["issues"]


def test_actual_page_cropped_in_slide_units(probe):
    page = Image.new("RGB", (1920, 1080), "#102442")
    icon = _tile()
    page.paste(icon, (320, 220), icon)
    raw = vision._bytes(page)
    result = probe.inspect_page(raw, icon_box=(160, 110, 64, 64))
    assert result["observed"] == "chip"
    assert result["mask"] == "corners"
    assert probe.inspect_page(raw, icon_box=(0, 0, 64, 64))["observed"] is None
    tiny = probe.inspect_page(raw, icon_box=(190, 140, 3, 3))
    assert "low_resolution" in tiny["issues"]
    with pytest.raises(ValueError):
        probe.inspect_page(raw, icon_box=(190, 140, 0.01, 0.01))
    with pytest.raises(ValueError):
        probe.inspect_page(raw, icon_box=(160, 110, 64, 64), canvas=(960, 960))


@pytest.mark.parametrize(
    "options",
    [
        {"icon_box": (0, 0, 0, 280)},
        {"canvas": (True, 50)},
        {"canvas": (float("nan"), 100)},
        {"text_boxes": [(0, 0, 20, 40)]},
        {"icon_box": (0, 0, 25, 30), "caption_index": 0},
        {"expected": "unknown"},
        {"text": "a" * 1025},
    ],
)
def test_malformed_arguments(probe, options):
    with pytest.raises(ValueError):
        probe.inspect(vision._bytes(_tile()), **options)


def test_source_limits_and_gallery_mismatch(probe, tmp_path):
    with pytest.raises(ValueError):
        probe.inspect(b"corrupt")
    _tile().save(tmp_path / "vault.png")
    with pytest.raises(ValueError, match="indistinguishable"):
        vision.SceneVision("test", tmp_path)


def test_pair_measurement_rejects_different_geometry_and_opaque_input():
    raw = vision._bytes(_tile())
    changed = vision.compare_finish(raw, vision._bytes(_tile("#ADF991")))
    assert changed["comparable"] and changed["changed_fraction"] == 1
    assert vision.compare_finish(raw, raw)["changed_fraction"] == 0
    other = _tile()
    other.paste((0, 0, 0, 0), (0, 0, 40, 128))
    assert not vision.compare_finish(raw, vision._bytes(other))["comparable"]
    with pytest.raises(ValueError):
        vision.compare_finish(raw, vision._bytes(_tile().convert("RGB")))


def test_explicit_short_cue_after_abstention_but_not_against_a_strong_signal(
    monkeypatch,
):
    resolver = vision._BusinessIntent(None)
    resolver.backend = True
    resolver.centers = np.eye(4)
    monkeypatch.setattr(
        resolver, "_embed", lambda text: np.array([[0.75, 0.78, 0.80, 0.79]])
    )
    result = resolver("检查授权")
    assert result["label"] == "gate" and result["model_label"] is None
    assert result["method"] == "phrases_on_abstention"
    monkeypatch.setattr(
        resolver, "_embed", lambda text: np.array([[0.91, 0.74, 0.81, 0.75]])
    )
    result = resolver("检查授权")
    assert result["label"] is None and result["model_label"] == "chip"
    assert result["method"] == "disagreement"
    assert resolver("权限和芯片")["label"] is None
    assert resolver("授权" * 150)["method"] == "too_long"
