"""Pursuit milestones through authenticated commercial routes in a migrated disposable team."""

import json
from io import BytesIO
from zipfile import ZipFile
from datetime import UTC, datetime, timedelta
from uuid import uuid4
import pytest
from test_r5_commercial_journey import team as team
from test_commercial_r7_radar import capture, ok, project, ref, restrict, source


def case(team):
    req, ids = team
    src = source(team, "procurement")
    notice = capture(
        req,
        src,
        "平台公开招标采购公告",
        "notice",
        "采购人：示范机构\n项目编号：P-01\n包号：01\n投标截止时间：2099年12月20日 17:00\n采购需求：替换现有平台，须演示接口能力。",
    )
    opp = project(team, notice)
    root = "/api/commercial/opportunities/" + opp["id"]
    path = root + "/pursuit"
    read = lambda actor="admin": ok(req(actor, "GET", path))
    ev = ref(notice, "须演示接口能力")

    def post(action, actor="admin", *, status=200, key=None, revision=None, **data):
        rev = read(actor)["revision"] if revision is None else revision
        res = req(
            actor,
            "POST",
            path,
            dict(
                action=action,
                expected_revision=rev,
                idempotency_key=key or str(uuid4()),
                **data,
            ),
        )
        assert res.status_code == status, (action, res.text)
        return res.json()

    return req, ids, root, path, notice, opp, ev, src, read, post


def test_277_278_counterevidence_and_buyer_interview(team):
    req, ids, root, path, notice, opp, ev, src, read, post = case(team)
    assert req("external", "GET", path).status_code == 403
    payload = dict(claim="必须重建平台", falsifier="接口改造已能满足需求", evidence=ev)
    v = post("hypothesis", revision=0, key="first", **payload)
    assert post("hypothesis", revision=0, key="first", **payload)["revision"] == 1
    post("hypothesis", revision=0, status=409, **payload)
    post(
        "hypothesis",
        revision=0,
        key="first",
        status=409,
        **{**payload, "claim": "已修改内容"},
    )
    hypothesis = v["events"][0]["id"]
    v = post(
        "verify",
        "editor",
        target=hypothesis,
        result="inconclusive",
        finding="演示要求存在，暂未证明替换范围",
        evidence=ev,
    )
    assert v["events"][-1]["result"] == "inconclusive"
    q = post(
        "question",
        target=hypothesis,
        stakeholder="技术负责人",
        question="哪些接口必须替换？",
    )["events"][-1]
    v = post(
        "answer",
        "editor",
        target=q["id"],
        respondent="项目技术负责人",
        answer="先确认集成范围",
    )
    assert v["events"][-1]["target"] == q["id"] and v["events"][-1]["evidence"] is None
    post("answer", target=q["id"], respondent="销售", answer="重复", status=409)
    post(
        "verify",
        target=q["id"],
        result="supported",
        finding="错对象",
        evidence=ev,
        status=404,
    )
    restrict(req, src)
    assert req("editor", "GET", path).status_code in (403, 404)


def test_279_280_tradeoffs_and_rebuttal_signoff(team):
    req, ids, root, path, notice, opp, ev, src, read, post = case(team)

    def option(name, kind, rating, criterion):
        return post(
            "alternative",
            option=name,
            type=kind,
            criterion=criterion,
            rating=rating,
            assessment="适配范围待演示",
            evidence=ev,
        )["events"][-1]["id"]

    a = option("本方定制", "ours", 3, "接口改造")
    b = option("维持现状", "status_quo", 4, "接口改造")
    c = option("第三方", "rival", 5, "价格")
    post("tradeoff", preferred=a, other=c, reason="维度混用", status=422)
    v = post(
        "tradeoff", preferred=a, other=b, reason="改造覆盖范围更大，可接受实施成本"
    )["events"][-1]
    assert v["margin"] == -1 and v["other"] == b
    reply = post(
        "rebuttal",
        objection="现有供应商更熟悉现场",
        response="联合验证接口",
        limit="未经验证不承诺时延",
        evidence=ev,
    )["events"][-1]["id"]
    post(
        "review_rebuttal", target=reply, result="approved", reason="自己签", status=403
    )
    assert (
        post(
            "review_rebuttal",
            "editor",
            target=reply,
            result="revise",
            reason="补充适配证据",
        )["events"][-1]["result"]
        == "revise"
    )


