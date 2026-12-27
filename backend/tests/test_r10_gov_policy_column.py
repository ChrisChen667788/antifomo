"""Static latest-policy section and compatibility with earlier catalog registrations."""

import pytest
from app.services.commercial_source_parsers import parse_site_page
from test_r5_commercial_journey import team as team  # noqa: PLC0414 -- isolated team fixture

HOME = "https://www.gov.cn/zhengce/"
OLD = HOME + "zhengcewenjianku/"
LABEL = "中国政府网 · 政策文件"
HEADING = '<div class="title"><a href="./zuixin/">最新政策</a></div>'
SECTION = (
    '<div class="item item03"><div class="list fl"><ul>'
    '<li><a href="./content/202611/content_10001.htm">管理条例</a></li>'
    '<li><a href="./202611/content_10002.htm">合成政策文件二</a></li>'
    '<li><a href="./content/202611/content_10001.htm">管理条例</a></li>'
    '<li><a href="https://other.example/zhengce/202611/content_10003.htm">其他机构材料</a></li>'
    '<li><a href="./jiedu/202611/content_10004.htm">政策解读</a></li>'
    "</ul></div></div>"
)
CHROME = '<div class="list"><a href="./202611/content_10005.htm">周边导航中的其他文件</a></div>'


def test_home_reads_only_the_static_latest_policy_section():
    result = parse_site_page(
        '<div class="wrapper">' + CHROME + HEADING + SECTION + CHROME + "</div>",
        HOME,
        "gov_policy",
    )
    assert result == {
        "document": None,
        "next": None,
        "links": [
            HOME + "content/202611/content_10001.htm",
            HOME + "202611/content_10002.htm",
        ],
    }


@pytest.mark.parametrize(
    ("url", "markup", "error"),
    [
        (
            OLD,
            "<script>window.location.href='https://sousuo.www.gov.cn/zcwjk/policyDocumentLibrary'</script>",
            "site_dynamic_content_unsupported",
        ),
        (
            HOME + "zuixin/",
            '<div class="news_box"><ul id="list-1-ajax-id"></ul></div>',
            "site_dynamic_content_unsupported",
        ),
        (
            HOME,
            '<div class="wrapper">'
            + HEADING.replace("最新政策", "图解政策")
            + SECTION
            + "</div>",
            "site_layout_changed",
        ),
        (HOME, CHROME, "site_layout_changed"),
        (
            HOME,
            HEADING + '<div class="item03"><div class="list"></div></div>',
            "site_listing_empty_or_navigation",
        ),
    ],
)
def test_foreign_dynamic_or_rearranged_markup_cannot_produce_a_notice(
    url, markup, error
):
    with pytest.raises(ValueError, match=error):
        parse_site_page(markup, url, "gov_policy")


def test_catalog_upgrades_a_preexisting_registration_once(team):
    call, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/source-catalog/gov-policy/register"
    cmd = {"authorization_ref": "隔离栏目依据"}
    create = {
        "space_id": ids["space"],
        "name": LABEL,
        "column_name": LABEL,
        "entry_url": OLD,
        "approved_domains": ["www.gov.cn"],
        "path_prefixes": ["/zhengce/zhengcewenjianku/"],
        "parser_key": "gov_policy",
        "kind": "policy",
        "idempotency_key": "public-catalog:gov-policy",
        "status": "active",
        "collection_method": "both",
        **cmd,
    }
    legacy = call("admin", "POST", "/api/intelligence/sources", create)
    assert legacy.status_code == 201, legacy.text
    old_id = legacy.json()["id"]
    catalog = call(
        "admin", "GET", f"/api/commercial/spaces/{ids['space']}/source-catalog"
    ).json()
    offered = next(c for c in catalog if c["key"] == "gov-policy")
    assert offered["entry_url"] == HOME and "静态下一页" not in offered["capabilities"]
    assert call("editor", "POST", path, cmd).status_code == 403
    assert (
        call("admin", "POST", path, {"authorization_ref": "不同依据"}).status_code
        == 409
    )
    first = call("admin", "POST", path, cmd)
    assert first.is_success, first.text
    updated = first.json()
    assert (updated["id"], updated["revision"], updated["config"]["entry_url"]) == (
        old_id,
        2,
        HOME,
    )
    assert updated["config"]["path_prefixes"] == ["/zhengce"]
    again = call("admin", "POST", path, cmd)
    assert again.is_success and again.json()["revision"] == 2
    assert (
        len(
            [
                r
                for r in call(
                    "admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"]
                ).json()
                if r["id"] == old_id
            ]
        )
        == 1
    )


def test_reregister_leaves_a_paused_legacy_source_untouched(team):
    call, ids = team
    cmd = {"authorization_ref": "隔离栏目依据"}
    item = call(
        "admin",
        "POST",
        "/api/intelligence/sources",
        {
            "space_id": ids["space"],
            "name": LABEL,
            "column_name": LABEL,
            "entry_url": OLD,
            "approved_domains": ["www.gov.cn"],
            "path_prefixes": ["/zhengce"],
            "parser_key": "gov_policy",
            "kind": "policy",
            "status": "active",
            "collection_method": "both",
            "idempotency_key": "public-catalog:gov-policy",
            **cmd,
        },
    ).json()
    saved = call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + item["id"],
        {**item["config"], "status": "paused", "expected_revision": item["revision"]},
    )
    assert saved.is_success, saved.text
    got = call(
        "admin",
        "POST",
        f"/api/commercial/spaces/{ids['space']}/source-catalog/gov-policy/register",
        cmd,
    ).json()
    assert (
        got["id"] == item["id"]
        and got["revision"] == saved.json()["revision"]
        and got["status"] == "paused"
        and got["config"]["entry_url"] == OLD
    )
