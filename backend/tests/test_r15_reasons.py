"""Synthetic control for the 11 archived scenarios and two equipment distractors."""
from app.services.commercial_track_reasons import classify
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import team as team
from test_r15_manifest import fixture, run

AT = "2026-12-11T07:44:21.915156+00:00"
CFG = {
    "terms": ["知识库", "数字化"], "aliases": [], "regions": [], "exclude_terms": [],
    "synonym_groups": ["数字化=数智化|智能"], "title_exclusions": ["监理"],
}


def original(key, title, body, kind="procurement"):
    spans = []
    offset = 0
    for index, text in enumerate(body.splitlines()):
        spans.append({"text": text, "id": str(index), "revision_id": key, "char_start": offset})
        offset += len(text) + 1
    return {
        "url": "https://isolated.example/" + key, "title": title, "source_title": title,
        "source_kind": kind, "source_text": body, "source_spans": spans, "revision_id": key,
        "verified_detail": True,
    }


def controls():
    samples = [
        original("n" + str(i), "采购公告", "采购标的：" + name)
        for i, name in enumerate(("垃圾收运", "进口仪器", "洗消设备", "动物饲养系统"))
    ]
    samples.extend([
        original("p1", "关于推进基础教育高质量发展的意见", "深入实施基础教育数字化战略", "policy"),
        original("p2", "关于基础研究的意见", "支持开放教育。", "policy"),
        original("p3", "关于育人的意见", "优化人才培养。", "policy"),
        original("s1", "采购公告", "采购标的：物业"),
        original("s2", "采购公告", "采购标的：防火墙"),
        original("s3", "数字化设计咨询采购公告", "采购标的：数字化设计咨询\n响应截止时间：2026年12月10日 09:00"),
        original("s4", "数字化监理采购公告", "采购标的：数字化监理"),
        original("e1", "智能中心招标公告", "采购人：智能中心\n采购标的：洗消设备\n投标截止时间：2027年1月4日 09:30"),
        original("e2", "动物智能饲养招标公告", "采购人：研究中心\n采购标的：智能饲养设备\n投标截止时间：2027年1月4日 09:30"),
    ])
    return samples


def test_13_fixed_cases_repeatable():
    pairs = []
    for item in controls():
        old, new = [classify([item], CFG, 3, AT, exact=exact) for exact in (True, False)]
        assert classify([item], CFG, 3, AT) == new
        pairs.append([rows[0]["disposition"] if rows else "-" for rows in (old, new)])
    assert len(pairs) == 13 and pairs[4] == ["policy_watch", "policy_watch"]
    assert pairs[9] == ["archived", "archived"] and pairs[-2:] == [["-", "manual_review"]] * 2
    assert sum(old != "-" for old, new in pairs) == 2 and sum(new != "-" for old, new in pairs) == 4
    assert all("priority_review" not in pair for pair in pairs)


def test_three_lots_field_rules_offsets_and_missing_original():
    body = (
        "采购人：知识库中心\n项目编号：SYN-1\n投标截止时间：2027年01月04日 09:30\n"
        "包号：A\n采购标的：服务器\n包号：B\n采购标的：服务器和知识库软件\n实施要求：部署知识库\n"
        "包号：C\n采购标的：知识库软件许可"
    )
    hit = original("three", "招标公告", body)
    parts = {item["lot_id"]: item for item in classify([hit], CFG, 7, AT)}
    assert parts["A"]["disposition"] == "manual_review"
    assert parts["B"]["scope_kind"] == "mixed" and parts["B"]["disposition"] == "manual_review"
    assert parts["C"]["disposition"] == "priority_review"
    assert all(r["span_id"] in ("0", "9") for r in parts["C"]["reasons"])
    for row in parts.values():
        for reason in row["reasons"]:
            assert body[reason["offset"]:reason["offset"] + reason["length"]] == reason["term"]
    blocked = classify([hit], {**CFG, "implementation_exclusions": ["部署"]}, 8, AT)
    assert [r["lot_id"] for r in blocked if r["excluded"]] == ["B"]
    missing = {**hit, "revision_id": None, "source_spans": []}
    assert classify([missing], CFG, 7, AT)[0]["disposition"] == "verify_source"


def test_field_exclusions_persist_and_lose_grant(team, monkeypatch):
    req, _ = team
    src, path, tid, _, _, _ = fixture(team, monkeypatch, count=2)
    base = path.removesuffix("/coverage-periods") + "/tracks/" + tid
    body = dict(name="企业软件", terms=["企业软件"], synonym_groups=["企业软件=知识库"],
                subject_exclusions=["软件实施"], expected_revision=1, source_ids=[src["id"]], idempotency_key="update")
    assert req("admin", "PUT", base, {**body, "synonym_groups": ["错误"]}).status_code == 422
    ok(req("admin", "PUT", base, body))
    run(team, tid, "filtered")
    response = ok(req("editor", "GET", base + "/runs"))["items"][0]
    item = response["candidates"][0]
    assert item["rules_revision"] == 2 and item["excluded"] and item["disposition"] == "archived"
    assert item["reasons"][0]["term_group"] == "企业软件"
    assert item["reasons"][-1]["polarity"] == "exclude"
    restrict(req, src)
    redacted = ok(req("editor", "GET", base + "/runs"))["items"][0]
    assert redacted["candidates"] == [] and "知识库" not in str(redacted)
