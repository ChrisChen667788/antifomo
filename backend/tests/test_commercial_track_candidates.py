from datetime import date

from app.services.commercial_track_candidates import classify_candidates

DAY = date(2027, 2, 22)
BASE = "https://procure.example.cn/notices/7"
HEADER = "AI知识库招标公告"
META = "采购人：公共服务中心\n项目编号：KB-2027-01\n包号：02"
DUE = "响应截止时间：2027年2月23日 14时30分"


def hit(title=HEADER, body=None, url=BASE, **extra):
    return {
        "title": title,
        "url": url,
        "snippet": "拟采购企业知识库。",
        "source_text": body,
        "verified_detail": body is not None,
        **extra,
    }


def listing(*hits, as_of=DAY, terms=("知识库", "AI")):
    return classify_candidates(hits, terms=terms, as_of=as_of)


def test_only_original_matching_active_invitation_has_priority():
    item = hit(body=f"{HEADER}\n{META}\n{DUE}")
    result = listing(item)[0]
    assert (
        result["stage"] == "invitation" and result["disposition"] == "priority_review"
    )
    assert (
        result["evidence"]["level"] == "source"
        and result["evidence"]["quote"] == HEADER
    )
    assert result["matched_terms"] == ["知识库", "AI"]
    assert (
        listing({**item, "verified_detail": False})[0]["disposition"] == "verify_source"
    )
    assert (
        listing(hit(body="工业园绿化招标公告\n" + DUE))[0]["disposition"]
        == "manual_review"
    )
    assert (
        listing(hit(body="招标公告\n" + META + "\n" + DUE), terms=["ai"])[0][
            "disposition"
        ]
        == "manual_review"
    )
    assert (
        listing(hit(title="Training platform", snippet="post-training"), terms=["AI"])
        == []
    )
    assert listing(hit(title="AI算力", snippet=""), terms="ai")[0]["matched_terms"] == [
        "ai"
    ]


def test_deadline_precision_conflicts_and_source_currency():
    original = hit(body=f"{HEADER}\n{META}\n{DUE}")
    assert listing(original, as_of="2027-02-23")[0]["disposition"] == "verify_deadline"
    assert (
        listing(original, as_of="2027-02-23T06:29:59Z")[0]["disposition"]
        == "priority_review"
    )
    assert (
        listing(original, as_of="2027-02-23T06:30:00Z")[0]["disposition"] == "archived"
    )
    assert (
        listing(
            hit(body=HEADER + "\n投标截止：2027-02-22"),
            as_of="2027-02-22T08:00:00+08:00",
        )[0]["disposition"]
        == "verify_deadline"
    )
    assert (
        listing(
            hit(body=HEADER + "\n保证金缴纳截止时间：2027-08-01", deadline="2027-08-01")
        )[0]["disposition"]
        == "verify_deadline"
    )
    assert (
        listing(hit(body=HEADER + "\n" + DUE + "\n响应截止时间：2027-04-02"))[0][
            "disposition"
        ]
        == "verify_deadline"
    )
    assert (
        listing({**original, "deadline": "2027-03-20"})[0]["disposition"]
        == "verify_deadline"
    )
    assert (
        listing({**original, "published_at": "2028-01-01"})[0]["disposition"]
        == "manual_review"
    )
    assert (
        listing(hit(body=HEADER + "\n响应截止时间：2020-01-01"))[0]["disposition"]
        == "archived"
    )


def test_each_stage_and_authoritative_correction():
    for label, stage, disposition in [
        ("采购意向", "intention", "track_intention"),
        ("中标候选人公示", "result", "market_intelligence"),
        ("终止公告", "termination", "archived"),
        ("印发数字化转型规划的通知", "policy", "policy_watch"),
        ("更正公告", "correction", "review_change"),
        ("交流会议", "unknown", "manual_review"),
    ]:
        title = "企业知识库" + label
        row = listing(hit(title, title))[0]
        assert (row["stage"], row["disposition"]) == (stage, disposition)
    old_title = listing(hit(body="企业知识库终止公告\n" + META + "\n" + DUE))[0]
    assert (
        old_title["stage"] == "termination" and old_title["disposition"] == "archived"
    )