def test_281_282_go_gates_and_deadline_sequence(team):
    req, ids, root, path, notice, opp, ev, src, read, post = case(team)
    assert read()["submission_at"], (
        read(),
        ok(req("admin", "GET", root + "/procurement")),
    )
    for gate in ("eligibility", "capacity", "commercial"):
        post(
            "gate",
            requirement=gate,
            result="unknown" if gate == "commercial" else "pass",
            reason="根据本包要求逐项核实",
            evidence=ev,
        )
    post("decide", "editor", result="go", reason="尚有待核", status=422)
    post(
        "gate",
        requirement="commercial",
        result="pass",
        reason="商务条件已核对",
        evidence=ev,
    )
    post("decide", result="go", reason="经办人不可签", status=403)
    v = post("decide", "editor", result="go", reason="同意内部投标准备")
    assert v["decision_current"] and v["stage"] == "lead"
    v = post(
        "gate",
        requirement="capacity",
        result="unknown",
        reason="资源计划有变",
        evidence=ev,
    )
    assert not v["decision_current"] and "capacity" in v["blockers"]
    options = dict(
        qualification_hours=24,
        review_hours=12,
        submission_hours=4,
        qualification_owner=ids["admin"],
        review_owner=ids["editor"],
        submission_owner=ids["admin"],
        evidence=ref(notice, "投标截止时间"),
    )
    post("schedule", deadline="2099-12-21T17:00:00+08:00", status=422, **options)
    v = post("schedule", deadline=read()["submission_at"], **options)
    steps = v["plan"]["steps"]
    assert steps[0]["end"] == steps[1]["start"] and steps[1]["end"] == steps[2]["start"]
    assert datetime.fromisoformat(steps[-1]["end"]) - datetime.fromisoformat(
        steps[0]["start"]
    ) == timedelta(hours=40)
    post("finish_step", step="submission", note="越过资格", status=409)
    post("finish_step", "editor", step="qualification", note="代填", status=403)
    post("finish_step", step="qualification", note="已核定资质材料")
    assert (
        post("finish_step", "editor", step="review", note="响应已复核")["plan"][
            "steps"
        ][1]["status"]
        == "done"
    )
    assert (
        post("finish_step", step="submission", note="已人工递交")["plan"]["steps"][2][
            "status"
        ]
        == "done"
    )


def test_283_284_clarification_ranking_and_exchange_floor(team):
    req, ids, root, path, notice, opp, ev, src, read, post = case(team)

    def gap(label, days, impact):
        return post(
            "gap",
            issue=label,
            impact=impact,
            due_at=(datetime.now(UTC) + timedelta(days=days)).isoformat(),
            owner_id=ids["editor"],
            evidence=ev,
        )["events"][-1]["id"]

    future = gap("许可费谁支付", 1, 5)
    late = gap("接口版本", -1, 1)
    assert [r["id"] for r in read()["gap_queue"]] == [late, future]
    post("resolve", target=late, resolution="不能代填", evidence=ev, status=403)
    assert (
        len(
            post(
                "resolve",
                "editor",
                target=late,
                resolution="按本版接口核销",
                evidence=ev,
            )["gap_queue"]
        )
        == 1
    )
    exchange = post(
        "exchange",
        concession="增加验证工时",
        requested_return="采购方支付验证费",
        cost=9000,
        floor=1000,
        evidence=ev,
    )["events"][-1]["id"]
    v = post(
        "assess_exchange", target=exchange, offered_return=9800, note="折算含税合同对价"
    )["events"][-1]
    assert v["net_return"] == 800 and not v["meets_floor"]
    assert post(
        "assess_exchange", target=exchange, offered_return=10000, note="核对新条件"
    )["events"][-1]["meets_floor"]


def test_285_286_sealed_forecasts_and_crm_result(team):
    req, ids, root, path, notice, opp, ev, src, read, post = case(team)
    values = dict(low=30, estimate=50, high=70, driver="接口权限未确认", evidence=ev)
    post("forecast", "editor", **values)
    post("forecast", "editor", status=409, **values)
    sealed = read("admin")
    assert not sealed["events"] and sealed["forecast_summary"] == {
        "count": 1,
        "median": None,
        "spread": None,
    }
    export = req("admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive")
    assert export.is_success
    with ZipFile(BytesIO(export.content)) as archive:
        objects = json.loads(archive.read("manifest.json"))["objects"]
        forecasts = [o for o in objects if o["kind"] == "r11_pursuit"]
        assert len(forecasts) == 1
        blob = forecasts[0]["views"][ids["admin"]]
        file = next(
            name
            for name in archive.namelist()
            if name.split("/")[-1].split(".")[0] == blob
        )
        assert json.loads(archive.read(file))["data"] == {
            "action": "forecast",
            "sealed": True,
        }
    v = post("forecast", "admin", **{**values, "estimate": 70})["forecast_summary"]
    assert v == {"count": 2, "median": 60, "spread": 20}
    review = dict(
        lesson="高估采购周期", next_test="下一次核实预算下达日期", evidence=ev
    )
    post("retrospect", status=422, **review)
    ok(
        req(
            "editor",
            "POST",
            root + "/stage",
            dict(
                expected_revision=1,
                stage="lost",
                exit_evidence=[ev],
                idempotency_key="close",
                reason="客户暂缓采购",
            ),
        )
    )
    post("forecast", status=409, **values)
    v = post("retrospect", **review)
    assert v["calibration"] == {
        "outcome": "lost",
        "count": 2,
        "mean_brier": pytest.approx(0.37),
    }
    assert v["events"][-1]["next_test"] == review["next_test"]


