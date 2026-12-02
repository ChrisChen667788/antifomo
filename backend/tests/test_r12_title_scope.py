"""Keep references to a supervisor from excluding unrelated procurement lots."""

from app.services.commercial_track_subscriptions import scope_filter
from test_commercial_r7_radar import capture, ok
from test_r5_commercial_journey import team  # noqa: F401
from test_r11_coverage import create


def test_title_exclusion_trial_publication_and_legacy_editor(team):  # noqa: F811
    req, src, root, tid = create(team)
    capture(
        req, src, "深圳知识库监理服务询价公告", "supervision", "采购标的：知识库监理。"
    )
    capture(
        req,
        src,
        "深圳知识库设计咨询询价公告",
        "design",
        "采购标的：知识库设计咨询。交付材料抄送监理。",
    )
    url = root + "/coverage/tracks/" + tid
    rules = {
        "aliases": [],
        "regions": [],
        "exclude_terms": [],
        "title_exclusions": ["监理"],
    }
    trial = ok(req("editor", "POST", url + "/preview", rules))
    assert trial["counts"] == {"lost": 1, "retained": 1}
    rejected = next(item for item in trial["cases"] if item["change"] == "lost")
    assert rejected["after"]["reason"] == "excluded_title"
    saved = ok(
        req(
            "editor",
            "POST",
            url + "/adopt",
            {
                "rules": rules,
                "token": trial["token"],
                "as_of": trial["as_of"],
                "expected_revision": 1,
                "idempotency_key": "use-title",
            },
        )
    )
    assert saved["rules"]["title_exclusions"] == ["监理"]
    cfg = ok(req("admin", "GET", root + "/tracks"))["items"][0]["data"]
    hit = {
        "title": "检索结果摘要",
        "source_title": "深圳知识库监理服务询价公告",
        "source_text": "知识库平台",
    }
    assert scope_filter(hit, cfg)["reason"] == "excluded_title"
    assert (
        scope_filter(
            dict(hit, source_title="知识库平台采购", source_text="交付时与监理协调"),
            cfg,
        )
        is None
    )
    legacy = dict(cfg, expected_revision=2, idempotency_key="old-editor")
    del legacy["title_exclusions"]
    assert ok(req("admin", "PUT", root + "/tracks/" + tid, legacy))["data"][
        "title_exclusions"
    ] == ["监理"]
    cleared = dict(
        legacy, expected_revision=3, idempotency_key="clear", title_exclusions=[]
    )
    assert not ok(req("admin", "PUT", root + "/tracks/" + tid, cleared))["data"].get(
        "title_exclusions"
    )