def test_strong_dedupe_tracking_links_and_distinct_lots():
    original = hit(body=f"{HEADER}\n{META}\n{DUE}")
    mirror = {**original, "url": "https://mirror.example.cn/7"}
    variants = [
        original,
        mirror,
        {**original, "url": BASE + "?utm_source=demo#top"},
        hit(),
    ]
    result = listing(*variants)
    assert len(result) == 1 and len(result[0]["sources"]) == 2
    assert result == listing(*reversed(variants))
    assert (
        len(
            listing(
                original,
                {
                    **original,
                    "source_text": original["source_text"].replace(
                        "包号：02", "包号：03"
                    ),
                },
            )
        )
        == 2
    )
    first = hit(url=BASE + "?notice=1&utm_medium=rss")
    assert (
        listing(first)[0]["candidate_key"]
        == listing(hit(url=BASE + "?notice=1#x"))[0]["candidate_key"]
    )
    assert len(listing(first, hit(url=BASE + "?notice=2"))) == 2
    assert len(listing(hit(url=BASE + "#/detail/1"), hit(url=BASE + "#/detail/2"))) == 2
    assert (
        len(
            listing(
                hit(url="file:///tmp/a"),
                hit(url="https://user:password@procure.example.cn/u"),
            )
        )
        == 0
    )


def test_weak_matches_do_not_merge_and_sibling_notices_do_not_cancel_other_lots():
    original = hit(body=f"{HEADER}\n{META}\n{DUE}")
    stop = hit("知识库终止公告", "知识库终止公告\n" + META, BASE + "/stop")
    another_lot = hit(
        "知识库 第03包 招标公告",
        original["source_text"].replace("包号：02", "包号：03"),
        BASE + "/b",
    )
    rows = {item["url"]: item for item in listing(original, stop, another_lot)}
    assert rows[BASE]["disposition"] == "review_change"
    assert rows[BASE]["related_urls"] == [stop["url"]]
    assert rows[another_lot["url"]]["disposition"] == "priority_review"
    assert len(listing(hit(), hit(url=BASE + "/other"))) == 2


def test_related_notice_without_topic_words_still_blocks_an_old_invitation():
    original = hit(body=f"{HEADER}\n{META}\n{DUE}")
    amended = hit(
        "项目终止招标公告", "终止招标公告\n" + META, BASE + "/stop", snippet=""
    )
    result = listing(original, amended)
    assert len(result) == 1 and result[0]["disposition"] == "review_change"
    assert result[0]["related_urls"] == [amended["url"]]


def test_iso_instants_and_invalid_provider_values_do_not_promote_bad_hits():
    original = hit(
        body=HEADER + "\n" + DUE, published_at="2099-01-01T12:00:00.234+08:00"
    )
    assert (
        listing(original, as_of="2027-02-22T04:00:00.125Z")[0]["disposition"]
        == "manual_review"
    )
    assert (
        listing({}, None, {"title": {"a": "b"}, "url": BASE}, hit(body=[], snippet=[]))[
            0
        ]["disposition"]
        == "verify_source"
    )


def test_software_track_flags_hardware_contract_even_when_parent_project_matches():
    title = "知识库构建与应用示范项目硬件设备采购招标公告"
    row = hit(title, f"{title}\n{META}\n{DUE}")
    value = listing(row, terms=["知识库"])[0]
    assert (
        value["fit"] == "hardware_scope_review"
        and value["disposition"] == "manual_review"
    )
    assert title in value["evidence"]["fit_quote"]
    assert listing(row, terms=["设备"])[0]["disposition"] == "priority_review"
    assert (
        listing(row, terms=["知识库", "硬件设备"])[0]["disposition"]
        == "priority_review"
    )


def test_mixed_lot_and_unclear_scope_require_verification_without_equipment_false_positive():
    title = "市级知识库建设项目招标公告"
    mixed = hit(title, f"{title}\n采购内容：知识库软件及存储设备\n{DUE}")
    assert listing(mixed)[0]["fit"] == "mixed_scope_review"
    assert listing(mixed)[0]["disposition"] == "manual_review"
    software = hit(title, f"{title}\n采购标的：企业知识库应用软件，不含硬件设备\n{DUE}")
    assert listing(software)[0]["fit"] == "software_scope_indicated"
    assert listing(software)[0]["disposition"] == "priority_review"
    context = hit(
        "智慧项目招标公告", "智慧项目招标公告\n建设背景：市级知识库平台升级规划\n" + DUE
    )
    assert listing(context)[0]["fit"] == "scope_unconfirmed"
    assert listing(context)[0]["disposition"] == "manual_review"


