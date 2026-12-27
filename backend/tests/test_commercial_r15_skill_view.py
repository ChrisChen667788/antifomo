"""2.141.1, real local API and ACL with synthetic data."""
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.services.commercial_skill_view import ttl_ms
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from test_commercial_r7_radar import capture, ok, project, source
from test_r5_commercial_journey import team  # noqa: F401


def test_bounded_lease_and_subsecond_expiration():
    now = datetime.now(UTC)
    assert ttl_ms(None) == 25000
    assert ttl_ms(now + timedelta(days=1), now) == 25000
    assert ttl_ms(now + timedelta(milliseconds=130), now) == 130
    assert ttl_ms(now - timedelta(seconds=1), now) == 0


def test_review_lease_binding_and_scope_separation(team, tmp_path):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(req, src, "合成训练公告", "skill-ref", "采购人：演练甲方。项目编号：X-A。")
    other = capture(req, src, "另一个项目", "other-ref", "采购人：演练乙方。项目编号：X-B。")
    scope = "?project_id=" + project(team, signal)["id"]
    base = f"/api/commercial/spaces/{ids['space']}/memories"
    ref = {"resource_type": "evidence", "resource_id": signal["revision_id"],
           "revision": signal["version"], "content_digest": signal["content_sha256"]}
    text = ("适用岗位：售前\n适用情形：投标核验\n停止或转人工的条件：没有样本\n办理步骤：\n"
            "同条件验证\n交给下一岗的产物：偏离清单\n先问一句：目标是谁验收？\n替代动作：先补证")
    payload = dict(content=text, audience="project", kind="procedure", source_refs=[ref],
                   idempotency_key="test-distinct-approver")
    bad = req("admin", "POST", base + "/candidates" + scope,
              dict(payload, content=text.replace("没有样本", "")))
    assert bad.status_code == 409
    card = ok(req("admin", "POST", base + "/candidates" + scope, payload))
    assert card["skill_fields"]["steps"] == "同条件验证"
    path = base + "/" + card["id"]
    review = ok(req("admin", "POST", path + "/review" + scope))
    decision = dict(expected_revision=review["draft_revision"], expected_digest=review["content_digest"],
                    decision="approved", reason="逐项核对适用条件")
    review_path = "/api/reviews/" + review["id"]
    assert req("admin", "POST", review_path + "/decision", decision).status_code == 403
    preview = req("editor", "GET", review_path + "/experience")
    assert "no-store" in preview.headers["cache-control"]
    assert ok(preview)["record"]["display_ttl_ms"] <= 25000
    assert ok(req("editor", "POST", review_path + "/decision", decision))["effective"]
    accept = dict(expected_digest=card["content_digest"], expected_revision=1, review_id=review["id"])
    assert req("admin", "POST", path + "/approve" + scope, dict(accept, expected_revision=2)).status_code == 409
    approved = ok(req("admin", "POST", path + "/approve" + scope, accept))
    assert approved["reviewer_user_id"] != approved["owner_user_id"]
    for sub in [base, path]:
        response = req("admin", "GET", sub + scope)
        assert "no-store" in response.headers["cache-control"]
        result = ok(response)
        item = result["items"][0] if sub == base else result
        assert 0 < item["display_ttl_ms"] <= 25000
    query = {"query":"投标核验 偏离清单", "limit":8}
    item = ok(req("editor", "POST", base + "/recall" + scope, query))["items"][0]
    assert item["display_ttl_ms"] <= 25000 and item["skill_fields"]["alternative"] == "先补证"

    def open_evidence(data):
        return req("editor", "GET", "/api/intelligence/evidence/" + data["revision_id"] + "?memory_id=" + card["id"])

    assert open_evidence(signal).status_code == 200
    assert open_evidence(other).status_code == 404
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    with Session(engine) as db:
        db.get(CommercialMemoryRecord, UUID(card["id"])).content += "未核对的新承诺"
        db.commit()
    engine.dispose()
    assert ok(req("editor", "GET", base + scope))["items"] == []
    assert req("editor", "GET", path + scope).status_code == 404
    assert open_evidence(signal).status_code == 404
    assert ok(req("editor", "POST", base + "/recall" + scope, query))["items"] == []
    assert req("editor", "POST", path + "/feedback" + scope,
               {"task_ref":"first", "outcome":"useful"}).status_code == 409
