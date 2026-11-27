import base64
from email.message import EmailMessage
from email.policy import SMTP
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.services.commercial_material_intake import parse
from test_commercial_r7_radar import capture, ok, project, restrict, source
from test_r5_commercial_journey import team  # noqa: F401


def file_input(name, content):
    return {"filename": name, "content_base64": base64.b64encode(content).decode()}


def test_mime_and_webvtt_decode_and_locator():
    mail = EmailMessage()
    mail["Subject"] = "项目澄清"
    mail["From"] = "sender@example.com"
    mail.set_content("核对范围\n\n后续责任", cte="base64")
    mail.add_alternative("<p>HTML副本</p>", subtype="html")
    attached = EmailMessage()
    attached.set_content("客户私密附件")
    mail.add_attachment(attached)
    data = parse(
        **{
            "filename": "x.EML",
            "encoded": file_input("", mail.as_bytes(policy=SMTP))["content_base64"],
        }
    )
    assert data["headers"]["Subject"] == "项目澄清"
    assert [s["text"] for s in data["segments"]] == ["核对范围", "后续责任"]
    vtt = b"\xef\xbb\xbfWEBVTT\n\nNOTE internal note\n\nspeaker-1\n00:04.000 --> 00:08.500 align:start\nline one\nline two"
    data = parse("x.vtt", file_input("", vtt)["content_base64"])
    assert data["segments"] == [
        {"index": 1, "locator": "00:04.000 → 00:08.500", "text": "line one\nline two"}
    ]
    for bad in (b"WEBVTT\n\n00:08.000 --> 00:02.000\nbad", b"WEBVTT\n\nbad", b"?"):
        with pytest.raises(HTTPException) as info:
            parse("x.vtt", file_input("", bad)["content_base64"])
        assert info.value.status_code == 422


def test_identical_material_pins_url_and_authorization_to_each_receipt(team):
    from sqlalchemy import select

    from app.db.session import get_db
    from app.main import app
    from app.models.collector_evidence_entities import CollectorDocumentRevision
    from app.models.commercial_intelligence import IntelligenceSignalRevision, SourceImportReceipt

    req, _ = team
    src = source(team, "industry")
    base = "/api/intelligence/sources/" + src["id"] + "/material-"
    file = file_input("annual.eml", b"Subject: annual\n\npublic selection")
    preview = ok(req("editor", "POST", base + "preview", file))
    first = {
        **file, "title": "范围核准", "selected": [1],
        "expected_sha256": preview["sha256"], "expected_source_revision": preview["source_revision"],
        "url": "https://industry.example/original", "authorization_ref": "会议许可",
    }

    def ingest(cmd):
        return ok(req("editor", "POST", base + "import", cmd))

    updated_url = {**first, "url": "https://industry.example/updated"}
    updated_grant = {**updated_url, "authorization_ref": "内部评审许可"}
    a, b, c = [ingest(cmd) for cmd in (first, updated_url, updated_grant)]
    assert [row["version"] for row in (a, b, c)] == [1, 2, 3]
    assert len({row["signal_id"] for row in (a, b, c)}) == 1
    assert ingest(first) == {**a, "captured": 0}
    session = app.dependency_overrides[get_db]()
    db = next(session)
    try:
        for row, cmd in zip((a, b, c), (first, updated_url, updated_grant)):
            revision_id = UUID(row["revision_id"])
            stored = db.scalar(select(IntelligenceSignalRevision).where(IntelligenceSignalRevision.revision_id == revision_id))
            assert stored.payload["url"] == cmd["url"]
            assert db.get(CollectorDocumentRevision, revision_id).diagnostics_payload["authorization_ref"] == cmd["authorization_ref"]
        # Reproduce a receipt written by the earlier text-only revision identity.
        receipt = db.scalar(select(SourceImportReceipt).where(SourceImportReceipt.revision_id == UUID(c["revision_id"])))
        receipt.revision_id = UUID(a["revision_id"])
        db.commit()
    finally:
        session.close()
    assert ingest(updated_grant) == {**c, "captured": 0}
    assert ingest(first) == {**a, "captured": 0}


