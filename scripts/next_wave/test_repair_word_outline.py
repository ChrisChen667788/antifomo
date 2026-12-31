"""No native applications. Synthetic PDF objects, deterministic layout and font probes."""

import io
import json
from hashlib import sha256
from types import SimpleNamespace

import pagination
import pytest
import repair_word_outline as tool
from enterprise_pagination_sample import sample
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def pdf_bytes(change=None):
    writer = PdfWriter()
    writer.add_metadata({"/Producer": "Microsoft Word"})
    for _ in range(3):
        page = writer.add_blank_page(600, 830)
        stream = DecodedStreamObject()
        stream.set_data(
            b"q BT (example) Tj ET Q" if change != "stamp" else b"q 0 0 50 50 re f Q"
        )
        page[NameObject("/Contents")] = writer._add_object(stream)
    if change == "partial":
        writer.add_outline_item("One", 1)
    elif change == "signature":
        writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Sig")}))
    elif change == "form":
        writer.root_object[NameObject("/AcroForm")] = DictionaryObject()
    elif change == "action":
        writer.add_js("void(0)")
    elif change == "protected":
        writer.encrypt("fixture")
    elif change == "foreign":
        writer.add_metadata({"/Producer": "Test driver"})
    elif change == "derivative":
        writer.add_metadata({"/AntiFOMODerivative": "prior"})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture
def files(tmp_path, monkeypatch):
    docx, pdf, out = [tmp_path / k for k in ("source.docx", "source.pdf", "copy.pdf")]
    docx.write_bytes(sample(2))
    pdf.write_bytes(pdf_bytes())
    rows = tool.office.sections(docx.read_bytes())
    toc = "\n".join([f"{h}...{i}" for i, (h, _) in enumerate(rows, 2)]) + "\n1"
    body = [
        "\n".join([h, *paragraphs, str(i)]) for i, (h, paragraphs) in enumerate(rows, 2)
    ]
    probes = {
        "pdftotext": "\f".join([toc, *body]) + "\f",
        "pdffonts": "name\n-----\nAAAAAA+MicrosoftYaHei TrueType WinAnsi yes yes yes 1 0",
    }

    def render(args, **kwargs):
        assert kwargs["input"].startswith(b"%PDF")
        return SimpleNamespace(stdout=probes[args[0]].encode())

    monkeypatch.setattr(tool.subprocess, "run", render)
    return docx, pdf, out, probes


def run(files):
    return tool.repair(*files[:3], trusted_word_version="16.0", font="Microsoft YaHei")


def test_new_outline_has_real_destinations_and_cannot_count_as_word(files):
    docx, pdf, out, _ = files
    original = pdf.read_bytes()
    report = run(files)
    assert report == json.loads(out.with_suffix(".json").read_text())
    assert (
        pdf.read_bytes() == original
        and sha256(original).hexdigest() == report["native_sha256"]
    )
    assert report["derived_sha256"] == sha256(out.read_bytes()).hexdigest()
    assert report["docx_sha256"] == sha256(docx.read_bytes()).hexdigest()
    assert (
        report["derived_verified"]
        and not report["native_passed"]
        and not report["production_approved"]
    )
    clone = PdfReader(out, strict=True)
    assert list(pagination.entries(clone)) == list(
        zip(pagination.headings(docx.read_bytes()), [2, 3], strict=True)
    )
    with pytest.raises(ValueError):
        pagination.examine(
            "a" * 40, docx.read_bytes(), [("word", "16", out.read_bytes())]
        )


@pytest.mark.parametrize(
    "case",
    [
        "partial",
        "signature",
        "form",
        "action",
        "protected",
        "stamp",
        "foreign",
        "derivative",
    ],
)
def test_refuse_non_plain_input(files, case):
    _, pdf, out, _ = files
    raw = pdf_bytes(case)
    pdf.write_bytes(raw)
    with pytest.raises(ValueError):
        run(files)
    assert (
        pdf.read_bytes() == raw
        and not out.exists()
        and not out.with_suffix(".json").exists()
    )


@pytest.mark.parametrize("case", ["printed", "body", "footer", "font"])
def test_other_faults_block_derivative(files, case):
    _, _, out, probes = files
    if case == "printed":
        probes["pdftotext"] = probes["pdftotext"].replace("...2", "...3")
    if case == "body":
        probes["pdftotext"] = probes["pdftotext"].replace("REF-001-01", "omitted")
    if case == "footer":
        probes["pdftotext"] = probes["pdftotext"].replace("\n2\f", "\n9\f")
    if case == "font":
        probes["pdffonts"] = ""
    with pytest.raises(ValueError):
        run(files)
    assert not out.exists()


@pytest.mark.parametrize("which", ["source", "copy", "json", "link"])
def test_never_replace_source_or_existing_targets(files, which):
    docx, pdf, out, probes = files
    if which == "source":
        out = pdf
    if which == "link":
        out.symlink_to(pdf)
    target = out.with_suffix(".json") if which == "json" else out
    if which in ("copy", "json"):
        target.write_bytes(b"keep")
    before = target.read_bytes()
    with pytest.raises(ValueError):
        run((docx, pdf, out, probes))
    assert target.read_bytes() == before


def test_wrong_written_destination_is_not_published(files, monkeypatch):
    real = PdfWriter.add_outline_item

    def misplaced(writer, title, _page):
        return real(writer, title, 0)

    monkeypatch.setattr(PdfWriter, "add_outline_item", misplaced)
    with pytest.raises(ValueError):
        run(files)
    assert not files[2].exists()
