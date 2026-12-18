"""R18 notice triage. Isolated documents, no network."""
from app.services.commercial_track_reasons import classify
from app.services.commercial_track_screening import inspect_lot, review_flags
from test_r15_reasons import original
from test_r5_commercial_journey import team as team

AT = "2026-01-02T12:00:00+08:00"


def scope(body, lot=None):
    doc = original("1", "招标公告", body)
    return inspect_lot({"spans": doc["source_spans"], "revision_id": "1"}, lot)


def test_2199_1_continuation_stops_before_eligibility_and_preserves_evidence_location():
    raw = "公告内容\n5．采购需求：\n标的名称 单位 数量\n知识库软件开发 1 套\n合同履行期限：90日\n投标人须提交服务器证明材料。"
    result = scope(raw)
    assert result["kind"] == "software"
    assert all(raw[e["offset"]:].startswith(e["quote"]) for e in result["evidence"])
    assert scope("采购需求：详见招标文件。\n二、申请人的资格要求：\n知识库软件")["kind"] == "unknown"


def test_2199_2_preserves_lot_and_numeric_rows_without_inventing_more_packages():
    body = "包号 标的名称 单位 数量\n01 知识库软件开发 1\n02 主机服务器 1\n合同履行期限：90日"
    assert scope(body, "01")["kind"] == "software"
    assert scope(body, "02")["kind"] == "hardware"
    assert scope(body, None)["ambiguous"]
    cfg = dict(terms=["知识库"], aliases=[], regions=[], exclude_terms=[])
    rows = classify([original("1", "公开招标公告", body)], cfg, 1, AT)
    assert [r["package_id"] for r in rows] == ["01"]
    assert rows[0]["reasons"][0]["field"] == "subject"
    ordinary = "采购需求：\n序号 品目名称 数量\n1 服务器 2\n2 知识库软件 3"
    assert scope(ordinary)["kind"] == "mixed"



def test_2200_1_review_subscription_and_equipment_separately_without_discarding_ambiguous_hits():
    content = scope("采购需求：\n外文科技文献资源与 AI 科研平台组合订购")
    assert content["lane"] == "subscription" and "content_only" in review_flags(content, [])
    assert scope("采购标的：服务器与系统集成")["lane"] == "equipment"
    assert scope("5．采购需求：摄像机、调音台、供电设备、话筒")["lane"] == "equipment"
    assert scope("采购标的：服务器，另见附件")["lane"] == "pending"


def test_2200_2_preserve_explicit_app_deliverable_behind_hardware_and_licensing():
    mixed = scope("采购需求：\n1．服务器与设备集成\n2．部署知识库软件")
    assert mixed["lane"] == "combined"
    assert scope("采购需求：\n文献资源组合订购\n实施要求：另行定制平台建设")["lane"] == "app"
    assert scope("采购标的：一体机，内置大模型能力与推理服务框架")["lane"] == "combined"
    assert scope("采购标的：服务器，不含软件或系统集成")["lane"] != "combined"



def release():
    return {
        "id": "000123-2026", "ocid": "ocds-abcdef-123456", "tag": ["tender"],
        "date": "2026-12-01T11:00:00+00:00",
        "parties": [{"contactPoint": {"name": "person", "email": "person@example.com"}}],
        "tender": {
            "title": "Package person@example.com", "status": "active",
            "lots": [{"id": "01", "title": "Software"}, {"id": "02", "title": "Hardware"}],
            "tenderPeriod": {"endDate": "2026-12-09T13:00:00+01:00"},
            "enquiryPeriod": {"endDate": "2026-12-08T12:00:00Z"},
            "items": [{"relatedLot": "02", "classification": {"scheme": "CPV", "id": "30200000"}},
                      {"relatedLot": "01", "additionalClassifications": [{"scheme": "CPV", "id": "48000000"}]},
                      {"relatedLot": "99", "classification": {"scheme": "CPV", "id": "72000000"}}],
        },
    }


def test_2201_1_no_redirect_arbitrary_endpoints_oversize_or_contacts():
    import json
    import pytest
    from app.services.commercial_track_fts import acquire, project, ENDPOINT, PAGE_MAX, NoRedirect
    sample = dict(version="1.1", uri=ENDPOINT + "?limit=1", releases=[release()])
    body = json.dumps(sample).encode()
    assert "person" not in str(project(body)) and "parties" not in str(project(body))
    assert NoRedirect().redirect_request(None, None, None, None, None, "https://any.invalid") is None
    for raw in [b"x" * (PAGE_MAX + 1), body.replace(ENDPOINT.encode(), b"https://other.invalid")]:
        with pytest.raises(ValueError):
            project(raw)
    with pytest.raises(ValueError):
        acquire(101)
    with pytest.raises(ValueError):
        acquire(1, "https://other.invalid")


