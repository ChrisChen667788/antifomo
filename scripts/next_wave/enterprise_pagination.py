"""Augment the existing office matrix with body-text, physical footer and font checks.

Only pre-approved, trusted local exports. No conversion, network, or filename in receipts.
"""

import io
import json
import logging
import re
import subprocess
import sys
from contextlib import redirect_stderr
from functools import lru_cache
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import pagination
from defusedxml.ElementTree import fromstring
from forecast_io import Parser, ensure
from pagination import W, clean, read_local
from pypdf.errors import PyPdfError
from readiness import matrix


def sections(source):
    names = pagination.headings(source)
    with ZipFile(io.BytesIO(source)) as archive:
        xml = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    rows = []
    for p in xml.iter(W + "p"):
        txt = clean("".join(t.text or "" for t in p.iter(W + "t")))
        style = p.find(W + "pPr/" + W + "pStyle")
        if style is not None and re.fullmatch(
            r"(?:Heading|标题)[1-9]", style.get(W + "val", ""), re.IGNORECASE
        ):
            rows.append((txt, []))
        elif rows and txt:
            rows[-1][1].append(txt)
    ensure(
        names == [h for h, _ in rows]
        and 0 < sum(len(group) for _, group in rows) <= 100000
    )
    return rows


def font_match(table, fonts):
    # Require every used subset for each declared face to be embedded and mapped.
    names = {}

    def norm(v):
        return re.sub(r"[\s-]+", "", v).casefold()

    for line in table.splitlines()[2:]:
        parts = line.strip().split()
        # Last five cells are emb, sub, uni, object-id and generation.
        if len(parts) > 5:
            name = norm(parts[0].split("+")[-1])
            names[name] = (
                names.get(name, True) and parts[-5] == "yes" and parts[-3] == "yes"
            )
    return [
        i for i, expected in enumerate(fonts, 1) if not names.get(norm(expected), False)
    ]


def compare(rows, text, page_count):
    pages = pagination.layout_pages(text, page_count)
    bad_footers = []
    expected = {h: i for i, (h, _) in enumerate(rows)}
    around = [[] for _ in rows]
    seen = []
    at = None
    for n, raw in enumerate(pages, 1):
        lines = [clean(line) for line in raw.splitlines() if clean(line)]
        if not lines or lines[-1] != str(n):
            bad_footers.append(n)
        else:
            lines.pop()
        for line in lines:
            if line in expected:
                at = expected[line]
                seen.append(at)
            elif at is not None:
                around[at].append(line)
    problems = []
    for i, ((_, paragraphs), lines) in enumerate(zip(rows, around, strict=True)):
        actual = "".join(lines)
        offset = 0
        for pos, s in enumerate(paragraphs, 1):
            if not actual.startswith(s, offset):
                problems.append(
                    {"section": i + 1, "paragraph": pos, "type": "body_difference"}
                )
                break
            offset += len(s)
        else:
            if offset != len(actual):
                problems.append({"section": i + 1, "type": "extra_text"})
    return {
        "heading_order": seen == list(range(len(rows))),
        "footer_mismatches": bad_footers,
        "paragraphs": sum(len(lines) for _, lines in rows),
        "affected_sections": len(problems),
        "first_differences": problems[:50],
    }


def inspect(candidate, source, files, fonts):
    ensure(
        1 <= len(fonts) <= 10
        and all(isinstance(n, str) and n.strip() and len(n) <= 120 for n in fonts)
    )

    def probe(args, content):
        return subprocess.run(
            [*args, "-"],
            input=content,
            capture_output=True,
            timeout=180,
            check=True,
        ).stdout.decode()

    @lru_cache(maxsize=3)
    def render(pdf):
        # Use the same physical pages for printed TOC, headings, body and footer.
        return probe(["pdftotext", "-layout", "-"], pdf)

    out = pagination.examine(candidate, source, files, render)
    rows = sections(source)
    allowed = set()
    for scan, (_, _, pdf) in zip(out["exports"], files, strict=True):
        rendered = render(pdf)
        fontlist = probe(["pdffonts"], pdf)
        body = compare(rows, rendered, scan["pages"])
        misses = font_match(fontlist, fonts)
        scan.update(body=body, missing_embedded_fonts=misses)
        accepted = (
            not scan["issues"]
            and body["heading_order"]
            and not body["footer_mismatches"]
            and not body["affected_sections"]
            and not misses
        )
        scan["verified"] = accepted
        if accepted:
            allowed.add(scan["engine"])
    receipt = out["receipt"]
    receipt["documents"] = [
        doc for doc in receipt["documents"] if doc["engine"] in allowed
    ]
    out["assessment"] = matrix(receipt)
    out["repeatable_checks_passed"] = (
        len(allowed) == len(files) and not out["assessment"]["render_disagreement"]
    )
    return out


def cli():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate")
    parser.add_argument("docx")
    parser.add_argument("--pdf", nargs=3, action="append", required=True)
    parser.add_argument("--font", action="append", required=True)
    args = parser.parse_args()
    ensure(1 <= len(args.pdf) <= 3)
    return inspect(
        args.candidate,
        read_local(args.docx),
        [(label, v, read_local(path)) for label, v, path in args.pdf],
        args.font,
    )


if __name__ == "__main__":
    logging.getLogger("pypdf").disabled = True
    try:
        with redirect_stderr(io.StringIO()):
            result = cli()
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
        RuntimeError,
        OverflowError,
        AttributeError,
        BadZipFile,
        ParseError,
        PyPdfError,
        subprocess.SubprocessError,
    ):
        print('{"error":"unsupported_or_unreadable_documents"}')
        sys.exit(2)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["repeatable_checks_passed"] else 1)
