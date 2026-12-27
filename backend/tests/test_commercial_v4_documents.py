"""Synthetic documents and project-scoped HTTP tests. Native test requires opted-in local helper."""

import base64
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest
from app.services import commercial_v4_documents as review
from app.services import commercial_v4_documents_extraction as extractor
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle
from test_bid_documents import paragraph, pdf, word, workbook
from test_commercial_v3_volumes import Reader, part
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import STAMP, channel, ok  # noqa: F401
from test_r22_bids import desk  # noqa: F401


def file(name, raw):
    return {
        "name": name,
        "digest": sha256(raw).hexdigest(),
        "content": base64.b64encode(raw).decode(),
    }


class Panel:
    def __init__(self, d):
        self.desk = d
        self.source = Reader(d)
        self.url = d.url + "/inspection"
        self.state = self.get()

    def get(self, actor="admin"):
        return ok(self.desk.req(actor, "GET", self.url))

    @property
    def doc(self):
        return self.state["documents"][-1]

    def send(self, action, actor="admin", code=200, **values):
        params = {
            "basis": self.state["basis"],
            "expected_revision": self.state["revision"],
            "action": action,
            "idempotency_key": uuid4().hex,
            **values,
        }
        if action in {"index", "page", "ocr"}:
            params["volume"] = self.source.book["id"]
            if action != "index":
                params["document"] = self.doc["id"]
        r = self.desk.req(actor, "POST", self.url, params)
        assert r.status_code == code, r.text[:350]
        if code == 200:
            self.state = r.json()
        return r.json()


def test_415_418_pdf_physical_label_and_missing_pages():
    src = PdfReader(BytesIO(pdf("Cover", None, "Terms apply", None)))
    writer = PdfWriter()
    for page in src.pages:
        writer.add_page(page)
    writer.set_page_label(0, 1, style=PageLabelStyle.LOWERCASE_ROMAN)
    writer.set_page_label(2, 3, style=PageLabelStyle.DECIMAL)
    buf = BytesIO()
    writer.write(buf)
    record = extractor.extract("sample.pdf", buf.getvalue())
    assert record["pages"][2]["label"] == "1"
    assert record["rows"][1]["page"] == 3
    assert [p["physical"] for p in record["pages"] if p["status"] != "read"] == [2, 4]


def test_416_426_digest_binding_and_impact(desk, monkeypatch):  # noqa: F811
    p = Panel(desk)
    raw = pdf("Must provide training")
    p.source.register([part(raw)])
    p.source.parse(raw)
    p.send("index", **file("1-1.pdf", pdf("wrong file")), code=409)
    p.send("index", **file("1-1.pdf", raw))
    assert p.doc["rows"][0]["impact"]["ref"] == p.source.rows[0]["ref"]
    p.send("page", page=1, **file("1-1.pdf", pdf("wrong file")), code=409)
    monkeypatch.delenv("AF_DOCUMENT_VISION", raising=False)
    p.send("ocr", page=1, **file("1-1.pdf", raw), code=503)
    assert not p.get()["renderer"]
    assert not desk.req("external", "GET", p.url).is_success
    ref = p.doc["rows"][0]["ref"]
    p.source.new("Replacement", replaces=p.source.book["id"])
    assert p.get()["documents"] == []
    result = p.send("locate", refs=[ref])
    assert result["locators"] == [{"ref": ref, "issue": "unavailable"}]


def test_422_423_office_ignores_deleted_terms_hidden_values_and_formula():
    def setup(sheet):
        sheet.append(["Gross", "=3+8"])
        sheet.append(["Secret"])
        sheet.row_dimensions[2].hidden = True
        sheet.merge_cells("A1:A2")
        sheet["A1"].number_format = "0.000"
        sheet.parent.create_sheet("Other").append(["Gross"])

    rows = extractor.extract("values.xlsx", workbook(setup))["rows"]
    assert (
        rows[0]["location"].endswith("!A1")
        and rows[0]["merge"] == "A1:A2"
        and rows[0]["number_format"] == "0.000"
    )
    assert (
        rows[1]["mode"] == "formula"
        and not rows[1]["cached"]
        and rows[1]["text"] != "0"
    )
    assert rows[2]["mode"] == "hidden" and "Secret" not in str(rows)
    assert rows[3]["location"] == "Other!A1"
    raw = word(
        paragraph("Current")
        + "<w:p><w:del><w:r><w:delText>Penalty</w:delText></w:r></w:del><w:ins><w:r><w:t>Waived</w:t></w:r></w:ins></w:p>"
    )
    rows = extractor.extract("terms.docx", raw)["rows"]
    assert [row["mode"] for row in rows] == ["text", "deleted", "inserted"]


