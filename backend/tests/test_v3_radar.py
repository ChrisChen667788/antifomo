"""Synthetic procurement replay. All HTTP goes through TestClient and a migrated temporary database."""

from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from app.services import commercial_v3_radar_fields as f
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team  # noqa: PLC0414

NOW = datetime(2029, 1, 1, tzinfo=UTC)


def example(day=1, lines=(), stage="采购公告", lot="1"):
    return f.event(
        {
            "id": str(day),
            "revision_id": f"r{day}",
            "title": stage,
            "kind": "procurement",
            "notice_kind": "unknown",
            "discovered": "2028-12-21",
            "observed": "2028-12-21",
            "published_at": f"2028-12-{day:02d}" if day else None,
            "spans": [
                {"id": f"s{day}-{i}", "text": l}
                for i, l in enumerate([f"包号：{lot}", *lines])
            ],
        }
    )


def test_39_sparse_corrections_and_ambiguous_order():
    a = example(
        lines=["资格要求：A", "预算金额：200万元", "投标截止时间：2029-04-04 11:00"]
    )
    b = example(2, ["资格要求：B", "投标截止时间：不变"], "更正公告")
    c = example(3, ["预算金额：100万元"], "更正公告")
    resolved = f.adjudicate([a, b, c], "1", NOW)
    assert resolved["current"]["eligibility"]["revision_id"] == "r2"
    assert resolved["current"]["budget"]["value"] == "100万元"
    assert resolved["current"]["deadline"] is None
    assert resolved["timeline"][1]["fields"]["deadline"]["mode"] == "明确保留"
    assert not f.adjudicate(
        [a, example(0, ["预算金额：300万元"], "更正公告")], "1", NOW
    )["current"]["budget"]
    conflict = example(4, ["资格要求：甲", "资格要求：乙"], "更正公告")
    assert not f.adjudicate([a, conflict], "1", NOW)["current"]["eligibility"]


def test_310_registration_gate():
    a = example(
        lines=[
            "报名截止时间：2028-12-26 10:00",
            "答疑开始时间：2028-12-29 12:30",
            "答疑截止时间：2029-01-02 11:00",
            "投标截止时间：2029-01-12 12:00",
        ]
    )
    result = f.adjudicate([a], "1", NOW)["windows"]
    assert [r["status"] for r in result] == ["已关闭", "缺报名凭据", "缺报名凭据"]
    assert result[2]["closes"]["instant"] == "2029-01-12T12:00:00+08:00"
    assert f.adjudicate([a], "1", NOW, True)["windows"][1]["status"] == "窗口内"


def test_311_dst():
    fold = f.local_clock("2026-10-25 01:30", "Europe/London")
    assert len(fold["candidates"]) == 2 and fold["instant"] is None
    assert (
        f.local_clock("2026-10-25 01:30+01:00")["instant"]
        == "2026-10-25T08:30:00+08:00"
    )
    assert f.local_clock("2026-03-29 01:30 [Europe/London]")["candidates"] == []
    assert f.local_clock("2026-10-25")["instant"] is None


def test_316_award_and_317_anniversary():
    a = example(
        lines=[
            "中标供应商：合成供应商",
            "中标金额：50万",
            "币种：CNY",
            "联合体成员：乙方",
            "中标候选人：甲方",
            "品牌：品牌一",
            "合同起始日期：2028-02-29",
            "合同期限：一年",
            "续期条款：可续签一年",
        ],
        stage="中标公告",
    )
    row = f.adjudicate([a], "1", NOW)["timeline"][0]
    assert [i["role"] for i in row["suppliers"]] == [
        "正式授标",
        "联合体成员",
        "候选人",
        "正文提及",
    ]
    assert [i["amount"] is not None for i in row["suppliers"]] == [
        True,
        False,
        False,
        False,
    ]
    assert (
        row["contract"]["earliest"] == "2029-02-28"
        and row["contract"]["latest"] == "2030-02-28"
    )
    assert not f.expiration([{"name": "合同期限", "value": "一年"}])["earliest"]
    b = example(lines=["中标供应商：技术要求中的品牌"])
    assert (
        f.adjudicate([b], "1", NOW)["timeline"][0]["suppliers"][0]["role"] == "正文提及"
    )


