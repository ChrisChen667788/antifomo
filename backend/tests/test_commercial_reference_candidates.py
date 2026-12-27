"""Only synthetic, authenticated bidroom snapshots from isolated HTTP fixtures."""

from copy import deepcopy
from hashlib import sha256

from app.services.commercial_reference_candidates import candidates
from test_bid_documents import paragraph, word
from test_bid_documents_api import encoded, original, payload, preview, submit
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, notice, restrict  # noqa: F401
from test_r22_bids import desk  # noqa: F401

FIELDS = {
    "legacy_key",
    "book_id",
    "lot",
    "line",
    "document_digest",
    "location",
    "text_digest",
    "reason",
}


def test_scoped_excerpts_are_stable_across_assignments_and_do_not_expose_text(desk):  # noqa: F811
    assert candidates(desk.refresh()) == []
    desk.edition(text="第一条 synthetic\n\nClause two\f第三条")
    snapshot = desk.refresh()
    before = deepcopy(snapshot)
    records = candidates(snapshot)
    assert snapshot == before
    assert [r["location"] for r in records] == [
        "page:7/line:1",
        "page:7/line:3",
        "page:8/line:1",
    ]
    assert len({r["legacy_key"] for r in records}) == 3
    for r, row in zip(records, desk.book["rows"], strict=True):
        assert set(r) == FIELDS
        assert r["reason"] == ""
        assert r["text_digest"] == sha256(row["text"].encode()).hexdigest()
        assert r["document_digest"] == desk.book["sha256"]
        assert r["lot"] == "A"
        assert len(r["legacy_key"]) == 64
        assert row["text"] not in str(r)
    desk.assign()
    assert candidates(desk.refresh()) == records
    previous = desk.book["id"]
    desk.edition(replace=previous, text="第一条 synthetic")
    current = candidates(desk.refresh())
    assert len(current) == 1
    assert current[0]["legacy_key"] != records[0]["legacy_key"]
    assert previous not in str(current)
    restrict(desk.req, desk.c["source"])
    denied = desk.req("editor", "GET", desk.url)
    assert denied.status_code in (403, 404)
    assert not candidates(denied.json())


def test_two_originals_with_overlapping_prefix_use_distinct_document_hashes(desk):  # noqa: F811
    first, second = "a.docx", "a.docx · annex.docx"
    files = [
        encoded(first, word(paragraph("alpha"))),
        encoded(second, word(paragraph("beta"))),
    ]
    args = payload(desk, files)
    report = preview(desk, args)
    assert not candidates(report)
    submit(desk, args, report)
    board = desk.refresh()
    records = candidates(board)
    assert len(records) == 2
    assert [r["location"] for r in records] == [
        row["location"] for row in report["rows"]
    ]
    assert [r["document_digest"] for r in records] == [
        f["digest"] for f in report["coverage"]["files"]
    ]
    assert all(
        not r["reason"] and r["document_digest"] != desk.book["sha256"] for r in records
    )
    broken = deepcopy(board)
    broken["books"][0]["coverage"]["files"][0]["digest"] = "f" * 64
    assert {r["reason"] for r in candidates(broken)} == {"conflict_document"}
    broken = deepcopy(board)
    broken["books"][0]["rows"][1]["location"] = desk.book["rows"][0]["location"]
    assert candidates(broken)[1]["reason"] == "conflict_document"
    broken = deepcopy(board)
    broken["books"][0]["rows"][0].pop("location")
    assert candidates(broken)[0]["reason"] == "missing_location"


def test_unread_and_unattached_documents_do_not_create_synthetic_positions(desk):  # noqa: F811
    args = payload(desk, [original()], ["采购.DOCX", "missing.pdf"])
    report = preview(desk, args)
    submit(desk, args, report)
    board = desk.refresh()
    assert not desk.book["coverage"]["complete"]
    rows = candidates(board)
    assert len(rows) == 1 and rows[0]["reason"] == ""
    assert "missing.pdf" not in str(rows)
    board["books"][0]["coverage"]["files"] = []
    assert candidates(board)[0]["reason"] == "missing_document"


def test_closed_filtered_or_stale_snapshots_are_not_importable(desk):  # noqa: F811
    desk.edition()
    board = desk.refresh()
    assert candidates(board)
    for patch in (
        {"roles": []},
        {"closed": True},
        {"roles": ["external"]},
        {"as_of": ""},
    ):
        assert not candidates({**board, **patch})
    for patch in (
        {"basis": "other"},
        {"deadline": board["as_of"]},
        {"id": None},
        {"rows": []},
        {"block": "authority"},
        {"block": "refresh"},
        {"block": "edition_changed"},
    ):
        assert not candidates({**board, "books": [{**desk.book, **patch}]})


def test_changed_notice_removes_previously_visible_rows(desk):  # noqa: F811
    desk.link()
    desk.edition(lot="Lot 1", deadline=None)
    assert candidates(desk.refresh())
    desk.c["rows"].append(notice(2, "tenderUpdate"))
    desk.send("probe")
    assert desk.book["block"] == "check_feed"
    assert not candidates(desk.refresh())
    desk.link()
    assert desk.book["block"] == "edition_changed"
    assert not candidates(desk.refresh())


def test_missing_or_conflicting_excerpt_fields_never_resolve_by_position(desk):  # noqa: F811
    desk.edition(text="same line\nsame line")
    board = desk.refresh()
    records = candidates(board)
    assert len(records) == 2
    assert records[0]["text_digest"] == records[1]["text_digest"]
    assert records[0]["legacy_key"] != records[1]["legacy_key"]
    for key, value, reason in [
        ("sha256", None, "missing_document"),
        ("lot", "", "missing_lot"),
        ("coverage", {}, "missing_document"),
    ]:
        snapshot = {**board, "books": [{**desk.book, key: value}]}
        assert {r["reason"] for r in candidates(snapshot)} == {reason}
    for key, value, reason in [
        ("page", False, "missing_location"),
        ("number", None, "missing_location"),
        ("text", " ", "missing_text"),
    ]:
        snapshot = deepcopy(board)
        snapshot["books"][0]["rows"][0][key] = value
        assert [r["reason"] for r in candidates(snapshot)] == [reason, ""]
    snapshot = deepcopy(board)
    snapshot["books"][0]["rows"][0]["number"] = 2
    assert {r["reason"] for r in candidates(snapshot)} == {"conflict_location"}
    snapshot["books"][0]["rows"][0]["line"] = 2
    ambiguous = candidates(snapshot)
    assert len(ambiguous) == 1
    assert ambiguous[0]["reason"] == "conflict_line" and not ambiguous[0]["text_digest"]
    snapshot["books"][0]["rows"][0]["line"] = True
    assert candidates(snapshot) == records[1:]
