from uuid import uuid4

from app.services.commercial_pursuit_logic import overlaps
from r19_sales_fixture import scenario, PAIN, LINK, FEEDBACK, when
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import migrated_team
import pytest


@pytest.fixture
def team(tmp_path, monkeypatch):
    yield from migrated_team(f"sqlite:///{tmp_path / 'r19.sqlite'}", monkeypatch)


def test_22301_questions_follow_authorized_signal(team):
    w = scenario(team)
    view = w["read"]()
    assert any("准确率" in x["quote"] and x["span"] for x in view["questions"])
    assert all(not q["fact"] for q in view["questions"])
    assert w["req"]("external", "GET", w["url"]).status_code in (403, 404)
    restrict(w["req"], w["tender"])
    assert w["req"]("editor", "GET", w["url"]).status_code in (403, 404)


def test_22302_exact_quote_revision_and_replay(team):
    w = scenario(team)
    send = w["send"]
    for quote in ("未核实费用上限", "不存在的事实"):
        send("fact", meeting_id=w["first"], topic="pain", quote=quote, expected=422)
    data = dict(
        meeting_id=w["first"],
        topic="pain",
        quote=PAIN,
        expected_revision=0,
        idempotency_key="pin",
    )
    assert send("fact", **data)["revision"] == 1
    assert send("fact", **data)["revision"] == 1
    send("fact", **dict(data, idempotency_key="second"), expected=409)
    send("fact", **dict(data, signal_revision=str(uuid4())), expected=409)


def test_22311_link_integrity(team):
    w = scenario(team)
    branch = dict(meeting_id=w["first"], quote=LINK, alias="架构组", role="technical")
    for via in ("运营主管", "架构组"):
        w["send"]("link", via=via, expected=422, **branch)
    w["send"]("link", **branch)
    w["send"]("link", expected=409, **branch)
    w["send"]("link", expected=422, **dict(branch, alias="技术经理"))


def test_22312_graph_single_point_and_bypass(team):
    w = scenario(team)
    chain = w["links"]()["chain"]
    tech = next(a for a in chain["roles"] if a["role"] == "technical")
    assert set(tech["lost"]) == {"运营主管", "架构组"}
    assert "采购" in chain["next"]
    updated = w["send"](
        "link", meeting_id=w["second"], quote=FEEDBACK, alias="架构组", role="technical"
    )
    assert next(a for a in updated["chain"]["roles"] if a["role"] == "technical")[
        "lost"
    ] == ["架构组"]


ROUTE = dict(
    option="incumbent",
    topic="pain",
    hypothesis="现有系统成本过高",
    counterexample="人工已由其他团队接手",
)


def test_22321_distinguish_route_and_counterexample(team):
    w = scenario(team)
    w["send"]("route", expected=422, **ROUTE)
    w["facts"]()
    w["send"]("route", expected=422, **dict(ROUTE, counterexample=ROUTE["hypothesis"]))
    assert w["send"]("route", **ROUTE)["route"]["basis"]["quote"] == PAIN


def test_22322_new_meeting_required_and_rejection_blocks_launch(team):
    w = scenario(team)
    send = w["send"]
    w["facts"]()
    send("route", **ROUTE)
    params = dict(outcome="rejects", interpretation="客户要求先做对照测试")
    send("finding", meeting_id=w["first"], quote=PAIN, expected=422, **params)
    send("finding", meeting_id=w["second"], quote=FEEDBACK, **params)
    send("request", **w["slot"])
    send("accept", "editor", reason="可以接单")
    send("launch", **w["plan"], expected=409)


def test_22331_qualified_sa_only(team):
    w = scenario(team)
    send = w["send"]
    send("request", **w["slot"], expected=409)
    w["facts"]()
    for extra in [
        dict(start=when(-10)),
        dict(assignee=w["ids"]["admin"]),
        dict(minutes=1),
    ]:
        send("request", **{**w["slot"], **extra}, expected=422)
    send("request", **w["slot"])
    send("accept", reason="自批", expected=403)
    assert send("return", "editor", reason="缺少测试集")["slot"]["state"] == "return"


def test_22332_workspace_reservation_half_open():
    slot = dict(assignee="a", state="accept", start=when(30), end=when(80))
    assert overlaps(slot, dict(slot, start=when(45)))
    assert not overlaps(slot, dict(slot, start=slot["end"], end=when(100)))
    assert not overlaps(slot, dict(slot, assignee="b"))
    assert not overlaps(dict(slot, state="withdraw"), slot)