def test_36_authorized_pagination_37_history_38_rebid(team):
    req, ids = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"

    def add(number, slug, stage="采购公告", extra=""):
        return capture(
            req,
            src,
            "合成测试" + stage,
            slug,
            f"采购人：合成公司\n项目编号：{number}\n发布时间：2028-12-01 13:00\n包号：1\n{extra}",
        )

    add("A-10", "a", "终止公告")
    for i in range(7):
        add(f"D-{i}", "d" + str(i))
    add("P-10", "b", extra="原项目编号：A-10\n报名回执编号：A111")

    def read(**args):
        return ok(req("editor", "GET", path + "?" + urlencode(args)))

    page = read()
    assert page["total"] == 9
    assert len(read(cursor=page["next"])["items"]) == 3
    assert req("admin", "GET", path + "?cursor=" + page["next"]).status_code == 409
    assert req("external", "GET", path).status_code in (403, 404)
    assert read(at=(datetime.now(UTC) - timedelta(days=1)).isoformat())["total"] == 0
    p = read(q="P-10")["items"][0]
    assert p["link"]["number"] == "A-10" and p["link"]["decision"] == "pending"
    post = {
        "ref": p["ref"],
        "basis": p["basis"],
        "action": "confirm",
        "evidence": p["link"]["evidence"]["span_id"],
        "revision": 0,
        "idempotency_key": "a",
    }
    for _ in range(2):
        assert ok(req("editor", "POST", path, post))["revision"] == 1
    assert read(q="P-10")["items"][0]["link"]["decision"] == "confirm"
    assert (
        req(
            "editor", "POST", path, {**post, "action": "reject", "idempotency_key": "b"}
        ).status_code
        == 409
    )
    ok(
        req(
            "editor",
            "POST",
            path,
            {**post, "action": "unlink", "idempotency_key": "c", "revision": 1},
        )
    )
    assert (
        req(
            "editor",
            "POST",
            path,
            {
                **post,
                "action": "receipt",
                "lot": "1",
                "idempotency_key": "d",
                "revision": 2,
            },
        ).status_code
        == 409
    )
    ok(
        req(
            "editor",
            "POST",
            path,
            {
                **post,
                "action": "receipt",
                "evidence": p["lots"][0]["proofs"][0]["span_id"],
                "lot": "1",
                "idempotency_key": "e",
                "revision": 2,
            },
        )
    )
    assert read(q="P-10")["items"][0]["lots"][0]["receipt"]
    add("P-10", "c", "更正公告", "资格要求：A")
    changed = read(q="P-10")["items"][0]
    assert changed["stale"] and not changed["lots"][0]["receipt"]
    assert req("editor", "GET", path + "?cursor=" + page["next"]).status_code == 409
    restrict(req, src)
    assert read()["total"] == 0 and req("editor", "POST", path, post).status_code == 404


def test_36_300_notice_boundary_and_single_process_budget(team):
    req, ids = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"
    for i in range(300):
        number = "EDGE-1" if i in {0, 299} else "OVER-2" if i <= 41 else f"OTHER-{i}"
        stage = "更正公告" if i == 299 or 1 < i <= 41 else "采购公告"
        body = f"采购人：合成公司\n项目编号：{number}\n发布时间：2028-12-{2 if i == 299 else 1:02d} 09:00\n包号：1\n预算金额：{i + 100}万元"
        capture(req, src, "合成测试" + stage, f"p-{i}", body)
    page = ok(req("editor", "GET", path))
    assert page["total"] == 259
    edge = ok(req("editor", "GET", path + "?q=EDGE-1"))["items"][0]
    assert edge["count"] == 2 and not edge["blocked"]
    assert edge["lots"][0]["current"]["budget"]["value"] == "399万元"
    over = ok(req("editor", "GET", path + "?q=OVER-2"))["items"][0]
    assert over["blocked"] and not over["lots"]
    ordinary = ok(req("editor", "GET", path + "?q=OTHER-151"))["items"][0]
    assert not ordinary["blocked"] and ordinary["count"] == 1


