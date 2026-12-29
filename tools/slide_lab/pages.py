"""Read only structural statistics from a bounded subset of local OOXML files.

The semantic labels are weak labels for layout learning, not annotations of
quality or user preference. No extracted text, file metadata, media or labels
from the input document are returned. No Office binary or XML links are opened.
"""

from __future__ import annotations

import os
import re
import stat
import struct
import zlib
from collections import Counter
from pathlib import Path
from statistics import median
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_MIB = 1 << 20
_SKIP = re.compile(
    r"^(?:单击此处.*|点击此处.*|(?:请)?(?:在此|在这里)?(?:添加|输入|插入|填写|替换)(?:您的|你的)?"
    r"(?:大|小|主|副)?(?:标题|内容|文本|正文|文字|说明)(?:文字|文本|内容)?|"
    r"(?:标题|正文|内容|文本)(?:文字|内容)?(?:[0-9一二三四五六]+)?|"
    r"click to (?:edit|add).*|(?:add |insert |enter |your )?(?:slide )?"
    r"(?:title|subtitle|text|content)(?: here)?|lorem ipsum.*|x{3,}|[-.。…\s]*)$",
    re.IGNORECASE,
)
_LABELS = (
    ("compare", r"对比|比较|差异|优劣|前后|(?:\bvs\b|\bcompar|\bbefore\b|\bversus\b)"),
    (
        "journey",
        r"步骤|阶段|流程|时间轴|路径|路线图|闭环|里程碑|实施计划|\b(?:steps?|timeline|workflow|journey|process|roadmap|milestones?)\b",
    ),
    (
        "layers",
        r"架构|组成|拓扑|分层|层级|组织结构|技术栈|\b(?:architecture|layers?|stack|topology|components?|hierarchy)\b",
    ),
    (
        "evidence",
        r"统计|趋势|指标|数据分析|评估|结果|成效|验证|证据|复验|核验|对账|\b(?:evidence|results?|metrics?|analysis|kpi|outcomes?|validation)\b",
    ),
    (
        "brief",
        r"简介|概述|总结|概览|要点|建议|摘要|\b(?:summary|overview|introduction|recommendations?)\b",
    ),
)
_RULES = [(tag, re.compile(pattern, re.IGNORECASE)) for tag, pattern in _LABELS]


def _check(ok):
    if not ok:
        raise ValueError


def _number(node, key, default=0):
    s = node.get(key, "") if node is not None else ""
    return int(s) if re.fullmatch(r"-?[0-9]{1,12}", s) else default


def _geometry(shape, parent, group=False):
    """Normalize shape coordinates to fractions of the slide, including groups."""
    props = shape.find(_P + ("grpSpPr" if group else "spPr"))
    xfrm = props.find(_A + "xfrm") if props is not None else shape.find(_P + "xfrm")
    if xfrm is None:
        return parent if group else None
    off = xfrm.find(_A + "off")
    ext = xfrm.find(_A + "ext")
    x, y, sx, sy = parent
    x += _number(off, "x") * sx
    y += _number(off, "y") * sy
    w = _number(ext, "cx") * sx
    h = _number(ext, "cy") * sy
    if group:
        base = xfrm.find(_A + "chOff")
        size = xfrm.find(_A + "chExt")
        cw, ch = _number(size, "cx"), _number(size, "cy")
        if not cw or not ch:
            return parent
        sx, sy = w / cw, h / ch
        return x - _number(base, "x") * sx, y - _number(base, "y") * sy, sx, sy
    return (x, y, x + w, y + h) if w > 0 and h > 0 else None


def _objects(tree, parent, depth=0):
    _check(depth <= 12)
    for el in tree:
        if el.tag not in (
            _P + "pic",
            _P + "sp",
            _P + "cxnSp",
            _P + "graphicFrame",
            _P + "grpSp",
        ):
            continue
        meta = el.find("*/" + _P + "cNvPr")
        if meta is not None and meta.get("hidden", "").lower() in {"1", "on", "true"}:
            continue
        if el.tag == _P + "grpSp":
            yield from _objects(el, _geometry(el, parent, True), depth + 1)
        else:
            ph = el.find("*/" + _P + "nvPr/" + _P + "ph")
            role = ph.get("type", "") if ph is not None else ""
            if role not in {"dt", "sldNum", "ftr", "hdr"}:
                yield el, role, _geometry(el, parent)


