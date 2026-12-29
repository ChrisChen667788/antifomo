"""Bounded offline presentation structure audit. Never run embedded content.

For older binary decks, only CFB v3 and standard Active Presentation records
are supported. Follow the latest edit's references, never scan stale revisions
as active slides. Ignore embedded images, speaker notes and VBA streams.
"""

from __future__ import annotations

import json
import os
import stat
import struct
import zipfile
import zlib
from collections import Counter
from pathlib import Path

from lxml import etree as xml

from .catalog import save
from .inventory import zip_members
from .techniques import _deck, _xml_reader

_OLE = {"ppt", "pot", "pps"}
_MACRO = {"pptm", "potm", "ppsm"}
_OPEN = {"odp", "otp"}
_MIB = 1024 * 1024
_END = 0xFFFFFFFE


def _guard(condition):
    if not condition:
        raise ValueError("unsupported or incomplete presentation structure")


def _u32(buf, offset):
    return struct.unpack_from("<I", buf, offset)[0]


def _streams(f, size):
    """Read only the directory, allocation tables and selected stream sectors."""
    header = f.read(512)
    _guard(size % 512 == 0 and header[:8] == bytes.fromhex("d0cf11e0a1b11ae1"))
    _guard(
        struct.unpack_from("<4H", header, 26) == (3, 0xFFFE, 9, 6)
        and _u32(header, 56) == 4096
    )
    sectors = size // 512 - 1

    def sector(i):
        _guard(0 <= i < sectors)
        f.seek((i + 1) * 512)
        data = f.read(512)
        _guard(len(data) == 512)
        return data

    nfat = _u32(header, 44)
    nmore = _u32(header, 72)
    _guard(0 < nfat <= 2048 and nmore <= 16)
    tables = list(struct.unpack_from("<109I", header, 76))
    next_id = _u32(header, 68)
    seen = set()
    for _ in range(nmore):
        _guard(next_id not in seen)
        seen.add(next_id)
        ids = struct.unpack("<128I", sector(next_id))
        tables.extend(ids[:-1])
        next_id = ids[-1]
    tables = tables[:nfat]
    _guard(len(set(tables)) == nfat)
    fat = b"".join(sector(i) for i in tables)

    def chain(start, limit, table=fat, read=sector, *, bounded_directory=False):
        out = bytearray()
        visited = set()
        while start != _END:
            _guard(start not in visited and len(out) < limit)
            visited.add(start)
            out.extend(read(start))
            start = _u32(table, 4 * start)
        _guard(limit <= len(out) or bounded_directory)
        return bytes(out[:limit])

    directory = chain(_u32(header, 48), _MIB, bounded_directory=True)
    wanted = {"Root Entry": 5, "PowerPoint Document": 2, "Current User": 2}
    items = {}
    for at in range(0, len(directory), 128):
        n = struct.unpack_from("<H", directory, at + 64)[0]
        if n < 4 or n > 64:
            continue
        name = directory[at : at + n - 2].decode("utf-16le", errors="replace")
        if name in wanted:
            _guard(name not in items and directory[at + 66] == wanted[name])
            items[name] = _u32(directory, at + 116), _u32(directory, at + 120)
    root, root_len = items["Root Entry"]
    mini_fat = b""
    root_sectors = []
    if any(items[name][1] < 4096 for name in ("Current User", "PowerPoint Document")):
        _guard(0 < root_len <= 16 * _MIB and 1 <= _u32(header, 64) <= 2048)
        mini_fat = chain(_u32(header, 60), _u32(header, 64) * 512)
        current = root
        visited = set()
        while current != _END:
            _guard(
                current not in visited
                and 0 <= current < sectors
                and len(root_sectors) * 512 < root_len
            )
            visited.add(current)
            root_sectors.append(current)
            current = _u32(fat, 4 * current)
        _guard(len(root_sectors) * 512 >= root_len)

    def small(i):
        _guard((i + 1) * 64 <= root_len)
        j, k = divmod(i, 8)
        return sector(root_sectors[j])[k * 64 : (k + 1) * 64]

    def stream(name, cap):
        start, n = items[name]
        _guard(0 < n <= cap)
        return chain(start, n) if n >= 4096 else chain(start, n, mini_fat, small)

    return stream("Current User", 4096), stream("PowerPoint Document", 64 * _MIB)


