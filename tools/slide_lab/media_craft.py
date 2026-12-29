"""Bounded offline style survey. Only aggregate numeric features leave the reader."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import struct
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from defusedxml.ElementTree import fromstring
from PIL import Image

from . import assets, material

MB = 1024**2
RASTER = {
    **{k[1:]: v for k, v in assets._RASTER.items()},
    "ico": "ICO",
    "gif": "GIF",
    "bmp": "BMP",
    "tif": "TIFF",
    "tiff": "TIFF",
}
SUPPORTED = {
    "svg",
    "blend",
    "glb",
    "psd",
    "usda",
    "step",
    "stp",
    "obj",
    "fbx",
    "stl",
    *RASTER,
}


def vector(raw):
    root = fromstring(raw, forbid_entities=True, forbid_external=True)
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError
    tags = Counter()
    rounded = 0
    widths = []
    dim = root.get("viewBox", "").replace(",", " ").split()
    scale = max(map(float, dim[2:])) if len(dim) == 4 else 0
    for i, el in enumerate(root.iter()):
        if i > 10000:
            raise ValueError
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in ("script", "foreignObject"):
            raise ValueError
        tags[tag] += 1
        rounded += (
            el.get("stroke-linecap") == "round"
            or el.get("stroke-linejoin") == "round"
            or bool(el.get("rx"))
        )
        s = el.get("stroke-width", "").removesuffix("px")
        if scale and re.fullmatch(r"\d{1,5}(\.\d{1,6})?", s):
            w = 24 * float(s) / scale
            if 0.2 <= w <= 5:
                widths.append(w)
    count = sum(
        tags[t]
        for t in ("path", "circle", "ellipse", "rect", "line", "polygon", "polyline")
    )
    if not count:
        raise ValueError
    signals = {
        "shapes": count,
        "rounded": int(rounded > 0),
        "gradient": int(bool(tags["linearGradient"] + tags["radialGradient"])),
    }
    if widths:
        signals["stroke_24"] = median(widths)
    return "vector", signals


def inspect(f, n, ext):
    if ext == "psd":
        return "layers", material._psd(f, n)
    if ext == "glb":
        try:
            return "pbr", material._glb(f, n)
        except (ValueError, KeyError, TypeError, IndexError, struct.error, OSError):
            f.seek(0)
        geom = assets._glb(f, n)
        if geom:
            return "geometry", {"aspect": geom["aspect"]}
    if ext == "blend":
        from .blend import read_scene

        return read_scene(f)
    if ext == "svg" and n <= 2 * MB:
        return vector(f.read(n))
    if ext in ("step", "stp", "usda") and n <= 16 * MB:
        raw = f.read(n)
        if raw.startswith(b"ISO-10303-21;") and b"CARTESIAN_POINT" in raw:
            return "cad", {
                "points": raw.count(b"CARTESIAN_POINT"),
                "faces": raw.count(b"ADVANCED_FACE"),
            }
        if raw.startswith(b"#usda") and b"def Mesh" in raw:
            return "usd", {
                "meshes": raw.count(b"def Mesh"),
                "materials": raw.count(b"def Material"),
                "lights": len(re.findall(rb"def [a-zA-Z]{0,24}Light\b", raw)),
            }
    if ext in ("obj", "fbx", "stl") and n <= 16 * MB:
        geom = assets._mesh(f, "." + ext, n)
        if geom:
            return "geometry", {"aspect": geom["aspect"]}
    if ext in RASTER and n <= 20 * MB:
        result = assets._raster(f, RASTER[ext])
        if result:
            return result["family"], {
                "coverage": result["coverage"],
                "aspect": result["aspect"],
            }
    raise ValueError


def measure(row, seen):
    p, n, ext = row
    if ext not in SUPPORTED:
        return "inventory", None
    if not 0 < n <= 512 * MB:
        return "limit", None
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(p, flags), "rb") as f:
        before = os.fstat(f.fileno())
        if (
            before.st_size != n
            or not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_flags", 0) & 0x40000000
        ):
            return "unavailable", None
        # Conservative near-duplicate suppression for large PSD/scene files. No digest saved.
        sig = hashlib.sha256()
        if n <= MB:
            sig.update(f.read(n))
        else:
            for at in (0, n // 2, n - 65536):
                f.seek(at)
                sig.update(f.read(65536))
        key = (ext, n, sig.digest())
        if key in seen:
            return "repeat", None
        f.seek(0)
        kind, data = inspect(f, n, ext)
        if before.st_mtime_ns != os.fstat(f.fileno()).st_mtime_ns or not all(
            math.isfinite(v) for v in data.values()
        ):
            return "changed", None
        seen.add(key)
        return kind, data


def survey(rows, progress=None):
    counts = defaultdict(Counter)
    groups = defaultdict(lambda: defaultdict(list))
    seen = set()
    for i, row in enumerate(rows, 1):
        try:
            kind, data = measure(row, seen)
        except (FileNotFoundError, PermissionError):
            kind, data = "unavailable", None
        except Exception:  # noqa: BLE001 - isolate malformed files across codecs
            kind, data = "unparsed", None
        counts[row[2] if row[2] in SUPPORTED else "other"][kind] += 1
        if data:
            for k, v in data.items():
                groups[kind][k].append(v)
        if progress and not i % 2000:
            progress(i, len(seen))
    return {
        "unique": len(seen),
        "counts": dict(counts),
        "features": {
            kind: {
                k: {
                    "n": len(v),
                    "median": round(median(v), 4),
                    "mean": round(sum(v) / len(v), 4),
                }
                for k, v in data.items()
            }
            for kind, data in groups.items()
        },
    }


def rows(paths):
    for path in paths:
        with path.open() as fp:
            for line in fp:
                yield json.loads(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    Image.MAX_IMAGE_PIXELS = 24000000
    data = survey(rows(args.manifest), lambda *a: print(*a, flush=True))
    args.out.write_text(json.dumps(data, indent=2, sort_keys=True))
