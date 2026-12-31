"""Create a marked derivative of a trusted, plain-text Word PDF. Never issue a native receipt."""

import io
import json
import logging
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import enterprise_pagination as office
import pagination
from defusedxml.ElementTree import fromstring
from forecast_io import Parser, ensure
from pagination import W
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import IndirectObject

MARK = "word-outline-v1"


def _titles(source, rows):
    with ZipFile(io.BytesIO(source)) as archive:
        ensure(
            all(
                re.fullmatch(
                    r"\[Content_Types\]\.xml|_rels/\.rels|word/(?:document|styles|footer[0-9]+)\.xml|word/_rels/document\.xml\.rels",
                    name,
                )
                for name in archive.namelist()
            )
        )
        root = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    complex_tags = {
        W + name
        for name in [
            "drawing",
            "object",
            "pict",
            "sdt",
            "fldSimple",
            "fldChar",
            "tbl",
            "altChunk",
        ]
    }
    ensure(not any(node.tag in complex_tags for node in root.iter()))
    titles = []
    for p in root.iter(W + "p"):
        style = p.find(W + "pPr/" + W + "pStyle")
        if style is not None and re.fullmatch(
            r"(?:Heading|标题)[1-9]", style.get(W + "val", ""), re.IGNORECASE
        ):
            titles.append("".join(n.text or "" for n in p.iter(W + "t")).strip())
    ensure([pagination.clean(t) for t in titles] == [name for name, _ in rows])
    return titles


def _plain(reader, raw):
    # Intentionally narrow. Reject outlines (including partial ones), destinations,
    # annotations, actions, forms, encryption, incremental revisions and attachments.
    ensure(not reader.is_encrypted and 0 < len(reader.pages) <= 5000)
    ensure(reader.trailer.keys() <= {"/Root", "/ID", "/Info", "/Size"})
    ensure(reader.trailer["/Root"].keys() == {"/Type", "/Pages"})
    ensure(
        not reader.xref_objStm and raw.count(b"%%EOF") == 1 and b"/ByteRange" not in raw
    )
    ensure(reader.metadata and "/AntiFOMODerivative" not in reader.metadata)
    ensure(
        re.search(
            r"Quartz PDFContext|Microsoft.*Word",
            str(reader.metadata.get("/Producer", "")),
        )
    )
    forbidden = {
        "/Sig",
        "/ByteRange",
        "/Perms",
        "/FT",
        "/Annots",
        "/AcroForm",
        "/OpenAction",
        "/A",
        "/AA",
        "/JS",
        "/Names",
        "/Dests",
        "/Outlines",
        "/XObject",
        "/EmbeddedFiles",
        "/Filespec",
        "/RichMedia",
        "/OCProperties",
    }
    operators = set(b"q Q cm BT ET Tf Tm Tj TJ Td TD T* Tc Tw TL cs sc rg g".split())
    for generation, offsets in reader.xref.items():
        for ident, offset in offsets.items():
            if not ident or not offset:
                continue
            obj = IndirectObject(ident, generation, reader).get_object()
            if isinstance(obj, dict):
                ensure(forbidden.isdisjoint(obj))
                ensure(
                    obj.get("/Type")
                    in (None, "/Page", "/Pages", "/Catalog", "/Font", "/FontDescriptor")
                )
                ensure(obj.get("/Subtype") in (None, "/TrueType", "/Type1"))
    for page in reader.pages:
        ensure(
            page.keys() <= {"/Type", "/Parent", "/Resources", "/Contents", "/MediaBox"}
        )
        ensure(page["/Resources"].keys() <= {"/ProcSet", "/ColorSpace", "/Font"})
        stream = page.get_contents()
        ensure(
            stream is not None and all(op in operators for _, op in stream.operations)
        )


def _verify(reader, pdf, rows, font, *, original):
    def probe(*cmd):
        return subprocess.run(
            [*cmd, "-"], input=pdf, capture_output=True, check=True, timeout=180
        ).stdout.decode()

    rendered = probe("pdftotext", "-layout", "-")
    scan = pagination.inspect_pdf(reader, [h for h, _ in rows], rendered=rendered)
    body = office.compare(rows, rendered, scan["pages"])
    ensure(
        body["heading_order"]
        and not body["affected_sections"]
        and not body["footer_mismatches"]
    )
    ensure(not office.font_match(probe("pdffonts"), [font]))
    issues = scan["issues"]
    if original:
        ensure(
            len(issues) == len(rows)
            and all(item["issues"] == ["bookmark_count"] for item in issues)
        )
    else:
        ensure(not issues)
    return scan["toc"], rendered, body["paragraphs"]


def repair(docx, pdf, output, *, trusted_word_version, font):
    ensure(
        re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,4}", trusted_word_version) and font.strip()
    )
    ensure(output.suffix.lower() == ".pdf")
    receipt = output.with_suffix(".json")
    ensure(not any(p.exists() or p.is_symlink() for p in (output, receipt)))
    source, raw = map(pagination.read_local, (docx, pdf))
    rows = office.sections(source)
    titles = _titles(source, rows)
    reader = PdfReader(io.BytesIO(raw))
    _plain(reader, raw)
    toc, text, paragraphs = _verify(reader, raw, rows, font, original=True)
    writer = PdfWriter(clone_from=reader)
    writer.add_metadata(
        {
            "/Producer": "Anti-FOMO outline repair",
            "/AntiFOMODerivative": MARK,
            "/AntiFOMOSourceSHA256": sha256(raw).hexdigest(),
        }
    )
    for i, title in enumerate(titles, 1):
        writer.add_outline_item(title, toc[f"H{i:03}"] - 1)
    buf = io.BytesIO()
    writer.write(buf)
    result = buf.getvalue()
    ensure(len(result) <= pagination.MAX)
    derived = PdfReader(io.BytesIO(result), strict=True)
    ensure(
        derived.metadata["/AntiFOMODerivative"] == MARK
        and len(derived.outline) == len(titles)
    )
    ensure(
        (toc, text, paragraphs) == _verify(derived, result, rows, font, original=False)
    )
    for a, b in zip(reader.pages, derived.pages, strict=True):
        ensure(
            a.mediabox == b.mediabox
            and a.get_contents().get_data() == b.get_contents().get_data()
        )
    report = {
        "kind": MARK,
        "word_version_operator_supplied": trusted_word_version,
        "docx_sha256": sha256(source).hexdigest(),
        "native_sha256": sha256(raw).hexdigest(),
        "derived_sha256": sha256(result).hexdigest(),
        "pages": len(reader.pages),
        "bookmarks_added": len(titles),
        "paragraphs": paragraphs,
        "font": font,
        "page_content_unchanged": True,
        "derived_verified": True,
        "native_passed": False,
        "native_issues": ["bookmark_count"],
        "production_approved": False,
        "manual_review_required": True,
    }
    # Both names are exclusive. Do not replace existing files, including symlinks.
    with output.open("xb") as stream:
        stream.write(result)
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return report


if __name__ == "__main__":
    logging.getLogger("pypdf").disabled = True
    cli = Parser(description=__doc__, allow_abbrev=False)
    for name in ("docx", "pdf", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--trusted-word-version", required=True)
    cli.add_argument("--font", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(repair(**vars(args)), ensure_ascii=False))
    except (
        OSError,
        TypeError,
        ValueError,
        KeyError,
        IndexError,
        AttributeError,
        RuntimeError,
        OverflowError,
        ParseError,
        BadZipFile,
        PyPdfError,
        subprocess.SubprocessError,
    ):
        raise SystemExit(
            "Refused: verify the plain Word export, complete source, tool dependencies and unused output names."
        ) from None