def test_review_import_selected_only_replay_and_revocation(team):
    req, ids = team
    src = source(team, "industry")
    base = "/api/intelligence/sources/" + src["id"] + "/material-"
    cmd = file_input(
        "demo.vtt",
        "WEBVTT\n\n00:00.000 --> 00:02.000\n未核密文\n\n00:03.000 --> 00:05.000\n接口待核".encode(),
    )
    preview = ok(req("editor", "POST", base + "preview", cmd))
    selected = {
        **cmd,
        "expected_source_revision": preview["source_revision"],
        "expected_sha256": preview["sha256"],
        "selected": [2],
        "title": "项目资料核准段落",
        "url": "https://industry.example/material",
        "authorization_ref": "内部许可",
    }
    assert (
        req(
            "editor", "POST", base + "import", {**selected, "selected": [3]}
        ).status_code
        == 422
    )
    assert (
        req(
            "editor", "POST", base + "import", {**selected, "expected_sha256": "0" * 64}
        ).status_code
        == 409
    )
    receipt = ok(req("editor", "POST", base + "import", selected))
    replay = ok(req("editor", "POST", base + "import", selected))
    assert (
        receipt["signal_id"] == replay["signal_id"]
        and receipt["captured"] == 1
        and replay["captured"] == 0
    )
    signal = ok(
        req("editor", "GET", "/api/intelligence/signals/" + receipt["signal_id"])
    )
    snippets = "".join(s["text"] for s in signal["spans"])
    assert (
        "接口待核" in snippets
        and "00:03.000" in snippets
        and "未核密文" not in snippets
    )
    restrict(req, src)
    assert req("editor", "POST", base + "import", selected).status_code == 403


def test_advice_budget_review_once_and_scope(team):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(req, src, "采购项目", "rfp", "资格要求：厂商授权文件")
    opp = project(team, signal)
    base = "/api/commercial/opportunities/" + opp["id"]
    route = base + "/advice-runs"
    cmd = {"role": "sa", "max_steps": 2, "idempotency_key": "basic"}
    assert req("editor", "POST", route, {**cmd, "role": "sales"}).status_code == 403
    assert req("editor", "POST", route, {**cmd, "max_steps": 3}).status_code == 422

    def create(steps):
        return ok(
            req(
                "editor",
                "POST",
                route,
                {**cmd, "idempotency_key": str(uuid4()), "max_steps": steps},
            )
        )

    def update(row, action, key="decide", revision=1):
        return req(
            "editor",
            "POST",
            route + "/" + row["id"] + "/decision",
            {
                "action": action,
                "idempotency_key": key,
                "reason": "逐段已核",
                "due_at": "2030-04-01T10:00:00+08:00",
                "expected_revision": revision,
            },
        )

    limited = create(1)
    assert len(limited["data"]["steps"]) == 1 and not limited["can_adopt"]
    assert update(limited, "adopt").status_code == 409
    assert ok(update(limited, "cancel"))["data"]["status"] == "cancelled"
    row = create(2)
    assert (
        row["can_adopt"]
        and "厂商授权" in row["quote"]
        and row["data"]["external_cost_fen"] == 0
    )
    assert not ok(req("admin", "GET", route))["items"]
    assert not [
        i
        for i in ok(req("editor", "GET", base + "/assignments"))["items"]
        if i["origin_key"].startswith("advice:")
    ]
    accepted = ok(update(row, "adopt"))
    assert accepted["data"]["action_title"] == "逐项核对授权主体、产品范围和有效期"
    assert (
        accepted["data"]["assignment_id"]
        == ok(update(row, "adopt"))["data"]["assignment_id"]
    )
    assert update(row, "cancel", "another", 2).status_code == 409
    assert (
        len(
            [
                i
                for i in ok(req("editor", "GET", base + "/assignments"))["items"]
                if i["origin_key"].startswith("advice:")
            ]
        )
        == 1
    )
    stale = create(2)
    capture(req, src, "采购项目", "rfp", "资格要求：新修订待核", "revise")
    assert update(stale, "adopt").status_code == 409
    from app.api.commercial_r8_materials import KIND, archive_item
    from app.db.session import get_db
    from app.main import app
    from app.services.commercial_identity import Principal
    from app.services.commercial_work_record import lookup, output

    editor = Principal(UUID(ids["editor"]), persona="sa")

    def archive(actor, item, revision):
        session = app.dependency_overrides[get_db]()
        db = next(session)
        try:
            rec, rev = lookup(
                db,
                actor,
                UUID(ids["space"]),
                KIND,
                UUID(item["id"]),
                UUID(opp["id"]),
                revision,
            )
            return archive_item(db, actor, rec.space_id, rec, output(rec, rev))
        finally:
            session.close()

    assert archive(editor, row, 1) is None
    assert archive(editor, row, 2)["data"]["status"] == "adopted"
    assert archive(Principal(UUID(ids["admin"])), row, 2) is None
    restrict(req, src)
    assert req("editor", "GET", route).status_code in (403, 404)
    with pytest.raises(HTTPException) as denied:
        archive(editor, row, 2)
    assert denied.value.status_code in (403, 404)


