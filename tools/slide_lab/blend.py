"""Count Blender data blocks offline without running Blender or reading scene names."""

from __future__ import annotations

import gzip
import io
import struct
from collections import Counter

MAX_BYTES = 128 * 1024**2
MAX_BLOCKS = 100_000
_CHUNK = 64 * 1024
_KINDS = {
    b"ME\0\0": "meshes",
    b"MA\0\0": "materials",
    b"LA\0\0": "lights",
    b"CA\0\0": "cameras",
}


def _parse(stream):
    header = stream.read(12)
    if len(header) != 12 or not header.startswith(b"BLENDER"):
        raise ValueError("not a scene")
    if (
        header[7:8] in (b"-", b"_")
        and header[8:9] in (b"v", b"V")
        and header[9:].isdigit()
    ):
        order = "<" if header[8:9] == b"v" else ">"
        size = 24 if header[7:8] == b"-" else 20
        length = struct.Struct(order + "I")
        at = 4
    elif header[7:] == b"17-01":
        # Format 01 has a 17-byte header and 32-byte BHeads. Data length
        # is now a 64-bit integer at offset 16 (not the SDNA index at 4).
        suffix = stream.read(5)
        if len(suffix) != 5 or suffix[:1] != b"v" or not suffix[1:].isdigit():
            raise ValueError("unsupported Blender revision")
        header += suffix
        size = 32
        length = struct.Struct("<Q")
        at = 16
    else:
        raise ValueError("unsupported Blender header")
    offset = len(header)
    counts = Counter()
    for _ in range(MAX_BLOCKS):
        offset += size
        if offset > MAX_BYTES:
            raise ValueError("scene exceeds size budget")
        block = stream.read(size)
        if len(block) != size:
            raise ValueError("missing scene end")
        n = length.unpack_from(block, at)[0]
        if block[:4] == b"ENDB":
            if n or not (counts["meshes"] or counts["materials"]):
                raise ValueError("invalid scene end")
            return "scene", {kind: counts[kind] for kind in _KINDS.values()}
        if n > MAX_BYTES - offset:
            raise ValueError("block exceeds size budget")
        if block[:4] in _KINDS:
            counts[_KINDS[block[:4]]] += 1
        offset += n
        while n:
            chunk = stream.read(min(n, _CHUNK))
            if not chunk:
                raise ValueError("truncated block")
            n -= len(chunk)
    raise ValueError("scene exceeds block budget")


def read_scene(f):
    """Read raw, gzip or multi-frame Zstd streams, keeping caller's file open."""
    sig = f.read(4)
    f.seek(0)
    if sig == b"\x28\xb5\x2f\xfd":
        import zstandard

        # Several Blender builds use 67,137-byte frame windows. The historical
        # 65,536 limit prevented the reader from reaching even the first header.
        with (
            zstandard.ZstdDecompressor(max_window_size=16 * 1024**2).stream_reader(
                f, read_across_frames=True, closefd=False
            ) as reader,
            io.BufferedReader(reader, buffer_size=_CHUNK) as buf,
        ):
            return _parse(buf)
    if sig[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=f, mode="rb") as reader:
            return _parse(reader)
    return _parse(f)
