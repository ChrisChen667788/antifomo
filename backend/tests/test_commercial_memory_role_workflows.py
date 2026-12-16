"""Exercise reviewed procedures in the commercial application with four signed-in synthetic roles."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.services import commercial_memory, commercial_memory_bridge
from app.services.commercial_identity import bootstrap_identity
from test_commercial_r7_radar import capture, ok, project, source
from test_r5_commercial_journey import team  # noqa: F401


def review_procedure(call, actor, reviewer, url, record, scope=""):
    review = ok(call(actor, "POST", url + "/review" + scope))
    ok(
        call(
            reviewer,
            "POST",
            f"/api/reviews/{review['id']}/decision",
            {
                "expected_revision": review["draft_revision"],
                "expected_digest": review["content_digest"],
                "decision": "approved",
                "reason": "独立核对演练资料",
            },
        )
    )
    return ok(
        call(
            reviewer,
            "POST",
            url + "/approve" + scope,
            {
                "review_id": review["id"],
                "expected_digest": record["content_digest"],
                "expected_revision": record["revision"],
            },
        )
    )


def test_four_roles_recall_reviewed_procedures_and_stop_using_superseded_sources(team, tmp_path, monkeypatch):
    base_request, people = team
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    password = token_urlsafe(24)
    try:
        with Session(engine) as db:
            for persona in ("delivery", "service"):
                bootstrap_identity(
                    db,
                    username="trial." + persona,
                    password=password,
                    name="演练" + persona,
                    persona=persona,
                    space_id=UUID(people["space"]),
                )
    finally:
        engine.dispose()

    procedures = {
        "admin": ("首访预算", "销售先向采购人询问项目预算归口及截止时间。"),
        "editor": ("标包验核", "售前将标包原句逐条匹配能力证明，缺件时继续补证。"),
        "delivery": ("交付回放", "交付接收签发承诺后按工况和追踪号回放验收样本。"),
        "service": ("回访复盘", "服务回访前先核对合同日历、未决工单和续约窗口。"),
    }
    with TestClient(app) as client:
        headers = {}
        for role in ("delivery", "service"):
            login = ok(
                client.post(
                    "/api/commercial/auth/login",
                    json={"username": "trial." + role, "password": password},
                )
            )
            headers[role] = {"Authorization": "Bearer " + login["access_token"]}

        def call(actor, method, path, body=None):
            if actor in headers:
                return client.request(method, path, json=body, headers=headers[actor])
            return base_request(actor, method, path, body)

        src = source(team, "procurement")
        sig = capture(
            call,
            src,
            "四岗合成采购",
            "archive/roles",
            "合成采购原文：需要现场核验流程。",
        )
        opp = project(team, sig)
        scope = "?project_id=" + opp["id"]
        root = "/api/commercial/spaces/" + people["space"] + "/memories"
        source_ref = {
            "resource_type": "evidence",
            "resource_id": sig["revision_id"],
            "revision": sig["version"],
            "content_digest": sig["content_sha256"],
        }
        records = {}
        for actor, (query, procedure) in procedures.items():
            cmd = {
                "audience": "project",
                "destination": "memos",
                "kind": "procedure",
                "content": query + "：" + procedure,
                "idempotency_key": actor,
                "source_refs": [source_ref],
            }
            if actor == "service":
                cmd["expires_at"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
            record = ok(call(actor, "POST", root + "/candidates" + scope, cmd))
            url = root + "/" + record["id"]

            def recall():
                return ok(
                    call(
                        actor,
                        "POST",
                        root + "/recall" + scope,
                        {"query": query, "use_providers": True},
                    )
                )

            assert record["id"] not in {item["id"] for item in recall()["items"]}
            reviewer = "admin" if actor != "admin" else "editor"
            accepted = review_procedure(call, actor, reviewer, url, record, scope)
            assert accepted["reviewer_user_id"] != accepted["owner_user_id"]
            result = recall()
            target = next(item for item in result["items"] if item["id"] == record["id"])
            assert target["content"] == cmd["content"] and target["source_refs"] == [source_ref]
            assert target["retrieval_mode"] == "local_lexical"
            assert result["evidence_class"] == "reviewed_experience_not_authoritative_fact"
            assert call(actor, "POST", url + "/publish" + scope).status_code == 409
            assert call(actor, "GET", url).status_code == 404
            records[actor] = record
        # Run all requests against the complete pool using the actions from the procedure, not its title.
        for actor, query in [
            ("admin", "采购人项目预算归口"),
            ("editor", "能力证明缺件"),
            ("delivery", "追踪号回放验收样本"),
            ("service", "合同日历未决工单"),
        ]:
            result = ok(
                call(
                    actor,
                    "POST",
                    root + "/recall" + scope,
                    {"query": query, "limit": 1},
                )
            )
            assert [item["id"] for item in result["items"]] == [records[actor]["id"]]
        assert ok(call("editor", "POST", root + "/recall" + scope, {"query": "GPU显存带宽"}))["items"] == []
        other_signal = capture(call, src, "另一项目演练", "archive/second", "独立采购，另一单位核对现场。")
        other_opportunity = ok(
            call(
                "editor",
                "POST",
                "/api/commercial/opportunities",
                {
                    "space_id": people["space"],
                    "account_id": opp["account_id"],
                    "signal_id": other_signal["id"],
                    "title": "另一采购项目",
                    "owner_id": people["editor"],
                    "next_action": "复核采购意向",
                    "reason": "不同来源",
                    "idempotency_key": "other-project",
                },
            )
        )
        other_scope = "?project_id=" + other_opportunity["id"]
        assert (
            ok(
                call(
                    "editor",
                    "POST",
                    root + "/recall" + other_scope,
                    {"query": "标包验核"},
                )
            )["items"]
            == []
        )
        assert call("editor", "GET", root + "/" + records["editor"]["id"] + other_scope).status_code == 404
        # A project procedure is intentionally shared with another authorized function.
        assert ok(call("service", "GET", root + "/" + records["delivery"]["id"] + scope))["kind"] == "procedure"
        other = call("external", "POST", root + "/recall" + scope, {"query": "交付回放"})
        assert other.status_code == 403

        def inaccessible(actor, key):
            rid = records[key]["id"]
            assert call(actor, "GET", root + "/" + rid + scope).status_code == 404
            assert rid not in {row["id"] for row in ok(call(actor, "GET", root + scope))["items"]}
            assert rid not in {
                row["id"]
                for row in ok(
                    call(
                        actor,
                        "POST",
                        root + "/recall" + scope,
                        {"query": procedures[key][0], "use_providers": True},
                    )
                )["items"]
            }

        ok(
            call(
                "editor",
                "POST",
                root + "/" + records["editor"]["id"] + "/revoke" + scope,
                {"reason": "演练：旧标包办理方法撤回"},
            )
        )
        inaccessible("editor", "editor")

        class AfterExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return super().now(tz) + timedelta(days=2)

        with monkeypatch.context() as clock:
            clock.setattr(commercial_memory, "datetime", AfterExpiry)
            clock.setattr(commercial_memory_bridge, "datetime", AfterExpiry)
            inaccessible("service", "service")
        # Narrow the licensed column while retaining the same source registration and document version.
        url = src["config"]["entry_url"] + "active/"
        ok(
            call(
                "admin",
                "PATCH",
                "/api/intelligence/sources/" + src["id"],
                {
                    **src["config"],
                    "entry_url": url,
                    "path_prefixes": ["/active/"],
                    "expected_revision": src["revision"],
                },
            )
        )
        assert call("editor", "GET", "/api/intelligence/signals/" + sig["id"]).status_code == 403
        inaccessible("admin", "admin")
        inaccessible("delivery", "delivery")


def test_space_memory_stops_after_licensed_column_narrows(team):
    request, ids = team
    src = source(team, "policy")
    signal = capture(request, src, "演练政策", "archive/rule", "演练政策：申请前复核试点主体。")
    locator = {
        "resource_type": "evidence",
        "resource_id": signal["revision_id"],
        "revision": signal["version"],
        "content_digest": signal["content_sha256"],
    }
    root = f"/api/commercial/spaces/{ids['space']}/memories"
    content = "申请主体复核只用于本次演练。"
    candidate = ok(
        request(
            "editor",
            "POST",
            root + "/candidates",
            {
                "idempotency_key": "column-memory",
                "audience": "project",
                "destination": "memos",
                "kind": "procedure",
                "source_refs": [locator],
                "content": content,
            },
        )
    )
    memory_url = root + "/" + candidate["id"]
    review_procedure(request, "editor", "admin", memory_url, candidate)
    assert ok(request("editor", "POST", root + "/recall", {"query": "申请主体"}))["items"]
    ok(
        request(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            {
                **src["config"],
                "entry_url": src["config"]["entry_url"] + "active/",
                "path_prefixes": ["/active/"],
                "expected_revision": src["revision"],
            },
        )
    )
    assert request("editor", "GET", "/api/intelligence/signals/" + signal["id"]).status_code == 403
    assert request("editor", "GET", memory_url).status_code == 404
    assert ok(request("editor", "GET", root))["items"] == []
    assert (
        ok(
            request(
                "editor",
                "POST",
                root + "/recall",
                {"query": "申请主体", "use_providers": True},
            )
        )["items"]
        == []
    )
