"""Sales development over authenticated HTTP, using isolated workspaces and source material."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

from test_commercial_pilot import checked, prepare, trial
from test_r5_commercial_journey import sample_opportunity, team


def test_230_role_specific_gap_creates_exactly_one_owned_action(team):
    req, ids = team
    _, opp = sample_opportunity(team)
    root = "/api/commercial/opportunities/" + opp["id"]
    for actor, role, answer, gap in (
        ("admin", "sales", "need", "stakeholders"),
        ("editor", "sa", "data", "interface"),
    ):
        session = checked(
            req(
                actor,
                "POST",
                root + "/coaching",
                {
                    "role": role,
                    "scenario": "first_meeting",
                    "answers": {answer: "已与采购核对"},
                    "idempotency_key": "practice-" + role,
                },
            )
        )
        assert gap in [q["key"] for q in session["data"]["gaps"]]
        path = root + "/sales-development/coaching/" + session["id"] + "/debrief"
        cmd = {
            "expected_revision": 1,
            "idempotency_key": "debrief",
            "gap_key": gap,
            "reflection": "需要识别另一位能确认这个条件的人",
            "next_action": "请项目接口人复核",
            "owner_id": ids[actor],
            "due_at": "2099-05-16T10:00:00Z",
        }
        assert req(actor, "POST", path, {**cmd, "gap_key": answer}).status_code == 422
        assert req("external", "POST", path, cmd).status_code == 403
        final = checked(req(actor, "POST", path, cmd))
        assert checked(req(actor, "POST", path, cmd)) == final
        note = final["data"]["debriefs"][0]
        assert note["gap_key"] == gap and note["actor_id"] == ids[actor]
        assert (
            req(actor, "POST", path, {**cmd, "expected_revision": 2, "idempotency_key": "again"}).status_code
            == 409
        )
        tasks = checked(req(actor, "GET", root + "/assignments"))["items"]
        hits = [t for t in tasks if t["id"] == note["assignment_id"]]
        assert len(hits) == 1 and hits[0]["owner_id"] == ids[actor] and hits[0]["status"] == "open"
        history = checked(req(actor, "GET", root + "/coaching/sessions"))["items"]
        assert next(s for s in history if s["id"] == session["id"])["data"]["debriefs"] == [note]


def test_231_verified_competitor_scope_expiry_revocation_and_pending_claim(team, monkeypatch):
    from app.services import commercial_knowledge as kb

    req, ids = team
    signal, opp = sample_opportunity(team)
    root = "/api/commercial/opportunities/" + opp["id"] + "/sales-development/objections"
    q = {
        "objection": "客户担心离线部署时能否继续检索",
        "unresolved": "需取目标版本的许可证核对",
        "idempotency_key": "objection",
    }
    pending = checked(req("editor", "POST", root, q))
    assert pending["data"]["state"] == "pending" and pending["data"]["basis"] is None
    assert req("external", "GET", root).status_code == 403
    span = signal["spans"][0]
    ref = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    expiry = datetime.now(UTC) + timedelta(days=10)
    claim = {
        "space_id": ids["space"],
        "opportunity_id": opp["id"],
        "expected_revision": 0,
        "idempotency_key": "source",
        "title": "脱机检索范围",
        "body": "仅覆盖本地索引",
        "scenario": "脱机演示",
        "usage_scope": "project",
        "product_version": "2.0",
        "expires_at": expiry.isoformat(),
        "sources": [ref],
        "subject_type": "competitor",
        "subject_name": "演示厂商",
        "claim_type": "public_fact",
        "limitations": "云索引需另行核对",
    }
    revision = {**q, "expected_revision": 1, "idempotency_key": "revision"}
    path = root + "/" + pending["id"]
    approval = {
        "space_id": ids["space"],
        "opportunity_id": opp["id"],
        "expected_revision": 1,
        "idempotency_key": "approve",
        "decision": "approve",
        "reason": "核对了原文与适用条件",
    }
    for kind in ("candidate", "public_fact"):
        item = checked(
            req(
                "editor",
                "POST",
                "/api/commercial/capability-claims",
                {
                    **claim,
                    "claim_type": kind,
                    "idempotency_key": kind,
                    "verification_step": "核实合同版本",
                },
            )
        )
        revpath = "/api/commercial/knowledge-entries/" + item["id"] + "/review"
        assert (
            req("editor", "POST", path, {**revision, "entry_id": item["id"], "entry_revision": 1}).status_code
            == 409
        )
        checked(req("admin", "POST", revpath, approval))
        edit = {**revision, "entry_id": item["id"], "entry_revision": 2}
        if kind == "candidate":
            assert req("editor", "POST", path, edit).status_code == 422
            continue
        saved = checked(req("editor", "POST", path, edit))
        assert saved["data"]["state"] == "supported" and saved["data"]["basis"]["sources"] == [ref]
        assert saved["data"]["unresolved"] == q["unresolved"]

        class AfterExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return expiry + timedelta(seconds=1)

        with monkeypatch.context() as patch:
            patch.setattr(kb, "datetime", AfterExpiry)
            expired = checked(req("admin", "GET", root))["items"][0]
            assert expired["data"] == {"state": "needs_review", "basis": None}
        project = "/api/commercial/opportunities/" + opp["id"]
        review = checked(
            req(
                "admin",
                "POST",
                project + "/decision-reviews",
                {
                    "question": "是否进一步验证竞品方案",
                    "requested_roles": ["sales", "sa"],
                    "independent_round": True,
                    "idempotency_key": "compare",
                },
            )
        )
        review_path = project + "/decision-reviews/" + review["id"]
        for i, (actor, role) in enumerate((("admin", "sales"), ("editor", "sa")), 1):
            checked(
                req(
                    actor,
                    "POST",
                    review_path + "/opinions",
                    {
                        "role": role,
                        "position": "support",
                        "reason": "根据实测资料",
                        "references": [{"entry_id": item["id"], "entry_revision": 2}],
                        "expected_revision": i,
                        "idempotency_key": "opinion",
                    },
                )
            )
        marker = "废弃证据独有的行动描述"
        result = checked(
            req(
                "admin",
                "POST",
                review_path + "/decision",
                {
                    "choice": "adopt",
                    "reason": "需向采购人补证",
                    "next_action": marker,
                    "action_owner_id": ids["editor"],
                    "due_at": "2099-12-01T00:00:00Z",
                    "expected_revision": 3,
                    "idempotency_key": "decide",
                },
            )
        )
        task_id = result["data"]["decision"]["assignment_id"]
        assert task_id in [t["id"] for t in checked(req("admin", "GET", project + "/assignments"))["items"]]
        checked(
            req(
                "admin",
                "POST",
                revpath,
                {
                    **approval,
                    "idempotency_key": "withdraw",
                    "decision": "revoke",
                    "expected_revision": 2,
                },
            )
        )
        assert checked(req("editor", "GET", root))["items"][0]["data"] == {
            "state": "needs_review",
            "basis": None,
        }
        assert checked(req("editor", "POST", path, edit))["data"] == {"state": "needs_review", "basis": None}
        assert not checked(req("admin", "GET", project + "/assignments"))["items"]
        assert not checked(req("admin", "GET", project + "/decision-drafts"))["items"]
        archive = req("admin", "GET", "/api/commercial/spaces/" + ids["space"] + "/pilot/archive")
        assert archive.is_success, archive.text[:120]
        with ZipFile(BytesIO(archive.content)) as package:
            assert all(marker.encode() not in package.read(name) for name in package.namelist())


def test_232_four_independent_roles_decision_reconciliation_and_assignment(trial):
    req, ids, sid, _, _ = trial
    _, oids = prepare(trial)
    root = "/api/commercial/opportunities/" + oids[0]
    topic = {
        "question": "是否承诺跨厂区试点",
        "independent_round": True,
        "requested_roles": ["sales", "sa", "delivery", "service"],
        "idempotency_key": "review",
    }
    item = checked(req("sales", "POST", root + "/decision-reviews", topic))
    detail = root + "/decision-reviews/" + item["id"]
    dec = {
        "choice": "adopt",
        "reason": "先验证一个厂区",
        "next_action": "由服务经理确认运维窗口",
        "action_owner_id": ids["service"],
        "due_at": "2099-03-04T12:00:00Z",
        "idempotency_key": "decide",
    }
    for rev, role in enumerate(topic["requested_roles"], 1):
        opinion = {
            "role": role,
            "position": "oppose" if role == "delivery" else "support",
            "reason": "先确定设备停工窗口" if role == "delivery" else "可先验证单厂效果",
            "gap": "现场窗口未确定",
            "expected_revision": rev,
            "idempotency_key": "opinion",
        }
        checked(req(role, "POST", detail + "/opinions", opinion))
        if rev == 1:
            waiting = checked(req("delivery", "GET", root + "/decision-reviews"))["items"][0]["data"]
            assert (
                waiting["waiting_for_opinions"] and not waiting["opinions"] and not waiting["show_discussion"]
            )
            assert (
                req(
                    "sales",
                    "POST",
                    detail + "/opinions",
                    {**opinion, "expected_revision": 2, "idempotency_key": "repeat"},
                ).status_code
                == 409
            )
            assert (
                req("sales", "POST", detail + "/decision", {**dec, "expected_revision": 2}).status_code == 409
            )
    final = checked(req("service", "GET", root + "/decision-reviews"))["items"][0]["data"]
    assert len(final["opinions"]) == 4 and final["show_discussion"] and not final["waiting_for_opinions"]
    assert req("sales", "POST", detail + "/decision", {**dec, "expected_revision": 5}).status_code == 422
    dec.update(expected_revision=5, dissent_resolution="采纳交付的停工限制，仅验证单厂。")
    assert req("sa", "POST", detail + "/decision", dec).status_code == 403
    decision = checked(req("sales", "POST", detail + "/decision", dec))["data"]["decision"]
    assert decision["current_owner_id"] == ids["service"] and decision["assignment_status"] == "open"
    assert (
        checked(req("sales", "POST", detail + "/decision", dec))["data"]["decision"]["assignment_id"]
        == decision["assignment_id"]
    )
    ack = root + "/sales-development/reviews/" + item["id"] + "/acknowledge"
    cmd = {"expected_revision": 6, "idempotency_key": "accept"}
    assert req("delivery", "POST", ack, cmd).status_code == 403
    receipt = checked(req("service", "POST", ack, cmd))
    assert (
        receipt["data"]["decision"]["current_acknowledged"]
        and receipt["data"]["decision"]["acknowledged_by"] == ids["service"]
    )
    assert checked(req("service", "POST", ack, cmd)) == receipt
    task_path = "/api/commercial/assignments/" + decision["assignment_id"]
    edit_task = {
        "action": "edit",
        "expected_revision": 1,
        "idempotency_key": "reassign",
        "owner_id": ids["delivery"],
    }
    checked(req("sales", "PATCH", task_path, edit_task))
    changed = checked(req("delivery", "GET", root + "/decision-reviews"))["items"][0]["data"]["decision"]
    assert changed["current_owner_id"] == ids["delivery"] and not changed["current_acknowledged"]
    new_ack = {"expected_revision": 7, "idempotency_key": "takeover"}
    assert req("service", "POST", ack, new_ack).status_code == 403
    assert checked(req("delivery", "POST", ack, new_ack))["data"]["decision"]["current_acknowledged"]
    checked(
        req(
            "sales",
            "POST",
            "/api/commercial/spaces/" + sid + "/pilot/exit",
            {"reason": "隔离演练结束", "idempotency_key": "end", "reconciliation_owner_id": ids["sales"]},
        )
    )
    assert (
        req(
            "sales", "PATCH", task_path, {**edit_task, "expected_revision": 2, "idempotency_key": "exited"}
        ).status_code
        == 409
    )
    assert (
        req(
            "sales",
            "POST",
            root + "/decision-reviews",
            {**topic, "question": "另一次会审", "idempotency_key": "after"},
        ).status_code
        == 409
    )
    assert (
        req(
            "sales",
            "POST",
            root + "/sales-development/objections",
            {"objection": "新增异议", "unresolved": "待核", "idempotency_key": "after"},
        ).status_code
        == 409
    )
