"""R15: review manifests stay shareable; only the authorized reviewer sees the pinned text."""

from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.commercial_memory_entities import CommercialMemoryRecord
from test_commercial_r7_radar import capture, ok, project, restrict, source
from test_r5_commercial_journey import team  # noqa: F401


def test_review_experience_with_real_evidence_and_access_change(team, tmp_path):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(req, src, "演练主公告", "primary", "项目编号：SC-8，采购人：合成仓储厂。")
    opportunity = project(team, signal)
    space = ids["space"]
    base = f"/api/commercial/spaces/{space}/memories"
    scope = "?project_id=" + opportunity["id"]
    ref = {"resource_type": "evidence", "resource_id": signal["revision_id"],
           "revision": signal["version"], "content_digest": signal["content_sha256"]}

    def submit(key, audience):
        candidate = ok(req("admin", "POST", base + "/candidates" + scope, {
            "content": "验收条件缺失时停止签发 " + key, "audience": audience, "kind": "procedure",
            "source_refs": [ref], "idempotency_key": key,
        }))
        review = ok(req("admin", "POST", base + "/" + candidate["id"] + "/review" + scope))
        decision = {"expected_revision": review["draft_revision"], "expected_digest": review["content_digest"],
                    "decision": "approved", "reason": "核对过签发依据"}
        return candidate, "/api/reviews/" + review["id"], decision

    private, path, _ = submit("personal", "personal")
    assert req("editor", "GET", path + "/experience").status_code == 404
    assert ok(req("admin", "GET", path + "/experience"))["record"]["content"] == private["content"]
    card, path, decision = submit("project", "project")
    assert req("external", "GET", path + "/experience").status_code in {403, 404}
    preview = ok(req("editor", "GET", path + "/experience"))
    assert preview["record"]["content"] == card["content"]
    assert preview["sources"] == [{**ref, "title": signal["title"], "url": signal["url"]}]
    assert preview["draft_digest"] == decision["expected_digest"]
    for listing in ["/api/reviews", "/api/commercial/drafts"]:
        assert "验收条件缺失时停止签发" not in req("editor", "GET", listing + "?space_id=" + space).text

    broken, broken_path, broken_decision = submit("broken", "project")
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            db.get(CommercialMemoryRecord, UUID(broken["id"])).content = "未经审阅的替换内容"
            db.commit()
    finally:
        engine.dispose()
    assert req("admin", "GET", broken_path + "/experience").status_code == 409
    assert req("admin", "POST", broken_path + "/decision", broken_decision).status_code == 409

    restrict(req, src)
    assert req("editor", "GET", path + "/experience").status_code == 403
    assert req("editor", "POST", path + "/decision", decision).status_code == 403
    assert ok(req("admin", "POST", path + "/decision", decision))["effective"]