def test_two_concurrent_writes_and_reopening_a_revised_gap(team):
    from concurrent.futures import ThreadPoolExecutor

    req, ids, root, path, notice, opp, ev, src, read, post = case(team)
    body = dict(
        action="hypothesis",
        claim="需要接口",
        falsifier="不要求接入",
        evidence=ev,
        expected_revision=0,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda key: req(
                    "editor", "POST", path, {**body, "idempotency_key": key}
                ),
                ["one", "two"],
            )
        )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert read()["revision"] == 1
    g = post(
        "gap",
        issue="核对协议版本",
        due_at=datetime.now(UTC).isoformat(),
        owner_id=ids["editor"],
        impact=3,
        evidence=ev,
    )["events"][-1]["id"]
    post("resolve", "editor", target=g, resolution="首版已核", evidence=ev)
    newer = capture(
        req,
        src,
        "平台公开招标采购公告",
        "notice",
        "采购人：示范机构\n项目编号：P-01\n包号：01\n调整采购需求：增加认证方式。",
        key="newer-revision",
    )
    assert newer["id"] == notice["id"] and newer["revision_id"] != notice["revision_id"]
    assert [r["id"] for r in read()["gap_queue"]] == [g]
    post("resolve", "editor", target=g, resolution="仍用旧版", evidence=ev, status=409)
    revised = ref(newer, "增加认证方式")
    assert not post(
        "resolve", "editor", target=g, resolution="已重新核实认证方式", evidence=revised
    )["gap_queue"]
    post(
        "verify",
        target=str(uuid4()),
        result="supported",
        finding="伪造的段落",
        evidence={**revised, "quote": "不存在的原句"},
        status=422,
    )


def test_owner_can_reassign_an_open_gap_after_assignee_departure(team, tmp_path):
    from sqlalchemy import create_engine, update
    from sqlalchemy.orm import Session
    from app.models.commercial_identity import CommercialCredential
    from uuid import UUID

    req, ids, root, path, notice, opp, ev, src, read, post = case(team)
    issue = post(
        "gap",
        issue="验收边界",
        impact=3,
        due_at=datetime.now(UTC).isoformat(),
        owner_id=ids["editor"],
        evidence=ev,
    )["events"][-1]["id"]
    cmd = dict(
        target=issue,
        owner_id=ids["admin"],
        reason="先前负责人离开项目，由项目负责人接手",
    )
    post("reassign_gap", "editor", status=403, **cmd)
    post("reassign_gap", status=422, **{**cmd, "owner_id": str(uuid4())})
    db_engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(db_engine) as db:
            db.execute(
                update(CommercialCredential)
                .where(CommercialCredential.user_id == UUID(ids["editor"]))
                .values(is_active=False)
            )
            db.commit()
        assert read()["gap_queue"][0]["owner_available"] is False
        post("resolve", status=403, target=issue, resolution="需先交接", evidence=ev)
        new = post("reassign_gap", revision=1, key="handover-gap", **cmd)
        assert (
            new["revision"] == 2
            and new["gap_queue"][0]["owner_id"] == ids["admin"]
            and new["gap_queue"][0]["owner_available"]
        )
        assert (
            new["events"][-1]["previous_owner_id"] == ids["editor"]
            and new["events"][-1]["reason"] == cmd["reason"]
        )
        assert (
            post("reassign_gap", revision=1, key="handover-gap", **cmd)["revision"] == 2
        )
        post("reassign_gap", status=409, revision=1, key="stale", **cmd)
        post("reassign_gap", status=422, **{**cmd, "owner_id": ids["editor"]})
        assert not post(
            "resolve", target=issue, resolution="新负责人对照原文核销", evidence=ev
        )["gap_queue"]
        post("reassign_gap", status=409, **cmd)
    finally:
        db_engine.dispose()
