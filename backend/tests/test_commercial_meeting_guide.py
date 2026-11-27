"""Meeting preparation through the workspace HTTP interface and a migrated, temporary DB."""

from uuid import UUID, uuid4

from sqlalchemy import create_engine, update

from app.models.commercial_business import CommercialOpportunity
from test_r5_commercial_journey import team


def ok(response):
    assert response.is_success, response.text
    return response.json()


def deal(team, kind, body, title, action):
    req, ids = team
    host = f"{kind}.example"
    source = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": title,
                "entry_url": "https://" + host,
                "approved_domains": [host],
                "authorization_ref": "synthetic",
                "kind": kind,
                "status": "active",
                "idempotency_key": kind,
            },
        )
    )
    signal = ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{source['id']}/imports",
            {
                "url": f"https://{host}/one",
                "title": title,
                "body": body,
                "authorization_ref": "synthetic",
                "idempotency_key": kind,
            },
        )
    )["signals"][0]
    account = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": ids["space"],
                "name": title,
                "signal_ids": [signal["id"]],
                "idempotency_key": kind,
            },
        )
    )
    opp = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": account["id"],
                "signal_id": signal["id"],
                "title": title,
                "owner_id": ids["editor"],
                "next_action": action,
                "reason": "作为访谈候选",
                "idempotency_key": kind,
            },
        )
    )
    return source, signal, "/api/commercial/opportunities/" + opp["id"]


def test_meeting_and_practice_use_the_same_role_specific_opportunity_evidence(team):
    req, ids = team
    purchase = deal(
        team,
        "procurement",
        "采购人：港区运营中心\n项目编号：P-702\n包号：A2\n采购需求：核对泊位传感器读数\n资格要求：须有临港现场案例\n"
        "答疑截止时间：2030-04-09\n投标截止时间：2030-04-18",
        "港区感知采购公告",
        "取得泊位样本授权",
    )
    policy = deal(
        team,
        "policy",
        "文号：数转〔2030〕7号\n适用范围：临港船舶维修企业\n申请条件：本地企业实际运营满一年\n"
        "施行日期：2030-03-01\n申报时间：2030-05-01 至 2030-05-31",
        "船舶企业改造支持通知",
        "核对申报主体的登记地",
    )
    company = deal(team, "company", "业务需求：装配异常工单仍靠手工分发", "装配线排程", "访谈装配班组")
    all_guides = {}
    for source, signal, path in [purchase, policy, company]:
        guides = {}
        for role in ("sales", "sa"):
            guide = ok(req("editor", "GET", path + "/meeting-guide?role=" + role))
            first = ok(req("editor", "GET", path + "/coaching?scenario=first_meeting&role=" + role))
            assert [t["question"] for t in first["targets"]] == guide["questions"]
            assert first["materials"] == guide["materials"] and first["completion"] == guide["completion"]
            assert len(guide["questions"]) == 3 and guide["current_next_action"] in guide["questions"][-1]
            assert (
                guide["guide_mode"] == "source_linked"
                and guide["source_revision_id"] == signal["revision_id"]
            )
            spans = {s["id"]: s["text"] for s in signal["spans"]}
            assert guide["source_refs"] and all(
                ref["quote"] in spans[ref["span_id"]] and ref["signal_id"] == signal["id"]
                for ref in guide["source_refs"]
            )
            guides[role] = guide
        assert guides["sales"]["questions"] != guides["sa"]["questions"]
        assert guides["sales"]["completion"] != guides["sa"]["completion"]
        all_guides[signal["kind"]] = guides
    assert len({tuple(v["sales"]["questions"]) for v in all_guides.values()}) == 3
    purchase_guide = all_guides["procurement"]
    sales = "".join(purchase_guide["sales"]["questions"])
    assert all(term in sales for term in ["港区运营中心", "P-702", "A2", "须有临港现场案例", "2030-04-18"])
    assert "2030-04-09" not in sales
    assert "泊位传感器读数" in purchase_guide["sa"]["questions"][0]
    assert "技术条款" in "".join(purchase_guide["sa"]["materials"])
    policy_sales = "".join(all_guides["policy"]["sales"]["questions"])
    assert all(
        term in policy_sales
        for term in [
            "数转〔2030〕7号",
            "本地企业实际运营满一年",
            "施行日期“2030-03-01”",
            "2030-05-31",
            "预算",
        ]
    )
    assert "临港船舶维修企业" in all_guides["policy"]["sa"]["questions"][0]
    assert "装配异常工单" in all_guides["company"]["sa"]["questions"][0]
    path = purchase[-1]
    concern = ok(req("editor", "GET", path + "/coaching?scenario=objection&role=sales"))
    assert "须有临港现场案例" in concern["targets"][0]["question"]
    visit = ok(
        req(
            "admin",
            "POST",
            path + "/meetings",
            {
                "role": "sales",
                "customer_facts": "已确认传感器型号",
                "unconfirmed": "专网可否远程接入",
                "next_action": "找客户网络组核对",
                "owner_id": ids["editor"],
                "idempotency_key": "visit",
            },
        )
    )
    objection = ok(
        req("editor", "GET", path + "/coaching?scenario=objection&role=sa&meeting_id=" + visit["id"])
    )
    assert "专网可否远程接入" in objection["targets"][0]["question"]
    assert (
        "专网"
        not in ok(req("editor", "GET", policy[-1] + "/coaching?scenario=objection&role=sa"))["targets"][0][
            "question"
        ]
    )


