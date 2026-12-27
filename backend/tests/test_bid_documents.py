"""In-memory originals only. No external services, OCR, or fixture files."""

import json
import subprocess
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services import commercial_bid_documents as documents
from app.services.commercial_bid_documents import inspect_document


def packed(entries):
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return data.getvalue()


def word(body):
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    return packed({"word/document.xml": xml})


def paragraph(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def workbook(configure):
    book = Workbook()
    sheet = book.active
    sheet.title = "采购条件"
    configure(sheet)
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def pdf(*texts, encrypted=False):
    doc = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for text in texts:
        page = doc.add_blank_page(width=320, height=480)
        if text is None:
            continue
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        source = DecodedStreamObject()
        source.set_data(f"BT /F1 12 Tf 20 220 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = source
    if encrypted:
        doc.encrypt("test-only")
    data = BytesIO()
    doc.write(data)
    return data.getvalue()


def warning(report, term):
    assert not report["complete"]
    assert any(term in message and "待核" in message for message in report["warnings"]), report


def test_word_preserves_order_titles_merges_and_byte_digest():
    body = (
        paragraph("项目报名")
        + '<w:tbl><w:tr><w:trPr><w:tblHeader/></w:trPr>'
        + '<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>'
        + paragraph("资格要求") + "</w:tc></w:tr>"
        + '<w:tr><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr>'
        + paragraph("A") + "</w:tc><w:tc>" + paragraph("材料原件")
        + "</w:tc></w:tr></w:tbl>" + paragraph("提交地点")
    )
    raw = word(body)
    report = inspect_document("采购.DOCX", raw)
    assert report["digest"] == sha256(raw).hexdigest()
    assert report["format"] == "docx" and report["version"]
    assert report["complete"] and not report["warnings"]
    assert json.loads(json.dumps(report)) == report
    assert [r["text"] for r in report["rows"]] == ["项目报名", "资格要求", "A ｜ 材料原件", "提交地点"]
    assert all(r["page"] == 1 for r in report["rows"])
    assert "表头" in report["rows"][1]["location"]
    assert "横向合并" in report["rows"][1]["location"]
    assert "纵向合并" in report["rows"][2]["location"]
    assert inspect_document("other.docx", raw) == report
    assert inspect_document("采购.docx", word(body + paragraph("新增")))["digest"] != report["digest"]


def test_nested_word_table_is_not_silently_flattened_or_duplicated():
    nested = "<w:tbl><w:tr><w:tc>" + paragraph("内表") + "</w:tc></w:tr></w:tbl>"
    raw = word("<w:tbl><w:tr><w:tc>" + paragraph("外表") + nested + "</w:tc></w:tr></w:tbl>")
    result = inspect_document("test.docx", raw)
    warning(result, "嵌套表格")
    assert [r["text"] for r in result["rows"]] == ["外表"]


def test_excel_preserves_headers_coordinates_merged_cells_and_visible_sheets():
    def configure(sheet):
        sheet.append(["标包", "证明"])
        sheet.append(["01", "服务证明"])
        sheet.merge_cells("B2:C2")
        sheet.parent.create_sheet("须知")["C7"] = "按期提交"

    report = inspect_document("响应.xlsx", workbook(configure))
    assert report["complete"] and not report["warnings"]
    header, row, note = report["rows"]
    assert header["text"] == "标包 ｜ 证明"
    assert "采购条件!A1" in header["location"]
    assert "01" in row["text"] and "合并 B2:C2" in row["location"]
    assert "须知!C7" in note["location"] and note["page"] == 1


def test_hidden_sheet_and_uncached_formula_are_not_answers():
    def configure(sheet):
        sheet.append(["条件", "数量"])
        sheet.append(["培训", "=SUM(B3:B4)"])
        other = sheet.parent.create_sheet("私人笔记")
        other["B2"] = "绝不带出"
        other.sheet_state = "hidden"

    result = inspect_document("条件.xlsx", workbook(configure))
    warning(result, "公式")
    warning(result, "隐藏工作表")
    content = json.dumps(result, ensure_ascii=False)
    assert "SUM" not in content and "绝不带出" not in content and "私人笔记" not in content


def test_pdf_preserves_exact_page_and_position():
    result = inspect_document("terms.PDF", pdf("Lot A", "Lot B"))
    assert result["complete"] and not result["warnings"]
    assert [(r["page"], r["text"]) for r in result["rows"]] == [(1, "Lot A"), (2, "Lot B")]
    assert "第 2 页" in result["rows"][1]["location"]


def test_pdf_blank_and_low_text_do_not_hide_readable_pages():
    result = inspect_document("terms.pdf", pdf(None, "X", "Delivery date"))
    warning(result, "第 1 页")
    warning(result, "置信度低")
    assert result["rows"][-1]["page"] == 3


def test_pdf_encrypted_and_timeout_fail_closed(monkeypatch):
    data = pdf("Confidential text", encrypted=True)
    report = inspect_document("private.pdf", data)
    warning(report, "加密")
    assert report["rows"] == []

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("pdf", 6)

    monkeypatch.setattr(documents.subprocess, "run", fail)
    warning(inspect_document("sample.pdf", data), "超时")


@pytest.mark.parametrize("name,raw,reason", [
    ("secret.docx", b"\xd0\xcf\x11\xe0", "加密"),
    ("broken.xlsx", b"PK\x03\x04bad", "损坏"),
    ("broken.pdf", b"not a PDF", "格式不符"),
    ("unknown.zip", b"PK", "不支持"),
    ("empty.docx", b"", "为空"),
    ("too-large.xlsx", b"0" * (documents.MAX_BYTES + 1), "5 MiB"),
    ("traversal.docx", packed({"../denied": b""}), "不支持"),
    ("damaged.docx", packed({"word/document.xml": '<!DOCTYPE x><x/>'}), "损坏"),
    ("huge.docx", packed({"word/document.xml": "a" * (documents.MAX_EXPANDED + 1)}), "解包超限"),
    ("blank.docx", word(paragraph(" ")), "未找到"),
])
def test_corrupt_untrusted_or_empty_input(name, raw, reason):
    report = inspect_document(name, raw)
    warning(report, reason)
    assert not report["rows"]
    assert report["digest"] == sha256(raw).hexdigest()


def test_truncation_does_not_imply_complete_coverage():
    raw = word(paragraph("示例条款") * (documents.MAX_ROWS + 1))
    report = inspect_document("many.docx", raw)
    warning(report, "行数")
    assert len(report["rows"]) == documents.MAX_ROWS
    assert report["rows"][0]["location"] != report["rows"][-1]["location"]


def test_untrusted_spreadsheet_range_is_not_expanded_or_displayed():
    def configure(sheet):
        sheet.append(["包号", "要求"])
        sheet["A10001"] = "范围外"

    result = inspect_document("报价.xlsx", workbook(configure))
    warning(result, "行列范围超限")
    assert len(result["rows"]) == 1
    assert "范围外" not in str(result)


def test_word_control_characters_and_overlong_rows_are_not_silently_removed():
    raw = word(paragraph("首行") + paragraph("金额\u202e21") + paragraph("a" * 1201))
    result = inspect_document("核查.docx", raw)
    warning(result, "控制字符")
    warning(result, "单行上限")
    assert [row["text"] for row in result["rows"]] == ["首行"]


def test_too_many_pdf_pages_is_an_explicit_coverage_gap():
    data = pdf(*([None] * (documents.MAX_PAGES + 1)))
    result = inspect_document("长文档.pdf", data)
    warning(result, "页数超限")
    assert not result["rows"]
