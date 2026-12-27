"""Bounded, local inspection of *one* authorised original for the bid desk.

Completeness describes extraction of this file, never the lot or its attachments.
No OCR, formula evaluation, external references, on-disk copies or inferred pages.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import PurePath
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

VERSION = "bid-original/1"
MAX_BYTES = 5 * 1024 * 1024
MAX_EXPANDED = 8_000_000
MAX_ROWS, MAX_CHARS, MAX_LINE = 500, 150_000, 1200
MAX_PAGES = 200
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


class _Stop(Exception):
    """A bounded read stopped; only messages from this module are exposed."""


class _Limit(_Stop):
    """A partial read beyond an enforced resource cap cannot be imported."""


class _Report:
    def __init__(self):
        self.rows = []
        self.pages = []
        self.warnings = []
        self.chars = 0
        self.limited = False

    def warn(self, message):
        if len(self.warnings) < 40:
            self.warnings.append(CONTROLS.sub("", message)[:200] + "，待核")
        elif len(self.warnings) == 40:
            self.warnings.append("另有未读内容，待核")

    def add(self, text, location, page=1):
        if CONTROLS.search(text + location):
            self.warn("发现异常控制字符，已跳过该行")
            return
        text = " ".join(text.splitlines()).strip()
        if not text:
            return
        if len(text) > MAX_LINE or len(location) > 500:
            self.limited = True
            self.warn(location[:80] + " 超过单行上限，未录入")
            return
        if len(self.rows) >= MAX_ROWS or self.chars + len(text) > MAX_CHARS:
            raise _Limit("超过单份文件的行数或字数上限，余下内容未读")
        if "\ufffd" in text or re.search(r"[\ue000-\uf8ff]", text):
            self.warn(location + " 含无法可靠识别的字符")
        self.chars += len(text)
        self.rows.append({"text": text, "location": location, "page": page})


def _xml(archive, path):
    from defusedxml import ElementTree

    # Limit both byte size and tree complexity. XML entities and DTDs are never needed.
    with archive.open(path) as data:
        parser = ElementTree.iterparse(data, events=("start", "end"), forbid_dtd=True)
        depth = nodes = 0
        for event, _ in parser:
            if event == "start":
                depth += 1
                nodes += 1
                if depth > 64 or nodes > 100_000:
                    raise _Limit("文档层级或节点数量超限")
            else:
                depth -= 1
        return parser.root


def _office(content, fmt, out, *, indexer=None):
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise _Stop("加密或旧版 Office 文件无法读取")
    if not content.startswith(b"PK\x03\x04"):
        raise _Stop("文件内容与 Office 格式不符")
    with ZipFile(BytesIO(content)) as archive:
        entries = archive.infolist()
        if len(entries) > 1000 or sum(i.file_size for i in entries) > MAX_EXPANDED:
            raise _Limit("压缩包解包超限")
        names = set()
        for entry in entries:
            name = entry.filename
            if entry.flag_bits & 1:
                raise _Stop("压缩包已加密")
            if (
                name in names or name.startswith("/") or ".." in name.split("/")
                or "\\" in name or entry.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
            ):
                raise _Stop("压缩包存在不支持的成员")
            names.add(name)
            if "/embeddings/" in name or name.endswith("vbaProject.bin"):
                out.warn("含嵌入文件或宏，未展开")
            if "/media/" in name:
                out.warn("含图片或媒体，未识别其中内容")
        if indexer:
            return indexer(archive, out)
        if fmt == "docx":
            _word(archive, out)
        else:
            _excel(archive, out)


def _word_text(paragraph):
    return "".join(
        (node.text or "") if node.tag == WORD + "t" else " "
        for node in paragraph.iter()
        if node.tag in (WORD + "t", WORD + "tab", WORD + "br", WORD + "cr")
    ).strip()


def _word_table(table, title, out):
    if table.find(".//" + WORD + "tbl") is not None:
        out.warn(title + " 含嵌套表格，内表未读")
    for number, row in enumerate(table.findall(WORD + "tr"), 1):
        cells, merged = [], []
        header = row.find(WORD + "trPr/" + WORD + "tblHeader") is not None
        column = 1
        for cell in row.findall(WORD + "tc"):
            span = cell.find(WORD + "tcPr/" + WORD + "gridSpan")
            width = int(span.get(WORD + "val", "1")) if span is not None else 1
            if width < 1 or column + width - 1 > 128:
                raise _Limit(title + " 表格列数超限")
            if width > 1:
                merged.append(f"第 {column}–{column + width - 1} 列横向合并")
            vertical = cell.find(WORD + "tcPr/" + WORD + "vMerge")
            if vertical is not None:
                phase = "起始" if vertical.get(WORD + "val") == "restart" else "延续"
                merged.append(f"第 {column} 列纵向合并{phase}")
            # Direct children only: a nested table never becomes an outer cell's text.
            cells.append(" ".join(_word_text(p) for p in cell.findall(WORD + "p")).strip())
            column += width
        if any(cells):
            label = " · 表头" if header else " · 首行" if number == 1 else ""
            suffix = " · " + "、".join(merged) if merged else ""
            out.add(" ｜ ".join(cells), f"{title} · 第 {number} 行{label}{suffix}")


def _word(archive, out):
    body = _xml(archive, "word/document.xml").find(WORD + "body")
    if body is None:
        raise _Stop("未找到 Word 正文")
    if any(re.match(r"word/(header|footer|footnotes|endnotes).*\.xml$", s) for s in archive.namelist()):
        out.warn("页眉、页脚或注释未纳入正文")
    unsupported = {
        WORD + tag
        for tag in ("sdt", "ins", "del", "txbxContent", "altChunk", "drawing", "hMerge", "object")
    }
    if any(node.tag in unsupported for node in body.iter()):
        out.warn("含修订、特殊版式或嵌入内容，可能未完整读取")
    paragraphs = tables = 0
    for part in body:
        if part.tag == WORD + "p":
            paragraphs += 1
            out.add(_word_text(part), f"段落 {paragraphs}")
        elif part.tag == WORD + "tbl":
            tables += 1
            _word_table(part, f"表 {tables}", out)
        elif part.tag != WORD + "sectPr":
            out.warn("有未识别的 Word 正文结构")


def _rich_text(node):
    return "".join(t.text or "" for t in node.iter(SHEET + "t")) if node is not None else ""


def _cell_value(cell, shared, out, locator):
    kind = cell.get("t", "n")
    value = cell.findtext(SHEET + "v") or ""
    if cell.find(SHEET + "f") is not None:
        out.warn(locator + " 含公式，仅读缓存值，未求值")
    if kind == "e":
        out.warn(locator + " 含错误值")
        return ""
    if kind == "inlineStr":
        return _rich_text(cell.find(SHEET + "is"))
    if kind == "s":
        if not value.isdecimal() or int(value) >= len(shared):
            out.warn(locator + " 共享文本不可读")
            return ""
        return shared[int(value)]
    return value


def _coordinate(value):
    match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", value)
    if not match:
        raise _Stop("单元格坐标无效")
    column = 0
    for letter in match[1]:
        column = 26 * column + ord(letter) - 64
    number = int(match[2])
    if column > 128 or number > 10000:
        raise _Limit("工作表行列范围超限")
    return number


def _worksheet(sheet, title, shared, out):
    merges = {}
    for merge in sheet.iter(SHEET + "mergeCell"):
        ref = merge.get("ref", "")
        start, end = ref.split(":")
        first, last = _coordinate(start), _coordinate(end)
        if last < first or last - first > MAX_ROWS or len(merges) > 1000:
            raise _Limit("合并单元格范围无效或超限")
        merges.setdefault(first, []).append(ref)
    if sheet.find(SHEET + "drawing") is not None:
        out.warn(title + " 含未读取的绘图对象")
    if any(col.get("hidden") in ("1", "true") for col in sheet.iter(SHEET + "col")):
        out.warn(title + " 含隐藏列，整张表留待人工核对")
        return
    seen = set()
    first = True
    for row in sheet.iter(SHEET + "row"):
        if row.get("hidden") in ("1", "true"):
            out.warn(title + " 有隐藏行，未读取")
            continue
        values = []
        refs = []
        number = None
        for cell in row.findall(SHEET + "c"):
            ref = cell.get("r", "")
            line = _coordinate(ref)
            if ref in seen or (number is not None and number != line) or row.get("r", str(line)) != str(line):
                raise _Stop("工作表含重复或冲突坐标")
            number = line
            seen.add(ref)
            value = _cell_value(cell, shared, out, title + "!" + ref)
            if len(value) > MAX_LINE:
                raise _Limit(title + " 单元格数据超限")
            value = value.strip()
            if value:
                refs.append(ref)
                values.append(value)
        if values:
            where = title + "!" + "、".join(refs)
            if first:
                where += " · 首行"
                first = False
            if number in merges:
                where += " · 合并 " + "、".join(merges.pop(number))
            out.add(" ｜ ".join(values), where)
    if merges:
        out.warn(title + " 有未能定位的合并单元格")


def _excel(archive, out):
    workbook = _xml(archive, "xl/workbook.xml")
    rels = _xml(archive, "xl/_rels/workbook.xml.rels")
    paths = {r.get("Id"): r.get("Target", "") for r in rels if r.get("TargetMode") != "External"}
    shared = []
    if "xl/sharedStrings.xml" in archive.namelist():
        shared = [_rich_text(item) for item in _xml(archive, "xl/sharedStrings.xml").findall(SHEET + "si")]
    visited = set()
    for item in workbook.iter(SHEET + "sheet"):
        target = paths.get(item.get(REL_ID), "")
        path = target[1:] if target.startswith("/") else "xl/" + target
        title = item.get("name", "")
        if not re.fullmatch(r"xl/worksheets/[^/]+\.xml", path) or not title or len(title) > 100:
            out.warn("有工作表无法定位")
            continue
        if CONTROLS.search(title):
            raise _Limit("工作表名称含异常控制字符")
        if path in visited:
            raise _Stop("工作表引用重复")
        visited.add(path)
        if item.get("state", "visible") != "visible":
            out.warn("有隐藏工作表，未读取")
            continue
        worksheet = _xml(archive, path)
        if worksheet.tag != SHEET + "worksheet":
            out.warn(title + " 不是可读工作表")
            continue
        _worksheet(worksheet, title, shared, out)


def _pdf_pages(data, out):
    from pypdf import PdfReader

    source = PdfReader(BytesIO(data), strict=True)
    if source.is_encrypted:
        raise _Stop("PDF 已加密，未读取")
    if len(source.pages) > MAX_PAGES:
        raise _Limit("PDF 页数超限")
    root = source.trailer["/Root"]
    if "/AcroForm" in root or ("/Names" in root and "/EmbeddedFiles" in root["/Names"]):
        out.warn("PDF 包含表单或嵌入附件，未读取这些内容")
    labels = source.page_labels if "/PageLabels" in root else []
    # Unknown labels stay null. A physical PDF index is not a printed folio.
    out.pages = [
        {"physical": n, "label": CONTROLS.sub("", str(labels[n-1]))[:80] if n <= len(labels) else None,
         "status": "pending", "rotation": None}
        for n in range(1, len(source.pages) + 1)
    ]
    for index, page in enumerate(source.pages, 1):
        label = f"第 {index} 页"
        try:
            meta = out.pages[index-1]
            meta["rotation"] = int(page.rotation) % 360
            image = False
            if "/Resources" in page:
                resources = page["/Resources"]
                image = "/XObject" in resources and any(
                    obj.get_object().get("/Subtype") in ("/Image", "/Form")
                    for obj in resources["/XObject"].values()
                )
            text = page.extract_text() or ""
            if not text.strip():
                meta["status"] = "image" if image else "blank"
                out.warn(label + " 未读，可能是扫描页或空白页")
                continue
            if len(text) > 500_000:
                out.limited = True
                meta["status"] = "limit"
                out.warn(label + " 文本层超限，已跳过")
                continue
            meta["status"] = "read"
            if sum(c.isalnum() for c in text[:2000]) < 4:
                meta["status"] = "uncertain"
                out.warn(label + " 有效文字过少，识别置信度低")
            if image:
                meta["status"] = "mixed"
                out.warn(label + " 含图形或扫描区域，仅读取文本层")
            for line, value in enumerate(text.splitlines(), 1):
                before = len(out.rows)
                out.add(value, f"{label} · 第 {line} 行", index)
                if value.strip() and (len(out.rows) == before or "\ufffd" in value):
                    meta["status"] = "limit" if out.limited else "uncertain"
        except (_Stop, MemoryError):
            meta["status"] = "limit"
            raise
        except Exception:
            meta["status"] = "error"
            out.warn(label + " 文本层不可读")


def _pdf_worker(*, details=False):
    # The PDF interpreter may expand compressed streams before the first text
    # callback. Keep it outside the web process and bound its lifetime and RSS.
    if os.name == "posix":
        import resource
        import signal

        def cap(kind, maximum):
            soft, hard = resource.getrlimit(kind)
            limit = maximum if soft == resource.RLIM_INFINITY else min(maximum, soft)
            resource.setrlimit(kind, (limit, hard))

        cap(resource.RLIMIT_CORE, 0)
        cap(resource.RLIMIT_CPU, 4)
        if sys.platform == "darwin":
            # macOS does not implement RLIMIT_AS for this use case.
            def check_memory(_signum, _frame):
                if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > 384 * 1024**2:
                    os._exit(70)

            signal.signal(signal.SIGALRM, check_memory)
            signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
        else:
            cap(resource.RLIMIT_AS, 512 * 1024**2)
    out = _Report()
    try:
        _pdf_pages(sys.stdin.buffer.read(MAX_BYTES + 1), out)
    except _Stop as exc:
        out.limited |= isinstance(exc, _Limit)
        out.warn(str(exc))
    except Exception:
        out.limited = True
        out.warn("PDF 结构损坏或资源超限，无法完整读取")
    if sys.platform == "darwin":
        signal.setitimer(signal.ITIMER_REAL, 0)
    # Older long-lived API processes invoke this same file for every read.
    # Keep the original protocol at exactly three fields through rolling upgrades.
    fields = [out.rows, out.warnings, out.limited]
    if details:
        fields.append(out.pages)
    sys.stdout.buffer.write(json.dumps(fields, ensure_ascii=True).encode("ascii"))


def _pdf(data, out, *, details=False):
    if not data.startswith(b"%PDF-"):
        raise _Stop("文件内容与 PDF 格式不符")
    try:
        mode = "--inspect-pdf-details" if details else "--inspect-pdf"
        result = subprocess.run(
            [sys.executable, "-I", "-B", os.path.abspath(__file__), mode],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=6,
            env={},
        )
        fields = json.loads(result.stdout)
        if details:
            out.rows, out.warnings, out.limited, out.pages = fields
        else:
            out.rows, out.warnings, out.limited = fields
    except (OSError, subprocess.SubprocessError, ValueError):
        raise _Limit("PDF 解析超时、资源超限或解析器不可用") from None


def inspect_document(filename: str, content: bytes, *, details=False) -> dict:
    """Inspect a supplied byte string, without fetching or opening the given name."""
    extension = PurePath(filename).suffix.lower().removeprefix(".")
    fmt = extension if extension in {"docx", "xlsx", "pdf"} else "unknown"
    out = _Report()
    try:
        if fmt == "unknown":
            raise _Stop("不支持此文件格式")
        if not content or len(content) > MAX_BYTES:
            raise _Limit("原件为空或超过 5 MiB 上限")
        if fmt == "pdf":
            _pdf(content, out, details=details)
        else:
            _office(content, fmt, out)
    except _Stop as exc:
        out.limited |= isinstance(exc, _Limit)
        out.warn(str(exc))
    except Exception:
        # Never expose parser diagnostics containing customer paths or raw XML.
        out.warn("文件结构损坏、已加密或不受支持，未能完整读取")
    if not out.rows and not out.warnings:
        out.warn("未找到可读正文")
    return {
        "digest": sha256(content).hexdigest(),
        "format": fmt,
        **({"pages": out.pages} if details else {}),
        "version": VERSION,
        "rows": out.rows,
        "warnings": out.warnings,
        "complete": bool(out.rows) and not out.warnings,
        "limited": out.limited,
    }


if __name__ == "__main__" and sys.argv[1:] in (["--inspect-pdf"], ["--inspect-pdf-details"]):
    _pdf_worker(details=sys.argv[1] == "--inspect-pdf-details")
