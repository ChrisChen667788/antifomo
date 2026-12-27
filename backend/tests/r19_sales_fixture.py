"""Synthetic discovery calls. No desktop or third-party services are involved."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from r18_proposal_fixture import claim
from test_commercial_r7_radar import source, capture, project, ok

PAIN = "运营主管每周人工核对工单需三天"
METRIC = "架构组要求离线检索准确率达到九成"
LINK = "运营主管引荐架构组和预算委员会参加评审"
FEEDBACK = "架构组指出离线检索口径不同，要求同一批样本复测"


def when(minutes):
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def scenario(team):
    req, ids = team
    tender = source(team, "procurement")
    notice = capture(
        req,
        tender,
        "检索服务采购意向",
        "forecast",
        "采购人：示例单位。人工审核造成工单积压。离线检索按准确率验收。预算审批后安排上线。",
    )
    deal = project(team, notice)
    path = "/api/commercial/opportunities/" + deal["id"]

    def meeting(text):
        return ok(
            req(
                "admin",
                "POST",
                path + "/meetings",
                {
                    "role": "sales",
                    "customer_facts": text,
                    "unconfirmed": "未核实费用上限",
                    "next_contact": "业务负责人",
                    "next_action": "安排一次复测",
                    "owner_id": ids["admin"],
                    "idempotency_key": str(uuid4()),
                },
            )
        )["id"]

    first = meeting("。".join((PAIN, METRIC, LINK)) + "。")
    second = meeting(FEEDBACK + "。")
    claim_id = claim(dict(req=req, ids=ids, deal=deal, source=source(team, "policy")))
    sales = path + "/sales-development"
    objection = ok(
        req(
            "editor",
            "POST",
            sales + "/objections",
            {
                "entry_id": claim_id,
                "entry_revision": 2,
                "objection": "离线检索能否用同样的样本评估？",
                "unresolved": "确认断网复测条件",
                "idempotency_key": "query",
            },
        )
    )
    url = sales + "/pursuit"

    def read():
        return ok(req("admin", "GET", url))

    def send(action, actor="admin", expected=200, **kwargs):
        old = read()
        values = dict(
            action=action,
            idempotency_key=str(uuid4()),
            expected_revision=old["revision"],
            signal_revision=old["signal_revision"],
        )
        values.update(kwargs)
        reply = req(actor, "POST", url, values)
        assert reply.status_code == expected, reply.text[:400]
        return reply.json()

    def facts():
        send("fact", meeting_id=first, topic="pain", quote=PAIN)
        send("fact", meeting_id=first, topic="metric", quote=METRIC)

    def links():
        send("link", meeting_id=first, alias="运营主管", role="user", quote=PAIN)
        send(
            "link",
            meeting_id=first,
            alias="架构组",
            role="technical",
            via="运营主管",
            quote=LINK,
        )
        return send(
            "link",
            meeting_id=first,
            alias="预算委员会",
            role="decision",
            via="运营主管",
            quote=LINK,
        )

    slot = dict(
        assignee=ids["editor"],
        start=when(120),
        minutes=60,
        deliverable="同环境复测报告",
    )
    reaction = dict(
        objection_id=objection["id"],
        objection_revision=1,
        meeting_id=second,
        quote=FEEDBACK,
        reaction="challenged",
        next_check="向技术评审确认复测用例和样本",
    )
    plan = dict(
        sales_action="确认业务验收人",
        sa_action="准备脱敏用例",
        due_at=when(240),
        use_feedback=False,
    )
    return locals()
