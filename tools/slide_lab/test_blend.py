"""Tiny synthetic Blender headers and blocks. No runtime or local file access."""

import gzip
import io
import struct

import pytest

from . import blend


def _block(code, data=b"", dialect="modern"):
    if dialect == "modern":
        header = struct.pack("<4sIQQQ", code, 72, 16, len(data), 1)
    elif dialect == "legacy64":
        header = struct.pack("<4sIQII", code, len(data), 16, 72, 1)
    else:
        header = struct.pack(">4sIIII", code, len(data), 16, 72, 1)
    return header + data


_HEADERS = {
    "modern": b"BLENDER17-01v0503",
    "legacy64": b"BLENDER-v300",
    "legacy32": b"BLENDER_V273",
}


def _file(dialect="modern", padding=0):
    header = _HEADERS[dialect]
    # Fake mesh and end markers in payloads must not be interpreted as blocks.
    payload = b"CONFIDENTIAL" + _block(b"ME") + _block(b"ENDB") + bytes(padding)
    items = [
        (b"REND", payload),
        (b"ME", b"data"),
        (b"ME", b"1234"),
        (b"MA", b"name"),
        (b"LA", b""),
        (b"CA", b""),
        (b"ENDB", b""),
    ]
    return header + b"".join(_block(kind, data, dialect) for kind, data in items)


def _assert_scene(blob):
    f = io.BytesIO(blob)
    assert blend.read_scene(f) == (
        "scene",
        {"meshes": 2, "materials": 1, "lights": 1, "cameras": 1},
    )
    assert not f.closed


@pytest.mark.parametrize("dialect", _HEADERS)
def test_bhead_formats(dialect):
    raw = _file(dialect)
    _assert_scene(raw)
    _assert_scene(gzip.compress(raw))


def test_split_zstd_frames_with_nonstandard_window():
    zstd = pytest.importorskip("zstandard")
    compressor = zstd.ZstdCompressor()
    raw = _file(padding=100_000)
    first = compressor.compress(raw[:67137])
    assert zstd.get_frame_parameters(first).window_size == 67137
    _assert_scene(first + compressor.compress(raw[67137:]))
    _assert_scene(compressor.compress(raw[:13]) + compressor.compress(raw[13:]))


@pytest.mark.parametrize(
    "data",
    [
        _file()[:-1],
        _file()[:53],
        _file().replace(b"17-01", b"17-02"),
        _file().replace(b"v0503", b"v050X"),
        _HEADERS["modern"] + _block(b"ENDB"),
        _HEADERS["modern"] + struct.pack("<4sIQQQ", b"ME", 0, 0, 1 << 48, 0),
        b"BLENDER-test placeholder",
    ],
)
def test_unsupported_or_truncated_input(data):
    with pytest.raises(ValueError):
        blend.read_scene(io.BytesIO(data))


def test_decompression_and_block_limits(monkeypatch):
    monkeypatch.setattr(blend, "MAX_BLOCKS", 2)
    with pytest.raises(ValueError, match="block budget"):
        blend.read_scene(io.BytesIO(_file()))
    monkeypatch.setattr(blend, "MAX_BYTES", 1000)
    with pytest.raises(ValueError, match="size budget"):
        blend.read_scene(io.BytesIO(gzip.compress(_file(padding=20000))))
