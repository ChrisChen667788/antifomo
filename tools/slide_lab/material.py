"""Optional aggregate layer and surface priors for native editable PPTX symbols.

PSD visibility is per-record; it does not resolve group masks, occlusion or
compositing. Metallic/roughness maps are sampled in texture space, not on a
projected mesh. No layer names, images, meshes or paths leave the scanner.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import stat
import struct
from collections import Counter
from pathlib import Path
from statistics import median

from PIL import Image

from .assets import _INVALID, _at
from .catalog import digest, files, save

_DEFAULT = (0.42, 0.43)


def _guard(condition):
    if not condition:
        raise ValueError("invalid material")


def _psd(f, size):
    magic, version, channels, h, w, depth, _mode = struct.unpack(
        ">4sH6xHIIHH", f.read(26)
    )
    _guard(
        magic == b"8BPS"
        and version == 1
        and 0 < channels <= 56
        and 0 < min(h, w) <= max(h, w) <= 30000
        and depth in (8, 16)
    )

    def u32():
        return struct.unpack(">I", f.read(4))[0]

    for _ in range(2):  # color data and image resources
        _guard(f.seek(u32(), 1) <= size)
    section = u32()
    section_end = f.tell() + section
    _guard(section >= 6 and section_end <= size)
    length = u32()
    end = f.tell() + length
    _guard(length >= 2 and end <= section_end)
    total = abs(struct.unpack(">h", f.read(2))[0])
    _guard(0 < total <= 2048)
    pixels = 0
    opacity = []
    overlays = 0
    for _ in range(total):
        _guard(f.tell() + 18 <= end)
        top, left, bottom, right, n = struct.unpack(">iiiiH", f.read(18))
        _guard(0 <= n <= 56 and f.tell() + n * 6 + 16 <= end)
        for _ in range(n):
            _, length = struct.unpack(">hI", f.read(6))
            pixels += length
        signature, blend, alpha, _clip, flags, _unused = struct.unpack(
            ">4s4s4B", f.read(12)
        )
        _guard(signature == b"8BIM")
        _guard(f.seek(u32(), 1) <= end)
        if flags & 2 or not n or not alpha or blend == b"pass" or flags & 16:
            continue
        if min(bottom, h) <= max(top, 0) or min(right, w) <= max(left, 0):
            continue
        opacity.append(alpha / 255)
        overlays += int(blend != b"norm")
    _guard(f.tell() + pixels <= end and opacity)
    return {
        "layers": len(opacity),
        "opacity": sum(opacity) / len(opacity),
        "blend": overlays / len(opacity),
    }


def _map(f, doc, index, base, length):
    texture = _at(doc["textures"], index)
    image = _at(doc["images"], texture["source"])
    _guard("uri" not in image)
    view = _at(doc["bufferViews"], image["bufferView"])
    start, n = view.get("byteOffset", 0), view["byteLength"]
    _guard(
        view.get("buffer") == 0
        and type(start) is int
        and type(n) is int
        and 0 < n <= 8 * 1024**2
        and 0 <= start <= length - n
    )
    fmt = {"image/jpeg": "JPEG", "image/png": "PNG"}[image["mimeType"]]
    f.seek(base + start)
    with Image.open(io.BytesIO(f.read(n)), formats=(fmt,)) as im:
        _guard(
            im.width * im.height <= 16_777_216
            and max(im.size) <= 16384
            and not getattr(im, "is_animated", False)
        )
        # glTF PBR channels are linear, green = roughness, blue = metallic.
        hist = im.convert("RGB").histogram()

        def mean(i):
            return sum(j * count for j, count in enumerate(hist[i : i + 256])) / (
                im.width * im.height * 255
            )

        return mean(256), mean(512)


def _unit(v):
    return type(v) in (int, float) and 0 <= v <= 1 and math.isfinite(v)


def _glb(f, size):
    magic, version, total, n, kind = struct.unpack("<4sIII4s", f.read(20))
    _guard(
        magic == b"glTF"
        and version == 2
        and total == size
        and kind == b"JSON"
        and 0 < n <= 1024**2
        and n % 4 == 0
    )
    doc = json.loads(f.read(n).decode("utf8"))
    length, kind = struct.unpack("<I4s", f.read(8))
    base = f.tell()
    buffer = _at(doc["buffers"], 0)
    _guard(
        kind == b"BIN\x00"
        and length > 0
        and base + length <= size
        and "uri" not in buffer
    )
    usable = buffer.get("byteLength")
    _guard(type(usable) is int and 0 < usable <= length)
    surfaces = []
    cache = {}
    ids = {
        p["material"]
        for mesh in doc["meshes"]
        for p in mesh["primitives"]
        if "material" in p
    }
    _guard(0 < len(ids) <= 256)
    for i in ids:
        props = _at(doc["materials"], i).get("pbrMetallicRoughness", {})
        rough = props.get("roughnessFactor")
        metal = props.get("metallicFactor")
        if "metallicRoughnessTexture" in props:
            index = props["metallicRoughnessTexture"]["index"]
            _guard(type(index) is int and index >= 0)
            if index not in cache:
                _guard(len(cache) < 4)
                cache[index] = _map(f, doc, index, base, usable)
            rough, metal = (
                props.get("roughnessFactor", 1),
                props.get("metallicFactor", 1),
            )
            _guard(_unit(rough) and _unit(metal))
            rough *= cache[index][0]
            metal *= cache[index][1]
        elif rough is None or metal is None:
            continue  # absent constants do not teach a material style
        _guard(_unit(rough) and _unit(metal))
        surfaces.append((rough, metal))
    _guard(surfaces)
    return {
        "roughness": median([s[0] for s in surfaces]),
        "metallic": median([s[1] for s in surfaces]),
        "maps": len(cache),
    }


def _valid_summary(profile):
    if not isinstance(profile, dict) or profile.get("format") != "af-surface-1":
        return False
    if any(
        type(profile.get(k)) is not int or not 5 <= profile[k] <= 1_000_000
        for k in ("psd", "glb")
    ):
        return False
    return all(
        _unit(profile.get(k)) for k in ("opacity", "blend", "metallic", "roughness")
    )


def tones(profile) -> tuple[float, float]:
    """Map aggregate signals to bounded highlight and occlusion blend ratios."""
    if not _valid_summary(profile):
        return _DEFAULT
    # A stylistic approximation. It does not relight or sample the user's artwork.
    light = 0.34 + 0.16 * (1 - profile["roughness"]) + 0.06 * profile["metallic"]
    dark = (
        0.32
        + 0.1 * profile["opacity"]
        + 0.06 * profile["blend"]
        + 0.04 * profile["metallic"]
    )
    return round(light, 4), round(dark, 4)


def valid_material(profile) -> bool:
    """Only accept complete, aggregate-only, internally consistent profiles."""
    if not _valid_summary(profile) or set(profile) != {
        "format",
        "psd",
        "glb",
        "visible_layer_records",
        "texture_maps",
        "scan",
        "opacity",
        "blend",
        "roughness",
        "metallic",
        "highlight_mix",
        "shadow_mix",
    }:
        return False
    layers, textures = profile["visible_layer_records"], profile["texture_maps"]
    if (
        type(layers) is not int
        or type(textures) is not int
        or not profile["psd"] <= layers <= 2048 * profile["psd"]
        or not 0 <= textures <= 4 * profile["glb"]
    ):
        return False
    counts = profile["scan"]
    if (
        not isinstance(counts, dict)
        or set(counts)
        - {
            "encountered",
            "duplicates",
            "unreadable_or_unsupported",
            "unreadable_directories",
            "skipped_special",
            "unreadable",
        }
        or not all(type(n) is int and 0 <= n <= 100_000_000 for n in counts.values())
    ):
        return False
    total = (
        profile["psd"]
        + profile["glb"]
        + counts.get("duplicates", 0)
        + counts.get("unreadable_or_unsupported", 0)
    )
    return counts.get("encountered") == total and tones(profile) == (
        profile["highlight_mix"],
        profile["shadow_mix"],
    )


def learn(roots: list[Path], out: Path):
    out = Path(out)
    _guard(not out.is_symlink() and not (out / "material.json").exists())
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    counts = Counter()
    seen = set()
    psd, glb = [], []
    for path, st in files(roots, out, counts):
        ext = path.suffix.lower()
        if ext not in (".psd", ".glb"):
            continue
        counts["encountered"] += 1
        try:
            key = digest(path)
            if key in seen:
                counts["duplicates"] += 1
                continue
            with open(
                path,
                "rb",
                opener=lambda p, m: os.open(p, m | os.O_NOFOLLOW | os.O_NONBLOCK),
            ) as f:
                now = os.fstat(f.fileno())
                _guard(
                    stat.S_ISREG(now.st_mode)
                    and now.st_size == st.st_size
                    and (now.st_dev, now.st_ino, now.st_mtime_ns)
                    == (st.st_dev, st.st_ino, st.st_mtime_ns)
                )
                row = (_psd if ext == ".psd" else _glb)(f, st.st_size)
                _guard(os.fstat(f.fileno()).st_mtime_ns == st.st_mtime_ns)
            (psd if ext == ".psd" else glb).append(row)
            seen.add(key)
        except _INVALID:
            counts["unreadable_or_unsupported"] += 1
    profile = {
        "format": "af-surface-1",
        "psd": len(psd),
        "glb": len(glb),
        "visible_layer_records": sum(x["layers"] for x in psd),
        "texture_maps": sum(x["maps"] for x in glb),
        "scan": dict(counts),
    }
    for records, keys in [
        (psd, ("opacity", "blend")),
        (glb, ("roughness", "metallic")),
    ]:
        for key in keys:
            profile[key] = (
                round(median([v[key] for v in records]), 5)
                if len(records) >= 5
                else None
            )
    profile["highlight_mix"], profile["shadow_mix"] = tones(profile)
    save(out / "material.json", profile)
    return profile


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(learn(args.root, args.out)))