def _record(data, start, expected=None):
    version, kind, n = struct.unpack_from("<HHI", data, start)
    _guard(start + 8 + n <= len(data) and (expected is None or kind == expected))
    return kind, version >> 4, memoryview(data)[start + 8 : start + 8 + n]


def _records(data, budget):
    at = 0
    while at < len(data):
        budget[0] -= 1
        _guard(budget[0] >= 0)
        kind, instance, body = _record(data, at)
        yield kind, instance, body
        at += len(body) + 8


def _references(current, doc):
    _, _, cu = _record(current, 0, 4086)
    _guard(_u32(cu, 4) == 0xE391C05F)
    offset = _u32(cu, 8)
    # Newer edit tables override older offsets. A deck can keep references
    # from earlier edits without displaying the obsolete version of a slide.
    refs = {}
    edits = set()
    entries_left = 65535
    while offset:
        _guard(len(edits) < 128 and offset not in edits)
        edits.add(offset)
        _, _, edit = _record(doc, offset, 4085)
        _guard(len(edit) == 28)
        if len(edits) == 1:
            root = _u32(edit, 16)
        _, _, table = _record(doc, _u32(edit, 12), 6002)
        at = 0
        while at < len(table):
            entry = _u32(table, at)
            start = entry & 0xFFFFF
            count = entry >> 20
            at += 4
            _guard(0 < count <= entries_left and at + 4 * count <= len(table))
            entries_left -= count
            for obj in range(start, start + count):
                refs.setdefault(obj, _u32(table, at))
                at += 4
        offset = _u32(edit, 8)
    _guard(bool(edits))
    return refs[root], refs


def _drawing(data, stats, budget, depth=0):
    _guard(depth <= 32)
    for kind, instance, body in _records(data, budget):
        if kind in {0xF002, 0xF003, 0xF004}:
            _drawing(body, stats, budget, depth + 1)
        elif kind == 0xF00A:
            flags = _u32(body, 4)
            if flags & 12:
                continue
            if flags & 1:
                stats["groups"] += 1
                continue
            stats["shapes"] += 1
            if instance == 75:
                stats["picture_frames"] += 1
            elif instance == 202:
                stats["text_boxes"] += 1
            elif instance == 20:
                stats["lines"] += 1
            elif flags & 256:
                stats["connectors"] += 1


def _binary(current, doc):
    root, refs = _references(current, doc)
    _, _, deck = _record(doc, root, 1000)
    budget = [250000]
    slides = []
    stats = Counter()
    for kind, instance, body in _records(deck, budget):
        if kind == 1001:
            width, height = struct.unpack_from("<II", body)
            _guard(0 < width <= 1000000 and 0 < height <= 1000000)
            stats["wide_decks" if width / height >= 1.6 else "standard_decks"] += 1
        if kind == 4080 and instance == 0:
            for rec, _, child in _records(body, budget):
                if rec == 1011:
                    slides.append(refs[_u32(child, 0)])
    _guard(0 < len(slides) <= 2048 and len(set(slides)) == len(slides))
    layouts = set()
    masters = set()
    for offset in slides:
        _, _, slide = _record(doc, offset, 1006)
        page = Counter()
        for kind, _, body in _records(slide, budget):
            if kind == 1007:
                layouts.add(_u32(body, 0))
                masters.add(_u32(body, 12))
            if kind == 1036:
                _drawing(body, page, budget)
        # Object counts and frame ratios are not estimates of screen area.
        n = page["shapes"]
        if n <= 5:
            stats["pages_0_to_5_shapes"] += 1
        elif n <= 29:
            stats["pages_6_to_29_shapes"] += 1
        else:
            stats["pages_30_plus_shapes"] += 1
        if n and page["picture_frames"] * 2 >= n:
            stats["pages_picture_frames_at_least_half"] += 1
        if page["groups"] and (page["lines"] or page["connectors"]):
            stats["pages_group_and_line_or_connector"] += 1
        stats.update(page)
        for k in page:
            stats["pages_with_" + k] += 1
    stats.update(
        slides=len(slides), layout_types=len(layouts), masters_referenced=len(masters)
    )
    return stats


