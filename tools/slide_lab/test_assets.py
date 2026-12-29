"""Synthetic, offline fixtures only. No corpus or designer assets required."""

import io
import json
import struct

import pytest
from PIL import Image

from .assets import SUPPORTED, extract


def _file(tmp_path, ext, blob):
    path = tmp_path / ("PRIVATE_TOKEN" + ext)
    path.write_bytes(blob)
    result = extract(path)
    assert path.read_bytes() == blob
    assert "PRIVATE_TOKEN" not in json.dumps(result, allow_nan=False)
    return result


def _png():
    image = Image.new("RGBA", (60, 30), (30, 91, 209, 255))
    image.paste((255, 255, 255, 0), (0, 0, 30, 30))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_alpha_and_no_filename_or_metadata(tmp_path):
    r = _file(tmp_path, ".PNG", _png())
    assert r == {
        "family": "icon",
        "detail": "pixels",
        "accent": "1858D8",
        "width": 60,
        "height": 30,
        "aspect": 2.0,
        "coverage": 0.5,
    }


@pytest.mark.parametrize(("fmt", "suffix"), [("JPEG", ".jpg"), ("WEBP", ".webp")])
def test_raster(tmp_path, fmt, suffix):
    output = io.BytesIO()
    Image.new("RGB", (240, 120), (45, 77, 221)).save(output, format=fmt)
    r = _file(tmp_path, suffix, output.getvalue())
    assert r["family"] == "image" and r["aspect"] == 2.0 and r["coverage"] == 1.0
    assert len(r["accent"]) == 6


def test_svg_geometry_only_and_no_script_or_uri(tmp_path):
    svg = b'<svg viewBox="0 0 48 32"><style>a{color:black}</style><script>PRIVATE_TOKEN</script><image href="file:/PRIVATE_TOKEN"/><path fill="#06D" d="M0 0L0 2Z"/></svg>'
    r = _file(tmp_path, ".svg", svg)
    assert r["accent"] == "0066DD" and r["aspect"] == 1.5 and r["detail"] == "vector"
    assert (
        _file(tmp_path, ".svg", b'<!DOCTYPE svg SYSTEM "file:/PRIVATE_TOKEN">' + svg)
        is None
    )
    assert (
        _file(tmp_path, ".svg", b'<svg width="12" height="24"></svg>')["detail"]
        == "header"
    )


@pytest.mark.parametrize("depth", [8, 16])
@pytest.mark.parametrize("compression", [0, 1, 2])
def test_psd_composite(tmp_path, depth, compression):
    header = struct.pack(">4sH6xHIIHH", b"8BPS", 1, 3, 1, 3, depth, 3)
    resource = b"PRIVATE_TOKEN"
    sections = (
        struct.pack(">II", 0, len(resource))
        + resource
        + struct.pack(">IH", 0, compression)
    )
    values = [218, 135, 8]
    count = 3 * depth // 8
    if compression == 1:
        samples = struct.pack(">3H", 2, 2, 2) + b"".join(
            bytes([257 - count, c]) for c in values
        )
    else:
        samples = b"".join(bytes([c]) * count for c in values)
    r = _file(tmp_path, ".psd", header + sections + samples)
    assert r["family"] == "psd" and r["width"] == 3
    if compression == 2:
        assert r["detail"] == "header" and r["accent"] == ""
    else:
        assert r["detail"] == "pixels" and r["accent"] == "D88808"


def _glb(material):
    pos = struct.pack("<9f", 0, 0, 0, 2, 1, 3, 1, 0, 3)
    image = _png()
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(pos) + len(image)}],
        "bufferViews": [
            {"buffer": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteLength": len(image), "byteOffset": len(pos)},
        ],
        "accessors": [
            {
                "type": "VEC3",
                "count": 3,
                "componentType": 5126,
                "bufferView": 0,
                "min": [0, 0, 0],
                "max": [2, 1, 3],
            }
        ],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [material],
        "meshes": [
            {
                "name": "PRIVATE_TOKEN",
                "primitives": [{"attributes": {"POSITION": 0}, "material": 0}],
            }
        ],
    }
    data = json.dumps(doc).encode()
    data += b" " * (-len(data) % 4)
    buf = pos + image
    buf += bytes(-len(buf) % 4)
    total = 28 + len(data) + len(buf)
    return (
        struct.pack("<4sIII4s", b"glTF", 2, total, len(data), b"JSON")
        + data
        + struct.pack("<I4s", len(buf), b"BIN\0")
        + buf
    )


def test_glb_embedded_texture_only(tmp_path):
    m = {"bufferView": 1, "mimeType": "image/png"}
    r = _file(tmp_path, ".glb", _glb(m))
    assert r["family"] == "3d" and r["detail"] == "geometry"
    assert r["aspect"] == 2 and r["accent"] == "1858D8"
    assert (
        _file(tmp_path, ".glb", _glb({**m, "uri": "file:/PRIVATE_TOKEN"}))["accent"]
        == ""
    )
    assert (
        _file(tmp_path, ".glb", _glb({"uri": "https://invalid.example/PRIVATE_TOKEN"}))[
            "accent"
        ]
        == ""
    )
    assert _file(tmp_path, ".glb", _glb(m)[:-1]) is None


@pytest.mark.parametrize(
    ("ext", "blob"),
    [
        (".obj", b"mtllib PRIVATE_TOKEN.mtl\nv 0 0 0\nv 2 1 0\nv 1 0 0\n"),
        (".stl", b"solid mesh\nvertex 0 0 0\nvertex 2 1 0\nvertex 1 0 0\nendsolid"),
        (".stl", bytes(80) + struct.pack("<I12x9f2x", 1, 0, 0, 0, 2, 1, 0, 1, 0, 0)),
        (".fbx", b"Vertices: *9 { a: 0,0,0,2,1,0,1,0,0 }"),
    ],
)
def test_local_coordinate_spans(tmp_path, ext, blob):
    r = _file(tmp_path, ext, blob)
    assert r["aspect"] == 2 and r["coverage"] == 0 and r["detail"] == "geometry"


@pytest.mark.parametrize("suffix", sorted(SUPPORTED))
def test_bad_data_is_skipped(tmp_path, suffix):
    assert _file(tmp_path, suffix, b"invalid PRIVATE_TOKEN") is None


def test_limits_and_symlinks(tmp_path):
    target = tmp_path / "a.png"
    target.write_bytes(_png())
    link = tmp_path / "b.png"
    link.symlink_to(target)
    assert extract(link) is None
    assert _file(tmp_path, ".svg", b" " * 1048577) is None
    assert _file(tmp_path, ".svg", b'<svg width="nan" height="12"/>') is None
    assert _file(tmp_path, ".obj", b"v 0 0 0\nv nan 1 0\n") is None
    assert (
        _file(tmp_path, ".svg", b'<?xml version="1.0" encoding="typo"?><svg/>') is None
    )