def test_revoked_or_missing_evidence_cannot_leak_through_guides_or_sessions(team, tmp_path):
    req, _ = team
    source, signal, path = deal(
        team,
        "procurement",
        "采购人：合成保密局\n答疑截止时间：2030-11-07",
        "保密接入项目采购公告",
        "私有事项复核",
    )
    before = ok(req("editor", "GET", path + "/meeting-guide?role=sales"))
    assert "尚未核到原文的资格条件" in "".join(before["questions"])
    assert "2030-11-07" not in "".join(before["questions"])
    payload = {
        "role": "sa",
        "scenario": "first_meeting",
        "answers": {"data": "保密测试复核"},
        "idempotency_key": "prepare",
    }
    saved = ok(req("editor", "POST", path + "/coaching", payload))
    private = [signal["id"], signal["revision_id"], "保密", "私有事项", "2030-11-07"]
    assert ok(req("editor", "GET", path + "/coaching/sessions"))["items"]
    direct = req("external", "GET", path + "/meeting-guide?role=sales")
    assert direct.status_code == 403 and not any(v in direct.text for v in private)
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + source["id"],
            {**source["config"], "audience": "owner", "expected_revision": source["revision"]},
        )
    )
    generic = ok(req("editor", "GET", path + "/meeting-guide?role=sales"))
    assert (
        len(generic["questions"]) == 3 and generic["guide_mode"] == "generic" and not generic["source_refs"]
    )
    assert not any(v in str(generic) for v in private)
    for scenario in ("objection", "first_meeting"):
        hidden = ok(
            req("editor", "GET", path + f"/coaching?role=sa&scenario={scenario}&meeting_id={uuid4()}")
        )
        assert (
            not hidden["meeting_context"]
            and not hidden["meeting_id"]
            and not any(v in str(hidden) for v in private)
        )
    for response in [
        req("editor", "GET", path + "/coaching/sessions"),
        req("editor", "POST", path + "/coaching", payload),
        req(
            "editor",
            "POST",
            path + "/coaching/" + saved["id"] + "/comments",
            {"field": "data", "comment": "复核", "expected_revision": 1, "idempotency_key": "comment"},
        ),
    ]:
        assert response.status_code == 403 and not any(v in response.text for v in private)

    # Imported legacy projects can outlive a source. Rebinding must not expose a snapshot of the old project.
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        oid = UUID(path.rsplit("/", 1)[1])

        def rebind(new_id):
            with engine.begin() as db:
                db.execute(
                    update(CommercialOpportunity)
                    .where(CommercialOpportunity.id == oid)
                    .values(signal_id=new_id)
                )

        rebind(uuid4())
        orphan = ok(req("admin", "GET", path + "/meeting-guide?role=sales"))
        assert orphan == generic
        other = deal(team, "company", "需求：备件清单改为在线订阅", "订阅线索", "估算订阅工作量")
        rebind(UUID(other[1]["id"]))
        assert ok(req("admin", "GET", path + "/coaching/sessions"))["items"] == []
        denied = req(
            "admin",
            "POST",
            path + "/coaching/" + saved["id"] + "/comments",
            {"field": "data", "comment": "复核", "expected_revision": 1, "idempotency_key": "comment"},
        )
        assert denied.status_code in (403, 404) and not any(v in denied.text for v in private)
    finally:
        engine.dispose()


