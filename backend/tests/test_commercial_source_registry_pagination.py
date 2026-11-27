"""Pagination operates on sources visible to the reader in this space."""

from uuid import UUID

from sqlalchemy import create_engine, func, insert, select, update
from sqlalchemy.orm import Session

from app.models.commercial_intelligence import SourceRegistration
from app.models.decision_studio_entities import KnowledgeSpace
from app.schemas.commercial_intelligence import SourceConfig
from test_r5_commercial_journey import team


def test_mixed_public_private_and_revoked_sources_span_multiple_pages(team, tmp_path):
    request, ids = team
    space = UUID(ids["space"])
    admin, editor = UUID(ids["admin"]), UUID(ids["editor"])

    def key(i):
        return UUID(f"aaaaaaaa-aaaa-aaaa-aaaa-{i:012x}")

    config = SourceConfig(name="示例来源", kind="company", entry_url="https://fixture.invalid/source",
                          authorization_ref="fixture only", approved_domains=["fixture.invalid"],
                          collection_method="authorized_import").model_dump()
    rows = []
    for i in range(1, 313):
        audience = "owner" if i % 3 == 1 else "space"
        rows.append({
            "id": key(i), "space_id": space, "owner_id": editor if i == 1 else admin,
            "name": f"来源 {i}", "access_revoked": i % 3 == 0, "status": "active",
            "config": {**config, "audience": audience}, "request_digest": "a" * 64, "idempotency_key": str(i),
        })
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            other = db.scalars(select(KnowledgeSpace).where(KnowledgeSpace.id != space)).one()
            rows.append({**rows[0], "id": key(313), "space_id": other.id, "owner_id": other.owner_user_id})
            db.execute(insert(SourceRegistration), rows)
            db.execute(update(SourceRegistration).values(created_at=func.current_timestamp()))
            db.commit()
    finally:
        engine.dispose()

    root = f"/api/intelligence/sources?space_id={space}"
    expected = [str(key(i)) for i in range(312, 0, -1) if i % 3 == 2 or i == 1]
    first = request("editor", "GET", root)
    assert first.is_success, first.text
    assert [r["id"] for r in first.json()] == expected[:100]
    second = request("editor", "GET", root + "&after=" + first.json()[-1]["id"])
    assert second.is_success, second.text
    assert [r["id"] for r in second.json()] == expected[100:] and len(second.json()) == 5
    assert request("editor", "GET", root + "&limit=1&after=" + expected[-2]).json()[0]["id"] == str(key(1))
    assert request("editor", "GET", root + "&after=" + expected[-1]).json() == []
    assert request("editor", "GET", f"/api/intelligence/sources/{key(1)}/health").is_success
    assert request("admin", "GET", root + "&limit=2").json()[1]["id"] == str(key(310))
    for i in (4, 3, 313, 999):
        unavailable = request("editor", "GET", root + f"&after={key(i)}")
        assert unavailable.status_code == 404 and unavailable.json()["detail"]["code"] == "source_page_cursor_unavailable"
    assert request("external", "GET", root).status_code == 403
    assert request("editor", "GET", root + "&limit=0").status_code == 422