def _copy(shape, scale):
    text = []
    sizes = Counter()
    for para in shape.iter(_A + "p"):
        runs = para.findall(_A + "r")
        line = "".join(r.findtext(_A + "t", "") for r in runs).strip()
        if not line or _SKIP.fullmatch(line):
            continue
        text.append(line)
        default = _number(para.find(_A + "pPr/" + _A + "defRPr"), "sz")
        for run in runs:
            size = _number(run.find(_A + "rPr"), "sz", default) * scale / 100
            if 1 <= size <= 240:
                sizes[round(size, 2)] += len(run.findtext(_A + "t", ""))
    return " ".join(text), sizes.most_common(1)[0][0] if sizes else 0.0


def _color(value):
    if value and re.fullmatch("[0-9A-Fa-f]{6}", value):
        channels = [int(value[i : i + 2], 16) for i in (0, 2, 4)]
        if max(channels) - min(channels) >= 28 and max(channels) >= 60:
            return value.upper()
    return ""


def _kind(num, title, n, charts, links, explicit):
    if charts:
        return "evidence"
    for tag, pattern in _RULES:
        if pattern.search(title):
            return tag
    if n and (explicit or num == 1 and n <= 3):
        return "cover"
    if links >= 2 and n >= 3:
        return "journey"
    if 1 <= n <= 6:
        return "brief"
    return "other"


def _page(tree, num, width, height, theme):
    blocks = []
    shapes = pics = charts = links = 0
    grid = [0] * 54
    colors = Counter()
    margins = []
    objects = _objects(tree, (0.0, 0.0, 1 / width, 1 / height))
    for index, (el, role, box) in enumerate(objects):
        _check(index < 5000)
        content, pt = _copy(el, 960 * 12700 / width)
        if content:
            blocks.append((role, box, content, pt))
        if el.tag == _P + "pic":
            pics += 1
        elif el.tag == _P + "graphicFrame":
            charts += int(el.find(".//" + _C + "chart") is not None)
        else:
            shapes += 1
            links += int(el.tag == _P + "cxnSp")
        if not box:
            continue
        x, y, r, b = box
        x, y, r, b = max(0, x), max(0, y), min(1, r), min(1, b)
        if x >= r or y >= b or (r - x) * (b - y) > 0.90 and not content:
            continue
        # Grouped transparent outlines and empty placeholders do not occupy
        # their full bounding boxes. This is a grid estimate, not pixel OCR.
        fill = el.find(_P + "spPr/" + _A + "solidFill")
        if not content and el.tag == _P + "sp" and fill is None:
            continue
        if content or el.tag in (_P + "pic", _P + "graphicFrame"):
            margins.append(max(0, min(x, 1 - r)))
        for node in el.iter(_A + "srgbClr"):
            color = _color(node.get("val"))
            if color:
                colors[color] += 1
        left, right = round(x * 96), round(r * 96)
        strip = (1 << right) - (1 << left)
        for i in range(round(y * 54), round(b * 54)):
            grid[i] |= strip
    # Title placeholders first, then the largest upper text. Avoid treating
    # a large body statistic as an independently observed title.
    candidates = [
        i for i, (role, *_) in enumerate(blocks) if role in {"title", "ctrTitle"}
    ]
    if not candidates:
        candidates = [
            i for i, (_, box, _, _) in enumerate(blocks) if box and box[1] < 0.22
        ]
    title_idx = max(candidates, key=lambda i: blocks[i][3], default=-1)
    title = blocks[title_idx][2][:220] if title_idx >= 0 else ""
    title_pt = blocks[title_idx][3] if title_idx >= 0 else 0.0
    body = [s for i, (_, _, _, s) in enumerate(blocks) if i != title_idx and s]
    kind = _kind(
        num,
        title,
        len(blocks),
        charts,
        links,
        any(role == "ctrTitle" for role, *_ in blocks),
    )
    return {
        "page": num,
        "chars": sum(len(t) for _, _, t, _ in blocks),
        "blocks": len(blocks),
        "pictures": pics,
        "shapes": shapes,
        "charts": charts,
        "title_pt": float(title_pt),
        "body_pt": float(median(body)) if body else 0.0,
        "margin": round(min(margins, default=0.0), 4),
        "ink": round(sum(row.bit_count() for row in grid) / (96 * 54), 4),
        "accent": colors.most_common(1)[0][0] if colors else theme,
        "kind": kind,
    }