def test_adopted_advice_retains_readable_receipt_and_hides_withdrawn_history(team):
    req, _ids = team
    src = source(team, "procurement")
    host = src["config"]["entry_url"]
    imports = f"/api/intelligence/sources/{src['id']}/imports"

    def publish(path, body):
        return ok(req("admin", "POST", imports, {
            "title": "采购澄清", "body": body, "url": host + path,
            "native_id": "same-notice", "authorization_ref": "内部试点",
            "idempotency_key": path,
        }))["signals"][0]

    original = publish("prior/notice", "授权资料：客户确认第一版授权清单")
    opp = project(team, original)
    route = f"/api/commercial/opportunities/{opp['id']}/advice-runs"
    start = {"role": "sa", "max_steps": 2, "idempotency_key": "original-advice"}
    row = ok(req("editor", "POST", route, start))
    decide = route + "/" + row["id"] + "/decision"
    sign = {
        "action": "adopt", "reason": "售前已与客户逐项核对",
        "due_at": "2030-04-01T10:00:00+08:00", "expected_revision": 1,
        "idempotency_key": "sign-once",
    }
    accepted = ok(req("editor", "POST", decide, sign))
    newer = publish("current/notice", "技术接口：客户确认第二版联调日期")
    assert newer["id"] == original["id"] and newer["revision_id"] != original["revision_id"]
    for replay in (
        ok(req("editor", "GET", route))["items"][0],
        ok(req("editor", "POST", route, start)),
        ok(req("editor", "POST", decide, sign)),
    ):
        assert replay["quote"] == row["quote"] and not replay["can_adopt"]
        assert replay["data"] == accepted["data"]

    ok(req("admin", "PATCH", f"/api/intelligence/sources/{src['id']}", {
        **src["config"], "entry_url": host + "current/",
        "path_prefixes": ["/current"], "expected_revision": src["revision"],
    }))
    assert ok(req("editor", "GET", "/api/intelligence/signals/" + original["id"]))["version"] == 2
    for replay in (
        ok(req("editor", "GET", route))["items"][0],
        ok(req("editor", "POST", route, start)),
        ok(req("editor", "POST", decide, sign)),
    ):
        assert replay["data"]["status"] == "adopted" and not replay["can_adopt"]
        assert not replay["quote"] and not replay["data"]["reference"]
        assert accepted["data"]["action_title"] != replay["data"]["action_title"]
        assert not {"reason", "assignment_id", "due_at"}.intersection(replay["data"])
    tasks = ok(req("editor", "GET", route.removesuffix("/advice-runs") + "/assignments"))["items"]
    assert accepted["data"]["assignment_id"] not in {item["id"] for item in tasks}
