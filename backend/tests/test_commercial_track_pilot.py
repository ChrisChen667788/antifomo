"""Evidence boundaries between index results, registered details and the combined trial."""

import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from r10_track_pilot import summarize


def test_untrusted_index_fields_and_out_of_scope_urls_never_qualify():
    hit = {
        "url": "https://approved.example/notice/1",
        "title": "知识库平台建设招标公告",
        "snippet": "投标截止时间：2027-01-15 10:00",
        "source_text": "知识库平台建设招标公告\n投标截止时间：2027-01-15 10:00",
        "verified_detail": True,
    }
    out = summarize(
        ["知识库"],
        ["approved.example"],
        [
            (
                "search_index",
                {
                    "hits": [
                        hit,
                        {**hit, "url": "https://other.example/1"},
                        {**hit, "url": "https://approved.example/1?token=private"},
                        {**hit, "url": None},
                    ]
                },
            ),
        ],
        as_of=datetime(2026, 11, 28, tzinfo=UTC),
    )
    assert out["channel_counts"] == [
        {"channel": "search_index", "input_rows": 4, "in_scope": 1, "detail_rows": 0}
    ]
    assert out["disposition_counts"] == {"verify_source": 1}
    assert out["candidates"][0]["deadline"] is None
    assert out["candidates"][0]["evidence"]["level"] == "snippet"


def test_reference_count_comes_only_from_real_channels_and_duplicate_detail_supersedes_index():
    hit = {"url": "https://approved.example/1", "title": "人工智能建设服务采购意向公告"}
    source = {
        **hit,
        "verified_detail": True,
        "source_text": "拟建设知识图谱，计划下月采购。",
    }
    out = summarize(
        ["知识图谱"],
        ["approved.example"],
        [
            ("search_index", {"hits": [{**hit, "snippet": "知识图谱"}]}),
            ("registered_column", {"hits": [source]}),
        ],
        as_of=datetime(2026, 11, 28, tzinfo=UTC),
    )
    assert out["channel_counts"][1]["detail_rows"] == 1
    assert out["candidate_count"] == 1
    assert out["candidates"][0]["evidence"]["level"] == "source"
    assert out["disposition_counts"] == {"track_intention": 1}