def test_2201_2_cpv_joins_only_explicit_lots_and_surfaces_orphans():
    from app.services.commercial_track_fts import release_rows
    r = release()
    r["tender"]["classification"] = {"scheme": "CPV", "id": "12345678"}
    one, two = list(release_rows(r))
    assert one["own"] == ["48000000"] and two["own"] == ["30200000"]
    assert one["shared"] == two["shared"] == ["12345678"] and one["unmapped"] == 1


def test_2202_1_stop_and_correction_take_precedence_over_tender_tag():
    from app.services.commercial_track_fts import release_rows
    r = release()
    r["tag"].append("tenderUpdate")
    assert next(release_rows(r))["stage"] == "update"
    r["tag"].append("award")
    assert next(release_rows(r))["stage"] == "closed"


def test_2202_2_keep_enquiry_clock_apart_from_submission_and_require_timezones():
    from app.services.commercial_track_fts import release_rows
    r = release()
    r["tender"]["lots"][1]["tenderPeriod"] = {"endDate": "2026-12-10T17:00:00"}
    one, two = list(release_rows(r))
    assert one["deadline"] == "2026-12-09T12:00:00+00:00"
    assert two["deadline"] is None and two["enquiry"] == "2026-12-08T12:00:00+00:00"



def test_2204_1_miss_recheck_stays_inside_visible_examined_scope(team, monkeypatch):
    from test_r15_manifest import fixture, run, ENTRY
    from test_commercial_r7_radar import ok, restrict
    from app.services import commercial_track_subscriptions as tracks
    req, _ = team
    src, path, tid, urls, *_ = fixture(team, monkeypatch, count=3)
    read = tracks.intel.http_read

    def transport(url, config, remaining):
        if url == ENTRY:
            return read(url, config, remaining)
        value = ["数据治理软件开发", "普通办公用品", "知识库软件"][urls.index(url)]
        body = ("<html><title>合成公开招标公告</title><article><p>采购标的：" + value +
                "，供应商应当负责项目实施、后续技术支撑、培训、维护和配套验收工作。</p></article></html>")
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    run(team, tid, "rescue")
    base = path.removesuffix("/coverage-periods") + "/tracks?screen_track=" + tid
    missed = base + "&missed=true"
    assert req("external", "GET", missed).status_code == 403
    initial = ok(req("editor", "GET", base))
    review = ok(req("editor", "GET", missed))
    assert review["recheck"] == {"examined": 2, "available": 2, "found": 1}
    assert len(initial["rows"]) == len(review["rows"]) == 1
    assert review["rows"][0]["queue"] == "verify"
    assert review["rows"][0]["signal_id"] != initial["rows"][0]["signal_id"]
    assert review["rows"][0]["evidence"][0]["code"] == "recheck"
    assert req("editor", "GET", missed + "&confirm=" + initial["snapshot"]).status_code == 409
    restrict(req, src)
    assert ok(req("editor", "GET", missed))["rows"] == []



def test_2204_2_venue_does_not_replace_the_item_for_sale_or_change_original_offsets():
    cfg = dict(terms=["管理系统"], aliases=[], regions=[], exclude_terms=[])
    venue = ("地点：本项目采用政府采购评审管理系统进行网上投标、开标\n"
             "登录政府采购评审管理系统，报名并免费下载采购文件电子版。\n"
             "投标人通过政府采购评审管理系统进行开标。")
    assert not classify([original("1", "食材招标公告", "采购标的：食材\n" + venue)], cfg, 1, AT)
    original_body = "采购内容：建设政府采购评审管理系统\n" + venue
    row, = classify([original("2", "软件招标公告", original_body)], cfg, 1, AT)
    assert row["reasons"][0]["offset"] == original_body.index("管理系统")
    another = "采购内容：管理系统升级\n本项目通过采购评审管理系统办理报名。"
    assert classify([original("3", "平台招标公告", another)], cfg, 1, AT)



def test_2204_2_recover_technical_service_in_it_industry_only_and_require_invitation():
    from app.services.commercial_track_rescue import second_read
    cfg = dict(terms=["知识库"], aliases=[], regions=[], exclude_terms=[])
    title = "某平台技术服务采购项目"
    invitation = "本项目开展公开招标采购，现邀请符合资格条件的投标人前来投标。"
    industry = "行业类型：软件和信息技术服务业"

    def check(text):
        doc = original("1", title, text)
        return second_read(dict(id="id", source_id="src", title=title, kind="procurement", facts={}, url=doc["url"],
                                revision_id="1", spans=doc["source_spans"]), cfg, 1, AT)

    raw = invitation + "\n（一）服务内容\n包件1 1 平台技术服务 1\n" + industry
    rows = check(raw)
    assert rows and rows[0]["disposition"] == "manual_review"
    assert not check(raw.replace(industry, "行业类型：其他服务业"))
    assert not check(raw.replace(invitation, "前期沟通"))
    assert not check(raw.replace(invitation, "中标公告"))