def test_312_shared_provider_lease_across_independent_connections(
    tmp_path, monkeypatch
):
    from urllib.error import HTTPError
    from uuid import uuid4

    import pytest
    from app.models.commercial_v3_radar import ProviderLease
    from app.services import commercial_v3_radar_lease as quota
    from app.services.commercial_identity import Principal
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    engines = [
        create_engine(f"sqlite:///{tmp_path / 'lease.sqlite'}") for _ in range(2)
    ]
    ProviderLease.__table__.create(engines[0])
    one, two = Principal(uuid4()), Principal(uuid4())
    calls = []
    with Session(engines[0]) as a, Session(engines[1]) as b:

        def blocked(ocid):
            calls.append(ocid)
            with pytest.raises(HTTPException) as err:
                quota.read(b, two, ocid, NOW)
            assert err.value.status_code == 429 and err.value.detail["owner"] == "other"
            raise HTTPError("", 429, "limited", {"Retry-After": "300"}, None)

        monkeypatch.setattr(quota.uk, "read_process", blocked)
        with pytest.raises(HTTPException):
            quota.read(a, one, "ocds-h6vhtk-123456", NOW)
        with pytest.raises(HTTPException) as err:
            quota.read(b, two, "other", NOW + timedelta(minutes=4))
        assert err.value.detail["reason"] == "limited" and calls == [
            "ocds-h6vhtk-123456"
        ]
        monkeypatch.setattr(quota.uk, "read_process", lambda ocid: ocid)
        assert quota.read(b, two, "new", NOW + timedelta(minutes=6)) == "new"
    for engine in engines:
        engine.dispose()


def test_313_314_ted_boundaries_315_sam_observations(team):
    req, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"

    def variant(language, amount):
        return f"""<ContractNotice><ID>N-99</ID><VersionID>03</VersionID>
        <NoticeLanguageCode>{language}</NoticeLanguageCode><IssueDate>2026-09-01</IssueDate><CountryCode>FR</CountryCode>
        <ProcurementProjectLot><ID>LOT-1</ID><ProcurementProject><ItemClassificationCode>12345678</ItemClassificationCode>
        <EstimatedOverallContractAmount currencyID="EUR">{amount}</EstimatedOverallContractAmount></ProcurementProject></ProcurementProjectLot>
        <ProcurementProjectLot><ID>LOT-2</ID><ItemClassificationCode>87654321</ItemClassificationCode></ProcurementProjectLot>
        <ProcurementProjectLot><ID>LOT-3</ID></ProcurementProjectLot>
        </ContractNotice>"""

    ted = {
        "action": "ted",
        "xml": f"<Notices>{variant('en', 21)}{variant('fr', 22)}</Notices>",
        "confirmed": True,
        "cpv": "12345678",
        "country": "FR",
        "since": "2026-09-01",
        "until": "2026-09-30",
    }
    reply = ok(req("editor", "POST", path, ted))
    assert reply["count"] == 1 and reply["items"][0]["conflicts"] == ["amount"]
    assert [r["cpv"] for r in reply["items"][0]["variants"][0]["lots"]] == [
        ["12345678"],
        ["87654321"],
        [],
    ]
    assert ok(
        req(
            "editor",
            "POST",
            path,
            {**ted, "xml": "<Root>" + variant("en", 1) * 21 + "</Root>"},
        )
    )["truncated"]
    for update in [
        {"confirmed": False},
        {"xml": "<!DOCTYPE x><Root />"},
        {"xml": "<Other/>"},
        {"until": "2027-01-02"},
    ]:
        assert req("editor", "POST", path, {**ted, **update}).status_code == 422
    sam = {
        "action": "sam",
        "noticeId": "AAA",
        "title": "Synthetic notice",
        "postedDate": "2026-09-19",
        "confirmed": True,
        "idempotency_key": "a",
    }
    first = ok(req("editor", "POST", path, sam))
    assert first["observations"] == 1
    assert ok(req("editor", "POST", path, {**sam, "idempotency_key": "b"})) == first
    changed = ok(
        req("editor", "POST", path, {**sam, "title": "Revised", "idempotency_key": "c"})
    )
    assert changed["observations"] == 2 and changed["first"] == first["first"]
    assert (
        req("editor", "POST", path, {**sam, "api_key": "not-a-key"}).status_code == 422
    )
    assert req("external", "POST", path, sam).status_code in {403, 404}


