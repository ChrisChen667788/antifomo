from datetime import UTC, datetime
from urllib.parse import urlencode
from uuid import UUID, uuid4

from sqlalchemy import update

from app.models.commercial_intelligence import IntelligenceSignalRevision
from test_r12_radar import db_factory

from test_commercial_r12_bid import build_workflow
from test_commercial_r7_radar import capture, ok, restrict
from test_r5_commercial_journey import team  # noqa: F401


def test_historical_picker_scopes_version_pages_and_consent(team):
    req, people = team
    w = build_workflow(team)
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                **w["src"]["config"],
                "name": "采购方澄清",
                "space_id": people["space"],
                "idempotency_key": "replies",
            },
        )
    )
    path = w["url"] + "/clarifications"
    a = capture(
        req, src, "采购人答复", "right", w["header"] + "采购人答复：接受电子原件。"
    )
    a2 = capture(
        req,
        src,
        "采购人答复",
        "right",
        w["header"] + "采购人答复：接受审计原件。",
        key="new-edition",
    )
    b = capture(
        req,
        src,
        "采购人答复",
        "partial",
        w["header"].replace("项目编号：2026-BOOK\n", "") + "采购人答复：验收结论待定。",
    )
    other = capture(
        req,
        src,
        "采购人答复",
        "other",
        w["header"].replace("2026-BOOK", "2026-OTHER") + "采购人答复：别的项目。",
    )
    for i in range(101):
        capture(
            req,
            src,
            f"其他采购公告{i}",
            f"other-{i}",
            f"采购人：示例{i}\n项目编号：P-{i}\n包号：B\n采购标的：例行维护。",
        )
    # Force a database-sort tie across three real imports, including on microsecond-resolution PostgreSQL.
    with db_factory()() as db:
        db.execute(
            update(IntelligenceSignalRevision)
            .where(
                IntelligenceSignalRevision.revision_id.in_(
                    [UUID(i["revision_id"]) for i in (a, a2, b)]
                )
            )
            .values(created_at=datetime(2026, 1, 1, tzinfo=UTC))
        )
        db.commit()
    seen = []
    url = path + "?limit=1"
    while True:
        page = ok(req("editor", "GET", url))
        assert not {i["id"] for i in seen} & {i["id"] for i in page["items"]}
        seen.extend(page["items"])
        if not page["next_cursor"]:
            break
        url = path + "?" + urlencode({"limit": 1, "after": page["next_cursor"]})
    assert len(seen) == len({i["id"] for i in seen}) == 3
    assert all("spans" not in i and "payload" not in i for i in seen)
    assert {(i["revision_id"], i["status"]) for i in seen} == {
        (a["revision_id"], "historical"),
        (a2["revision_id"], "matched"),
        (b["revision_id"], "manual_review"),
    }
    assert other["id"] not in {i["signal_id"] for i in seen}
    archived = next(i for i in seen if i["status"] == "historical")
    past = ok(req("editor", "GET", path + "/" + archived["id"]))
    assert (
        past["status"] == "historical"
        and past["spans"][0]["text"] == "采购人答复：接受电子原件。"
    )
    current = next(i for i in seen if i["status"] == "matched")
    preview = ok(req("editor", "GET", path + "/" + current["id"]))
    assert [s["text"] for s in preview["spans"]] == ["采购人答复：接受审计原件。"]
    assert [
        i["id"] for i in ok(req("editor", "GET", path + "?query=审计原件"))["items"]
    ] == [current["id"]]
    assert req("external", "GET", path).status_code == 403
    restrict(req, src)
    assert ok(req("editor", "GET", path))["items"] == []
    assert req("editor", "GET", path + "/" + current["id"]).status_code == 404


def test_fields_revisions_and_idempotent_recovery(team):
    w = build_workflow(team)
    send, req = w["send"], w["req"]
    for body, code, field in [
        ({**w["clause"], "quote": "没有出现"}, "bid_clause_quote", "quote"),
        (
            {**w["clause"], "obligation": "optional"},
            "bid_obligation_required",
            "obligation",
        ),
    ]:
        error = send("split", expected=422, **body)["detail"]
        assert (error["code"], error["field"]) == (code, field)
    body = send("split", **w["clause"])
    cid = body["criteria"][0]["id"]
    error = send("assess", target=cid, result="full", note="判断草稿", expected=422)[
        "detail"
    ]
    assert (error["code"], error["field"]) == ("bid_proof_required", "proof")
    q = send("ask", target=cid, question="交付格式？")["questions"][0]
    error = send(
        "reply",
        target=q["id"],
        source_key="invalid",
        quote="未披露的答复",
        expected=422,
    )["detail"]
    assert (error["code"], error["field"]) == ("bid_reply_quote", "quote")
    request = {
        "action": "assess",
        "target": cid,
        "result": "full",
        "note": "判断草稿",
        "use_row_proof": True,
        "expected_revision": body["revision"],
        "bid_revision": body["bid_revision"],
        "idempotency_key": str(uuid4()),
    }
    conflict = req("editor", "POST", w["url"], request)
    assert (
        conflict.status_code == 409
        and conflict.json()["detail"]["code"] == "bid_revision_changed"
    )
    request.update(
        expected_revision=w["read"]()["revision"], idempotency_key=str(uuid4())
    )
    first = ok(req("editor", "POST", w["url"], request))
    replay = ok(req("editor", "POST", w["url"], request))
    assert first["revision"] == replay["revision"]
    assert replay["criteria"][0]["assessment"]["note"] == "判断草稿"