def _open_document(package):
    office = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    draw = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
    doc = _xml_reader(package)("content.xml", office + "document-content")
    pages = doc.findall(office + "body/" + office + "presentation/" + draw + "page")
    _guard(0 < len(pages) <= 2048)
    result = Counter(slides=len(pages))
    elements = {
        "g": "groups",
        "frame": "frames",
        "custom-shape": "custom_shapes",
        "connector": "connectors",
        "line": "lines",
        "rect": "rectangles",
        "image": "images",
        "text-box": "text_boxes",
    }
    for page in pages:
        pending = list(page)
        while pending:
            child = pending.pop()
            if not isinstance(child.tag, str) or not child.tag.startswith(draw):
                continue
            local = child.tag[len(draw) :]
            if local in elements:
                result[elements[local]] += 1
            if local in {"g", "frame"}:
                pending.extend(child)
    return result


def _package(f, ext):
    with zipfile.ZipFile(f) as archive:
        members = set(archive.namelist())
        _guard(len(members) == len(archive.filelist))
        if ext in _OPEN:
            return "odp", _open_document(archive)
        _guard(ext in _MACRO)
        row = _deck(archive, members)
        return "macro_ooxml", Counter(
            slides=row["kinds"]["global"], hidden=row["hidden"], **row["parts"]
        )


def _inspect(path, size, ext):
    path = Path(path)
    _guard(
        type(size) is int
        and 0 < size <= 128 * _MIB
        and path.suffix.lower() == "." + ext
    )
    _guard(path.is_absolute() and path.resolve() == path and not path.is_symlink())
    if ext not in _OLE:
        # Reuse the central-directory, ZIP64 and entry count limits.
        zip_members(path, size)
    with open(
        path,
        "rb",
        opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK),
    ) as stream:
        meta = os.fstat(stream.fileno())
        _guard(
            stat.S_ISREG(meta.st_mode)
            and meta.st_size == size
            and not getattr(meta, "st_flags", 0) & 0x40000000
        )
        if ext in _OLE:
            if size < 4096 or stream.read(8) != bytes.fromhex("d0cf11e0a1b11ae1"):
                return "not_cfb", None
            stream.seek(0)
            current, doc = _streams(stream, size)
            result = "ole", _binary(current, doc)
        else:
            result = _package(stream, ext)
        after = os.fstat(stream.fileno())
        _guard(meta.st_mtime_ns == after.st_mtime_ns and meta.st_size == after.st_size)
        return result


def audit(lines):
    """Return aggregate structural evidence, without paths, names or document text."""
    coverage = Counter()
    totals = {}
    profiles = {}
    seen = set()
    for line in lines:
        coverage["manifest_rows"] += 1
        try:
            _guard(len(line) <= 32768)
            data = json.loads(line)
            _guard(isinstance(data, list) and len(data) == 3)
            name, size, ext = data
            if ext not in (_OLE | _MACRO | _OPEN):
                coverage["unsupported_suffix"] += 1
                continue
            group, row = _inspect(name, size, ext)
            if row is None:
                coverage[group] += 1
                continue
            coverage["parsed"] += 1
            totals.setdefault(group, Counter()).update(row)
            # Coarse sensitivity check only. Distinct decks can have matching counts.
            key = group, tuple(sorted(row.items()))
            if key in seen:
                coverage["repeated_count_profile"] += 1
                continue
            seen.add(key)
            profiles.setdefault(group, Counter()).update(row)
        except (
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            LookupError,
            EOFError,
            struct.error,
            zipfile.BadZipFile,
            OverflowError,
            zlib.error,
            xml.XMLSyntaxError,
        ):
            coverage["unreadable_or_unsupported"] += 1
    return {
        "schema": "af-legacy-structure-v1",
        "coverage": coverage,
        "occurrences": totals,
        "count_profile_totals": profiles,
        "scope": [
            "CFB v3 only. Follow active slide references, including any hidden pages. Shape counts are drawing records, not rendered objects.",
            "Frame share and density use shape records, excluding group containers. Visibility and occupied area are not inferred.",
            "Matching aggregate record counts may conflate different designs. Profile totals are for sensitivity analysis only.",
            "Macro-enabled OOXML uses declared visible slides and XML parts only. OpenDocument uses content.xml. No linked files, VBA or scripts are run.",
            "All .key candidates skipped before opening. No inference of visual quality, usage rights or training eligibility.",
        ],
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if (
        args.manifest.is_symlink()
        or not args.manifest.is_file()
        or args.out.exists()
        or args.out.is_symlink()
    ):
        parser.error("select a regular private manifest and a new receipt path")
    with args.manifest.open(encoding="utf-8") as lines:
        result = audit(lines)
    save(args.out, result)
    print(json.dumps(result["coverage"]))


if __name__ == "__main__":
    main()