def test_318_319_compare_is_frozen_and_trial_and_rollback_are_track_local(team):
    req, ids = team
    src = source(team, "procurement")
    base = f"/api/commercial/spaces/{ids['space']}/tracks"
    path = base + "/followup/processes"

    def create(key):
        return ok(
            req(
                "editor",
                "POST",
                base,
                {
                    "name": key,
                    "terms": ["知识库"],
                    "source_ids": [src["id"]],
                    "idempotency_key": key,
                },
            )
        )

    first, second = create("first"), create("second")
    for i in range(7):
        title = "知识库" if i <= 4 else "智能导办"
        stage = "更正公告" if 0 < i <= 4 else "采购公告"
        number = "RED-01" if i <= 4 else f"BLUE-{i}"
        capture(
            req,
            src,
            title + stage,
            f"signal-{i}",
            f"采购人：合成买方\n项目编号：{number}\n包号：1\n采购标的：{title}",
        )
    cmd = {
        "action": "compare",
        "track_id": first["id"],
        "revision": 1,
        "terms": ["智能导办"],
        "idempotency_key": "comparison",
    }
    report = ok(req("editor", "POST", path, cmd))
    assert report["count"] == 3 and report["current"]["unlabelled"] == 3
    assert report["current"]["recall"] is None
    assert report["current"]["hits"] == 1 and report["candidate"]["hits"] == 2
    row = next(r for r in report["items"] if r["number"] == "BLUE-5")
    ok(
        req(
            "editor",
            "POST",
            path,
            {
                "action": "positive",
                "ref": row["ref"],
                "basis": row["basis"],
                "revision": 0,
                "idempotency_key": "tag",
            },
        )
    )
    launch = {
        **cmd,
        "action": "trial",
        "basis": report["basis"],
        "idempotency_key": "trial",
    }
    assert req("editor", "POST", path, launch).status_code == 409
    report = ok(req("editor", "POST", path, cmd))
    assert report["current"]["missed"] == 1 and report["candidate"]["recall"] == 1
    assert (
        ok(req("editor", "POST", path, {**launch, "basis": report["basis"]}))[
            "revision"
        ]
        == 2
    )
    tracks = ok(req("editor", "GET", base))["items"]
    assert next(t for t in tracks if t["id"] == second["id"])["revision"] == 1
    rollback = {
        **cmd,
        "action": "rollback",
        "idempotency_key": "rollback",
        "revision": 2,
    }
    assert ok(req("editor", "POST", path, rollback)) == {
        "revision": 3,
        "terms": ["知识库"],
    }
    assert ok(req("editor", "POST", path, rollback))["revision"] == 3


def test_310_elapsed_preparation_across_dst_and_inconsistent_opening():
    before_dst = datetime(2029, 3, 20, tzinfo=UTC)
    a = example(
        lines=[
            "报名截止时间：2029-03-25 09:00 [Europe/London]",
            "答疑开始时间：2029-03-25 11:15 [Europe/London]",
            "答疑截止时间：2029-03-25 11:00 [Europe/London]",
        ]
    )
    windows = f.adjudicate([a], "1", before_dst, team="Europe/London")["windows"]
    assert windows[0]["closes"]["instant"] == "2029-03-25T09:00:00+01:00"
    assert windows[0]["prepare"] == "2029-03-24T08:00:00+00:00"
    assert windows[1]["status"] == "开放与截止冲突" and not windows[1]["prepare"]
    assert not f.adjudicate([a], "1", before_dst, True)["windows"][0]["prepare"]
    assert not f.adjudicate([a], "1", datetime(2029, 4, 1, tzinfo=UTC))["windows"][0][
        "prepare"
    ]


