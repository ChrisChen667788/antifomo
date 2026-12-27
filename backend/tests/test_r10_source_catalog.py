from io import BytesIO
from uuid import UUID

import pytest
from app.schemas.commercial_signal_evidence import AttachmentCapture
from app.services import commercial_attachment_capture as capture
from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as filing
from app.services.commercial_attachment_rows import located_rows
from app.services.commercial_source_parsers import parse_site_page
from fastapi import HTTPException
from openpyxl import Workbook
from pypdf import PdfWriter
from test_commercial_intelligence import ctx, import_doc, source  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def test_catalog_registration_and_scope(team):  # noqa: F811
    req, ids = team
    path = "/api/commercial/spaces/" + ids["space"] + "/source-catalog"
    columns = req("editor", "GET", path).json()
    assert len(columns) == 7 and any(item["parser_key"] == "ggzy" for item in columns)
    assert req("external", "GET", path).status_code == 403
    cmd = {"authorization_ref": "试点来源依据"}
    assert req("editor", "POST", path + "/hebut/register", cmd).status_code == 403
    source = req("admin", "POST", path + "/hebut/register", cmd)
    assert source.is_success, source.text
    assert (
        req("admin", "POST", path + "/hebut/register", cmd).json()["id"]
        == source.json()["id"]
    )
    assert source.json()["config"]["path_prefixes"] == ["/cggg"]
    trading = req("admin", "POST", path + "/ggzy-national/register", cmd)
    assert trading.is_success, trading.text
    assert trading.json()["config"]["path_prefixes"] == ["/index.html", "/information/deal/html"]
    assert req("admin", "POST", path + "/unknown/register", cmd).status_code == 404


def test_new_portals_scope_and_multipackage_rows():
    entry = "https://www.ccgp.gov.cn/cggg/zygg/gkzb/"
    link = "202611/t20261128_12345.htm"
    result = parse_site_page(
        f'<ul class="c_list_bid"><li><a href="{link}">公共数据平台升级招标公告</a></li></ul>',
        entry,
        "ccgp",
    )
    assert result["links"] == [entry + link]
    hb = "https://zbcg.hebut.edu.cn/cggg/"
    detail = "a" * 32 + ".htm"
    result = parse_site_page(
        f'<a href="{detail}">软件采购项目的招标公告</a><a href="/news/1">其他新闻</a>',
        hb,
        "hebut",
    )
    assert result["links"] == [hb + detail]
    with pytest.raises(ValueError):
        parse_site_page(
            "<body>页面布局改变</body>", hb + detail, "hebut", expected="detail"
        )
    wb = Workbook()
    sheet = wb.active
    sheet.title = "采购清单"
    sheet.append(["包号", "采购标的", "预算"])
    sheet.append(["01", "硬件", 15])
    sheet.append(["02", "软件", 20])
    stream = BytesIO()
    wb.save(stream)
    rows, error = located_rows(stream.getvalue(), "清单.xlsx")
    assert error is None
    assert [(r["table"], r["row"], r["lot"]) for r in rows] == [
        ("采购清单", 2, "01"),
        ("采购清单", 3, "02"),
    ]
    assert "硬件" not in rows[1]["quote"] and "20" in rows[1]["quote"]
    assert located_rows(b"unreadable", "a.xlsx") == ([], "table_unreadable")
    pdf = PdfWriter()
    pdf.add_blank_page(width=100, height=100)
    out = BytesIO()
    pdf.write(out)
    assert filing.extract_page(out.getvalue(), "扫描.pdf", 1) == ("", 1)


def test_capture_only_the_link_in_the_current_authorized_revision(ctx, monkeypatch):  # noqa: F811
    src = source(ctx, readable_scope="body_and_attachments")
    notice = import_doc(ctx, src)["signals"][0]
    sid = UUID(notice["id"])
    url = "https://fixture.example/table.csv"
    cmd = AttachmentCapture(
        revision_id=notice["revision_id"], url=url, expected_version=0
    )
    csv = "包号,采购标的\n01,软件\n02,硬件".encode()
    calls = []

    def origin(target, config):
        calls.append(target)
        return csv

    monkeypatch.setattr(capture, "read_file", origin)
    with ctx["factory"]() as db:
        with pytest.raises(HTTPException):
            capture.capture(db, ctx["stranger"], sid, cmd)
        with pytest.raises(HTTPException, match="attachment_not_in_revision"):
            capture.capture(db, ctx["owner"], sid, cmd)
        assert calls == []
        # Model a link emitted by the authorized fetch parser; manual imports have no attachments.
        original = intel.get_signal

        def linked(*args):
            return {**original(*args), "attachments": [{"url": url}]}

        monkeypatch.setattr(intel, "get_signal", linked)
        record = capture.capture(db, ctx["owner"], sid, cmd)
        assert (
            record["table_rows"][1]["lot"] == "02"
            and record["table_rows"][1]["row"] == 3
        )
        assert not record["review_reason"] and calls == [url]
        assert capture.capture(db, ctx["owner"], sid, cmd)["id"] == record["id"]


def test_submission_modes_preserve_scope_and_sender(ctx):  # noqa: F811
    from app.schemas.commercial_intelligence import ManualImport

    exact = source(ctx, origin_mode="known_link", collection_method="authorized_import")
    cmd = ManualImport(
        url="https://fixture.example/unlisted",
        title="成员提交记录",
        body="原文",
        authorization_ref="演练授权",
        idempotency_key="record-01",
    )
    with ctx["factory"]() as db:
        with pytest.raises(HTTPException, match="source_known_link_mismatch"):
            intel.manual_import(db, ctx["editor"], UUID(exact["id"]), cmd)
        allowed = cmd.model_copy(update={"url": exact["config"]["entry_url"]})
        res = intel.manual_import(db, ctx["editor"], UUID(exact["id"]), allowed)
        assert res["captured"] == 1
        pushed = source(
            ctx,
            origin_mode="authorized_push",
            collection_method="authorized_import",
            idempotency_key="integration",
        )
        with pytest.raises(HTTPException, match="source_push_principal_mismatch"):
            intel.manual_import(db, ctx["editor"], UUID(pushed["id"]), cmd)
        assert (
            intel.manual_import(db, ctx["owner"], UUID(pushed["id"]), cmd)["captured"]
            == 1
        )