def test_corrected_bid_enriches_questions_and_loses_visibility_after_withdrawal(team):
    req, ids = team
    original, notice, path = deal(
        team,
        "procurement",
        "采购人：测试港\n项目编号：DEMO-IT-27\n包号：A",
        "港口订舱招标公告",
        "安排样本联测",
    )
    source = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                **original["config"],
                "name": "独立补遗来源",
                "space_id": ids["space"],
                "idempotency_key": "changes",
            },
        )
    )
    imported = ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{source['id']}/imports",
            {
                "url": "https://procurement.example/changes",
                "title": "订舱平台更正公告",
                "authorization_ref": "synthetic",
                "body": "采购人：测试港\n项目编号：DEMO-IT-27\n包号：A\n技术条款：须交接口清单和三条脱敏测试样本\n"
                "澄清截止时间：2030-11-18 11:15\n投标截止时间：2030-11-25 13:30",
                "idempotency_key": "changes",
            },
        )
    )["signals"][0]
    ref = lambda span: {
        "signal_id": imported["id"],
        "revision_id": imported["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    evidence = [ref(span) for span in imported["spans"]]
    packages = path + "/bids"

    def add_package(package_key):
        return ok(
            req(
                "editor",
                "POST",
                packages,
                {"package_key": package_key, "title": package_key + "标", "idempotency_key": package_key},
            )
        )

    a = add_package("A")
    add_package("B")
    a_path = packages + "/" + a["id"]
    clause = next(v for v in evidence if "脱敏测试样本" in v["quote"])
    a = ok(
        req(
            "editor",
            "POST",
            a_path + "/requirements",
            {
                "expected_revision": a["revision"],
                "idempotency_key": "row",
                "category": "document",
                "label": "联测材料",
                "quote": "接口清单和三条脱敏测试样本",
                "evidence": clause,
                "deadline_kind": "submission",
            },
        )
    )
    for kind, prefix, timestamp in [
        ("question", "澄清截止", "2030-11-18T11:15:00+08:00"),
        ("submission", "投标截止", "2030-11-25T13:30:00+08:00"),
    ]:
        ev = next(v for v in evidence if prefix in v["quote"])
        a = ok(
            req(
                "editor",
                "POST",
                a_path + "/corrections",
                {
                    "expected_revision": a["revision"],
                    "idempotency_key": kind,
                    "kind": kind,
                    "evidence": ev,
                    "raw_text": ev["quote"],
                    "at": timestamp,
                },
            )
        )
    decision = ok(req("editor", "GET", path + "/bid-decision"))
    corrected = {item["kind"]: item for item in decision["procurement"]["notice_deadlines"]}
    assert "2030-11-18" in corrected["question"]["at"]
    assert "2030-11-25" in corrected["submission"]["at"]
    for role in ("sales", "sa"):
        result = ok(req("editor", "GET", path + "/meeting-guide?role=" + role))
        questions = "".join(result["questions"])
        assert len(result["questions"]) == 3 and result["bid_context_ref"]["id"] == a["id"]
        assert all(
            t in questions
            for t in [
                "A",
                "接口清单和三条脱敏测试样本",
                "更正后待复核",
                "澄清截止时间：2030-11-18",
                "投标截止时间：2030-11-25",
            ]
        )
        assert (
            ok(req("editor", "GET", path + "/coaching?scenario=first_meeting&role=" + role))["targets"][0][
                "question"
            ]
            == result["questions"][0]
        )
    simulation = ok(req("editor", "GET", path + "/coaching?scenario=objection&role=sa"))
    assert (
        "三条脱敏测试样本" in simulation["targets"][0]["question"]
        and "待复核" in simulation["targets"][0]["question"]
    )
    command = {"role": "sa", "scenario": "objection", "answers": {}, "idempotency_key": "rehearsal"}
    ok(req("editor", "POST", path + "/coaching", command))
    ok(
        req(
            "admin",
            "PATCH",
            f"/api/intelligence/sources/{source['id']}",
            {**source["config"], "audience": "owner", "expected_revision": source["revision"]},
        )
    )
    hidden = ok(req("editor", "GET", path + "/meeting-guide?role=sa"))
    assert hidden["source_signal_id"] == notice["id"] and hidden["bid_context_ref"] is None
    restricted = ok(req("editor", "GET", path + "/bid-decision"))["procurement"]
    assert restricted["deadline_status"] == "unknown" and "2030-11-25" not in str(restricted)
    assert all(
        term not in str(hidden) for term in ["三条脱敏测试样本", "2030-11-25", imported["revision_id"]]
    )
    assert ok(req("editor", "GET", path + "/coaching/sessions"))["items"] == []
    assert req("editor", "POST", path + "/coaching", command).status_code == 403
    assert "三条脱敏测试样本" in str(ok(req("admin", "GET", path + "/coaching/sessions")))


def test_multiple_packages_with_unspecified_lot_never_selects_one(team):
    req, _ = team
    _, _, path = deal(team, "procurement", "采购人：测试港\n项目编号：M-12", "范围待核采购公告", "确认标段")
    for key in ("A", "B"):
        ok(
            req(
                "editor",
                "POST",
                path + "/bids",
                {"title": "私有标包名称" + key, "package_key": key, "idempotency_key": key},
            )
        )
    guide = ok(req("editor", "GET", path + "/meeting-guide?role=sa"))
    assert guide["bid_context_ref"] is None and "私有标包名称" not in str(guide)


def test_document_interview_uses_buyer_requirement_type():
    from app.services.commercial_clause_coaching import document_kind, interview

    examples = (
        ("须取得供应商授权书", "manufacturer_authorization", ("签发主体","产品型号","留存")),
        ("核心产品需要原厂针对本项目的授权函", "manufacturer_authorization", ("签发主体","有效期","签章")),
        ("提交有效许可证", "certificate", ("签发机构","证书范围","核验日期")),
        ("须提供覆盖接口产品的认证证书", "certificate", ("签发机构","证书范围","核验日期")),
        ("提供数据访问授权书并完成接口联调", "technical", ("系统","样本","阈值")),
        ("投标人满足公告所列一般准入条件", None, ("准入条件","缺少依据","复核口径")),
    )
    for terms, expected, markers in examples:
        kind = document_kind(terms)
        assert kind == expected
        questions, materials, action = interview(kind, "sa")
        assert len(questions) == 3 and materials and action
        assert all(word in " ".join(questions) for word in markers)
        if kind != "technical":
            assert "接口" not in " ".join(questions)