def test_310_selective_amendment_never_reuses_replaced_proofs(team):
    req, ids = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"

    def add(day, lines):
        capture(
            req,
            src,
            "合成项目" + ("采购公告" if day == 1 else "更正公告"),
            f"p-{day}",
            f"采购人：合成公司\n项目编号：T-433\n发布时间：2028-12-{day:02d} 09:00\n来源时区：Europe/London\n{lines}",
        )

    add(
        1,
        "包号：1\n报名回执编号：REG1\n包号：2\n报名回执编号：REG2\n投标截止时间：2038-11-24 17:00",
    )

    def read():
        return ok(req("editor", "GET", path))["items"][0]

    def write(view, action, lot, key, status=200, **extra):
        payload = {
            "ref": view["ref"],
            "basis": view["basis"],
            "revision": view["revision"],
            "action": action,
            "lot": lot,
            "idempotency_key": key,
            **extra,
        }
        result = req("editor", "POST", path, payload)
        assert result.status_code == status, result.text[:250]

    initial = read()
    a, b = initial["lots"]
    assert not a["reasons"] and not b["reasons"]
    assert b["windows"][2]["closes"]["instant"] == "2038-11-25T01:00:00+08:00"
    original = a["proofs"][0]["span_id"]
    write(initial, "receipt", "1", "r1", evidence=original)
    write(read(), "receipt", "2", "r2", evidence=b["proofs"][0]["span_id"])
    prep = {"registration_deadline": 12, "clarification_deadline": 24, "deadline": 36}
    write(read(), "prepare", "2", "bad", 422, preparation={**prep, "deadline": -1})
    write(read(), "prepare", "2", "missing", 422)
    write(read(), "prepare", "3", "unknown", 409, preparation=prep)
    write(read(), "prepare", "2", "shift", preparation=prep)
    before = read()
    add(2, "包号：1\n报名回执编号：REG3")
    write(before, "prepare", "2", "stale", 409, preparation=prep)
    changed = read()
    a, b = changed["lots"]
    assert changed["stale"] and a["stale"] and not b["stale"]
    assert not a["receipt"] and [r["value"] for r in a["proofs"]] == ["REG3"]
    assert b["receipt"]["value"] == "REG2" and b["preparation"] == prep
    assert b["windows"][2]["prepare"] == "2038-11-23T13:00:00+08:00"
    write(changed, "receipt", "1", "superseded", 409, evidence=original)
    write(changed, "receipt", "1", "replacement", evidence=a["proofs"][0]["span_id"])
    assert [r["receipt"]["value"] for r in read()["lots"]] == ["REG3", "REG2"]
    assert read()["lots"][1]["preparation"] == prep
    add(3, "包号：1\n报名回执编号：已撤回")
    assert not read()["lots"][0]["proofs"]
    add(4, "资格要求：需补充证明")
    assert all(not r["receipt"] and not r["preparation"] for r in read()["lots"])


def test_314_ted_cross_batch_opt_in_retains_private_field_sources(team):
    from hashlib import sha256

    req, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"

    def xml(language, amount, version="02", identifier="X001"):
        return f"""<ContractNotice><ID>{identifier}</ID><VersionID>{version}</VersionID>
        <NoticeLanguageCode>{language}</NoticeLanguageCode><IssueDate>2026-06-05</IssueDate>
        <CountryCode>FR</CountryCode><Ignored>do-not-retain-me</Ignored>
        <ProcurementProjectLot><ID>1</ID><ItemClassificationCode>12345678</ItemClassificationCode>
        <EstimatedOverallContractAmount currencyID="EUR">{amount}</EstimatedOverallContractAmount>
        </ProcurementProjectLot></ContractNotice>"""

    def post(raw, actor="editor", status=200, retain=True):
        payload = {
            "action": "ted",
            "xml": raw,
            "cpv": "12345678",
            "country": "FR",
            "since": "2026-06-01",
            "until": "2026-06-05",
            "confirmed": True,
            "retain": retain,
        }
        r = req(actor, "POST", path, payload)
        assert r.status_code == status, r.text[:250]
        assert "do-not-retain-me" not in r.text
        if status == 200:
            return r.json()["items"][0]

    first = xml("FR", 99)
    original = post(first)
    assert original["variants"][0]["source"] == {
        "xml_sha256": sha256(first.encode()).hexdigest(),
        "position": 1,
    }
    assert post(first) == original
    assert not post(xml("EN", 98), retain=False)["conflicts"]
    assert not post(xml("EN", 98), actor="admin")["conflicts"]
    assert not post(xml("EN", 98, version="03"))["conflicts"]
    post(
        "<Notices>" + first + xml("EN", 98, identifier="X002") + "</Notices>",
        status=422,
    )
    post("<Notices>" + first * 21 + "</Notices>", status=422)
    post(first, status=422, retain="on")
    second = post(xml("EN", 98))
    assert second["conflicts"] == ["amount"]
    assert {v["language"]: v["in_batch"] for v in second["variants"]} == {
        "FR": False,
        "EN": True,
    }
    assert len(post(first)["variants"]) == 2


def test_317_conflicting_explicit_end_blocks_anniversary():
    labels = ["合同开始日期：2028-02-29", "合同期限：一年", "续签条款：无"]
    for explicit in ["2029-02-27", "2029-02-28", "2029-07-31", "待定"]:
        event = example(lines=[*labels, "合同截止日期：" + explicit], stage="中标公告")
        result = f.adjudicate([event], "1", NOW)["timeline"][0]["contract"]
        assert result["declared_end"] == explicit
        assert result["evidence"][-1]["quote"] == "合同截止日期：" + explicit
        if explicit.startswith("2029-02"):
            assert result["earliest"] == result["latest"] == "2029-02-28"
        else:
            assert result["earliest"] is result["latest"] is None
            assert "不一致" in result["pending"]
