"""Single-revision handoff and pagination of new vs historical response books."""
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from app.services import commercial_r12_bid as book
from app.services import commercial_pdf_queue as queue
from r15_bid_fixture import offers, finalize
from test_commercial_bid_publication import conversion, request
from test_r5_commercial_journey import team as team


def new_check(b):
    item = b["read"]()["rows"][-1]
    first = b["send"]("split", row_id=item["id"], source_key=item["source_keys"][0],
                      quote="必须提供第1项授权审计报告。", obligation="required", check="需追加授权证明")
    return first, first["criteria"][-1]["id"]


def test_gap_and_assignment_share_one_revision_and_cannot_replace_an_existing_review(team):
    a, b = offers(team, 1, lots=("01", "02"))
    first, cid = new_check(b)
    reason = "缺少二包授权页，请核定适用包号"
    due = datetime.now(UTC) + timedelta(days=1)
    kw = dict(target=cid, reason=reason, due_at=due.isoformat(), owner_id=team[1]["editor"])
    key = str(uuid4())
    for time in [datetime.now(UTC), datetime.fromisoformat(first["clock"])]:
        bad = b["send"]("assign_gap", "admin", expected=422, **{**kw, "due_at":time.isoformat()})
        assert bad["detail"]["field"] == "due_at"
    b["send"]("assign_gap", "admin", expected=409, **{**kw, "target":b["ids"][0]})
    assert b["read"]()["revision"] == first["revision"]
    result = b["send"]("assign_gap", "admin", idempotency_key=key, **kw)
    row = result["criteria"][-1]
    assert row["status"] == "gap" and not row["ready"] and not row["assessment"]["proof"]
    assert row["assignment"]["reason"] == row["assessment"]["note"] == reason
    assert row["assessment"]["by"] == team[1]["admin"]
    assert row["assignment"]["owner_id"] == team[1]["editor"]
    assert result["revision"] == first["revision"] + 1
    assert len(result["queue"]) == 1 and result["queue"][0]["target"] == cid
    # Network retry at the old revision must replay, never duplicate or redirect.
    replay = b["send"]("assign_gap", "admin", expected_revision=first["revision"], idempotency_key=key, **kw)
    assert replay["revision"] == result["revision"]
    b["send"]("assign_gap", "admin", expected=409, **kw)
    b["send"]("assign_gap", "admin", expected=409, expected_revision=first["revision"], **kw)
    assert not a["read"]()["queue"]
    b["send"]("sign", "admin", expected=409, expected_sha256=result["sha256"])
    remedy = dict(target=cid, result="full", use_row_proof=True, note="已核对授权页")
    b["send"]("remedy", "admin", expected=403, **remedy)
    repaired = b["send"]("remedy", **remedy)
    assert repaired["criteria"][-1]["status"] == "submitted"
    b["send"]("review", target=cid, decision="accept", reason="不允许自审", expected=409)
    checked = b["send"]("review", "admin", target=cid, decision="accept", reason="逐项核实")
    assert not checked["queue"] and checked["criteria"][-1]["ready"]


def xml(word):
    return ZipFile(BytesIO(word)).read("word/document.xml").decode()


def test_receipt_pins_original_or_grouped_layout_and_rejects_stale_template(team, monkeypatch):
    monkeypatch.setattr(queue, "render_pdf", lambda word: b"%PDF-synthetic")
    new, legacy = offers(team, 2, lots=("01", "02"))
    receipt = finalize(new)
    assert receipt["file_layout"] == 2
    base, state = conversion(new, receipt, "bid_technical")
    assert state["manifest"]["template_revision"] == 2
    word = request(new, "/issued/docx", base).content
    doc = xml(word)
    assert doc.count("<w:keepLines/>") == 8 and doc.count("<w:keepNext/>") == 7
    stale = {**base, "action":"prepare", "template_revision":1, "idempotency_key":str(uuid4()),
             "request_id":str(uuid4())}
    request(new, "", stale, status=409)
    original = book.apply
    def old_writer(ctx, old, cmd, who):
        data = original(ctx, old, cmd, who)
        if cmd.action == "sign":
            del data["receipts"][-1]["file_layout"]
        return data
    with monkeypatch.context() as patch:
        patch.setattr(book, "apply", old_writer)
        previous = finalize(legacy)
    prior_base, issued = conversion(legacy, previous, "bid_summary")
    assert issued["manifest"]["template_revision"] == 1
    prior = request(legacy, "/issued/docx", prior_base).content
    assert "<w:keepLines/>" not in xml(prior) and "模板版本 1" in xml(prior)
    assert request(new, "/issued/docx", base).content == word