def _parse(z):
    names = set(z.namelist())
    _check(len(names) == len(z.infolist()) <= 16000)
    budget = 96 * _MIB

    def xml(name, tag):
        nonlocal budget
        entry = z.getinfo(name)
        _check(
            entry.compress_type in (ZIP_DEFLATED, ZIP_STORED)
            and not entry.flag_bits & 1
        )
        _check(
            0 < entry.file_size <= min(5 * _MIB, budget)
            and entry.compress_size <= 6 * _MIB
        )
        _check(entry.file_size <= max(100000, entry.compress_size * 300))
        budget -= entry.file_size
        data = z.read(entry)
        _check(len(data) == entry.file_size)
        root = fromstring(data, forbid_dtd=True)
        _check(root.tag == tag)
        return root

    pres = xml("ppt/presentation.xml", _P + "presentation")
    rels = xml("ppt/_rels/presentation.xml.rels", _REL + "Relationships")
    size = pres.find(_P + "sldSz")
    width, height = _number(size, "cx"), _number(size, "cy")
    _check(1 <= width <= 100000000 and 1 <= height <= 100000000)
    paths = {}
    for rel in rels:
        if rel.get("Type") != _R + "/slide":
            continue
        rid = rel.get("Id")
        target = rel.get("Target", "")
        _check(rel.tag == _REL + "Relationship" and rid and rid not in paths)
        _check(rel.get("TargetMode", "Internal") == "Internal")
        _check(re.fullmatch(r"(?:/ppt/)?slides/slide[0-9]{1,7}\.xml", target))
        paths[rid] = target[1:] if target.startswith("/") else "ppt/" + target
    theme = ""
    if "ppt/theme/theme1.xml" in names:
        theme_root = xml("ppt/theme/theme1.xml", _A + "theme")
        color = theme_root.find(".//" + _A + "accent1/" + _A + "srgbClr")
        if color is not None:
            theme = _color(color.get("val"))
    slides = pres.findall(_P + "sldIdLst/" + _P + "sldId")
    _check(0 < len(slides) <= 1024)
    seen = set()
    out = []
    for num, slide in enumerate(slides, 1):
        path = paths[slide.get("{" + _R + "}id")]
        _check(path not in seen)
        seen.add(path)
        node = xml(path, _P + "sld")
        if node.get("show", "1").lower() not in ("false", "0", "off"):
            tree = node.find(_P + "cSld/" + _P + "spTree")
            _check(tree is not None)
            out.append(_page(tree, num, width, height, theme))
    return out


def extract(path: Path) -> list[dict]:
    """One record per visible physical page. Malformed/unsupported input is rejected."""
    try:
        _check(path.suffix.lower() in (".pptx", ".potx") and not path.is_symlink())
        with open(
            path,
            "rb",
            opener=lambda p, f: os.open(
                p, f | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            ),
        ) as stream:
            info = os.fstat(stream.fileno())
            _check(stat.S_ISREG(info.st_mode) and 22 <= info.st_size <= 512 * _MIB)
            # Bound the central directory before ZipFile builds Python objects.
            stream.seek(max(0, info.st_size - 65557))
            tail = stream.read()
            pos = tail.rfind(b"PK\x05\x06")
            _check(pos >= 0 and pos + 22 <= len(tail))
            count, size = struct.unpack_from("<HI", tail, pos + 10)
            _check(
                count <= 16000
                and size <= 4 * _MIB
                and tail[max(0, pos - 20) : pos - 16] != b"PK\x06\x07"
            )
            with ZipFile(stream) as z:
                return _parse(z)
    except (
        OSError,
        ValueError,
        KeyError,
        EOFError,
        BadZipFile,
        RuntimeError,
        LookupError,
        ParseError,
        DefusedXmlException,
        struct.error,
        zlib.error,
        OverflowError,
    ):
        raise ValueError("invalid_slide_deck") from None