def test_424_425_427_428_429_no_auto_chaining_or_claim_acceptance(desk):  # noqa: F811
    p = Panel(desk)
    p.source.new("General terms")
    p.send(
        "index",
        **file(
            "Annex 1.docx",
            word(
                paragraph("Not payable USD 123")
                + paragraph("Unless signed")
                + paragraph("See Annex 2")
            ),
        ),
    )
    a, b, c = p.doc["rows"]
    p.send("index", **file("Annex 2.docx", word(paragraph("Additional services"))))
    d = p.doc["rows"][0]
    assert p.state["documents"][0]["rows"][2]["candidates"] == [p.doc["id"]]
    p.send("link", ref=c["ref"], target=d["ref"], reason="See annex")
    p.send("link", ref=d["ref"], target=c["ref"], reason="Cycle", code=409)
    p.send(
        "supersede", ref=b["ref"], target=d["ref"], reason="Signed addendum", code=422
    )
    p.send(
        "supersede",
        ref=b["ref"],
        target=d["ref"],
        reason="Signed addendum",
        published=STAMP.isoformat(),
    )
    assert not p.state["documents"][0]["rows"][1]["usable"]
    check = p.send(
        "quote",
        ref=a["ref"],
        start=0,
        end=len(a["text"]),
        value="Payable USD 123",
        budget=16,
    )["check"]
    assert (
        check["manual"] and not check["segments"] and check["status"] == "insufficient"
    )
    check = p.send("quote", ref=d["ref"], start=0, end=len(d["text"]), value=d["text"])[
        "check"
    ]
    assert check["status"] == "review"
    manifest = p.send("locate", refs=[d["ref"]])["locators"]
    assert "services" not in str(manifest) and manifest[0]["ref"] == d["ref"]


@pytest.mark.skipif(
    not extractor.renderer(), reason="Optional local macOS page helper is disabled"
)
def test_417_421_native_rotation_and_header():
    book = PdfReader(BytesIO(pdf("Column Price", "Column Price", "Column Price")))
    writer = PdfWriter()
    for n, source in enumerate(book.pages):
        page = writer.add_page(source)
        page.replace_contents(page.get_contents())
        if n == 2:
            page.rotate(90)
    buf = BytesIO()
    writer.write(buf)
    first, second, rotated = [
        extractor.page(buf.getvalue(), i, 90 if i == 3 else 0)["lines"][0]
        for i in (1, 2, 3)
    ]
    assert abs(first["bbox"][0] - rotated["bbox"][1]) < 0.001
    assert abs(first["bbox"][2] - rotated["bbox"][3]) < 0.001
    doc = {"id": "A"}
    assert review.same_header(doc, {**first, "page": 1}, doc, {**second, "page": 2})
    assert not review.same_header(
        doc, {**first, "page": 1}, doc, {**second, "page": 2, "text": "Column Quantity"}
    )


@pytest.mark.skipif(
    not extractor.renderer(), reason="Optional local macOS OCR helper is disabled"
)
def test_419_420_native_ocr_overlay_separate_reviewer_and_expiry(desk, monkeypatch):  # noqa: F811
    img = Image.new("RGB", (600, 400), "white")
    ImageDraw.Draw(img).text(
        (20, 40),
        "Invoice total USD 2345",
        font=ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 38),
        fill="black",
    )
    buf = BytesIO()
    img.save(buf, format="PDF")
    raw = buf.getvalue()
    panel = Panel(desk)
    panel.source.register([part(raw)])
    panel.send("index", **file("1-1.pdf", raw))
    assert panel.doc["pages"][0]["status"] == "image"
    panel.send("ocr", page=1, **file("1-1.pdf", raw))
    assert panel.state["preview"]["seconds"] == 120 and "preview" not in panel.get()
    row = panel.doc["rows"][0]
    assert "2345" in row["text"] and row["manual"] and row["words"] and row["bbox"]
    panel.send(
        "correct", ref=row["ref"], reason="Clarification", value="Confirmed USD 2345"
    )
    proposal = panel.doc["rows"][0]["correction"]["id"]
    panel.send(
        "verify",
        ref=row["ref"],
        proposal=proposal,
        reason="Independent check",
        code=403,
    )
    monkeypatch.setattr(review.bids, "clock", lambda: STAMP + timedelta(hours=25))
    panel.send(
        "verify",
        "editor",
        ref=row["ref"],
        proposal=proposal,
        reason="Too late",
        code=409,
    )
    panel.send(
        "correct", ref=row["ref"], reason="Fresh check", value="Confirmed USD 2345"
    )
    inspection = panel.doc["rows"][0]["inspection"]
    if inspection["required"]:
        panel.send(
            "verify",
            "editor",
            ref=row["ref"],
            proposal=panel.doc["rows"][0]["correction"]["id"],
            reason="Missing source confirmation",
            code=422,
        )
    panel.send(
        "verify",
        "editor",
        ref=row["ref"],
        proposal=panel.doc["rows"][0]["correction"]["id"],
        source_check=inspection["proof"],
        checked_facts="USD 2345",
        reason="Independent check",
    )
    final = panel.doc["rows"][0]
    assert (
        final["text"] == row["text"]
        and final["verified"]
        and final["effective"] == "Confirmed USD 2345"
    )


def test_pdf_workers_preserve_legacy_protocol_during_rolling_restarts():
    import json
    import subprocess
    import sys

    raw = pdf("One versioned clause")
    path = extractor.docs.__file__
    args = [sys.executable, "-I", "-B", path]

    def worker(mode):
        result = subprocess.run(
            [*args, mode], input=raw, capture_output=True, timeout=6, check=True, env={}
        )
        return json.loads(result.stdout)

    rows, warnings, limited = worker("--inspect-pdf")
    assert len(rows) == 1 and not warnings and not limited
    current = worker("--inspect-pdf-details")
    assert current[:3] == [rows, warnings, limited]
    assert current[3][0]["physical"] == 1
