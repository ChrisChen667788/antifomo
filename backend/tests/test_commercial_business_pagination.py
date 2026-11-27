"""Business selectors and Today on a migrated workspace larger than one page."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import create_engine, insert, select, update
from sqlalchemy.orm import Session

from app.models.commercial_business import CommercialAccount as Account, CommercialOpportunity as Opportunity
from app.models.commercial_intelligence import SourceRegistration
from test_r5_commercial_journey import sample_opportunity, team


def test_visible_business_pages_and_today(team, tmp_path):
    request, ids = team
    space = ids["space"]
    public, original = sample_opportunity(team)
    private_source = request("admin", "POST", "/api/intelligence/sources", {
        "space_id": space, "idempotency_key": "private-buyers", "name": "我的采购附件",
        "entry_url": "https://private.example/", "approved_domains": ["private.example"],
        "authorization_ref": "owned-sample", "kind": "company", "status": "active", "audience": "owner",
    })
    assert private_source.is_success, private_source.text
    private = request("admin", "POST", f"/api/intelligence/sources/{private_source.json()['id']}/imports", {
        "url": "https://private.example/notice", "title": "采购内部提纲", "body": "项目编号：私有公告",
        "authorization_ref": "owned-sample", "idempotency_key": "private-notice",
    })
    assert private.is_success, private.text
    private_id = private.json()["signals"][0]["id"]

    def key(index):
        return UUID(f"aaaaaaaa-aaaa-aaaa-aaaa-{index:012x}")

    # Generate persisted rows with one public and one owner-only registered source;
    # larger IDs at the same timestamp are intentionally all hidden from the editor.
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            common = {"space_id": UUID(space), "owner_id": UUID(ids["editor"]), "request_digest": "a" * 64}
            accounts, deals = [], []
            for index in range(1, 404):
                sid = public["id"] if index <= 201 else private_id
                fields = {**common, "id": key(index), "idempotency_key": str(index)}
                accounts.append({**fields, "name": f"客户 {index}", "signal_ids": [sid]})
                deals.append({**fields, "account_id": key(index), "signal_id": UUID(sid),
                              "title": f"商机 {index}", "next_action": "复查", "stage": "won"})
            db.execute(insert(Account), accounts)
            db.execute(insert(Opportunity), deals)
            for model in (Account, Opportunity):
                # SQLite-generated timestamps omit fractional seconds. Preserve that
                # actual storage representation across the keyset boundary.
                db.execute(update(model).values(created_at=select(SourceRegistration.created_at)
                    .where(SourceRegistration.id == UUID(private_source.json()["id"])).scalar_subquery()))
            db.execute(update(Account).where(Account.id == UUID(original["account_id"])).values(created_at=datetime(2000, 1, 1)))
            db.execute(update(Opportunity).where(Opportunity.id == UUID(original["id"])).values(created_at=datetime(2000, 1, 1)))
            db.commit()

        for resource, oldest in (("accounts", original["account_id"]), ("opportunities", original["id"])):
            root = f"/api/commercial/{resource}?space_id={space}"
            first = request("editor", "GET", root)
            assert first.is_success, first.text
            assert [r["id"] for r in first.json()] == [str(key(i)) for i in range(201, 1, -1)]
            after = first.json()[-1]["id"]
            second = request("editor", "GET", root + f"&after={after}")
            assert second.is_success, second.text
            assert [r["id"] for r in second.json()] == [str(key(1)), oldest]
            earlier = request("editor", "GET", root + f"&limit=1&after={key(1)}")
            assert [r["id"] for r in earlier.json()] == [oldest]
            assert request("editor", "GET", root + f"&after={oldest}").json() == []
            assert request("admin", "GET", root + "&limit=2").json()[0]["id"] == str(key(403))
            assert request("editor", "GET", root + f"&after={key(403)}").status_code == 404
            assert request("external", "GET", root).status_code == 403

        today = request("editor", "GET", f"/api/commercial/today?space_id={space}")
        assert today.is_success, today.text
        work = today.json()
        assert len(work["closed"]) == 201
        assert {r["id"] for r in work["closed"]} == {str(key(i)) for i in range(1, 202)}
        assert [r["id"] for r in work["evidence_needed"]] == [original["id"]]
    finally:
        engine.dispose()