def test_unverified_source_text_is_ignored_for_scope_deadline_and_topic():
    source = "知识库软件招标公告\n采购内容：知识库软件及硬件设备\n" + DUE
    unverified = {
        "title": "知识库年度项目",
        "url": BASE,
        "snippet": "详见公告",
        "verified_detail": False,
        "source_text": source,
    }
    row = listing(unverified)[0]
    assert row["fit"] == "scope_unconfirmed"
    assert row["evidence"] == {"level": "snippet", "quote": "详见公告"}
    assert (
        row["deadline"] is None
        and row["stage"] == "unknown"
        and row["disposition"] == "verify_source"
    )
    assert listing({**unverified, "title": "年度项目"}) == []


def test_explicit_unrelated_purchase_scope_outweighs_general_project_title():
    title = "知识库建设项目招标公告"
    scope = "采购标的：档案搬运与仓储服务"
    value = listing(hit(title, f"{title}\n{scope}\n{DUE}"), terms=["知识库"])[0]
    assert (
        value["fit"] == "scope_unconfirmed" and value["disposition"] == "manual_review"
    )


def test_quotation_submission_deadline_is_distinct_from_quote_validity_period():
    title = "知识库系统询价公告"
    scope = "采购标的：知识库系统"
    active = listing(
        hit(title, f"{title}\n{scope}\n报价截止时间：2027年2月23日 17时00分")
    )[0]
    assert active["disposition"] == "priority_review"
    assert active["deadline"] == "2027-02-23T17:00:00+08:00"
    validity = listing(
        hit(title, f"{title}\n{scope}\n报价有效期至2027年2月23日 17时00分")
    )[0]
    assert validity["disposition"] == "verify_deadline" and validity["deadline"] is None


def test_official_notice_combines_opening_heading_or_gives_an_acceptance_window():
    combined = "提交投标文件截止时间、开标时间和地点 2026年11月25日09点00分"
    closed = listing(
        hit(body=f"{HEADER}\n{combined}"), as_of="2026-11-25T09:00:00+08:00"
    )[0]
    assert closed["deadline"] == "2026-11-25T09:00:00+08:00"
    assert closed["disposition"] == "archived"
    window = (
        "提交响应文件时间 2026年11月25日至11月27日（北京时间9:30-13:00，15:30-18:00）"
    )
    notice = hit(body=f"{HEADER}\n{window}")
    assert listing(notice, as_of="2026-11-28")[0]["disposition"] == "archived"
    last_day = listing(notice, as_of="2026-11-27")
    assert last_day[0]["deadline"] == "2026-11-27"
    assert last_day[0]["disposition"] == "verify_deadline"
    conflict = hit(body=f"{HEADER}\n{window}\n{combined}")
    assert listing(conflict, as_of="2026-11-24")[0]["deadline"] is None


def test_numbered_procurement_service_can_mention_track_only_in_body():
    t = "智能监管相关服务项目采购意向公告"
    row = listing(
        hit(t, "（二）知识图谱与大数据筛查服务", source_title=t), terms=["知识图谱"]
    )[0]
    assert row["fit"] == "software_scope_indicated"
    assert row["disposition"] == "track_intention" and row["deadline"] is None


def test_policy_source_disambiguates_opinion_but_preserves_mixed_column_tender():
    title = "关于深入推进基础教育高质量发展的意见_最新政策_中国政府网"
    policy = hit(title, "深入实施基础教育数字化战略", source_title=title, source_kind="policy")
    row = listing(policy, terms=["数字化"])[0]
    assert (row["stage"], row["disposition"], row["stage_basis"]) == ("policy", "policy_watch", title)
    assert row["term_locations"] == [{"term":"数字化","fields":["body"]}]
    assert listing({**policy, "source_kind":"procurement"}, terms=["数字化"])[0]["stage"] == "unknown"
    assert listing(hit(HEADER, HEADER + "\n" + DUE, source_title=HEADER, source_kind="policy"))[0]["disposition"] == "priority_review"


def test_buyer_only_match_and_same_term_in_subject_are_distinct():
    buyer = "天南智能中心"
    title = buyer + "办公桌采购公告"
    doc = hit(title, f"{title}\n采购人：{buyer}\n采购标的：办公桌\n{DUE}", source_title=title)
    row = listing(doc, terms=["智能"])[0]
    assert row["disposition"] == "manual_review"
    assert row["term_locations"] == [{"term":"智能","fields":["purchaser"]}]
    updated = {**doc, "source_text":doc["source_text"].replace("采购标的：办公桌", "采购标的：智能终端")}
    changed = listing(updated, terms=["智能"])[0]
    assert changed["term_locations"] == [{"term":"智能","fields":["purchaser","subject"]}]
    assert changed["disposition"] == "priority_review"
    assert listing(updated, as_of="2027-02-24", terms=["智能"])[0]["disposition"] == "archived"
