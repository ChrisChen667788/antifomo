import base64
from uuid import UUID

from fastapi import HTTPException
import pytest
from app.schemas.commercial_intelligence import SourceUpdate
from app.schemas.commercial_signal_evidence import AttachmentImport, DuplicateChoice
from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as filing
from test_commercial_intelligence import ctx, source, import_doc, GOLD


def test_attachment_bytes_versions_acl_and_page_lineage(ctx):
    src = source(ctx, readable_scope="body_and_attachments")
    notice = import_doc(ctx, src)["signals"][0]
    sid, actor = UUID(notice["id"]), ctx["owner"]
    raw = "封皮\f资格要求：具备行业经验"
    p = AttachmentImport(
        revision_id=notice["revision_id"],
        url="https://fixture.example/a.txt",
        filename="附件.txt",
        content_base64=base64.b64encode(raw.encode()).decode(),
        expected_version=0,
        page_no=2,
    )
    with ctx["factory"]() as db:
        a = filing.add_attachment(db, actor, sid, p)
        assert a["text"] == "资格要求：具备行业经验" and a["page_no"] == 2
        assert a["parsed_fields"]["eligibility"] == "具备行业经验"
        assert filing.add_attachment(db, actor, sid, p)["id"] == a["id"]
        b = filing.add_attachment(
            db,
            actor,
            sid,
            p.model_copy(
                update={
                    "expected_version": 1,
                    "content_base64": base64.b64encode("封皮\f资格要求：具备软件资质".encode()).decode(),
                }
            ),
        )
        assert (
            b["previous_id"] == a["id"] and b["sha256"] != a["sha256"] and b["changed_fields"] == ["eligibility"]
        )
        empty = filing.add_attachment(
            db, actor, sid, p.model_copy(update={"expected_version": 2, "content_base64": "AA=="})
        )
        assert empty["parse_status"] == "needs_manual_review"
        assert [v["version"] for v in filing.list_attachments(db, actor, sid)["items"]] == [3, 2, 1]
        assert intel.get_signal(db, actor, sid)["revision_id"] == notice["revision_id"]
        assert filing.attachment(db, actor, UUID(a["id"]))["content_base64"] == p.content_base64
        with pytest.raises(HTTPException):
            filing.attachment(db, ctx["stranger"], UUID(a["id"]))
        with pytest.raises(HTTPException):
            filing.add_attachment(db, actor, sid, p)
        intel.update_source(
            db,
            actor,
            UUID(src["id"]),
            SourceUpdate(**{**src["config"], "readable_scope": "body_only"}, expected_revision=1),
        )
        with pytest.raises(HTTPException):
            filing.attachment(db, actor, UUID(a["id"]))


def test_manual_near_merge_and_split_survives_refresh(ctx):
    src = source(ctx)
    base = GOLD[15]
    a = import_doc(ctx, src, base)["signals"][0]
    b = import_doc(
        ctx,
        src,
        {**base, "id": "near", "title": base["title"] + "（发布）", "body": base["body"] + "\n补充：公告转载。"},
    )["signals"][0]
    c = import_doc(ctx, src, {**base, "id": "another", "body": base["body"].replace("包号：", "包号：第二包")})[
        "signals"
    ][0]
    aid = UUID(a["id"])
    with ctx["factory"]() as db:
        actor = ctx["owner"]
        opts = filing.duplicates(db, actor, aid)["items"]
        assert any(v["other_signal_id"] == b["id"] and v["status"] == "candidate" for v in opts)
        p = DuplicateChoice(
            other_signal_id=b["id"], decision="merged", reason="核对主体与标段", expected_version=0
        )
        assert filing.decide(db, actor, aid, p)["version"] == 1
        assert filing.decide(db, actor, aid, p)["version"] == 1
        rows = intel.list_signals(db, actor, ctx["space"])
        assert any({r["id"], *r["duplicate_signal_ids"]} == {a["id"], b["id"]} for r in rows)
        filing.decide(db, actor, aid, p.model_copy(update={"decision": "separate", "expected_version": 1}))
        if a["facts"]["package_number"]["value"]:
            with pytest.raises(HTTPException):
                filing.decide(db, actor, aid, p.model_copy(update={"other_signal_id": UUID(c["id"])}))
    import_doc(
        ctx, src, {**base, "id": "near", "title": base["title"], "body": base["body"]}, idempotency_key="refresh"
    )
    with ctx["factory"]() as db:
        rows = intel.list_signals(db, actor, ctx["space"])
        assert not any({a["id"], b["id"]}.issubset({r["id"], *r["duplicate_signal_ids"]}) for r in rows)
        assert any(v["status"] == "separate" for v in filing.duplicates(db, actor, aid)["items"])


def test_collection_method_authorization_and_agency(ctx):
    src = source(ctx, collection_method="registered_http")
    with pytest.raises(HTTPException):
        import_doc(ctx, src)
    assert intel._extract("采购人：甲方\n采购代理机构：乙方")["buyer"]["value"] == "甲方"
    assert intel._extract("采购代理机构：乙方")["agency"]["value"] == "乙方"


def test_replacing_attachment_without_choosing_readers_keeps_the_existing_scope(ctx):
    src = source(ctx, readable_scope="body_and_attachments")
    notice = import_doc(ctx, src)["signals"][0]
    sid, owner = UUID(notice["id"]), ctx["owner"]
    base = dict(revision_id=notice["revision_id"], url="https://fixture.example/guide.txt",
                filename="说明.txt", content_base64=base64.b64encode(b"version 1").decode())
    with ctx["factory"]() as db:
        original = filing.add_attachment(db, owner, sid, AttachmentImport(
            **base, expected_version=0, reader_ids=[owner.user_id]))
        upload = AttachmentImport(**{**base, "content_base64":base64.b64encode(b"version 2").decode()}, expected_version=1)
        replaced = filing.add_attachment(db, owner, sid, upload)
        assert replaced["reader_ids"] == original["reader_ids"] == [str(owner.user_id)]
        assert filing.add_attachment(db, owner, sid, upload)["id"] == replaced["id"]
        assert filing.list_attachments(db, ctx["editor"], sid)["items"] == []
        # Selecting team visibility for a new version must remain an explicit owner decision.
        broad = filing.add_attachment(db, owner, sid, AttachmentImport(
            **base, expected_version=2, reader_ids=[]))
        assert broad["reader_ids"] == []


def test_inbox_finds_older_visible_notices_after_one_hundred_more_recent_entries(ctx):
    from app.api.commercial_triage import inbox

    src = source(ctx)
    older = import_doc(ctx, src)["signals"][0]
    restricted = source(ctx, idempotency_key="owner-only", audience="owner")
    for i in range(100):
        import_doc(ctx, restricted, {"id": f"private-{i}", "title": "独立采购", "body": f"项目编号：private-{i}"})
    with ctx["factory"]() as db:
        # A fresh actor (no triage yet) must still be able to find the old public entry.
        for rows in (intel.list_signals(db, ctx["editor"], ctx["space"]),
                     inbox(ctx["space"], "all", ctx["editor"], db)["items"]):
            assert len(rows) == 1 and (rows[0].get("signal_id") or rows[0]["id"]) == older["id"]
        assert len(inbox(ctx["space"], "all", ctx["owner"], db)["items"]) == 101
