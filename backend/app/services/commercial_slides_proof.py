"""Local office proofs of *newly exported* studio decks, never uploaded binaries.

Install LibreOffice Impress and Poppler (pdftoppm and pdftotext) on a POSIX
worker with the presentation fonts installed. Set AF_SLIDES_SOFFICE to an
absolute executable if soffice is not on PATH. Use a private, quota-limited
TMPDIR. The worker needs no network or account credentials. A private profile
per invocation keeps rendering separate from a user's running office session.

Scores are repeatable layout diagnostics, not measures of taste or correctness.
Density is the summed rendered word bounding-box fraction, capped at 100%.
Balance is the larger half's share of body edge pixels along the most
asymmetric of the two axes. Hierarchy is the requested title / median body
point size from the generated file (zero when undefined). Collisions count
pairs of materially overlapping rendered words, not overlapping decorations.
Only an approved layout delta may be applied by the caller.
"""

from __future__ import annotations

import base64
import math
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import numpy as np
from defusedxml.ElementTree import fromstring
from PIL import Image

from app.services import commercial_slides_pptx as office

_SLOT = threading.BoundedSemaphore(1)
_BUDGET = 65
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS = "{http://www.w3.org/1999/xhtml}"


class _Unavailable(Exception):
    pass


class _ImpressFailure(_Unavailable):
    """The PPTX conversion failed before Poppler was invoked."""


def _check(condition):
    if not condition:
        raise _Unavailable


@dataclass(frozen=True)
class _Tools:
    office: str
    bitmap: str
    words: str


def _tools():
    _check(os.name == "posix")
    binary = os.environ.get("AF_SLIDES_SOFFICE", "").strip()
    if not binary:
        binary = (
            shutil.which("soffice")
            or "/Applications/LibreOffice.app/Contents/MacOS/soffice"
        )
    tools = _Tools(
        binary, shutil.which("pdftoppm") or "", shutil.which("pdftotext") or ""
    )
    for path in (tools.office, tools.bitmap, tools.words):
        file = Path(path)
        _check(file.is_absolute() and file.is_file() and os.access(file, os.X_OK))
    return tools


def _run(args, root, deadline, *, output=subprocess.DEVNULL):
    """No shell, shared user profile, inherited secrets or unbounded child IO."""
    left = deadline - time.monotonic()
    _check(left > 0)
    env = {
        "PATH": os.defpath,
        "HOME": str(root),
        "TMPDIR": str(root),
        "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "LANG": "en_US.UTF-8",
        "SAL_USE_VCLPLUGIN": "svp",
    }
    with subprocess.Popen(
        args,
        cwd=root,
        env=env,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.DEVNULL,
    ) as child:
        try:
            _check(child.wait(timeout=min(35, left)) == 0)
        except subprocess.TimeoutExpired:
            # soffice can spawn helpers. Never address another office instance.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise _Unavailable from None


def _read(path, limit):
    _check(
        path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit
    )
    return path.read_bytes()


def _sizes(blob, page):
    """Read requested point sizes from the exact exported PPTX with role names."""
    root = fromstring(blob.read(f"ppt/slides/slide{page}.xml"))
    heading, body = [], []
    for shape in root.iter(_P + "sp"):
        info = shape.find(_P + "nvSpPr/" + _P + "cNvPr")
        name = info.get("name", "") if info is not None else ""
        if name not in {
            "af:title",
            "af:body",
            "af:item-copy",
            "af:item-label",
            "af:label-zh",
            "af:label-en",
            "af:item-tail",
        }:
            continue
        sizes = [int(r.get("sz")) / 100 for r in shape.iter(_A + "rPr") if r.get("sz")]
        if sizes:
            (heading if name == "af:title" else body).append(min(sizes))
    return min(heading, default=0), body


def _glyphs(text):
    return Counter(c for c in unicodedata.normalize("NFKC", text) if c.isalnum())


