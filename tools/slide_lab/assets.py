"""Read aggregate style signals, never filenames, text, links or image bytes.

Coverage is the visible alpha fraction *only* for raster assets. A zero for
other formats means unmeasured. 3D width and height are local coordinate
spans, not projected sizes. GLB geometry uses POSITION accessor bounds.
No external texture, stylesheet, font, material or linked document is opened.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import stat
import struct
import time
import zlib
from collections import Counter
from pathlib import Path

from defusedxml.ElementTree import fromstring
from PIL import Image

_RASTER = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
SUPPORTED = frozenset({*_RASTER, ".psd", ".svg", ".glb", ".obj", ".stl", ".fbx"})
_MIB = 1024 * 1024
_MAX_PIXELS = 16_777_216


def _result(family, width, height, detail, accent="", coverage=0.0):
    if not all(math.isfinite(x) and 0 < x <= 1e9 for x in (width, height)):
        return None
    aspect = width / height
    if not 1e-5 < aspect < 1e5:
        return None
    return {
        "family": family,
        "width": width,
        "height": height,
        "aspect": round(aspect, 6),
        "accent": accent,
        "coverage": round(coverage, 5),
        "detail": detail,
    }


def _colour(rgb):
    # Quantisation keeps near-identical pixels together. Ignore greys and
    # near-white page backgrounds instead of inventing an accent.
    if max(rgb) - min(rgb) < 28 or max(rgb) < 48:
        return ""
    return "".join(f"{(v // 16) * 16 + 8:02X}" for v in rgb)


def _mode(counts):
    return counts.most_common(1)[0][0] if counts else ""


def _pixels(image):
    image.thumbnail((96, 96), Image.Resampling.BOX)
    counts = Counter()
    alpha = 0
    for n, (r, g, b, a) in image.convert("RGBA").getcolors(96 * 96):
        alpha += n * a
        if a >= 64 and (colour := _colour((r, g, b))):
            counts[colour] += n * a
    return _mode(counts), alpha / (255 * image.width * image.height)


def _raster(stream, fmt):
    with Image.open(stream, formats=(fmt,)) as im:
        w, h = im.size
        if (
            w * h > _MAX_PIXELS
            or max(w, h) > 16384
            or getattr(im, "is_animated", False)
        ):
            return None
        icon = (
            "A" in im.getbands()
            or "transparency" in im.info
            or (max(w, h) <= 1024 and 0.8 <= w / h <= 1.25 and fmt != "JPEG")
        )
        im.draft("RGB", (192, 192))
        accent, frac = _pixels(im)
        if not frac:
            return None
        return _result("icon" if icon else "image", w, h, "pixels", accent, frac)


def _svg(raw):
    root = fromstring(raw, forbid_dtd=True)
    if root.tag.split("}")[-1] != "svg":
        return None
    if "viewBox" in root.attrib:
        _, _, w, h = map(float, root.get("viewBox").replace(",", " ").split())
    else:
        w, h = (float(root.get(k, "0").removesuffix("px")) for k in ("width", "height"))
    colors = Counter()
    shapes = 0
    for i, node in enumerate(root.iter()):
        if i >= 10000:
            return None
        if node.tag.split("}")[-1] in {
            "path",
            "rect",
            "circle",
            "ellipse",
            "line",
            "polygon",
            "polyline",
        }:
            shapes += 1
        for prop in ("stroke", "fill", "stop-color"):
            col = node.get(prop, "")
            if re.fullmatch(r"#(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6})", col):
                rgb = col[1:]
                if len(rgb) == 3:
                    rgb = "".join(c * 2 for c in rgb)
                if max(bytes.fromhex(rgb)) - min(bytes.fromhex(rgb)) >= 28:
                    colors[rgb.upper()] += 1
    return _result("icon", w, h, "vector" if shapes else "header", _mode(colors))


def _packbits(raw, expected):
    # PSD compresses each channel row independently. Reject overrun.
    row = bytearray()
    i = 0
    while i < len(raw):
        n = raw[i]
        i += 1
        if n < 128:
            row.extend(raw[i : i + n + 1])
            i += n + 1
        elif n > 128:
            row.extend(raw[i : i + 1] * (257 - n))
            i += 1
        if i > len(raw) or len(row) > expected:
            raise ValueError
    if len(row) != expected:
        raise ValueError
    return row


def _psd(f, size):
    magic, version, channels, h, w, bits, mode = struct.unpack(
        ">4sH6xHIIHH", f.read(26)
    )
    if (
        magic != b"8BPS"
        or version != 1
        or not 1 <= channels <= 56
        or not 0 < min(w, h) <= max(w, h) <= 30000
    ):
        return None
    header = _result("psd", w, h, "header")
    if mode != 3 or bits not in (8, 16) or channels < 3 or w > 16384:
        return header
    # Skip color data, resources and the entire layer/mask region. Sample
    # only the three merged RGB channels. Extra channels need not be alpha.
    for _ in range(3):
        n = struct.unpack(">I", f.read(4))[0]
        if f.seek(n, 1) > size:
            return header
    compression = struct.unpack(">H", f.read(2))[0]
    if compression not in (0, 1) or channels * h > 250000:
        return header
    stride = w * (bits // 8)
    count = channels * h
    if compression == 1:
        lengths = struct.unpack(f">{count}H", f.read(count * 2))
        if f.tell() + sum(lengths) > size:
            return header
    else:
        if f.tell() + stride * count > size:
            return header
        lengths = [stride] * (3 * h)
    offset = f.tell()
    planes = []
    y_step = max(1, math.ceil(h / 64))
    x_step = max(1, math.ceil(w / 64)) * (bits // 8)
    for channel in range(3):
        plane = bytearray()
        for y in range(h):
            length = lengths[channel * h + y]
            if y % y_step == 0:
                f.seek(offset)
                row = f.read(length)
                if compression:
                    row = _packbits(row, stride)
                plane.extend(row[::x_step])
            offset += length
        planes.append(plane)
    counts = Counter(c for rgb in zip(*planes, strict=True) if (c := _colour(rgb)))
    return _result("psd", w, h, "pixels", _mode(counts), 1.0)


def _geometry(spans, accent=""):
    if len(spans) != 3 or not all(math.isfinite(v) and 0 <= v <= 1e9 for v in spans):
        return None
    extents = [v for v in spans if v > 0]
    if len(extents) < 2:
        return None
    return _result("3d", extents[0], extents[1], "geometry", accent)


def _at(seq, index):
    if not isinstance(seq, list) or type(index) is not int or index < 0:
        raise ValueError
    return seq[index]


def _material(f, doc, index, offset, length):
    m = _at(doc.get("materials", []), index).get("pbrMetallicRoughness", {})
    base = m.get("baseColorFactor", [])
    if len(base) == 4 and all(0 <= v <= 1 for v in base):
        col = _colour([round(v * 255) for v in base[:3]])
        if col:
            return col
    texture = _at(doc["textures"], m["baseColorTexture"]["index"])
    image = _at(doc["images"], texture["source"])
    view = _at(doc["bufferViews"], image["bufferView"])
    start, n = view.get("byteOffset", 0), view["byteLength"]
    if (
        view.get("buffer") != 0
        or type(start) is not int
        or type(n) is not int
        or not 0 < n <= 8 * _MIB
        or start < 0
        or start + n > length
        or "uri" in image
    ):
        return ""
    fmt = {"image/jpeg": "JPEG", "image/png": "PNG"}[image["mimeType"]]
    f.seek(offset + start)
    raster = _raster(io.BytesIO(f.read(n)), fmt)
    return raster["accent"] if raster else ""


_INVALID = (
    ValueError,
    TypeError,
    LookupError,
    ZeroDivisionError,
    zlib.error,
    AttributeError,
    OverflowError,
    struct.error,
    OSError,
    RecursionError,
    Image.DecompressionBombError,
    SyntaxError,
    EOFError,
)


def _glb(f, size):
    magic, version, total, n, kind = struct.unpack("<4sIII4s", f.read(20))
    if (
        magic != b"glTF"
        or version != 2
        or total != size
        or kind != b"JSON"
        or not 0 < n <= _MIB
        or n % 4
    ):
        return None
    doc = json.loads(f.read(n).decode("utf8"))
    length, kind = struct.unpack("<I4s", f.read(8))
    if (
        kind != b"BIN\x00"
        or not length
        or f.tell() + length > size
        or "uri" in _at(doc["buffers"], 0)
    ):
        return None
    # Select the largest declared primitive, no scene scripts or URI fetch.
    best = 0
    spans = None
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            acc = _at(doc["accessors"], p["attributes"]["POSITION"])
            if (
                acc["type"] != "VEC3"
                or type(acc["count"]) is not int
                or acc["count"] <= best
            ):
                continue
            lo, hi = acc.get("min", []), acc.get("max", [])
            if len(lo) == len(hi) == 3:
                best = acc["count"]
                spans = [a - b for a, b in zip(hi, lo, strict=True)]
                material = p.get("material")
    if spans is None:
        return None
    try:
        accent = _material(f, doc, material, f.tell(), length)
    except _INVALID:
        accent = ""
    return _geometry(spans, accent)


def _points(vertices):
    low = [math.inf] * 3
    high = [-math.inf] * 3
    deadline = time.monotonic() + 1.5
    for i, vertex in enumerate(vertices):
        if i >= 150000 or (i % 2048 == 0 and time.monotonic() > deadline):
            return None
        if len(vertex) != 3:
            return None
        for j, x in enumerate(vertex):
            if not math.isfinite(x):
                return None
            low[j] = min(low[j], x)
            high[j] = max(high[j], x)
    return _geometry([a - b for a, b in zip(high, low, strict=True)])


def _mesh(f, ext, size):
    if ext == ".stl" and size >= 84:
        head = f.read(84)
        count = struct.unpack("<I", head[80:])[0]
        if size == 84 + count * 50:
            rows = struct.iter_unpack("<12x9f2x", f.read(size - 84))
            return _points(v[i : i + 3] for v in rows for i in (0, 3, 6))
        f.seek(0)
    if ext == ".fbx":
        raw = f.read(size)
        if raw.startswith(b"Kaydara FBX Binary"):
            return None
        match = re.search(rb"Vertices:\s*\*(\d{1,6})\s*\{\s*a:\s*", raw)
        if not match:
            return None
        end = raw.find(b"}", match.end(), match.end() + 1500001)
        if end < 0 or int(match[1]) > 450000:
            return None
        coords = raw[match.end() : end]
        if coords.count(b",") + 1 != int(match[1]):
            return None
        values = iter(map(float, coords.split(b",")))
        return _points(list(v) for v in zip(values, values, values, strict=True))
    key = b"v" if ext == ".obj" else b"vertex"

    def vertices():
        for i, line in enumerate(f):
            if len(line) > 65536 or i > 400000:
                raise ValueError
            parts = line.strip().split(None, 4)
            if parts and parts[0] == key:
                yield tuple(map(float, parts[1:4]))

    return _points(vertices())


def extract(path: Path) -> dict | None:
    """Sample one regular local file. Omit unsupported or malformed records."""
    ext = path.suffix.lower()
    if ext not in SUPPORTED or path.name.startswith("."):
        return None
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_flags", 0) & 0x40000000:
            return None
        flags = (
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        with os.fdopen(os.open(path, flags), "rb") as f:
            opened = os.fstat(f.fileno())
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(opened, info):
                return None
            size = opened.st_size
            limit = {".svg": 1, ".glb": 512, ".psd": 1024}.get(
                ext, 24 if ext in _RASTER else 6
            )
            if not 0 < size <= limit * _MIB:
                return None
            if ext in _RASTER:
                return _raster(f, _RASTER[ext])
            if ext == ".psd":
                return _psd(f, size)
            if ext == ".svg":
                return _svg(f.read(size))
            if ext == ".glb":
                return _glb(f, size)
            return _mesh(f, ext, size)
    except _INVALID:
        return None
