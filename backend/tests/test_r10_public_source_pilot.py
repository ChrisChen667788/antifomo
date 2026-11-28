import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import r10_public_source_pilot as pilot


def test_body_only_intent_found_from_list_and_contact_excluded():
    source = pilot.COLUMNS[-1]
    article = source.entry + "content/post_12.html"
    listed = f'<li><a href="{article}">甲局服务采购意向</a><span>2026-11-01</span></li>'
    html = '<h1>甲局服务采购意向</h1><div class="table-responsive"><p>建设知识图谱。</p><p>联系人：张先生。电话：13800000000。</p><p>公告期限至2026年12月2日。</p></div>'

    class Reader:
        def fetch(self, url, site, stage):
            return {source.entry: listed, article: html}[url]

    hits = []
    query = pilot.column_query(Reader(), source, ["知识图谱"], hits)
    assert (query["list_rows"], query["details_read"], query["matches"]) == (1, 1, 1)
    assert hits[0]["matched_in"] == "body"
    assert hits[0]["verified_detail"] and hits[0]["source_title"] == hits[0]["title"]
    assert hits[0]["source_text"] == "建设知识图谱"
    assert hits[0]["deadline"] is None


def test_list_scope_and_title_confirmation():
    source = pilot.COLUMNS[-1]
    html = '<li><a href="https://other.example/xwzx/zfcg/content/post_1.html">不采集</a></li>'
    assert pilot.rows_from_list(source, html) == []
    assert pilot.detail_title("<h1>无关联文章</h1>", "原来采购公告") is None
    assert not pilot.hit_record(
        {"title": "公告"}, "采购知识库", ["知识库"], "站点", "栏目", "范围"
    )


def test_only_specified_submission_times_are_deadlines():
    phrase = (
        "提交响应文件时间 2026年11月25日至11月27日（北京时间9:30-13:00，15:30-18:00）"
    )
    assert pilot.submission_deadline(phrase, "比选公告") == (
        "2026-11-27T18:00+08:00",
        phrase,
    )
    assert pilot.submission_deadline(
        "合同履行期限 2026年12月25日09点00分", "采购公告"
    ) == (None, None)
    label = "提交投标文件截止时间、开标时间和地点 2026年11月25日09点00分"
    body = f"采购需求：知识库系统\n{label}"
    hit = pilot.hit_record(
        {"title": "知识库招标公告"},
        body,
        ["知识库"],
        "站点",
        "栏目",
        "范围",
        "知识库招标公告",
    )
    assert hit["deadline"] == "2026-11-25T09:00+08:00" and label in hit["source_text"]


def test_challenge_status_never_becomes_zero_results():
    from datetime import date

    class Reader:
        def fetch(self, url, site, stage, fields):
            raise ValueError("access_limited")

    query = pilot.onsite_query(
        Reader(), "中国政府采购网·站内检索", "知识库", date(2026, 11, 28), []
    )
    assert query["list_rows"] is None and query["status"] == "access_limited"


def test_public_trading_resolves_same_origin_relative_links():
    import json
    from datetime import date

    path = "/information/deal/html/a/130000/0201/20261123/" + "a" * 32 + ".html"

    class Reader:
        def fetch(self, url, site, stage, fields):
            rows = [
                {"title": "知识库招标公告", "url": path},
                {"title": "知识库合作", "url": "https://unknown.example/"},
            ]
            return json.dumps({"code": 200, "data": {"records": rows}})

    hits = []
    result = pilot.onsite_query(
        Reader(), "全国公共资源交易平台", "知识库", date(2026, 11, 28), hits
    )
    assert result["status"] == "partial_unrecognized_targets"
    assert result["title_term_rows"] == 2 and result["matches"] == 1
    assert (
        hits[0]["url"] == "https://www.ggzy.gov.cn" + path
        and not hits[0]["verified_detail"]
    )
