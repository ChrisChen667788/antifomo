"""Independent controls for the extended office matrix."""

import enterprise_pagination as office
import pytest
from enterprise_pagination_sample import sample


def test_641_generated_source_reopens_and_fixture_has_1920_paragraphs():
    doc = sample()
    assert sample() == doc
    content = office.sections(doc)
    assert len(content) == 120
    assert all(len(ps) == 16 for _, ps in content)
    assert content[119][1][-1].endswith("REF-120-16")
    with pytest.raises(ValueError):
        sample(0)


def test_641_body_and_footer_preserved_across_soft_wrap():
    rows = [("A", ["text", "汉字", "one"]), ("B", ["two"])]
    check = office.compare(
        rows, "A ... 2\nB ... 3\n1\fA\nte xt\n汉\n字one\n2\fB\ntwo\n3\f", 3
    )
    assert check["heading_order"] and check["paragraphs"] == 4
    assert check["footer_mismatches"] == [] and check["affected_sections"] == 0


@pytest.mark.parametrize(
    "body", ["secret", "secretmoremore", "moresecret", "secret1more"]
)
def test_641_unchanged_headings_do_not_hide_body_loss_or_extra_text(body):
    result = office.compare([("H", ["secret", "more"])], "H\n" + body + "\n1\f", 1)
    assert result["heading_order"] and result["affected_sections"] == 1
    assert "secret" not in str(result)


def test_641_page_break_and_missing_header_detected():
    bad = office.compare([("A", ["x"]), ("B", ["y"])], "B\ny\n2\fA\nx\n1\f", 2)
    assert not bad["heading_order"] and bad["footer_mismatches"] == [1, 2]
    with pytest.raises(ValueError):
        office.compare([("A", ["x"])], "A\nx\n1\f", 2)


def test_641_declared_font_must_be_embedded_with_text_map():
    table = (
        "name type encoding  emb sub uni object ID\n-----------\n"
        "AAAA+MicrosoftYaHei TrueType WinAnsi yes yes yes  1 0\n"
        "Calibri TrueType WinAnsi no no yes  2 0\n"
        "AAAA+Carlito TrueType WinAnsi yes yes no  3 0"
    )
    assert office.font_match(
        table, ["Microsoft YaHei", "Calibri", "Carlito", "Arial"]
    ) == [2, 3, 4]


def test_641_substituted_export_excluded_from_compatibility_matrix(monkeypatch):
    # Exercise membership independently of the real LO/Poppler run.
    doc = sample(1)
    title, paragraphs = office.sections(doc)[0]
    item = {
        "engine": "LibreOffice",
        "version": "1",
        "pages": 1,
        "toc": {"H001": 1},
        "source": "1" * 64,
        "proof": "2" * 64,
    }

    def fake(*args):
        return {
            "exports": [{"pages": 1, "engine": "LibreOffice", "issues": []}],
            "receipt": {"candidate": "e" * 40, "documents": [item]},
        }

    monkeypatch.setattr(office.pagination, "examine", fake)

    class Output:
        def __init__(self, data):
            self.stdout = data.encode()

    def probe(args, **kw):
        if args[0] == "pdffonts":
            return Output(
                "name type encoding  emb sub uni object ID\n-----\nCalibri TrueType WinAnsi yes yes yes  1 0"
            )
        return Output("\n".join([title, *paragraphs, "1"]) + "\f")

    monkeypatch.setattr(office.subprocess, "run", probe)
    good = office.inspect("e" * 40, doc, [("libre", "1", b"fixture")], ["Calibri"])
    assert good["repeatable_checks_passed"] and len(good["receipt"]["documents"]) == 1
    bad = office.inspect(
        "e" * 40, doc, [("libre", "1", b"fixture")], ["Microsoft YaHei"]
    )
    assert not bad["repeatable_checks_passed"] and not bad["receipt"]["documents"]
    assert "LibreOffice" in bad["assessment"]["missing_office"]


def test_641_a_valid_font_subset_does_not_mask_an_unembedded_subset():
    valid = "AAAAAA+Calibri TrueType WinAnsi yes yes yes 1 0"
    missing = "BBBBBB+Calibri TrueType WinAnsi no no no 2 0"
    for a, b in [(valid, missing), (missing, valid)]:
        table = f"name type encoding emb sub uni object ID\n---\n{a}\n{b}\n"
        assert office.font_match(table, ["Calibri"]) == [1]
    assert office.font_match(f"name\n---\n{valid}\n", ["Calibr"]) == [1]


@pytest.mark.parametrize(
    ("mark", "printed", "duplicate", "expected"),
    [
        (2, 2, False, []),
        (None, 2, False, ["bookmark_count"]),
        (1, 2, False, ["bookmark_page"]),
        (2, 1, False, ["printed_page"]),
        (2, 2, True, ["index_count"]),
    ],
)
def test_641_layout_checks_printed_page_and_pdf_outline_independently(
    monkeypatch, mark, printed, duplicate, expected
):
    """A page layout can recover rows, but it must never supply a bookmark."""
    import io
    from types import SimpleNamespace

    from pypdf import PdfWriter

    doc = sample(1)
    title, paragraphs = office.sections(doc)[0]
    writer = PdfWriter()
    writer.add_blank_page(500, 800)
    writer.add_blank_page(500, 800)
    if mark is not None:
        writer.add_outline_item(title, mark - 1)
    buffer = io.BytesIO()
    writer.write(buffer)
    pdf = buffer.getvalue()
    toc = f"{title}....{printed}\n" * (2 if duplicate else 1)
    body = "\n".join([title, *paragraphs, "2"])
    rendered = f"目录\n{toc}1\f{body}\f"
    fonts = "name\n---\nAAAAAA+MicrosoftYaHei TrueType WinAnsi yes yes yes 1 0"
    calls = []

    def probe(args, **kwargs):
        assert kwargs["input"] == pdf
        calls.append(args[0])
        return SimpleNamespace(
            stdout=(fonts if args[0] == "pdffonts" else rendered).encode()
        )

    monkeypatch.setattr(office.subprocess, "run", probe)
    result = office.inspect("b" * 40, doc, [("word", "16", pdf)], ["Microsoft YaHei"])
    export = result["exports"][0]
    assert calls.count("pdftotext") == 1
    assert export["toc"] == {"H001": 2}
    assert export["body"]["heading_order"] and export["body"]["paragraphs"] == 16
    assert not export["body"]["affected_sections"]
    assert bool(result["receipt"]["documents"]) == (not expected)
    assert result["repeatable_checks_passed"] == (not expected)
    if expected:
        assert export["issues"][0]["issues"] == expected
    assert title not in str(result)
    assert result["production_approved"] is False
