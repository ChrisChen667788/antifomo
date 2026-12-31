"""Compare DOCX heading paragraphs, printed PDF index lines, bookmarks and body.
Input is local, trusted, bounded office exports. No conversion or approval.
"""

import io
import json
import logging
import re
import sys
import unicodedata
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import fromstring
from forecast_io import Parser, ensure
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from readiness import matrix

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX = 64 * 1024 * 1024
OFFICE = {"word": "Microsoft Word", "wps": "WPS", "libre": "LibreOffice"}
ENTRY = re.compile(r"(.+?)(?:[.…·．。]{2,}\s*|\t+ *| {3,})([0-9]{1,5})\s*")


def clean(text):
    return "".join(unicodedata.normalize("NFC", text).split())


def read_local(path):
    file = Path(path)
    ensure(not file.is_symlink() and file.is_file() and file.stat().st_size <= MAX)
    with file.open("rb") as src:
        data = src.read(MAX + 1)
    ensure(0 < len(data) <= MAX)
    return data


def headings(data):
    with ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        key = "word/document.xml"
        ensure(
            len(names) <= 5000
            and names.count(key) == 1
            and z.getinfo(key).file_size <= 16 * 1024 * 1024
        )
        root = fromstring(z.read(key), forbid_dtd=True)
    names = []
    for p in root.iter(W + "p"):
        style = p.find(W + "pPr/" + W + "pStyle")
        if style is None or not re.fullmatch(
            r"(?:Heading|标题)[1-9]", style.get(W + "val", ""), re.IGNORECASE
        ):
            continue
        text = clean("".join(t.text or "" for t in p.iter(W + "t")))
        ensure(0 < len(text) <= 240)
        names.append(text)
    ensure(0 < len(names) <= 500 and len(names) == len(set(names)))
    return names


def entries(reader):
    def walk(nodes, depth=0):
        ensure(depth <= 24)
        for node in nodes:
            if isinstance(node, list):
                yield from walk(node, depth + 1)
            else:
                index = reader.get_destination_page_number(node)
                yield (
                    clean(node.title),
                    index + 1 if isinstance(index, int) and index >= 0 else 0,
                )

    return walk(reader.outline)


def layout_pages(rendered, count):
    # pdftotext terminates the last page with one form feed. Keep blank pages
    # in the middle: discarding them changes the physical destination numbers.
    ensure(0 < len(rendered) <= 12_000_000)
    pages = rendered.removesuffix("\f").split("\f")
    ensure(len(pages) == count)
    return pages


def inspect_pdf(reader, names, *, rendered=None):
    ensure(not reader.is_encrypted and 0 < len(reader.pages) <= 5000)
    expected = set(names)
    printed, body, marks = (defaultdict(list) for _ in range(3))
    for text, page in entries(reader):
        if text in expected:
            marks[text].append(page)
    budget = 12_000_000
    # Quartz can encode one text run per page in stream order. Read the
    # visual rows instead. Destinations always come from the actual outline.
    layout = layout_pages(rendered, len(reader.pages)) if rendered is not None else None
    for number, page in enumerate(reader.pages, 1):
        if layout is not None:
            text = layout[number - 1]
        elif isinstance(page, dict) and "/Contents" not in page:
            text = ""
        else:
            text = page.extract_text(extraction_mode="layout")
        budget -= len(text)
        ensure(budget >= 0)
        for line in text.splitlines():
            name = clean(line)
            if name in expected:
                body[name].append(number)
                continue
            row = ENTRY.fullmatch(line.strip()) if len(line) < 1024 else None
            if row:
                name = clean(row[1].rstrip(" …·.．。\t"))
                if name in expected:
                    printed[name].append((number, int(row[2])))
    issues = []
    toc = {}
    last = 0
    for i, name in enumerate(names, 1):
        actual = body[name]
        index = printed[name]
        links = marks[name]
        key = f"H{i:03}"
        reasons = []
        if len(actual) != 1:
            reasons.append("heading_count")
        if len(index) != 1:
            reasons.append("index_count")
        if len(links) != 1:
            reasons.append("bookmark_count")
        if len(actual) == 1:
            hit = actual[0]
            toc[key] = hit
            if hit < last:
                reasons.append("order")
            last = hit
            if len(index) == 1 and (index[0][0] >= hit or index[0][1] != hit):
                reasons.append("printed_page")
            if len(links) == 1 and links[0] != hit:
                reasons.append("bookmark_page")
        if reasons:
            issues.append(
                {
                    "id": key,
                    "issues": reasons,
                    "body": actual[:3],
                    "index": index[:3],
                    "bookmark": links[:3],
                }
            )
    return {
        "pages": len(reader.pages),
        "checked": len(names),
        "toc": toc,
        "issues": issues,
    }


def examine(candidate, source, files, render=None):
    names = headings(source)
    docs = []
    used = set()
    names_used = set()
    scans = []
    ensure(1 <= len(files) <= 3)
    for label, version, data in files:
        engine = OFFICE[label]
        ensure(
            engine not in names_used
            and re.fullmatch(r"[0-9A-Za-z ._()+-]{1,60}", version)
            and version.strip()
        )
        names_used.add(engine)
        proof = sha256(data).hexdigest()
        ensure(proof not in used)
        used.add(proof)
        reader = PdfReader(io.BytesIO(data))
        ensure(not reader.is_encrypted and 0 < len(reader.pages) <= 5000)
        # A re-indexed copy may be useful to the reader, but cannot attest
        # to the native exporter. Never let our own derivatives enter the matrix.
        ensure("/AntiFOMODerivative" not in (reader.metadata or {}))
        check = inspect_pdf(reader, names, rendered=render(data) if render else None)
        scans.append({"engine": engine, **check})
        if not check["issues"]:
            docs.append(
                {
                    "engine": engine,
                    "version": version,
                    "source": sha256(source).hexdigest(),
                    "pages": check["pages"],
                    "toc": check["toc"],
                    "proof": proof,
                }
            )
    evidence = {"candidate": candidate, "documents": docs}
    status = matrix(evidence)
    return {
        "exports": scans,
        "receipt": evidence,
        "assessment": status,
        "operator_supplied_versions": True,
        "manual_review_required": True,
        "production_approved": False,
    }


def cli():
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument("candidate")
    p.add_argument("docx")
    p.add_argument(
        "--pdf",
        action="append",
        nargs=3,
        required=True,
        metavar=("ENGINE", "VERSION", "FILE"),
    )
    a = p.parse_args()
    ensure(1 <= len(a.pdf) <= 3)
    return examine(
        a.candidate,
        read_local(a.docx),
        [(k, v, read_local(file)) for k, v, file in a.pdf],
    )


if __name__ == "__main__":
    logging.getLogger("pypdf").disabled = True
    try:
        from contextlib import redirect_stderr

        with redirect_stderr(io.StringIO()):
            report = cli()
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        RuntimeError,
        OverflowError,
        AttributeError,
        BadZipFile,
        ParseError,
        PyPdfError,
    ):
        print('{"error":"unreadable_or_unsupported_office_export"}')
        sys.exit(2)
    if (
        any(x["issues"] for x in report["exports"])
        or report["assessment"]["render_disagreement"]
    ):
        sys.exit(1)
