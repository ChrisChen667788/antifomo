"""Small in-memory PSD layer directories and binary glTF fixtures."""

import io
import json
import struct
from pathlib import Path

import pytest
from PIL import Image

from .material import _glb, _psd, learn, tones, valid_material


def psd(opacity=205):
    head = struct.pack(">4sH6xHIIHH", b"8BPS", 1, 3, 380, 640, 8, 3)
    records = b""
    for blend, alpha, flags in [
        (b"mul ", opacity, 0),
        (b"norm", 127, 2),
        (b"pass", 255, 0),
    ]:
        hidden = b"do-not-index"
        records += (
            struct.pack(
                ">iiiiHhI4s4s4BI",
                0,
                0,
                380,
                640,
                1,
                0,
                4,
                b"8BIM",
                blend,
                alpha,
                0,
                flags,
                0,
                len(hidden),
            )
            + hidden
        )
    body = struct.pack(">h", 3) + records + b"z" * 12
    return head + struct.pack(">IIII", 0, 0, len(body) + 4, len(body)) + body


def glb(value=0.5, *, external=False, skip=False):
    pixels = io.BytesIO()
    Image.new("RGB", (3, 3), (255, 102, 51)).save(pixels, "PNG")
    data = pixels.getvalue()
    padded = data + b"\0" * (-len(data) % 4)
    props = {"roughnessFactor": value, "metallicRoughnessTexture": {"index": 0}}
    if skip:
        props = {}
    doc = {
        "buffers": [{"byteLength": len(data)}],
        "meshName": "do-not-index",
        "bufferViews": [{"buffer": 0, "byteLength": len(data)}],
        "meshes": [{"primitives": [{"material": 0}, {"material": 0}]}],
        "materials": [{"pbrMetallicRoughness": props}],
        "textures": [{"source": 0}],
        "images": [{"bufferView": 0, "mimeType": "image/png"}],
    }
    if external:
        doc["images"][0]["uri"] = "other.png"
    text = json.dumps(doc).encode("utf8")
    text += b" " * (-len(text) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(text) + len(padded), len(text), b"JSON"
        )
        + text
        + struct.pack("<I4s", len(padded), b"BIN\x00")
        + padded
    )


def test_psd_visible_records_and_bounds():
    data = psd()
    assert _psd(io.BytesIO(data), len(data)) == {
        "opacity": 205 / 255,
        "layers": 1,
        "blend": 1,
    }
    with pytest.raises(ValueError):
        _psd(io.BytesIO(data), len(data) - 1)


def test_surface_channel_order_and_range():
    data = glb()
    assert _glb(io.BytesIO(data), len(data)) == {
        "metallic": 0.2,
        "roughness": 0.2,
        "maps": 1,
    }
    for bad in (glb(external=True), glb(value=1.3), glb(skip=True)):
        with pytest.raises(ValueError):
            _glb(io.BytesIO(bad), len(bad))


def test_learning_is_aggregate_bounded_and_immutable(tmp_path: Path):
    source = tmp_path / "do-not-index"
    source.mkdir()
    for i in range(5):
        (source / f"{i}.psd").write_bytes(psd(185 + i * 5))
        (source / f"{i}.glb").write_bytes(glb(0.1 + i * 0.1))
    (source / "duplicate.GLB").write_bytes(glb(0.1))
    (source / "link.glb").symlink_to(source / "0.glb")
    (source / "invalid.PSD").write_bytes(b"x")
    out = tmp_path / "results"
    r = learn([source], out)
    assert r["psd"] == r["glb"] == r["texture_maps"] == r["visible_layer_records"] == 5
    assert r["scan"]["duplicates"] == r["scan"]["unreadable_or_unsupported"] == 1
    assert valid_material(r)
    for changed in (
        {"scan": {"encountered": 0}},
        {"path": "forbidden"},
        {"scan": {**r["scan"], "file": "unknown"}},
        {"highlight_mix": 0.8},
        {"visible_layer_records": 4},
        {"texture_maps": -1},
        {"psd": False, "highlight_mix": 0.42, "shadow_mix": 0.43},
    ):
        assert not valid_material(dict(r, **changed))
    s = (out / "material.json").read_text()
    assert "do-not-index" not in s and str(tmp_path) not in s
    assert tones(json.loads(s)) == (0.4928, 0.4645)
    assert tones(dict(r, highlight_mix=800, shadow_mix=-500)) == tones(r)
    for change in (
        {"roughness": float("nan")},
        {"glb": 0},
        {"opacity": True},
        {"blend": 2},
    ):
        assert tones(dict(r, **change)) == tones(None) == (0.42, 0.43)
    with pytest.raises(ValueError):
        learn([source], out)


def test_symbol_changes_native_colors_only():
    from pptx import Presentation

    from .badges import symbol

    def export(profile):
        book = Presentation()
        slide = book.slides.add_slide(book.slide_layouts[6])
        symbol(
            slide,
            100,
            100,
            "owner",
            "3C77A4",
            {"size": 62, "offset": 2.5, "material": profile},
        )
        group = slide.shapes[-1]
        colors = [el.attrib["val"] for el in group._element.xpath(".//a:srgbClr")]
        geometry = [(s.left, s.top, s.width, s.height) for s in group.shapes]
        return colors, geometry

    baseline = export(None)
    variant = export(
        {
            "format": "af-surface-1",
            "psd": 20,
            "glb": 10,
            "opacity": 0.9,
            "blend": 0.7,
            "metallic": 0.7,
            "roughness": 0.1,
        }
    )
    assert variant[0] != baseline[0] and variant[1] == baseline[1]
    assert export({}) == baseline
