"""Exercise page evidence without a desktop or any project documents."""

import io
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pagination import W, examine, headings, inspect_pdf, read_local
from pypdf import PdfWriter


def docx(*names):
    paras = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{n}</w:t></w:r></w:p>'
        for n in names
    )
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{W[1:-1]}"><w:body>{paras}</w:body></w:document>',
        )
    return out.getvalue()


def reader(pages, marks):
    return SimpleNamespace(
        is_encrypted=False,
        metadata=None,
        pages=[
            SimpleNamespace(extract_text=lambda txt=x, **kwargs: txt) for x in pages
        ],
        outline=[[SimpleNamespace(title=k, location=v) for k, v in marks]],
        get_destination_page_number=lambda n: n.location - 1,
    )


def test_index_bookmark_and_body_are_three_separate_checks():
    report = inspect_pdf(
        reader(
            ["一 本地···· 2\n阶段 B...3", "一  本地", "阶段 B"],
            [("一本地", 2), ("阶段 B", 3)],
        ),
        ["一本地", "阶段B"],
    )
    assert not report["issues"] and report["toc"] == {"H001": 2, "H002": 3}
    assert "本地" not in str(report)


@pytest.mark.parametrize(
    ("pages", "bookmarks", "expected"),
    [
        (["价格··· 2", "价价"], [("价格", 2)], "heading_count"),
        (["价格··· 2", "", "价格"], [("价格", 3)], "printed_page"),
        (["价格··· 2", "价格"], [("价格", 1)], "bookmark_page"),
        (["价格··· 2", "价格"], [], "bookmark_count"),
        (["价格··· 2", "价格", "价格"], [("价格", 2)], "heading_count"),
        (["价格··· 2", "价格"], [("价格", 2), ("价格", 2)], "bookmark_count"),
        (["价格··· 2\n价格··· 2", "价格"], [("价格", 2)], "index_count"),
        (["价格", "价格··· 1"], [("价格", 1)], "printed_page"),
    ],
)
def test_bad_evidence(pages, bookmarks, expected):
    r = inspect_pdf(reader(pages, bookmarks), ["价格"])
    assert expected in r["issues"][0]["issues"]


@pytest.mark.parametrize("titles", [[], ["A", " A "], ["\t"], ["x" * 241]])
def test_ambiguous(titles):
    with pytest.raises(ValueError):
        headings(docx(*titles))


def test_envelope_and_receipts(monkeypatch):
    import pagination

    def pdf(src):
        pos = src.read()[0]
        return reader([f"范围····{pos}"] + [""] * (pos - 2) + ["范围"], [("范围", pos)])

    monkeypatch.setattr(pagination, "PdfReader", pdf)
    a = ("word", "16.0", b"\x02")
    b = ("wps", "1.0", b"\x03")
    r = examine("b" * 40, docx("范围"), [a, b])
    assert r["assessment"]["missing_office"] == ["LibreOffice"]
    assert r["assessment"]["render_disagreement"] == [
        {"engine": "WPS", "different_headings": 1, "page_delta": 1}
    ]
    assert not r["production_approved"] and r["manual_review_required"]
    for items in [[a, a], [a, ("wps", "1.0", a[2])], [], [("word", "", a[2])]]:
        with pytest.raises(ValueError):
            examine("b" * 40, docx("范围"), items)


def test_missing_text_excludes_office_from_matrix():
    out = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(100, 200)
    w.write(out)
    r = examine("c" * 40, docx("付款"), [("wps", "16", out.getvalue())])
    assert not r["receipt"]["documents"]
    assert len(r["assessment"]["missing_office"]) == 3


def test_link_rejected_and_cli_on_malformed_file(tmp_path):
    file = tmp_path / "company-private"
    file.write_bytes(b"broken")
    link = tmp_path / "sym"
    link.symlink_to(file)
    with pytest.raises(ValueError):
        read_local(link)
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("pagination.py")),
            "c" * 40,
            str(file),
            "--pdf",
            "libre",
            "1.0",
            str(file),
        ],
        capture_output=True,
        check=False,
    )
    assert (
        result.returncode == 2
        and not result.stderr
        and b"company-private" not in result.stdout
    )


def test_single_line_plain_extraction_uses_page_layout_for_visual_rows():
    pdf = reader(["", ""], [("价格", 2)])

    def extract(layout):
        def text(extraction_mode="plain"):
            return layout if extraction_mode == "layout" else layout.replace("\n", " ")

        return text

    pdf.pages[0].extract_text = extract("目录\n价格····2")
    pdf.pages[1].extract_text = extract("价格\n正文")
    report = inspect_pdf(pdf, ["价格"])
    assert not report["issues"] and report["toc"] == {"H001": 2}


def test_layout_page_count_must_agree_with_pdf():
    pdf = reader(["", ""], [("价格", 2)])
    with pytest.raises(ValueError):
        inspect_pdf(pdf, ["价格"], rendered="价格····2\f价格\fextra\f")
