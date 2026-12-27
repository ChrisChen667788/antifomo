"""2.304. Synthetic originals through the authenticated team API and scratch DB."""

import base64
import json
from hashlib import sha256

from sqlalchemy import select

from app.db.session import get_db
from app.main import app
from app.models.commercial_work_record import WorkRecordRevision
from app.services import commercial_bid_documents as docs
from test_bid_documents import paragraph, pdf, word, workbook
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel  # noqa: F401
from test_r22_bids import EDITION, desk  # noqa: F401


def encoded(name, data):
    return {"filename": name, "content": base64.b64encode(data).decode("ascii")}


def original(text=EDITION["text"]):
    return encoded("采购.DOCX", word(paragraph(text)))


def payload(desk, files=None, expected=None):
    originals = files or [original()]
    return {
        "basis": desk.data["basis"],
        "expected_revision": desk.data["revision"],
        "documents": originals,
        "expected_files": expected or [f["filename"] for f in originals],
    }


def preview(desk, args, status=200):
    response = desk.req("admin", "POST", desk.url + "/documents/preview", args)
    assert response.status_code == status, response.text[:220]
    assert "no-store" in response.headers["Cache-Control"]
    for file in args["documents"]:
        assert file["content"] not in response.text
    return response.json()


def submit(desk, args, report, **kw):
    metadata = {k: v for k, v in EDITION.items() if k not in ("page", "text")}
    return desk.send("edition", **{
        **metadata, **args, "preview_checksum": report["coverage"]["checksum"], **kw,
    })


def test_originals_round_trip_team_mode_and_no_binary_retention(desk):
    files = [
        original(),
        encoded("response.xlsx", workbook(lambda sheet: sheet.append(["ID", "Terms"]))),
        encoded("notice.pdf", pdf("Original terms")),
    ]
    args = payload(desk, files)
    report = preview(desk, args)
    assert report["basis"] == args["basis"] and report["revision"] == 0
    assert desk.refresh()["revision"] == 0 and not desk.data["books"]
    cov = report["coverage"]
    assert cov["complete"] and cov["can_import"] and cov["row_count"] == 3
    assert [x["format"] for x in cov["files"]] == ["docx", "xlsx", "pdf"]
    assert cov["files"][0]["digest"] == sha256(base64.b64decode(files[0]["content"])).hexdigest()
    assert all(f["version"] == docs.VERSION for f in cov["files"])
    assert "response.xlsx" in report["rows"][1]["location"]
    assert "第 1 页" in report["rows"][2]["location"]
    result = submit(desk, args, report, idempotency_key="same")
    assert result == submit(desk, args, report, idempotency_key="same")
    assert desk.book["coverage"] == cov
    assert [r["location"] for r in desk.book["rows"]] == [r["location"] for r in report["rows"]]
    assert [r["text"] for r in desk.book["rows"]] == [r["text"] for r in report["rows"]]
    session = app.dependency_overrides[get_db]()
    try:
        history = json.dumps(list(next(session).scalars(select(WorkRecordRevision.data))))
        for file in files:
            assert file["content"] not in str(result) and file["content"] not in history
    finally:
        session.close()


def test_missing_and_scan_cannot_grant_full_coverage_or_proceed(desk):
    args = payload(desk, [original(), encoded("Scan.pdf", pdf(None))],
                   ["采购.docx", "scan.pdf", "附件三.xlsx"])
    report = preview(desk, args)
    cov = report["coverage"]
    assert not cov["complete"] and cov["can_import"]
    assert cov["missing"] == ["附件三.xlsx"]
    assert any("扫描" in v for v in cov["files"][1]["warnings"])
    submit(desk, args, report)
    desk.assign()
    desk.answer()
    desk.approve()
    assert desk.book["counts"]["accepted"] == 1 and not desk.book["ready"]
    desk.decide(code=409)
    desk.decide(proceed=False)


def test_preview_mismatch_old_versions_and_forged_rows_fail_closed(desk):
    args = payload(desk)
    report = preview(desk, args)
    submit(desk, args, report, documents=[original("Changed clause")], code=409)
    submit(desk, args, report, expected_files=["new.pdf"], code=409)
    submit(desk, args, report, text="forged", page=1, code=422)
    submit(desk, args, report, coverage={"complete": True}, code=422)
    submit(desk, args, report, rows=[{"text": "forged"}], code=422)
    assert desk.refresh()["revision"] == 0
    submit(desk, args, report)
    assert desk.book["sha256"] == report["coverage"]["files"][0]["digest"]
    first = desk.book["id"]
    preview(desk, args, 409)
    submit(desk, args, report, code=409, replace=first)
    desk.assign()
    desk.answer()
    desk.approve()
    assert desk.book["ready"]
    desk.decide()
    assert desk.book["checksum"]
    update = payload(desk, [original("New requirement")])
    changed = preview(desk, update)
    submit(desk, update, changed, replace=first)
    assert desk.book["supersedes"]["id"] == first and not desk.book["decision_live"]
    assert not desk.book["ready"] and "response" not in desk.row


def test_excerpt_can_proceed_internally_without_full_coverage(desk):
    desk.edition()
    desk.assign()
    desk.answer()
    desk.approve()
    desk.decide()
    assert desk.book["ready"] and desk.book["decision_live"]
    assert desk.book["coverage"]["mode"] == "excerpt"
    assert not desk.book["coverage"]["complete"]


def test_preview_caps_and_failures_never_persist_or_echo_originals(desk):
    first = original()
    for files in (
        [first, dict(first, filename="alias.docx")],
        [first, dict(original("second"), filename="采购.docx")],
        [dict(first, filename="../terms.docx")],
        [dict(first, filename="mine.txt")],
        [dict(first, content="private_invalid**")],
        [dict(first, unexpected="field")],
    ):
        preview(desk, payload(desk, files), 422)
    preview(desk, payload(desk, expected=["test.pdf", "TEST.PDF"]), 422)
    big = encoded("large.docx", b"x" * docs.MAX_BYTES)
    preview(desk, payload(desk, [big, first]), 413)
    preview(desk, payload(desk, [big, encoded("next.pdf", b"z" * 200000)]), 413)
    for file in (
        encoded("empty.pdf", pdf(None)),
        encoded("large.docx", word(paragraph("clause") * 81)),
        encoded("long-row.docx", word(paragraph("Readable") + paragraph("X" * 1201))),
    ):
        args = payload(desk, [file])
        report = preview(desk, args)
        assert not report["coverage"]["can_import"]
        assert report["coverage"]["warnings"]
        submit(desk, args, report, code=422)
    assert desk.refresh()["revision"] == 0


def test_authentication_and_role_checked_before_parsing(desk, monkeypatch):
    args = payload(desk)
    url = desk.url + "/documents/preview"
    assert desk.req("external", "POST", url, args).status_code in (403, 404)
    assert desk.req("admin", "GET", url).status_code == 403
    # The fixture administrator also has a sales persona by default.
    desk.c["staff"]("admin", "manager", "deny")
    desk.c["staff"]("admin", "sales", "deny")

    def forbidden(*a):
        raise AssertionError("parsed before authorisation")

    monkeypatch.setattr(docs, "inspect_document", forbidden)
    preview(desk, args, 403)
    desk.send("edition", **{k: v for k, v in EDITION.items() if k not in ("text", "page")},
              **args, preview_checksum="a"*64, code=403)