def test_22341_22342_feedback_is_lost_on_revision_change(team):
    w = scenario(team)
    send = w["send"]
    send("feedback", expected=409, **dict(w["reaction"], objection_revision=2))
    assert send("feedback", **w["reaction"])["feedback"]["quote"] == FEEDBACK
    url = w["sales"] + "/objections/" + w["objection"]["id"]
    ok(
        w["req"](
            "editor",
            "POST",
            url,
            dict(
                objection="需要重新核查",
                unresolved="待核",
                expected_revision=1,
                idempotency_key="next",
            ),
        )
    )
    updated = w["read"]()
    assert updated["feedback"] is None and updated["feedback_stale"]


def test_22351_22352_atomic_pair_and_new_meeting(team):
    w = scenario(team)
    send = w["send"]
    w["facts"]()
    send("request", **w["slot"])
    send("accept", "editor", reason="可以复测")
    send("feedback", **w["reaction"])
    pair = dict(
        w["plan"], use_feedback=True, idempotency_key="launch", expected_revision=5
    )
    plan = send("launch", **pair)["plan"]
    assert plan == send("launch", **pair)["plan"]
    assert {a["owner_id"] for a in plan["actions"]} == {
        w["ids"]["editor"],
        w["ids"]["admin"],
    }
    send("launch", **w["plan"], expected=409)
    close = dict(result="advance", rationale="两条行动均已完成")
    send("revisit", meeting_id=w["second"], quote=FEEDBACK, expected=409, **close)
    quote = "客户同意进入下一轮复测"
    new = w["meeting"](quote)
    send("revisit", meeting_id=new, quote=quote, expected=409, **close)
    for task in plan["actions"]:
        ok(
            w["req"](
                "admin",
                "PATCH",
                "/api/commercial/assignments/" + task["id"],
                dict(
                    action="complete", expected_revision=1, idempotency_key=str(uuid4())
                ),
            )
        )
    result = send("revisit", meeting_id=new, quote=quote, **close)
    assert result["plan"]["complete"] and not result["plan"]["active"]


def test_22312_revoked_introduction_removes_all_dependent_paths(team):
    w = scenario(team)
    linked = w["links"]()
    root = linked["links"][0]["link_id"]
    revised = w["send"]("unlink", link_id=root, reason="联络方式已经失效")
    assert revised["chain"]["contacts"] == 0
    w["send"]("unlink", link_id=root, reason="重复撤回", expected=409)


def test_22332_cross_project_conflict_never_exposes_another_opportunity(team):
    from test_commercial_r7_radar import capture

    w = scenario(team)
    send = w["send"]
    w["facts"]()
    send("request", **w["slot"])
    send("accept", "editor", reason="第一次接单")
    req, ids = team
    notice = capture(
        req,
        w["tender"],
        "另一项目意向",
        "second",
        "采购人：示例单位。软件采购预算与投标截止时间待核。",
    )
    other = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            dict(
                account_id=w["deal"]["account_id"],
                signal_id=notice["id"],
                title="第二个项目",
                owner_id=ids["editor"],
                space_id=ids["space"],
                next_action="约售前",
                reason="独立项目",
                idempotency_key="other",
            ),
        )
    )
    url = "/api/commercial/opportunities/" + other["id"]
    mid = ok(
        req(
            "admin",
            "POST",
            url + "/meetings",
            dict(
                role="sales",
                customer_facts=PAIN + "。准确率必须超过九成",
                next_action="复测",
                owner_id=ids["admin"],
                idempotency_key="record",
            ),
        )
    )["id"]
    url += "/sales-development/pursuit"

    def run(actor, action, **values):
        state = ok(req("admin", "GET", url))
        return req(
            actor,
            "POST",
            url,
            dict(
                action=action,
                expected_revision=state["revision"],
                signal_revision=state["signal_revision"],
                idempotency_key=str(uuid4()),
                **values,
            ),
        )

    ok(run("admin", "fact", topic="pain", quote=PAIN, meeting_id=mid))
    ok(run("admin", "fact", topic="metric", quote="准确率必须超过九成", meeting_id=mid))
    ok(run("admin", "request", **w["slot"]))
    denied = run("editor", "accept", reason="冲突请求")
    assert denied.status_code == 409 and w["deal"]["id"] not in denied.text
    send("withdraw", reason="释放预约")
    assert ok(run("editor", "accept", reason="可以接单"))["slot"]["state"] == "accept"


def test_22352_fact_revision_changes_the_current_joint_plan(team):
    w = scenario(team)
    send = w["send"]
    w["facts"]()
    send("request", **w["slot"])
    send("accept", "editor", reason="可以接单")
    send("launch", **w["plan"])
    changed = send("fact", meeting_id=w["second"], quote=FEEDBACK, topic="metric")
    assert changed["plan"]["changed"] and changed["slot"]["stale"]