def _overlaps(rects):
    # Leading, kerning and CJK font ascenders can overlap a little at normal
    # line spacing. Require both substantial width and vertical overlap.
    active = []
    count = 0
    for x, y, r, b in sorted(rects, key=lambda p: p[1]):
        active = [old for old in active if old[3] > y]
        for xx, yy, rr, bb in active:
            if min(r, rr) - max(x, xx) > max(1.5, 0.22 * min(r - x, rr - xx)) and min(
                b, bb
            ) - y > 0.45 * min(b - y, bb - yy):
                count += 1
        active.append((x, y, r, b))
    return count


def _faint_words(pixels, rects, words, width, height):
    # Check actual local luminance ranges, so a word whose PDF text is still
    # extractable but whose glyphs blend into the page cannot get a clean bill.
    h, w = pixels.shape
    for (left, top, right, bottom), word in zip(rects, words, strict=True):
        if right - left < 24 or bottom - top < 10 or len((word.text or "").strip()) < 4:
            continue
        x = max(0, round(w * left / width))
        y = max(0, round(h * top / height))
        window = pixels[y : round(h * bottom / height), x : round(w * right / width)]
        if window.size > 64 and np.ptp(window) < 44:
            return True
    return False


def _pixels(raw, rects, words, width, height):
    """Use edge mass, independent of the light/dark canvas and panel colour."""
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        w, h = image.size
        _check(760 <= w <= 768 and 428 <= h <= 436)
        # Exclude fixed header and footer regions from balance estimates.
        pixels = np.asarray(image.convert("L"), dtype=np.int16)
        faint = _faint_words(pixels, rects, words, width, height)
        field = pixels[h // 5 : h * 9 // 10]
        edges = (np.abs(np.diff(field, axis=0))[:, :-1] > 24) | (
            np.abs(np.diff(field, axis=1))[:-1] > 24
        )
        weight = int(edges.sum())
        ratios = [0.5]
        if weight:
            for half in (edges[:, : w // 2], edges[: len(edges) // 2]):
                share = int(half.sum()) / weight
                ratios.extend((share, 1 - share))
        out = BytesIO()
        image.convert("RGB").save(out, "JPEG", quality=82, subsampling=0)
        encoded = base64.b64encode(out.getvalue()).decode("ascii")
    return round(100 * max(ratios), 1), "data:image/jpeg;base64," + encoded, faint


@dataclass(frozen=True)
class _Report:
    stats: dict
    preview: str
    flags: set[str]
    fonts: str = ""


_BLOCK = frozenset({"edge", "text", "overlap", "faint", "fallback"})


def _n(page):
    return sum(bool(x.strip()) for x in page["body"])


def _measure(page, xml, sizes, raw, en, *, fallback=False):
    width, height = float(xml.attrib["width"]), float(xml.attrib["height"])
    _check(959 <= width <= 961 and 539 <= height <= 541)
    words = xml.findall(_NS + "word")
    _check(len(words) <= 2000)
    rects = [
        tuple(float(word.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax"))
        for word in words
    ]
    _check(all(math.isfinite(v) for rect in rects for v in rect))
    density = round(
        100
        * sum(max(0, r - x) * max(0, b - y) for x, y, r, b in rects)
        / (width * height),
        1,
    )
    collisions = _overlaps(rects)
    density = min(density, 100.0)
    balance, preview, faint = _pixels(raw, rects, words, width, height)
    title, body = sizes
    hierarchy = round(title / median(body), 2) if body else 0
    penalty = 0
    issues = []
    flags = set()

    def flag(code, cost, zh, eng):
        nonlocal penalty
        penalty += cost
        issues.append(eng if en else zh)
        flags.add(code)

    # A text multiset check tolerates wraps, layout separators and supplemental
    # numbering. A warning is not a claim of OCR or semantic equivalence.
    requested = _glyphs(" ".join((page["title"], *page["body"], page["source"])))
    rendered = _glyphs(" ".join(w.text or "" for w in words))
    if fallback:
        flag(
            "fallback",
            12,
            "原版式容纳不下，实际按要点排版",
            "The requested layout did not fit. The render uses a brief.",
        )
    if faint:
        flag(
            "faint",
            18,
            "局部文字对比度偏低，请核实颜色和字体",
            "Check faint text, colours and installed fonts",
        )
    if requested - rendered:
        flag(
            "text",
            35,
            "渲染文字可能缺失，请核对原文和字体",
            "Check missing characters and installed fonts",
        )
    if any(x < -1 or y < -1 or r > width + 1 or b > height + 1 for x, y, r, b in rects):
        flag("edge", 28, "文字可能越过页边", "Check text outside the canvas")
    if collisions:
        flag(
            "overlap",
            min(34, 18 + collisions * 3),
            "文字区域可能重叠",
            "Check overlapping text",
        )
    if body and (min(body) < 11 or median(body) < 13):
        flag(
            "small",
            14,
            "正文字号偏小，建议拆页或精简",
            "Small body text. Split or condense this page",
        )
    if title and (title < 17 or 0 < hierarchy < 1.28):
        flag(
            "hierarchy",
            10,
            "标题偏小或与正文字号过于接近",
            "Title is small or too similar to the body",
        )
    if density > 36:
        flag(
            "dense",
            min(20, 8 + round(density - 36)),
            "文字覆盖较多，建议减少同页信息",
            "Text fills much of the slide. Consider splitting it",
        )
    if page["layout"] != "cover" and not page.get("image") and not page.get("chart"):
        if balance > 80 and _n(page) >= 2:
            flag(
                "weight", 9, "内容集中在一侧，请核对留白", "Check uneven negative space"
            )
        if density < 3 and _n(page) < 2:
            flag(
                "sparse",
                6,
                "内容较少，请确认是否需要独立成页",
                "Check whether this needs a separate slide",
            )
    return _Report(
        {
            "density": density,
            "balance": balance,
            "hierarchy": hierarchy,
            "collisions": collisions,
            "blocked": bool(_BLOCK & flags),
            "effectiveLayout": "brief" if fallback else page["layout"],
            "score": max(0, 100 - penalty),
            "issues": issues,
        },
        preview,
        flags,
    )


def _font_key(name):
    return "".join(
        c for c in unicodedata.normalize("NFKC", name).casefold() if c.isalnum()
    )


def _family_status(deck, table):
    """Check document-wide presence, never infer per-run or embedded font fidelity."""
    actual = set()
    for row in table.splitlines()[2:]:
        if not row.strip():
            continue
        font = re.sub(r"^[A-Z]{6}\+", "", row.split()[0])
        actual.add(_font_key(font))
    expected = set()
    for page in deck["slides"]:
        for role, text in (
            ("heading", page["title"]),
            ("body", " ".join([*page["body"], page["source"]])),
        ):
            if re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
                expected.add(_font_key(deck["brand"][role]))
            if re.search(r"[a-zA-Z0-9]", text):
                expected.add(_font_key(deck["brand"][role + "Latin"]))
    if not actual or not expected:
        return "unverified"
    suffixes = {
        "",
        "regular",
        "medium",
        "bold",
        "italic",
        "bolditalic",
        "psmt",
        "boldmt",
        "mt",
        "semibold",
        "heavy",
        "demibold",
        "light",
    }
    if all(
        any(f.startswith(e) and f[len(e) :] in suffixes for f in actual)
        for e in expected
    ):
        return "detected"
    return "needs_review"


def _font_audit(deck, root, deadline):
    if not deck.get("brand"):
        return ""
    tool = shutil.which("pdffonts")
    if not tool or not Path(tool).is_absolute():
        return "unverified"
    try:
        table = root / "fonts.txt"
        with table.open("xb") as output:
            _run(
                [tool, "review.pdf"],
                root,
                min(deadline, time.monotonic() + 3),
                output=output,
            )
        return _family_status(deck, _read(table, 512 * 1024).decode("utf-8", "replace"))
    except (OSError, _Unavailable):
        return "unverified"


def _font_message(status, en):
    if status == "needs_review":
        return (
            " Some brand font names were not found in the PDF. Check substitutions and line breaks."
            if en
            else " PDF 中未识别到部分品牌字体，可能发生字体替换，请核对字形和换行。"
        )
    if status == "unverified":
        return (
            " Could not verify PDF fonts. Check them manually."
            if en
            else " 无法核对 PDF 字体，请在目标设备检查。"
        )
    return ""


def _render(deck, tools, deadline, en, *, format_trial=None, lossless=False):
    # Never forward speaker notes or an imported office binary to subprocesses.
    slides = [{**page, "notes": ""} for page in deck["slides"]]
    fallback = set()
    payload = office.export_pptx(
        {**deck, "slides": slides},
        fallback_pages=fallback,
        **({"_format_trial": format_trial} if format_trial else {}),
    )
    with (
        TemporaryDirectory(prefix="af-proof-") as folder,
        ZipFile(BytesIO(payload)) as blob,
    ):
        root = Path(folder).resolve()
        (root / "review.pptx").write_bytes(payload)
        # A Writer-only installation can provide soffice and return success
        # without loading the presentation or emitting a PDF.
        try:
            _run(
                [
                    tools.office,
                    "-env:UserInstallation=" + (root / "profile").as_uri(),
                    "--headless",
                    "--norestore",
                    "--nodefault",
                    "--nofirststartwizard",
                    "--convert-to",
                    "pdf:impress_pdf_Export",
                    "--outdir",
                    str(root),
                    "review.pptx",
                ],
                root,
                deadline,
            )
            pdf = root / "review.pdf"
            _check(
                pdf.is_file()
                and not pdf.is_symlink()
                and 0 < pdf.stat().st_size <= 48 * 1024 * 1024
            )
        except (OSError, _Unavailable) as exc:
            raise _ImpressFailure from exc
        _run([tools.words, "-bbox", "review.pdf", "words.xml"], root, deadline)
        doc = fromstring(_read(root / "words.xml", 8 * 1024 * 1024))
        records = list(doc.iter(_NS + "page"))
        _check(len(records) == len(slides))
        _run(
            [tools.bitmap, "-scale-to", "768", "-png", "review.pdf", "page"],
            root,
            deadline,
        )
        frames = sorted(
            root.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1])
        )
        _check(len(frames) == len(slides))
        result = []
        for i, (page, xml, frame) in enumerate(
            zip(slides, records, frames, strict=True), 1
        ):
            _check(time.monotonic() < deadline and int(frame.stem.split("-")[-1]) == i)
            pixels = _read(frame, 2_000_000)
            result.append(
                _measure(
                    page,
                    xml,
                    _sizes(blob, i),
                    pixels,
                    en,
                    fallback=i - 1 in fallback,
                )
            )
            if lossless:
                # Offline pixel analysis must not treat preview JPEG artifacts as print defects.
                result[-1] = replace(
                    result[-1],
                    preview="data:image/png;base64,"
                    + base64.b64encode(pixels).decode("ascii"),
                )
        if result and deck.get("brand"):
            result[0] = replace(result[0], fonts=_font_audit(deck, root, deadline))
        return result


def _candidate(page, report):
    """One conservative alternative. Do not invent a timeline or a comparison."""
    layout = page["layout"]
    if (
        page.get("locked")
        or page.get("image")
        or page.get("chart")
        or layout == "cover"
        or not report.flags
        or _n(page) < 2
    ):
        return layout
    if report.flags == {"weight"} and layout in {
        "layers",
        "journey",
        "evidence",
        "flow",
        "compare",
    }:
        return layout
    if layout == "brief":
        return "evidence" if _n(page) <= 3 else "action"
    return "brief"


def _better(before, after):
    # No new kind of problem, no disappearing content and no regression in
    # overlap count. The original remains the default on a tie.
    return (
        not after.flags.intersection(_BLOCK)
        and after.flags <= before.flags
        and after.stats["score"] >= before.stats["score"] + 5
    )


def _entry(i, page, first, choice, second, en):
    changed = second is not None and choice != page["layout"] and _better(first, second)
    if changed:
        action = (
            "Review the reflow before applying"
            if en
            else "候选版式减少了排版问题，请对照后应用"
        )
    elif page.get("locked"):
        action = "Locked page. Inspect only" if en else "已锁定，仅检查"
    elif page.get("image") or page.get("chart") or page["layout"] == "cover":
        action = "Inspect only. Visual retained" if en else "保留主视觉，仅检查"
    elif first.flags:
        action = "Check this page manually" if en else "请人工复核本页"
    else:
        action = "Keep this layout" if en else "保留原版式"
    return {
        "index": i,
        "layout": page["layout"],
        "proposed": choice if changed else page["layout"],
        "preview": first.preview,
        "revised": second.preview if changed else "",
        "before": first.stats,
        "after": second.stats if changed else first.stats,
        "action": action,
    }


_RENDER_ERRORS = (
    OSError,
    _Unavailable,
    ValueError,
    BadZipFile,
    ParseError,
    KeyError,
    OverflowError,
)


def proof(deck: dict, lang: str = "zh") -> dict:
    """Inspect an already validated Deck. Return only previews and proposed layout deltas."""
    en = lang == "en"

    def failure(zh, english):
        return {
            "available": False,
            "message": english if en else zh,
            "pages": [],
            "changed": [],
        }

    try:
        tools = _tools()
    except (OSError, ValueError, _Unavailable):
        return failure(
            "服务器需要 LibreOffice Impress 和 Poppler，仍可手动预览。",
            "LibreOffice Impress and Poppler are required. Manual preview is still available.",
        )
    if not _SLOT.acquire(blocking=False):
        return failure(
            "另一个文稿正在复审，请稍后重试。",
            "Another proof is running. Try again shortly.",
        )
    try:
        deadline = time.monotonic() + _BUDGET
        first = _render(deck, tools, deadline, en)
        slides = deck["slides"]
        choices = [
            _candidate(page, report) for page, report in zip(slides, first, strict=True)
        ]
        attempt = [
            {**p, "layout": layout} for p, layout in zip(slides, choices, strict=True)
        ]
        second = [None] * len(slides)
        message = (
            "Rendered by LibreOffice. Check on your target device."
            if en
            else "已用 LibreOffice 逐页渲染，交付前请在目标设备复核。"
        )
        if attempt != slides:
            try:
                second = _render({**deck, "slides": attempt}, tools, deadline, en)
            except _RENDER_ERRORS:
                message = (
                    "Only the original was rendered. Keep it and check manually."
                    if en
                    else "仅原稿渲染成功，保留当前版式并人工复核。"
                )
        pages = [
            _entry(i, page, first[i], choices[i], second[i], en)
            for i, page in enumerate(slides)
        ]
        statuses = {r.fonts for r in (first[0], second[0]) if r is not None and r.fonts}
        status = next(
            (v for v in ("needs_review", "unverified", "detected") if v in statuses), ""
        )
        return {
            "available": True,
            **({"fontCheck": status} if status else {}),
            "message": message + _font_message(status, en),
            "pages": pages,
            "changed": [p["index"] for p in pages if p["layout"] != p["proposed"]],
        }
    except _ImpressFailure:
        return failure(
            "演示文稿未能转换为 PDF，请检查服务器的 LibreOffice Impress 组件和导出环境。",
            "Could not convert the presentation to PDF. Check LibreOffice Impress and the export environment.",
        )
    except _RENDER_ERRORS:
        return failure(
            "无法完成逐页渲染，请核对文字容量与渲染环境后重试。",
            "Rendering failed. Check content density and server setup, then retry.",
        )
    finally:
        _SLOT.release()
