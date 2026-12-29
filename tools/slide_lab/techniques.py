"""Mine structural PowerPoint conventions without extracting text, macros or media.

Read only declared visible slide parts. Part-directory signatures are for approximate
structural deduplication, not for security, authentication or verifying a backup.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import stat
import struct
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from lxml import etree as xml

from .catalog import save
from .pages import _A, _C, _P, _R, _REL, _number

_KINDS = ("global", "grid", "diagram", "data", "hero")
_MIB = 1 << 20
_ROOT = _P + "cSld/" + _P + "spTree"
_PH = _P + "ph"
_OBJECTS = {_P + k for k in ("sp", "pic", "cxnSp", "graphicFrame", "grpSp")}
_EXT = {"pptx", "ppsx", "potx"}
_STRUCTURE = re.compile(
    r"ppt/(?:presentation\.xml|_rels/presentation\.xml\.rels|(?:slideMasters|slideLayouts|slides|theme|charts|diagrams)/[^/]+\.xml)$"
)
_PARTS = {
    "masters": re.compile(r"ppt/slideMasters/slideMaster[0-9]+\.xml"),
    "layouts": re.compile(r"ppt/slideLayouts/slideLayout[0-9]+\.xml"),
    "themes": re.compile(r"ppt/theme/theme[0-9]+\.xml"),
}
_FLAGS = {
    _A + "custGeom": "custom_geometry",
    _A + "gradFill": "gradient",
    _A + "outerShdw": "shadow",
    _A + "innerShdw": "shadow",
    _A + "glow": "glow",
    _A + "scene3d": "lighting",
    _A + "sp3d": "extrusion",
    _A + "alpha": "alpha",
    _A + "schemeClr": "theme_color",
    _A + "srcRect": "crop",
    _A + "lnSpc": "line_spacing",
    _A + "br": "soft_break",
    _A + "buChar": "bullet",
    _A + "buAutoNum": "auto_number",
    _A + "tbl": "table",
    _A + "fld": "field",
    _A + "normAutofit": "shrink",
    _A + "spAutoFit": "grow",
    _C + "chart": "chart",
    _A + "stCxn": "anchored",
    _A + "endCxn": "anchored",
    _A + "headEnd": "arrow",
    _A + "tailEnd": "arrow",
    "{http://schemas.openxmlformats.org/drawingml/2006/diagram}relIds": "smartart",
    "{http://schemas.openxmlformats.org/drawingml/2006/chartDrawing}userShapes": "chart_annotations",
    "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip": "svg",
}
_PEER = {_P + "transition": "transition", _P + "timing": "timing"}
_TRUE = {"true", "1", "on"}
# Geometric size scales linearly with slide width. Keep recommendations bounded.
# Fallbacks are design priors, not observations, and support is separately reported.
_BOUNDS = {
    "margin_pt": (30, 64, 40),
    "gutter_pt": (12, 36, 20),
    "title_pt": (26, 36, 30),
    "body_pt": (15, 20, 17),
    "title_ratio": (1.45, 2.2, 1.75),
    "line_space": (1.0, 1.38, 1.15),
    "anchor_share": (0, 1, 0.5),
    "whitespace": (0, 1, 0.55),
}
_MIN_DECKS = 8


def _require(condition):
    if not condition:
        raise ValueError("unsupported geometry or package")


def _xml_reader(archive):
    left = 192 * _MIB
    parser = xml.XMLParser(
        load_dtd=False,
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        remove_comments=True,
        recover=False,
    )

    def load(name, tag):
        nonlocal left
        # Large vector paths can dwarf ordinary slides. Keep manifest limits low.
        limit = (48 if tag == _P + "sld" else 8) * _MIB
        info = archive.getinfo(name)
        _require(
            info.compress_type in {ZIP_STORED, ZIP_DEFLATED} and not info.flag_bits & 1
        )
        _require(
            0 < info.file_size <= min(left, limit)
            and 0 < info.compress_size <= limit + _MIB
        )
        _require(info.file_size <= max(100000, info.compress_size * 300))
        left -= info.file_size
        data = archive.read(info)
        _require(len(data) == info.file_size)
        root = xml.fromstring(data, parser=parser)
        _require(root.tag == tag and not root.getroottree().docinfo.doctype)
        return root

    return load


def _bounds(obj, transform, is_group):
    a = obj.find(_P + ("grpSpPr" if is_group else "spPr"))
    t = a.find(_A + "xfrm") if a is not None else obj.find(_P + "xfrm")
    if t is None:
        return None
    # Do not approximate rotated/flipped geometry as aligned tracks.
    if _number(t, "rot") % 21600000 or (
        is_group and any(t.get(k, "").lower() in _TRUE for k in ("flipH", "flipV"))
    ):
        return None
    x, y, sx, sy = transform
    pos = t.find(_A + "off")
    ext = t.find(_A + "ext")
    x += sx * _number(pos, "x")
    y += sy * _number(pos, "y")
    w = sx * _number(ext, "cx")
    h = sy * _number(ext, "cy")
    if w <= 0 or h <= 0:
        return None
    if is_group:
        start, end = t.find(_A + "chOff"), t.find(_A + "chExt")
        cw, ch = _number(end, "cx"), _number(end, "cy")
        if min(cw, ch) <= 0:
            return None
        dx, dy = w / cw, h / ch
        return x - dx * _number(start, "x"), y - dy * _number(start, "y"), dx, dy
    return x, y, x + w, y + h


def _shapes(tree, transform, flags, depth=0):
    _require(depth <= 12)
    for obj in tree:
        if obj.tag not in _OBJECTS:
            continue
        props = obj[0] if len(obj) else None
        meta = props.find(_P + "cNvPr") if props is not None else None
        if meta is not None and meta.get("hidden", "").lower() in _TRUE:
            continue
        group = obj.tag == _P + "grpSp"
        b = _bounds(obj, transform, group) if transform is not None else None
        if group:
            flags.add("group")
            if depth:
                flags.add("nested_groups")
            yield from _shapes(obj, b, flags, depth + 1)
            continue
        ph = props.find(_P + "nvPr/" + _PH) if props is not None else None
        if ph is not None:
            flags.add("placeholder")
        role = ph.get("type", "") if ph is not None else ""
        if role in {"dt", "sldNum", "ftr", "hdr"}:
            continue
        yield obj, b, role


def _tracks(boxes):
    """Detect neighboring peers, avoiding all-pairs work on complex drawings."""
    if not 2 <= len(boxes) <= 200:
        return None, None, 0
    aligned = set()
    for axis in range(4):
        indices = sorted(range(len(boxes)), key=lambda i: boxes[i][axis])
        for a, b in itertools.pairwise(indices):
            if abs(boxes[a][axis] - boxes[b][axis]) <= 0.004:
                aligned.update([a, b])
    gaps = []
    columns = set()
    for i, (x, y, r, b) in enumerate(boxes):
        nearby = []
        for j, (x2, y2, r2, b2) in enumerate(boxes):
            gap = x2 - r
            if (
                0.006 <= gap <= 0.1
                and min(b, b2) - max(y, y2) >= 0.6 * min(b - y, b2 - y)
                and min(r - x, r2 - x2) > 0.075
            ):
                nearby.append((gap, j))
        if nearby:
            gap, j = min(nearby)
            gaps.append(gap)
            if abs((boxes[j][2] - boxes[j][0]) - (r - x)) < 0.018:
                columns.update([i, j])
    return len(aligned) / len(boxes), median(gaps) * 960 if gaps else None, len(columns)


def _letter_metrics(obj, scale):
    sizes = Counter()
    count = 0
    for para in obj.iter(_A + "p"):
        default = _number(para.find(_A + "pPr/" + _A + "defRPr"), "sz")
        for run in para.iterchildren(_A + "r"):
            n = len(run.findtext(_A + "t", "").strip())
            count += n
            sz = _number(run.find(_A + "rPr"), "sz", default) * scale / 100
            if n and 5 <= sz <= 100:
                sizes[round(sz, 1)] += n
    return count, sizes.most_common(1)[0][0] if sizes else None


def _page(node, width, height):
    flags = {v for k, v in _PEER.items() if node.find(k) is not None}
    tree = node.find(_ROOT)
    _require(tree is not None)
    grid = [0] * 36
    boxes = []
    typo = []
    leading = []
    hero = False
    for i, (obj, rect, role) in enumerate(
        _shapes(tree, (0, 0, 1 / width, 1 / height), flags)
    ):
        _require(i < 5000)
        if obj.tag == _P + "cxnSp":
            flags.add("connector")
        picture = obj.tag == _P + "pic"
        if picture:
            flags.add("picture")
        for item in obj.iter(*_FLAGS):
            name = _FLAGS[item.tag]
            if name == "alpha" and _number(item, "val", 100000) >= 100000:
                continue
            if name == "crop" and not any(
                _number(item, k) for k in ("t", "r", "b", "l")
            ):
                continue
            if name == "arrow" and item.get("type", "none") == "none":
                continue
            if name == "line_spacing":
                pct = _number(item.find(_A + "spcPct"), "val")
                if 50000 <= pct <= 250000:
                    leading.append(pct / 1e5)
            flags.add(name)
        if not rect:
            continue
        x, y, r, b = rect
        x, y, r, b = max(x, 0), max(y, 0), min(r, 1), min(b, 1)
        if r <= x or b <= y:
            continue
        area = (r - x) * (b - y)
        if picture and area > 0.35:
            hero = True
        text, size = (
            _letter_metrics(obj, 960 * 12700 / width)
            if obj.tag == _P + "sp"
            else (0, None)
        )
        content = text >= 2 or picture or obj.tag == _P + "graphicFrame"
        if text >= 2 and size:
            typo.append((role, y, size, text))
        if not content or area > 0.9:
            continue
        start, end = round(64 * x), round(64 * r)
        band = (1 << end) - (1 << start)
        for j in range(round(y * 36), round(b * 36)):
            grid[j] |= band
        if min(r - x, b - y) > 0.015:
            boxes.append((x, y, r, b))
    parts = {}
    if boxes:
        parts["whitespace"] = 1 - sum(m.bit_count() for m in grid) / 2304
        parts["margin_pt"] = 960 * min(min(x, 1 - r) for x, _, r, _ in boxes)
    share, gap, cols = _tracks(boxes)
    if share is not None:
        parts["anchor_share"] = share
    if gap is not None:
        parts["gutter_pt"] = gap
    if cols >= 2:
        flags.add("matched_columns")
    if leading:
        parts["line_space"] = median(leading)
    titles = [
        i
        for i, (role, y, _, n) in enumerate(typo)
        if role in {"title", "ctrTitle"} or y < 0.21 and n <= 80
    ]
    top = max(
        titles,
        key=lambda i: (typo[i][0] in {"title", "ctrTitle"}, typo[i][2]),
        default=-1,
    )
    body = [s for i, (_, _, s, n) in enumerate(typo) if i != top and n >= 8 and s <= 36]
    if body:
        parts["body_pt"] = median(body)
    if top != -1 and typo[top][2] >= 16:
        parts["title_pt"] = typo[top][2]
        if body:
            parts["title_ratio"] = typo[top][2] / parts["body_pt"]
    if flags & {"table", "chart"}:
        kind = "data"
    elif flags & {"smartart", "anchored", "arrow"}:
        kind = "diagram"
    elif hero:
        kind = "hero"
    elif cols >= 2:
        kind = "grid"
    else:
        kind = None
    return flags, parts, kind


def _deck(z, entries):
    read = _xml_reader(z)
    doc = read("ppt/presentation.xml", _P + "presentation")
    relations = read("ppt/_rels/presentation.xml.rels", _REL + "Relationships")
    ids = {}
    for rel in relations:
        if rel.get("Type") != _R + "/slide":
            continue
        rid = rel.get("Id")
        target = rel.get("Target", "")
        _require(
            rid
            and rid not in ids
            and rel.tag == _REL + "Relationship"
            and rel.get("TargetMode", "Internal") == "Internal"
        )
        _require(re.fullmatch(r"(?:/ppt/|\./)?slides/[A-Za-z0-9_-]{1,96}\.xml", target))
        ids[rid] = (
            target[1:] if target.startswith("/") else "ppt/" + target.removeprefix("./")
        )
    size = doc.find(_P + "sldSz")
    width, height = _number(size, "cx"), _number(size, "cy")
    _require(1 <= width <= 100000000 and 1 <= height <= 100000000)
    slides = doc.findall(_P + "sldIdLst/" + _P + "sldId")
    _require(1 <= len(slides) <= 2048)
    seen = set()
    flags = Counter()
    kinds = Counter()
    stats = defaultdict(lambda: defaultdict(list))
    hidden = 0
    for slide in slides:
        name = ids[slide.get("{" + _R + "}id")]
        _require(name not in seen)
        seen.add(name)
        node = read(name, _P + "sld")
        if node.get("show", "1").lower() in {"0", "off", "false"}:
            hidden += 1
            continue
        events, parts, kind = _page(node, width, height)
        flags.update(events)
        for group in ("global", kind):
            if not group:
                continue
            kinds[group] += 1
            for key, v in parts.items():
                stats[group][key].append(v)
    _require(kinds["global"] > 0)
    measures = {
        g: {k: round(median(vals), 5) for k, vals in fields.items()}
        for g, fields in stats.items()
    }
    masters = {
        k: sum(bool(pattern.fullmatch(n)) for n in entries)
        for k, pattern in _PARTS.items()
    }
    return {
        "flags": dict(flags),
        "kinds": dict(kinds),
        "medians": measures,
        "parts": masters,
        "hidden": hidden,
    }


def inspect(path, size, seen):
    if not 22 <= size <= 2**32 - 1:
        return "size", None
    if (
        path.suffix.lower().removeprefix(".") not in _EXT
        or not path.is_absolute()
        or path.is_symlink()
        or path.resolve() != path
    ):
        return "path", None
    with open(
        path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)
    ) as stream:
        meta = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(meta.st_mode)
            or meta.st_size != size
            or getattr(meta, "st_flags", 0) & 0x40000000
        ):
            return "changed", None
        stream.seek(max(0, size - 65557))
        tail = stream.read()
        pos = tail.rfind(b"PK\x05\x06")
        _require(pos >= 0 and pos + 22 <= len(tail))
        count, cd = struct.unpack_from("<HI", tail, pos + 10)
        _require(
            count <= 20000
            and cd <= 6 * _MIB
            and tail[max(0, pos - 20) : pos - 16] != b"PK\x06\x07"
        )
        with ZipFile(stream) as z:
            names = set(z.namelist())
            _require(len(names) == len(z.infolist()) <= 20000)
            # Collapse matching drawings without reading private media. This groups
            # packages differing only in previews, notes or image bytes.
            digest = hashlib.sha256()
            for n in sorted(names):
                if _STRUCTURE.fullmatch(n):
                    entry = z.getinfo(n)
                    digest.update(
                        n.encode()
                        + b"\0"
                        + struct.pack("<IQ", entry.CRC, entry.file_size)
                    )
            sig = digest.digest()
            if sig in seen:
                return "duplicate_structure", None
            row = _deck(z, names)
        after = os.fstat(stream.fileno())
        if (meta.st_size, meta.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            return "changed", None
        seen.add(sig)
        return "accepted", row


def read_line(line, seen):
    try:
        raw, size, ext = json.loads(line)
        p = Path(raw)
        _require(type(size) is int and ext in _EXT and p.suffix.lower() == "." + ext)
        return inspect(p, size, seen)
    except (
        TypeError,
        OSError,
        ValueError,
        KeyError,
        EOFError,
        BadZipFile,
        RuntimeError,
        LookupError,
        struct.error,
        zlib.error,
        OverflowError,
        xml.XMLSyntaxError,
    ):
        return "unreadable_or_unsupported", None


def _worker(line):
    seen = set()
    state, data = read_line(line, seen)
    return state, next(iter(seen), None), data


def mine(lines, jobs=1, callback=None, seen=None):
    from concurrent.futures import ProcessPoolExecutor

    if seen is None:
        seen = set()
    _require(1 <= jobs <= 8)
    counts = Counter()
    rows = []

    def collect(stream):
        for i, (status, key, data) in enumerate(stream, 1):
            if status == "accepted":
                if key in seen:
                    status = "duplicate_structure"
                else:
                    seen.add(key)
                    rows.append(data)
            counts[status] += 1
            if callback is not None and i % 100 == 0:
                callback(rows, counts)

    if jobs == 1:
        collect(map(_worker, lines))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as executor:
            for start in range(0, len(lines), 500):
                collect(executor.map(_worker, lines[start : start + 500], chunksize=2))
    return rows, counts


def _replication(cohort, group, key):
    """Cross-fit five disjoint deck blocks against the untrained style prior."""
    low, high, prior = _BOUNDS[key]
    train = [[] for _ in range(5)]
    for i, row in enumerate(cohort):
        fields = row["medians"].get(group, {})
        if key in fields:
            train[i * 5 // len(cohort)].append(fields[key])
    if min(map(len, train)) < _MIN_DECKS:
        return None
    observed = []
    default = []
    for i, test in enumerate(train):
        fit = median(v for j, block in enumerate(train) if j != i for v in block)
        prediction = min(high, max(low, fit))
        observed.extend(abs(prediction - v) for v in test)
        default.extend(abs(prior - v) for v in test)
    return {
        "decks": len(observed),
        "median_fit_mae": round(sum(observed) / len(observed), 5),
        "prior_mae": round(sum(default) / len(default), 5),
    }


def summarize(rows, counts):
    """Equal weight per presentation, then clip to practical design ranges."""
    flags = Counter()
    parts = Counter()
    for row in rows:
        flags.update(row["flags"])
        parts.update(row["parts"])
    groups = {}
    sources = {}
    for name in _KINDS:
        cohort = [row for row in rows if row["kinds"].get(name)]
        g = {"decks": len(cohort), "pages": sum(row["kinds"][name] for row in cohort)}
        source = {}
        for key, (low, high, default) in _BOUNDS.items():
            values = sorted(
                row["medians"][name][key]
                for row in cohort
                if key in row["medians"].get(name, {})
            )
            n = len(values)
            stats = {"support": n, "fallback": n < _MIN_DECKS}
            if n >= _MIN_DECKS:
                m = median(values)
                stats.update(
                    q25=round(values[(n - 1) // 4], 4),
                    median=round(m, 4),
                    q75=round(values[3 * (n - 1) // 4], 4),
                )
                g[key] = round(max(low, min(high, m)), 3)
            else:
                g[key] = default
            if audit := _replication(cohort, name, key):
                stats["five_fold"] = audit
            source[key] = stats
        groups[name] = g
        sources[name] = source
    profile = {
        "format": "af-technique-1",
        "decks": len(rows),
        "pages": groups["global"]["pages"],
        "groups": groups,
    }
    report = {
        "format": "af-technique-report-1",
        "inputs": sum(counts.values()),
        "counts": dict(sorted(counts.items())),
        "pages": profile["pages"],
        "hidden_pages_excluded": sum(row["hidden"] for row in rows),
        "package_parts": dict(sorted(parts.items())),
        "pages_with": dict(sorted(flags.items())),
        "metrics": sources,
        "minimum_support": _MIN_DECKS,
        "bounds_and_defaults": _BOUNDS,
        "method": [
            "Conventions, not aesthetic ratings. Median of per-deck medians, normalized to 960 pt wide, then clipped. Fewer than eight decks use priors.",
            "Five-fold blocks follow deck input order per group. Mean absolute errors against observed deck geometry compare bounded median fits with fixed priors. Related templates may span folds. This is not a test of beauty, preference or improved output.",
            "One count per feature per declared visible slide, regardless of repetitions. Parts count package definitions, not usage.",
            "Approximate duplicate based on structural XML names, CRC and byte sizes. Media and notes not compared. Same drawings with different pictures may be merged.",
            "Global includes all visible slides. Other groups mutually exclusive in order of data, diagram, hero image, matched columns. Unclassified pages contribute only to global.",
            "Geometry uses explicit, unrotated slide shapes, including group transforms. No inherited master geometry, text styles or rendering.",
            "Title/body and alignment are heuristics. Whitespace is 64x36 grid area outside content boxes, excluding near-full-canvas images and shapes. It does not measure visual contrast.",
            "Margin is the smaller horizontal inset. Gutter is between side-by-side peers. Line spacing covers explicit relative spacing only. Anchor share measures repeated box edges.",
        ],
    }
    return profile, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inventory",
        action="append",
        required=True,
        type=Path,
        help="Private JSONL of [absolute_path, byte_count, extension_without_dot]",
    )
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
    args = parser.parse_args(argv)
    if args.out.exists() or args.out.is_symlink():
        parser.error("select a new output directory")
    seen = set()
    records = []
    counts = Counter()
    for path in args.inventory:
        if path.is_symlink() or not path.is_file():
            parser.error("invalid inventory")
        with path.open(encoding="utf-8") as f:
            rows, c = mine(f.readlines(), jobs=args.jobs, seen=seen)
            counts.update(c)
            records.extend(rows)
    profile, report = summarize(records, counts)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    save(args.out / "profile.json", profile)
    save(args.out / "report.json", report)


if __name__ == "__main__":
    main()
