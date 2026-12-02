"""Quotation cutoffs found in the Shenzhen procurement column, using local notices only."""

from datetime import UTC, datetime
from uuid import UUID
import pytest
from app.services import commercial_intelligence as intel
from app.services import commercial_notice_fields as fields
from app.services.commercial_track_candidates import classify_candidates
from test_commercial_intelligence import ctx as ctx, source as registered
from test_commercial_r7_radar import capture, ok, project, source
from test_r5_commercial_journey import team as team

LABEL = "响应材料递交的截止时间（报价截止时间）"
LINE = LABEL + "为2026年12月9日23：59，递交方式为彩色扫描电子版发送至邮箱"
TITLE = "数据平台服务项目询价公告"
BODY = "采购标的：数据平台服务\n" + LINE


def candidate(body=BODY, at="2026-12-09T23:58:59+08:00", title=TITLE):
    return classify_candidates(
        [
            {
                "url": "https://test.example/notice",
                "title": title,
                "source_title": title,
                "verified_detail": True,
                "source_text": body,
            }
        ],
        terms=["数据平台"],
        as_of=at,
    )[0]


def extracted(body, title=TITLE):
    fact = intel._extract(body, title=title)["deadline"]
    fact["span_ids"] = ["row"]
    return (
        fields.notice_deadlines(
            {
                "kind": "procurement",
                "facts": {"deadline": fact},
                "spans": [{"id": "row", "text": (fact.get("raw_lines") or [body])[-1]}],
            }
        )
        .get("submission", {})
        .get("at")
    )


def test_quote_cutoff_is_exact_and_beijing_in_both_consumers():
    hit = candidate()
    assert hit["deadline"] == "2026-12-09T23:59:00+08:00"
    assert hit["disposition"] == "priority_review"
    assert hit["evidence"]["deadline_quote"] == LINE.split("，")[0]
    assert extracted(BODY) == datetime(2026, 12, 9, 15, 59, tzinfo=UTC)
    assert candidate(at="2026-12-09T15:59:00Z")["disposition"] == "archived"


@pytest.mark.parametrize(
    "body,title",
    [
        (LINE + "\n" + LINE.replace("9日", "4日"), TITLE),
        ("原公告内容：\n" + LINE, TITLE),
        ("更正前" + LINE, TITLE),
        ("示例：" + LINE, TITLE),
        ("报名期：" + LINE, TITLE),
        ("公告期限：" + LINE, TITLE),
        ("包号：02\n" + LINE, "数据平台第一包询价公告"),
        (LINE.replace("23：59", "23：59（以其他时区为准）"), TITLE),
        (LINE.replace("23：59", "待定"), TITLE),
        (LINE.replace("23：59", "23：75"), TITLE),
        ("报价文件获取截止时间：2026年12月9日23：59", TITLE),
        (LINE + "\n投标截止时间：2026年12月4日23时59分", TITLE),
    ],
)
def test_ambiguous_unrelated_and_superseded_quotation_is_not_actionable(body, title):
    hit = candidate(body, title=title)
    assert hit["deadline"] is None and hit["disposition"] != "priority_review"
    assert extracted(body, title) is None


def test_quotation_in_actual_project_ledger_preserves_original_span(team):
    req, _ = team
    src = source(team, "procurement")
    n = capture(req, src, TITLE, "quote", BODY)
    opp = project(team, n)
    clock = next(
        x
        for x in ok(
            req(
                "admin",
                "GET",
                "/api/commercial/opportunities/" + opp["id"] + "/procurement",
            )
        )["notice_deadlines"]
        if x["kind"] == "submission"
    )
    assert (
        n["notice_kind"] == "invitation" and clock["at"] == "2026-12-09T15:59:00+00:00"
    )
    assert clock["raw_text"] == LINE.split("，")[0]
    assert next(s["text"] for s in n["spans"] if s["id"] == clock["span_id"]) == LINE


def test_same_document_reprocessed_once_only_for_the_affected_parser(ctx, monkeypatch):
    import re

    src = registered(ctx)
    # Simulate the old parser identity on unchanged bytes, then allow today's extraction.
    doc = {
        "url": "https://fixture.example/quote",
        "title": "数据平台咨询",
        "body": BODY,
    }
    with ctx["factory"]() as db:
        row = intel.source_for(db, ctx["owner"], UUID(src["id"]))
        with monkeypatch.context() as old:
            old.setattr(fields, "QUOTATION_LABEL", re.compile(r"(?!)"))
            _, first, _ = intel._record(db, row, doc, "fixture")
            assert intel._extract(BODY)["deadline"]["status"] == "unknown"
            other = {
                **doc,
                "url": "https://fixture.example/unaffected",
                "body": "采购标的：软件",
            }
            _, unchanged, _ = intel._record(db, row, other, "fixture")
            db.commit()
        _, new, _ = intel._record(db, row, doc, "fixture")
        _, repeat, _ = intel._record(db, row, doc, "fixture")
        _, same, _ = intel._record(db, row, other, "fixture")
        assert new.id != first.id and new.id == repeat.id and same.id == unchanged.id
        db.commit()


def test_equivalent_republished_clock_and_unrecognized_qualifiers():
    repeated = BODY + "\n投标截止时间：2026年12月09日23时59分"
    assert extracted(repeated) == datetime(2026, 12, 9, 15, 59, tzinfo=UTC)
    qualified = LINE.split("，")[0] + "，以美国东部时间为准"
    assert candidate(qualified)["deadline"] is None and extracted(qualified) is None
    archived_heading = "历史版本：\n" + LINE
    assert (
        candidate(archived_heading)["deadline"] is None
        and extracted(archived_heading) is None
    )
